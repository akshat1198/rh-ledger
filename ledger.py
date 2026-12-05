"""Yearly money math — pure, unit-tested.

Growth is measured with deposits stripped out, using Robinhood's own
deposit-adjusted performance line (`perf`: date → value, where the difference
between two dates is the return over that span, net of deposits/withdrawals):

    G  = perf(end) − perf(start)                  total gain (realized + unrealized)
    N  = deposits − withdrawals inside the period
    V1 = equity at period end (live equity for a current period)
    V0 = V1 − N − G                              equity the period started with
    %  = $ ÷ (V0 + N)                            return on money put in

Since 2025 also gets an average per year: $ ÷ years elapsed, and a
money-weighted annual % (`annualized`, XIRR over V0 and each deposit).

Realized = signed-FIFO trade P&L + dividends/interest received; net realized
subtracts margin interest; "unrealized (and other)" is the residual G − net
realized (open-position paper change plus small fees).
"""
from __future__ import annotations
from collections import defaultdict
from datetime import date, datetime, timedelta

FIRST_YEAR = 2025
SINCE = f"since{FIRST_YEAR}"


def periods(today: date) -> list[str]:
    """The tabs: last year and this year (never before FIRST_YEAR), then since FIRST_YEAR.
    Rolls over on Jan 1, e.g. in 2028: 2027, 2028, since2025."""
    years = [y for y in (today.year - 1, today.year) if y >= FIRST_YEAR]
    return [str(y) for y in years] + [SINCE]


def _f(x, default=0.0) -> float:
    try:
        return float(x)
    except (TypeError, ValueError):
        return default


def _day(ts) -> str | None:
    return ts[:10] if isinstance(ts, str) and len(ts) >= 10 else None


# ----------------------------- normalizers -------------------------------
def normalize_transfers(rows) -> list[dict]:
    """unified_transfers → [{date, amount}] (+deposit / −withdrawal), completed only."""
    out = []
    for r in rows or []:
        if r.get("state") != "completed" or r.get("direction") not in ("pull", "push"):
            continue
        d = _day(r.get("completed_at")) or _day(r.get("created_at"))
        if not d:
            continue
        amt = _f(r.get("amount"))
        out.append({"date": d, "amount": amt if r["direction"] == "pull" else -amt})
    return out


def normalize_interest(rows) -> list[dict]:
    """margin_interest charges → [{date, amount}] net of credits, dated by charge."""
    out = []
    for r in rows or []:
        d = _day(r.get("created_at"))
        if d:
            out.append({"date": d, "amount": round(_f(r.get("amount")) - _f(r.get("credit")), 2)})
    return out


def normalize_dividends(rows) -> list[dict]:
    """dividends → [{date, amount}] for paid or reinvested payouts."""
    out = []
    for r in rows or []:
        d = _day(r.get("paid_at"))
        if r.get("state") in ("paid", "reinvested") and d:
            out.append({"date": d, "amount": _f(r.get("amount"))})
    return out


def parse_perf_points(points) -> dict[str, float]:
    """Performance-chart points → {YYYY-MM-DD: value}. Intraday labels are skipped."""
    out = {}
    for p in points or []:
        cd = p.get("cursor_data") or {}
        try:
            d = datetime.strptime((cd.get("label") or {}).get("value", ""), "%b %d, %Y").date()
        except ValueError:
            continue
        v = ((cd.get("price_chart_data") or {}).get("dollar_value_for_return") or {}).get("amount")
        if v is None:
            v = str((cd.get("primary_value") or {}).get("value", "")).replace("$", "").replace(",", "")
        v = _f(v, None)
        if v is not None:
            out[d.isoformat()] = v
    return out


# ----------------------------- helpers -----------------------------------
def period_bounds(period: str, today: date) -> tuple[date, date]:
    if period not in periods(today):
        raise ValueError(f"unknown period {period!r}")
    if period == SINCE:
        return date(FIRST_YEAR, 1, 1), today
    y = int(period)
    return date(y, 1, 1), min(date(y, 12, 31), today)


def merge_official(fifo: list[dict], official: dict | None) -> list[dict]:
    """Robinhood's official daily realized P&L (synced via the Robinhood
    connector; see sync_official.py) wins for every day up to `through`; the
    FIFO estimate only covers days after the last sync."""
    if not official or not official.get("through"):
        return fifo
    through = official["through"]
    events = [{"date": d, "pnl": float(v)} for d, v in (official.get("daily") or {}).items() if d <= through]
    events += [e for e in fifo if e["date"] > through]
    return sorted(events, key=lambda e: e["date"])


def merge_perf(daily: dict[str, float], monthly: dict[str, float]) -> dict[str, float]:
    """Daily points win; monthly points (where the 1st-of-month point is the prior
    trading day's close) only fill history older than the daily range — the two
    disagree on what a same-date key means, so they must never mix."""
    first = min(daily, default=None)
    return {**{k: v for k, v in monthly.items() if first is None or k < first}, **daily}


def perf_at(series: dict[str, float], d: date) -> float | None:
    """Value of the last point on or before `d`."""
    key = d.isoformat()
    best = max((k for k in series if k <= key), default=None)
    return series[best] if best else None


def pct(x, base) -> float | None:
    return round(x / base * 100, 2) if (x is not None and base and base > 0) else None


