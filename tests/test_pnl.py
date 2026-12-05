"""Known-value tests for realized P&L (signed-FIFO)."""
from datetime import date
import pnl as P


def test_simple_stock_gain():
    txns = [
        {"date": "2026-01-05", "symbol": "TSLA", "side": "buy", "qty": 10, "price": 100, "multiplier": 1},
        {"date": "2026-01-10", "symbol": "TSLA", "side": "sell", "qty": 10, "price": 110, "multiplier": 1},
    ]
    ev = P.realized_events(txns)
    assert len(ev) == 1 and ev[0]["pnl"] == 100.0  # (110-100)*10


def test_short_option_premium_kept():
    # sell-to-open a put @ $2.00, buy-to-close @ $0.50 → keep $1.50 * 100 = $150
    txns = [
        {"date": "2026-02-02", "symbol": "TSLA_P", "side": "sell", "qty": 1, "price": 2.00, "multiplier": 100},
        {"date": "2026-02-06", "symbol": "TSLA_P", "side": "buy", "qty": 1, "price": 0.50, "multiplier": 100},
    ]
    ev = P.realized_events(txns)
    assert len(ev) == 1 and ev[0]["pnl"] == 150.0


def test_partial_and_multiple_lots_fifo():
    # buy 5@100, buy 5@120, sell 8@130 → close 5@100 (+150) then 3@120 (+30) = +180 total, one date
    txns = [
        {"date": "2026-03-01", "symbol": "X", "side": "buy", "qty": 5, "price": 100, "multiplier": 1},
        {"date": "2026-03-02", "symbol": "X", "side": "buy", "qty": 5, "price": 120, "multiplier": 1},
        {"date": "2026-03-10", "symbol": "X", "side": "sell", "qty": 8, "price": 130, "multiplier": 1},
    ]
    ev = P.realized_events(txns)
    assert round(sum(e["pnl"] for e in ev), 2) == 180.0


def test_expired_short_option_books_premium():
    # sold a put, never bought back — expired/assigned → premium is realized on expiry
    txns = [{"date": "2026-06-01", "symbol": "OPT:x", "side": "sell", "qty": 1, "price": 2.0, "multiplier": 100}]
    ev = P.realized_events(txns, expiries={"OPT:x": "2026-06-19"}, as_of=date(2026, 7, 1))
    assert len(ev) == 1 and ev[0]["pnl"] == 200.0 and ev[0]["date"] == "2026-06-19"
    # same lot but expiry still in the future → NOT booked (open position)
    assert P.realized_events(txns, expiries={"OPT:x": "2026-07-19"}, as_of=date(2026, 7, 1)) == []
    # without expiries map, behaviour is unchanged (no booking)
    assert P.realized_events(txns) == []


def test_expired_long_option_books_loss():
    txns = [{"date": "2026-06-01", "symbol": "OPT:y", "side": "buy", "qty": 2, "price": 1.5, "multiplier": 100}]
    ev = P.realized_events(txns, expiries={"OPT:y": "2026-06-19"}, as_of=date(2026, 7, 1))
    assert len(ev) == 1 and ev[0]["pnl"] == -300.0   # lost the full premium paid


def test_cross_year_lot_matching():
    # bought before the year, sold this year — the realized event belongs to the
    # sell year and matches the prior-year lot (regression for the YTD-only bug)
    txns = [
        {"date": "2025-06-01", "symbol": "TSLA", "side": "buy", "qty": 10, "price": 100, "multiplier": 1},
        {"date": "2026-02-01", "symbol": "TSLA", "side": "sell", "qty": 10, "price": 150, "multiplier": 1},
    ]
    ev = P.realized_events(txns)
    assert len(ev) == 1 and ev[0]["pnl"] == 500.0 and ev[0]["date"] == "2026-02-01"
    s = P.realized_summary(ev, date(2026, 3, 1))
    assert s["ytd"] == 500.0


def test_summary_buckets_and_averages():
    events = [
        {"date": "2026-01-08", "symbol": "A", "pnl": 100.0},   # week 2, jan
        {"date": "2026-01-15", "symbol": "A", "pnl": 200.0},   # week 3, jan
        {"date": "2025-12-30", "symbol": "A", "pnl": 999.0},   # prior year — excluded from YTD
    ]
    today = date(2026, 1, 20)   # ISO week 4, month 1
    s = P.realized_summary(events, today)
    assert s["ytd"] == 300.0
    assert s["month"] == 300.0                 # both Jan events
    assert s["week"] == 0.0                     # nothing in ISO week 4
    assert s["weekly_avg"] == round(300.0 / 4, 2)     # 4 weeks elapsed
    assert s["monthly_avg"] == 300.0                  # 1 month elapsed
    assert "2026-01" in s["by_month"]
