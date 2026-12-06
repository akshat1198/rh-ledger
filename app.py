"""RH Ledger — FastAPI. One JSON endpoint plus the static page.

Per-source fail-soft: a source that errors is reported in `errors` and every
number that depends on it is withheld (never computed from a silently-empty
list — missing deposits would masquerade as gains).
"""
from __future__ import annotations
import threading
import time
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles

import data as D
import ledger as L
from sync_official import load as load_official

STATIC = Path(__file__).parent / "static"
INSTANCE = Path(__file__).parent / ".instance"   # this copy's random id, written by launch.py
_cache: dict[str, tuple[float, object]] = {}
_cache_lock = threading.Lock()

# source → (ttl seconds, fetch+normalize)
SOURCES = {
    "snapshot": (30, D.account_snapshot),
    "perf": (600, lambda: L.merge_perf(L.parse_perf_points(D.perf_points("year")),
                                       L.parse_perf_points(D.perf_points("all")))),
    "transfers": (600, lambda: L.normalize_transfers(D.transfers())),
    "interest": (600, lambda: L.normalize_interest(D.margin_interest())),
    "dividends": (600, lambda: L.normalize_dividends(D.dividends_and_interest())),
    "trades": (600, D.realized_trade_events),
}


@asynccontextmanager
async def _lifespan(_app):
    # pre-warm in the background — the full order history is the slow part
    threading.Thread(target=_load, args=(False,), daemon=True).start()
    yield


app = FastAPI(title="RH Ledger", lifespan=_lifespan)


def _today():
    return datetime.now(ZoneInfo("America/New_York")).date()


def _get(name: str, refresh: bool):
    ttl, fn = SOURCES[name]
    hit = _cache.get(name)
    if hit and not refresh and time.time() - hit[0] < ttl:
        return hit[1]
    with _cache_lock:                      # one fetch at a time; robin_stocks is a global session
        hit = _cache.get(name)
        if hit and not refresh and time.time() - hit[0] < ttl:
            return hit[1]
        val = fn()
        _cache[name] = (time.time(), val)
        return val


def _load(refresh: bool) -> tuple[dict, dict]:
    vals, errors = {}, {}
    for name in SOURCES:
        try:
            vals[name] = _get(name, refresh)
        except Exception as e:             # noqa: BLE001 — degrade this source only
            vals[name], errors[name] = None, f"{type(e).__name__}: {e}"[:200]
    return vals, errors


@app.get("/api/summary")
def api_summary(period: str | None = None, refresh: bool = False):
    today = _today()
    tabs = L.periods(today)
    period = period or tabs[-2]                     # default: the current year
    if period not in tabs:
        raise HTTPException(400, f"period must be one of {tabs}")
    v, errors = _load(refresh)
    snap = v["snapshot"] or {}
    official = load_official()
    trades = L.merge_official(v["trades"], official) if v["trades"] is not None else None
    s = L.summarize(period, today,
                    equity_now=snap.get("equity"), perf=v["perf"] or {},
                    transfers=v["transfers"] or [], trades=trades or [],
                    dividends=v["dividends"] or [], interest=v["interest"] or [])
    # withhold anything computed from a failed source
    if v["transfers"] is None:
        s["money_in"] = s["growth"] = None
    if v["trades"] is None or v["dividends"] is None:
        s["realized"] = None
    if v["interest"] is None:
        s["interest"] = None
    if None in (v["trades"], v["dividends"], v["interest"]):
        s["net_realized"] = None
        if s["growth"]:
            for k in ("net_realized", "net_realized_pct", "unrealized", "unrealized_pct"):
                s["growth"][k] = None
            if s["growth"]["annual"]:
                s["growth"]["annual"]["net_realized_per_year"] = s["growth"]["annual"]["net_realized_pct"] = None
    s["official_through"] = (official or {}).get("through")
    s["snapshot"] = v["snapshot"]
    s["errors"] = errors
    s["as_of"] = datetime.now(ZoneInfo("America/New_York")).isoformat(timespec="seconds")
    s["periods"] = tabs
    return s


@app.get("/api/account")
def account():
    """Which account the ledger shows, so the /ledger skill syncs realized P&L
    for the same one (people with several accounts would otherwise mix them up)."""
    try:
        return {"account_number": D.account_number()}
    except Exception as e:
        raise HTTPException(503, f"Robinhood login failed: {e}")


@app.get("/api/instance")
def instance():
    """This copy's random id (.instance, written by launch.py). The launcher uses it to tell its
    own server from another person's ledger on the same computer (each gets its own port)."""
    return {"id": INSTANCE.read_text().strip() if INSTANCE.exists() else None}


@app.get("/")
def index():
    """The page, with ?v=<file mtime> on its script and stylesheet: a changed file
    gets a new URL, so no browser cache (Safari's is the stubborn one) can serve
    a stale copy after an update."""
    html = (STATIC / "index.html").read_text()
    for name in ("app.js", "styles.css"):
        v = int((STATIC / name).stat().st_mtime)
        html = html.replace(f'"/static/{name}"', f'"/static/{name}?v={v}"')
    return HTMLResponse(html)


app.mount("/static", StaticFiles(directory=STATIC), name="static")


@app.middleware("http")
async def revalidate(request, call_next):
    """Make the browser check for a newer page/script on every load (a cheap 304
    when unchanged). Without it, Chrome guesses a cache lifetime and keeps
    serving the old app.js for days after an update."""
    resp = await call_next(request)
    if request.url.path == "/" or request.url.path.startswith("/static/"):
        resp.headers["Cache-Control"] = "no-cache"
    return resp
