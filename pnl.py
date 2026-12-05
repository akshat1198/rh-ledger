"""Realized P&L via signed-FIFO lot matching.

Handles long stock lots (buy then sell) and short option-premium lots
(sell-to-open then buy-to-close) uniformly. Input is a list of normalized
transactions; output is realized events plus week/month/YTD rollups and averages.

Normalized transaction dict:
    {"date": "YYYY-MM-DD", "symbol": str, "side": "buy"|"sell",
     "qty": float, "price": float, "multiplier": 1 (stock) | 100 (option)}
"""
from __future__ import annotations
from collections import defaultdict, deque
from datetime import date


def _sign(x: float) -> int:
    return (x > 0) - (x < 0)


def _run_fifo(txns: list[dict]):
    """Core signed-FIFO. Returns (events, books) where books holds the leftover
    OPEN lots per symbol as deques of [signed_qty, price, mult]."""
    books: dict[str, deque] = defaultdict(deque)
    events: list[dict] = []
    for t in sorted(txns, key=lambda t: t["date"]):
        sym = t["symbol"]
        mult = t.get("multiplier", 1)
        qty = t["qty"] if t["side"] == "buy" else -t["qty"]  # +long / -short
        price = float(t["price"])
        book = books[sym]
        while qty != 0 and book and _sign(book[0][0]) != _sign(qty) and _sign(book[0][0]) != 0:
            lot = book[0]
            match = min(abs(qty), abs(lot[0]))
            if lot[0] > 0:            # long lot closed by a sell
                pnl = (price - lot[1]) * match * mult
            else:                     # short lot covered by a buy
                pnl = (lot[1] - price) * match * mult
            events.append({"date": t["date"], "symbol": sym, "pnl": round(pnl, 2)})
            lot[0] -= _sign(lot[0]) * match
            qty -= _sign(qty) * match
            if lot[0] == 0:
                book.popleft()
        if qty != 0:                  # remainder opens a new lot
            book.append([qty, price, mult])
    return events, books


def realized_events(txns: list[dict], expiries: dict | None = None, as_of: date | None = None) -> list[dict]:
    """Realized P&L events. FIFO matches orders; additionally, an option lot left
    open with NO closing order is booked on its expiration date once that date has
    passed (short = premium kept, long = cost lost) — this captures weekly options
    that expire worthless or are assigned, which Robinhood records without a
    closing order. Pass `expiries` (symbol → 'YYYY-MM-DD') and `as_of` to enable it."""
    events, books = _run_fifo(txns)
    if expiries and as_of:
        for sym, book in books.items():
            exp = expiries.get(sym)
            if not exp:
                continue
            try:
                if date.fromisoformat(exp) >= as_of:
                    continue          # not yet expired — still an open position
            except (ValueError, TypeError):
                continue
            for lot in book:
                sq, price, mult = lot[0], lot[1], lot[2]
                pnl = (abs(sq) * price * mult) if sq < 0 else (-sq * price * mult)
                events.append({"date": exp, "symbol": sym, "pnl": round(pnl, 2)})
    return events


def open_symbols(txns: list[dict], prefix: str | None = None) -> set[str]:
    """Symbols that still have an open lot after FIFO (optionally filtered by a
    symbol prefix, e.g. 'OPT:')."""
    _, books = _run_fifo(txns)
    return {sym for sym, book in books.items() if book and (prefix is None or sym.startswith(prefix))}


def _iso_week_key(d: date) -> str:
    y, w, _ = d.isocalendar()
    return f"{y}-W{w:02d}"


def realized_summary(events: list[dict], today: date) -> dict:
    """Week / month / YTD totals + weekly & monthly averages + per-bucket series
    (for the charts). Averages are YTD-total divided by weeks/months elapsed."""
    ytd = [e for e in events if date.fromisoformat(e["date"]).year == today.year]
    cur_week = _iso_week_key(today)
    cur_month = f"{today.year}-{today.month:02d}"

    by_week: dict[str, float] = defaultdict(float)
    by_month: dict[str, float] = defaultdict(float)
    for e in ytd:
        d = date.fromisoformat(e["date"])
        by_week[_iso_week_key(d)] += e["pnl"]
        by_month[f"{d.year}-{d.month:02d}"] += e["pnl"]

    ytd_total = round(sum(e["pnl"] for e in ytd), 2)
    weeks_elapsed = today.isocalendar()[1]      # ISO week number within the year
    months_elapsed = today.month

    return {
        "week": round(by_week.get(cur_week, 0.0), 2),
        "month": round(by_month.get(cur_month, 0.0), 2),
        "ytd": ytd_total,
        "weekly_avg": round(ytd_total / weeks_elapsed, 2) if weeks_elapsed else 0.0,
        "monthly_avg": round(ytd_total / months_elapsed, 2) if months_elapsed else 0.0,
        "by_week": {k: round(v, 2) for k, v in sorted(by_week.items())},
        "by_month": {k: round(v, 2) for k, v in sorted(by_month.items())},
        "n_events": len(ytd),
    }
