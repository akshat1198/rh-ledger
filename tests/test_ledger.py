from datetime import date
import pytest
import ledger as L


# ----------------------------- normalizers -------------------------------
def test_transfers_completed_only_signed_by_direction():
    rows = [
        {"direction": "pull", "state": "completed", "amount": "1000", "created_at": "2025-03-01T10:00:00-05:00", "completed_at": "2025-03-03T09:00:00-05:00"},
        {"direction": "push", "state": "completed", "amount": "250.50", "created_at": "2025-04-01T10:00:00-04:00", "completed_at": None},
        {"direction": "pull", "state": "cancelled", "amount": "5000", "created_at": "2025-04-02T10:00:00-04:00"},
        {"direction": "pull", "state": "reversed", "amount": "700", "created_at": "2025-04-03T10:00:00-04:00"},
        {"direction": "pull", "state": "failed", "amount": "9", "created_at": "2025-04-04T10:00:00-04:00"},
    ]
    assert L.normalize_transfers(rows) == [
        {"date": "2025-03-03", "amount": 1000.0},   # landed date wins over created
        {"date": "2025-04-01", "amount": -250.5},
    ]


def test_margin_charges_net_of_credit():
    rows = [{"amount": "525.73", "credit": "0.00", "created_at": "2026-10-15T04:27:45Z"},
            {"amount": "100.00", "credit": "20.00", "created_at": "2026-09-15T04:27:45Z"}]
    assert L.normalize_interest(rows) == [{"date": "2026-10-15", "amount": 525.73},
                                          {"date": "2026-09-15", "amount": 80.0}]


def test_dividends_paid_or_reinvested_only():
    rows = [{"amount": "1.50", "state": "paid", "paid_at": "2026-01-10T00:00:00Z"},
            {"amount": "0.16", "state": "reinvested", "paid_at": "2026-07-23T00:54:24Z"},
            {"amount": "3.00", "state": "pending", "paid_at": None},
            {"amount": "2.00", "state": "voided", "paid_at": "2026-02-01T00:00:00Z"}]
    assert L.normalize_dividends(rows) == [{"date": "2026-01-10", "amount": 1.5},
                                           {"date": "2026-07-23", "amount": 0.16}]


def test_perf_points_parse_labels_and_values():
    pts = [{"cursor_data": {"label": {"value": "Dec 31, 2025"},
                            "price_chart_data": {"dollar_value_for_return": {"amount": "163896.88"}}}},
           {"cursor_data": {"label": {"value": "Jan 2, 2026"},
                            "primary_value": {"value": "$162,110.57"}}},          # fallback to display string
           {"cursor_data": {"label": {"value": "9:30 AM"}}}]                        # unparseable → skipped
    assert L.parse_perf_points(pts) == {"2025-12-31": 163896.88, "2026-01-02": 162110.57}


# ----------------------------- periods -----------------------------------
TODAY = date(2026, 10, 30)


@pytest.mark.parametrize("period,expected", [
    ("2025", (date(2025, 1, 1), date(2025, 12, 31))),
    ("2026", (date(2026, 1, 1), TODAY)),           # current year ends today
    ("since2025", (date(2025, 1, 1), TODAY)),
])
def test_period_bounds(period, expected):
    assert L.period_bounds(period, TODAY) == expected


def test_period_bounds_rejects_unknown():
    with pytest.raises(ValueError):
        L.period_bounds("2019", TODAY)


def test_perf_at_uses_last_point_on_or_before():
    s = {"2025-12-01": 10.0, "2025-12-31": 20.0, "2026-01-02": 30.0}
    assert L.perf_at(s, date(2025, 12, 31)) == 20.0
    assert L.perf_at(s, date(2026, 1, 1)) == 20.0
    assert L.perf_at(s, date(2025, 11, 1)) is None


def test_pct_guards_zero_or_negative_base():
    assert L.pct(50, 1000) == 5.0
    assert L.pct(50, 0) is None
    assert L.pct(50, -10) is None


# ----------------------------- summary -----------------------------------
# A small world: account empty at end of 2024; deposits through 2025/2026.
PERF = {"2024-12-01": 1000.0, "2025-01-01": 1000.0, "2025-12-31": 1500.0, "2026-10-30": 1300.0}
TRANSFERS = [{"date": "2025-02-01", "amount": 10000.0},
             {"date": "2025-06-01", "amount": -1000.0},
             {"date": "2026-03-01", "amount": 5000.0}]
TRADES = [{"date": "2025-05-05", "pnl": 900.0},
          {"date": "2026-10-28", "pnl": 120.0},        # this ISO week (W44) and month
          {"date": "2026-10-05", "pnl": -20.0},        # this month, earlier week
          {"date": "2026-02-10", "pnl": -400.0}]