def annualized(v0: float, flows: list[dict], v1: float, start: date, end: date) -> float | None:
    """Money-weighted annual return in % (XIRR): the yearly rate r at which the
    starting balance plus each deposit, compounded for the time it sat in the
    account, grows to v1:  v0·(1+r)^T + Σ amountᵢ·(1+r)^tᵢ = v1  (years = days/365).
    A deposit made in July counts for half a year, unlike `pct`, which treats
    all money put in as if it were there from day one."""
    yrs = lambda d: max((end - d).days, 0) / 365
    terms = [(v0, yrs(start))] + [(f["amount"], yrs(date.fromisoformat(f["date"]))) for f in flows]
    if yrs(start) <= 0 or sum(a for a, _ in terms) <= 0:
        return None
    fv = lambda r: sum(a * (1 + r) ** t for a, t in terms) - v1
    lo, hi = -0.99, 10.0
    if fv(lo) > 0 or fv(hi) < 0:
        return None
    for _ in range(200):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if fv(mid) < 0 else (lo, mid)
    return round((lo + hi) / 2 * 100, 2)


def _sum(rows, lo: date, hi: date, field: str = "amount") -> float:
    lo_s, hi_s = lo.isoformat(), hi.isoformat()
    return round(sum(r[field] for r in rows if lo_s <= r["date"] <= hi_s), 2)


def _months(lo: date, hi: date):
    y, m = lo.year, lo.month
    while (y, m) <= (hi.year, hi.month):
        yield y, m
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)


def _month_end(y: int, m: int) -> date:
    return (date(y + 1, 1, 1) if m == 12 else date(y, m + 1, 1)) - timedelta(days=1)


# ----------------------------- summary -----------------------------------
def summarize(period: str, today: date, *, equity_now, perf, transfers, trades,
              dividends, interest) -> dict:
    """Every number on the page for one period. `trades` are pnl.realized_events
    ({date, pnl}); the other lists are normalized {date, amount} rows."""
    start, end = period_bounds(period, today)
    is_current = end == today
    trades = [{"date": t["date"], "amount": t["pnl"]} for t in trades]

    deposits = round(sum(t["amount"] for t in transfers if t["amount"] > 0 and start.isoformat() <= t["date"] <= end.isoformat()), 2)
    withdrawals = round(-sum(t["amount"] for t in transfers if t["amount"] < 0 and start.isoformat() <= t["date"] <= end.isoformat()), 2)
    net = round(deposits - withdrawals, 2)

    r_trades, r_divs = _sum(trades, start, end), _sum(dividends, start, end)
    r_total = round(r_trades + r_divs, 2)
    i_total = _sum(interest, start, end)
    n_total = round(r_total - i_total, 2)

    # this-week / this-month figures only make sense when the period includes today
    r_week = r_month = i_month = n_month = None
    if is_current:
        wk_lo, mo_lo = today - timedelta(days=today.weekday()), today.replace(day=1)
        r_week = round(_sum(trades, wk_lo, today) + _sum(dividends, wk_lo, today), 2)
        r_month = round(_sum(trades, mo_lo, today) + _sum(dividends, mo_lo, today), 2)
        i_month = _sum(interest, mo_lo, today)
        n_month = round(r_month - i_month, 2)

    growth = None
    p_start = perf_at(perf, start)        # Jan 1 is never a trading day → the prior close
    p_end = perf_at(perf, end) if not is_current else perf_at(perf, today)
    p_now = perf_at(perf, today)
    if None not in (p_start, p_end, p_now, equity_now):
        g = round(p_end - p_start, 2)
        later_net = _sum(transfers, end + timedelta(days=1), today)
        v1 = round(equity_now if is_current else equity_now - later_net - (p_now - p_end), 2)
        v0 = round(v1 - net - g, 2)
        if abs(v0) < 1:                     # rounding dust on an empty account
            v0 = 0.0
        base = round(v0 + net, 2)
        unreal = round(g - n_total, 2)
        growth = {
            "start_value": v0, "end_value": v1, "capital_base": base,
            "total": g, "total_pct": pct(g, base),
            "net_realized": n_total, "net_realized_pct": pct(n_total, base),
            "unrealized": unreal, "unrealized_pct": pct(unreal, base),
            "annual": None,
        }
        if period == SINCE:                 # multi-year: average per year, money-weighted
            yrs = (end - start).days / 365
            flows = [t for t in transfers if start.isoformat() <= t["date"] <= end.isoformat()]
            growth["annual"] = {
                "years": round(yrs, 2),
                "total_per_year": round(g / yrs, 2),
                "total_pct": annualized(v0, flows, v1, start, end),
                "net_realized_per_year": round(n_total / yrs, 2),
                "net_realized_pct": annualized(v0, flows, v0 + net + n_total, start, end),
            }
    base = growth["capital_base"] if growth else None

    monthly = []
    for y, m in _months(start, end):
        lo, hi = date(y, m, 1), min(_month_end(y, m), end)
        rz = round(_sum(trades, lo, hi) + _sum(dividends, lo, hi), 2)
        it = _sum(interest, lo, hi)
        monthly.append({"month": f"{y}-{m:02d}", "net_deposits": _sum(transfers, lo, hi),
                        "realized": rz, "interest": it, "net_realized": round(rz - it, 2)})

    return {
        "period": period, "start": start.isoformat(), "end": end.isoformat(),
        "is_current": is_current,
        "money_in": {"deposits": deposits, "withdrawals": withdrawals, "net": net},
        "growth": growth,
        "realized": {"trades": r_trades, "dividends": r_divs, "total": r_total,
                     "week": r_week, "month": r_month,
                     "week_pct": pct(r_week, base), "month_pct": pct(r_month, base),
                     "total_pct": pct(r_total, base)},
        "interest": {"month": i_month, "total": i_total},
        "net_realized": {"month": n_month, "total": n_total,
                         "month_pct": pct(n_month, base), "total_pct": pct(n_total, base)},
        "monthly": monthly,
    }
