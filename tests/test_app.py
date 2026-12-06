"""API fail-soft rules, with every Robinhood source stubbed (no network)."""
import pytest
from fastapi.testclient import TestClient

import app as A

STUBS = {
    "snapshot": lambda: {"equity": 14300.0, "day_change": 0.0, "day_change_pct": 0.0,
                         "market_value": 20000.0, "margin_used": 5700.0, "interest_accruing": 1.0},
    "perf": lambda: {"2025-01-01": 1000.0, "2025-12-31": 1500.0, "2026-01-02": 1300.0},
    "transfers": lambda: [{"date": "2025-02-01", "amount": 14000.0}],
    "interest": lambda: [{"date": "2025-12-19", "amount": 50.0}],
    "dividends": lambda: [],
    "trades": lambda: [{"date": "2025-05-05", "pnl": 900.0}],
}


def boom():
    raise RuntimeError("upstream down")


@pytest.fixture
def client(monkeypatch):
    def use(official=None, **overrides):
        A._cache.clear()
        monkeypatch.setattr(A, "load_official", lambda: official)
        monkeypatch.setattr(A, "SOURCES", {k: (0, overrides.get(k, f)) for k, f in STUBS.items()})
        return TestClient(A.app)
    return use


def test_happy_path_has_every_section(client):
    d = client().get("/api/summary?period=since2025").json()
    assert d["errors"] == {}
    assert d["growth"]["capital_base"] == 14000.0
    assert d["realized"]["total"] == 900.0 and d["net_realized"]["total"] == 850.0


def test_failed_transfers_hide_growth_instead_of_counting_deposits_as_gains(client):
    d = client(transfers=boom).get("/api/summary?period=since2025").json()
    assert "transfers" in d["errors"]
    assert d["growth"] is None and d["money_in"] is None
    assert d["realized"]["total"] == 900.0        # unrelated sections still render


def test_failed_trades_withhold_realized_split_but_keep_total_growth(client):
    d = client(trades=boom).get("/api/summary?period=since2025").json()
    assert d["realized"] is None and d["net_realized"] is None
    assert d["growth"]["total"] == 300.0
    assert d["growth"]["unrealized"] is None and d["growth"]["net_realized"] is None


def test_unknown_period_is_rejected(client):
    assert client().get("/api/summary?period=1999").status_code == 400


def test_synced_official_realized_overrides_fifo(client):
    d = client(official={"through": "2025-12-31", "daily": {"2025-05-05": 700.0}}).get(
        "/api/summary?period=since2025").json()
    assert d["realized"]["trades"] == 700.0
    assert d["official_through"] == "2025-12-31"


def test_failed_trades_withhold_realized_per_year_too(client):
    a = client(trades=boom).get("/api/summary?period=since2025").json()["growth"]["annual"]
    assert a["net_realized_per_year"] is None and a["net_realized_pct"] is None
    assert a["total_per_year"] is not None


def test_page_and_scripts_always_revalidate(client):
    c = client()
    for path in ("/", "/static/app.js", "/static/styles.css"):
        assert c.get(path).headers.get("cache-control") == "no-cache"
    assert "cache-control" not in c.get("/api/summary?period=2026").headers


def test_page_links_versioned_assets(client):
    html = client().get("/").text
    assert '/static/app.js?v=' in html and '/static/styles.css?v=' in html


def test_account_endpoint_reports_the_ledgers_account(client, monkeypatch):
    c = client()
    monkeypatch.setattr(A.D, "account_number", lambda: "123456789")
    assert c.get("/api/account").json() == {"account_number": "123456789"}
    monkeypatch.setattr(A.D, "account_number", boom)
    assert c.get("/api/account").status_code == 503


def test_instance_endpoint_reports_this_copys_id(client, monkeypatch, tmp_path):
    c = client()
    monkeypatch.setattr(A, "INSTANCE", tmp_path / ".instance")
    assert c.get("/api/instance").json() == {"id": None}
    (tmp_path / ".instance").write_text("ab12cd34\n")
    assert c.get("/api/instance").json() == {"id": "ab12cd34"}


def test_periods_roll_with_the_calendar(client, monkeypatch):
    from datetime import date
    c = client()
    monkeypatch.setattr(A, "_today", lambda: date(2028, 3, 1))
    d = c.get("/api/summary?period=2027").json()
    assert d["periods"] == ["2027", "2028", "since2025"] and d["is_current"] is False
    assert c.get("/api/summary?period=2026").status_code == 400