DIVS = [{"date": "2026-07-23", "amount": 10.0}]
INTEREST = [{"date": "2025-12-19", "amount": 50.0}, {"date": "2026-10-15", "amount": 30.0},
            {"date": "2026-09-15", "amount": 40.0}]
# equity now must equal V0(≈0) + all net deposits + all growth:
#   0 + 14000 + (1300 - 1000) = 14300
EQUITY_NOW = 14300.0


def summary(period):
    return L.summarize(period, TODAY, equity_now=EQUITY_NOW, perf=PERF, transfers=TRANSFERS,
                       trades=TRADES, dividends=DIVS, interest=INTEREST)


def test_since2025_growth_strips_deposits():
    s = summary("since2025")
    assert s["money_in"] == {"deposits": 15000.0, "withdrawals": 1000.0, "net": 14000.0}
    g = s["growth"]
    assert g["start_value"] == 0.0
    assert g["end_value"] == 14300.0
    assert g["capital_base"] == 14000.0
    assert g["total"] == 300.0
    assert g["total_pct"] == pytest.approx(300 / 14000 * 100, abs=0.01)
    # reconciliation identity: end = start + net deposits + growth
    assert g["start_value"] + s["money_in"]["net"] + g["total"] == pytest.approx(g["end_value"])


def test_past_year_end_value_rolled_back_from_today():
    s = summary("2025")
    g = s["growth"]
    # 2025: growth = 1500-1000 = 500, net deposits 9000, start ≈ 0 → end 9500
    assert g["total"] == 500.0
    assert g["end_value"] == 9500.0
    assert g["start_value"] == 0.0
    assert s["money_in"]["net"] == 9000.0


def test_current_year_start_value_is_prior_year_end():
    g = summary("2026")["growth"]
    assert g["start_value"] == 9500.0           # carries over from 2025 end
    assert g["capital_base"] == 14500.0         # 9500 + 5000 deposited in 2026
    assert g["total"] == -200.0                 # 1300 - 1500


def test_realized_breakdown_and_net_of_interest():
    s = summary("2026")
    r = s["realized"]
    assert r["trades"] == -300.0                # -400 -20 +120
    assert r["dividends"] == 10.0
    assert r["total"] == -290.0
    assert r["week"] == 120.0
    assert r["month"] == 100.0                  # Oct: 120 - 20
    i = s["interest"]
    assert i["month"] == 30.0 and i["total"] == 70.0
    n = s["net_realized"]
    assert n["month"] == 70.0                   # 100 - 30
    assert n["total"] == -360.0                 # -290 - 70
    # unrealized (and other) is the residual of total growth
    assert s["growth"]["unrealized"] == pytest.approx(-200.0 - (-360.0))
    assert s["growth"]["net_realized_pct"] == pytest.approx(-360 / 14500 * 100, abs=0.01)


def test_past_period_has_no_week_or_month_figures():
    s = summary("2025")
    assert s["realized"]["week"] is None and s["realized"]["month"] is None
    assert s["interest"]["month"] is None and s["net_realized"]["month"] is None
    assert s["is_current"] is False


def test_monthly_table_rows_cover_period():
    rows = summary("2025")["monthly"]
    assert [r["month"] for r in rows] == [f"2025-{m:02d}" for m in range(1, 13)]
    feb = rows[1]; may = rows[4]; dec = rows[11]
    assert feb["net_deposits"] == 10000.0
    assert may["realized"] == 900.0
    assert dec["interest"] == 50.0 and dec["net_realized"] == -50.0


def test_missing_perf_degrades_growth_not_everything():
    s = L.summarize("2026", TODAY, equity_now=EQUITY_NOW, perf={}, transfers=TRANSFERS,
                    trades=TRADES, dividends=DIVS, interest=INTEREST)
    assert s["growth"] is None
    assert s["realized"]["total"] == -290.0


def test_merge_perf_daily_wins_monthly_only_fills_older_history():
    monthly = {"2025-01-01": 1.0, "2025-12-01": 2.0, "2026-01-01": 3.0}   # 1st-of-month = prior close
    daily = {"2025-11-28": 2.0, "2025-12-01": 2.5, "2025-12-31": 3.0}
    assert L.merge_perf(daily, monthly) == {"2025-01-01": 1.0, **daily}


def test_year_start_reads_jan1_monthly_point_as_prior_close():
    # only monthly data: the Jan 1 point is the Dec 31 close and must be used as V0's anchor
    perf = {"2025-12-01": 900.0, "2026-01-01": 1500.0, "2026-10-30": 1300.0}
    g = L.summarize("2026", TODAY, equity_now=EQUITY_NOW, perf=perf, transfers=TRANSFERS,
                    trades=[], dividends=[], interest=[])["growth"]
    assert g["total"] == -200.0


