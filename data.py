"""Robinhood fetchers — read-only. Reuses the cached robin_stocks session
(~/.tokens/robinhood.pickle); a phone push is needed only when it has expired.
Functions raise on hard failure; app.py degrades per section.
"""
from __future__ import annotations
import io
import os
import threading
from contextlib import redirect_stdout
from datetime import date

import robin_stocks.robinhood as rh
from robin_stocks.robinhood import globals as rh_globals, urls
from robinhood_mcp.auth import login as _rh_login

import pnl

try:  # silence robin_stocks' spinner / stray prints
    from robin_stocks.robinhood import helper as _rh_helper
    _rh_helper.set_output(open(os.devnull, "w"))
except Exception:
    pass

_LOCK = threading.Lock()
_LOGGED_IN = False
_ACCT: str | None = None
_SYMBOL_CACHE: dict[str, str] = {}
_PERF_URL = ("https://bonfire.robinhood.com/portfolio/performance/{acct}"
             "?chart_style=PERFORMANCE&chart_type=historical_portfolio"
             "&include_all_hours=false&display_span={span}")


def ensure_login() -> None:
    global _LOGGED_IN, _ACCT
    with _LOCK:
        if not _LOGGED_IN:
            with redirect_stdout(io.StringIO()):
                _rh_login()            # reuses cached session; push only if expired
            _ACCT = rh.profiles.load_account_profile(info="account_number")
            _LOGGED_IN = True


def account_number() -> str:
    """The account this ledger reads (Robinhood's default account for the login)."""
    ensure_login()
    return _ACCT


def _f(x, default=None):
    try:
        return float(x)
    except (TypeError, ValueError):
        return default


def _get_json(url: str) -> dict:
    res = rh_globals.SESSION.get(url)
    res.raise_for_status()
    return res.json()


def _all_pages(url: str) -> list[dict]:
    """Follow `next` links ourselves — robin_stocks' pagination 404s or is skipped."""
    rows = []
    while url:
        j = _get_json(url)
        rows += j.get("results") or []
        url = j.get("next")
    return rows


# ----------------------------- snapshot (fast) ---------------------------
def account_snapshot() -> dict:
    """Portfolio value (what the app shows), today's change, margin in use."""
    ensure_login()
    pp = rh.profiles.load_portfolio_profile() or {}
    mb = (rh.profiles.load_account_profile() or {}).get("margin_balances") or {}
    eq_core = _f(pp.get("equity"))
    eq_ext = _f(pp.get("extended_hours_portfolio_equity"))
    equity = eq_ext if eq_ext is not None else eq_core   # app shows the after-hours value
    prev = _f(pp.get("portfolio_equity_previous_close") or pp.get("equity_previous_close"))
    chg = round(equity - prev, 2) if (equity is not None and prev) else None
    portfolio_cash = _f(mb.get("portfolio_cash"))
    return {
        "equity": equity,
        "day_change": chg,
        "day_change_pct": round(chg / prev * 100, 2) if (chg is not None and prev) else None,
        "market_value": _f(pp.get("extended_hours_market_value") or pp.get("market_value")),
        "margin_used": round(max(0.0, -portfolio_cash), 2) if portfolio_cash is not None else None,
        "interest_accruing": _f(mb.get("outstanding_interest")),
    }


# ----------------------------- history (slow) ----------------------------
def perf_points(span: str) -> list[dict]:
    ensure_login()
    j = _get_json(_PERF_URL.format(acct=_ACCT, span=span))
    return [p for line in (j.get("lines") or [])[:1]
            for seg in line.get("segments") or [] for p in seg.get("points") or []]


def transfers() -> list[dict]:
    ensure_login()
    return _all_pages(urls.unifiedtransfers_url())


def margin_interest() -> list[dict]:
    ensure_login()
    return rh.account.get_margin_interest() or []


def dividends_and_interest() -> list[dict]:
    """Dividends plus cash-sweep interest, both as raw dividend-shaped rows."""
    ensure_login()
    rows = list(rh.account.get_dividends() or [])
    for p in rh.account.get_interest_payments() or []:
        if p.get("direction") == "credit":
            rows.append({"state": "paid", "paid_at": p.get("pay_date"),
                         "amount": (p.get("amount") or {}).get("amount")})
    return rows


# ----------------------------- realized trades ---------------------------
def _id_from_url(url: str) -> str:
    return url.rstrip("/").split("/")[-1] if url else ""


def _symbol_for_url(url: str) -> str:
    if url in _SYMBOL_CACHE:
        return _SYMBOL_CACHE[url]
    try:
        sym = rh.stocks.get_symbol_by_url(url)
    except Exception:
        sym = _id_from_url(url)
    _SYMBOL_CACHE[url] = sym
    return sym


def _transactions() -> list[dict]:
    """ALL filled stock + option orders → pnl.py transactions. Full history is
    required for correct FIFO (a lot sold this year may have opened years ago)."""
    txns: list[dict] = []
    for o in (rh.orders.get_all_stock_orders() or []):
        if o.get("state") != "filled":
            continue
        sym = _symbol_for_url(o.get("instrument", ""))
        for ex in (o.get("executions") or []):
            qty, price = _f(ex.get("quantity")), _f(ex.get("price"))
            when = (ex.get("timestamp") or o.get("last_transaction_at") or "")[:10]
            if None in (qty, price) or not when:
                continue
            txns.append({"date": when, "symbol": sym, "side": o.get("side"),
                         "qty": qty, "price": price, "multiplier": 1})
    for o in (rh.orders.get_all_option_orders() or []):
        if o.get("state") != "filled":
            continue
        when = (o.get("last_transaction_at") or o.get("created_at") or "")[:10]
        for leg in (o.get("legs") or []):
            cid = _id_from_url(leg.get("option", ""))
            side = leg.get("side")
            for ex in (leg.get("executions") or []):
                qty, price = _f(ex.get("quantity")), _f(ex.get("price"))
                w = (ex.get("timestamp") or when or "")[:10]
                if None in (qty, price) or not w or side not in ("buy", "sell"):
                    continue
                txns.append({"date": w, "symbol": f"OPT:{cid}", "side": side,
                             "qty": qty, "price": price, "multiplier": 100})
    return txns


def _option_expirations(symbols) -> dict:
    out = {}
    for sym in symbols:
        try:
            inst = rh.options.get_option_instrument_data_by_id(sym[4:]) or {}
            out[sym] = inst.get("expiration_date")
        except Exception:
            out[sym] = None
    return out


def realized_trade_events() -> list[dict]:
    """Signed-FIFO realized events, including option lots that expired/assigned
    with no closing order (booked on their expiration date)."""
    ensure_login()
    txns = _transactions()
    expiries = _option_expirations(pnl.open_symbols(txns, prefix="OPT:"))
    return pnl.realized_events(txns, expiries=expiries, as_of=date.today())