# ----------------------------- official realized merge --------------------
def test_merge_official_replaces_fifo_through_sync_date_only():
    fifo = [{"date": "2026-05-19", "pnl": -4412.42}, {"date": "2026-10-29", "pnl": 10.0},
            {"date": "2026-10-31", "pnl": 99.0}]
    official = {"through": "2026-10-30", "daily": {"2026-05-19": -529.42, "2026-10-30": 714.0}}
    assert L.merge_official(fifo, official) == [
        {"date": "2026-05-19", "pnl": -529.42},
        {"date": "2026-10-30", "pnl": 714.0},
        {"date": "2026-10-31", "pnl": 99.0},      # after the sync → FIFO estimate
    ]


def test_merge_official_without_sync_is_plain_fifo():
    fifo = [{"date": "2026-05-19", "pnl": -4412.42}]
    assert L.merge_official(fifo, None) == fifo
    assert L.merge_official(fifo, {}) == fifo


# ----------------------------- annual average ----------------------------
def test_annualized_no_deposits_is_compound_rate():
    # 100 grows to 121 over exactly 2 years (730 days) → 10%/yr
    r = L.annualized(100.0, [], 121.0, date(2025, 1, 1), date(2027, 1, 1))
    assert r == pytest.approx(10.0, abs=0.01)


def test_annualized_deposit_on_day_one_counts_full_period():
    # empty account, 1000 in on day one, 1100 a year later → 10%
    r = L.annualized(0.0, [{"date": "2025-01-01", "amount": 1000.0}], 1100.0,
                     date(2025, 1, 1), date(2026, 1, 1))
    assert r == pytest.approx(10.0, abs=0.01)


def test_annualized_weights_late_deposits_by_time_in_account():
    # same $100 gain, but half the money arrived mid-year: the rate must be HIGHER
    # than gain ÷ money put in (100/2000 = 5%), and must solve the NPV equation
    flows = [{"date": "2025-07-02", "amount": 1000.0}]
    start, end = date(2025, 1, 1), date(2026, 1, 1)
    r = L.annualized(1000.0, flows, 2100.0, start, end)
    assert r > 5.0
    g = 1 + r / 100
    yrs = lambda d: (end - d).days / 365
    fv = 1000 * g ** yrs(start) + 1000 * g ** yrs(date(2025, 7, 2))
    assert fv == pytest.approx(2100.0, abs=0.05)


def test_annualized_needs_a_positive_base():
    assert L.annualized(0.0, [], 0.0, date(2025, 1, 1), date(2026, 1, 1)) is None


def test_since2025_has_annual_average_years_dont():
    g = summary("since2025")["growth"]
    a = g["annual"]
    yrs = (TODAY - date(2025, 1, 1)).days / 365
    assert a["years"] == pytest.approx(yrs, abs=0.01)
    assert a["total_per_year"] == pytest.approx(300 / yrs, abs=0.01)
    net_realized = g["net_realized"]
    assert a["net_realized_per_year"] == pytest.approx(net_realized / yrs, abs=0.01)
    assert a["total_pct"] is not None and a["net_realized_pct"] is not None
    # realized beat total in this world (unrealized is negative) → its rate is higher
    assert (a["net_realized_pct"] > a["total_pct"]) == (net_realized > g["total"])
    assert summary("2026")["growth"]["annual"] is None
    assert summary("2025")["growth"]["annual"] is None


# ----------------------------- rolling year tabs -------------------------
@pytest.mark.parametrize("today,expected", [
    (date(2025, 6, 1), ["2025", "since2025"]),              # no year before 2025 to show
    (date(2026, 12, 5), ["2025", "2026", "since2025"]),
    (date(2027, 1, 1), ["2026", "2027", "since2025"]),       # rolls over on Jan 1
    (date(2028, 3, 1), ["2027", "2028", "since2025"]),
])
def test_periods_are_last_year_this_year_and_since2025(today, expected):
    assert L.periods(today) == expected


def test_period_bounds_follow_the_calendar_in_later_years():
    today = date(2028, 3, 1)
    assert L.period_bounds("2027", today) == (date(2027, 1, 1), date(2027, 12, 31))   # full past year
    assert L.period_bounds("2028", today) == (date(2028, 1, 1), today)                 # current year so far
    assert L.period_bounds("since2025", today) == (date(2025, 1, 1), today)
    with pytest.raises(ValueError):
        L.period_bounds("2026", today)        # no longer a tab
    with pytest.raises(ValueError):
        L.period_bounds("2029", today)        # future


def test_summary_in_a_later_year():
    s = L.summarize("2027", date(2028, 3, 1), equity_now=EQUITY_NOW, perf=PERF, transfers=TRANSFERS,
                    trades=TRADES, dividends=DIVS, interest=INTEREST)
    assert (s["start"], s["end"], s["is_current"]) == ("2027-01-01", "2027-12-31", False)
