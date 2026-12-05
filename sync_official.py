"""Store Robinhood's official daily realized P&L for the ledger.

The realized-P&L API is only reachable through the Robinhood connector (Claude
chat), not from this app. A sync, run by Claude when asked "sync my ledger":
  1. get_realized_pnl(account, start_date=<month start>, end_date=<month end>) per
     month — a one-month window returns DAILY buckets (start_time[:10] = the ET day).
  2. python sync_official.py month YYYY-MM '{"YYYY-MM-DD": gain, ...}'
     (skip null buckets; include "0" buckets that had trades)
  3. python sync_official.py through YYYY-MM-DD   once every month up to it is stored.
Re-syncing a month replaces that whole month. Only the current and previous month
normally need re-syncing.
"""
from __future__ import annotations
import json
import sys
from pathlib import Path

PATH = Path(__file__).parent / "official_realized.json"


def load() -> dict:
    try:
        return json.loads(PATH.read_text())
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def save(d: dict) -> None:
    d["daily"] = dict(sorted(d.get("daily", {}).items()))
    PATH.write_text(json.dumps(d, indent=1))


def main(argv: list[str]) -> None:
    d = load()
    d.setdefault("daily", {})
    if argv[:1] == ["month"] and len(argv) == 3:
        month, days = argv[1], json.loads(argv[2])
        if any(not k.startswith(month + "-") for k in days):
            sys.exit(f"every date must be in {month}")
        d["daily"] = {k: v for k, v in d["daily"].items() if not k.startswith(month + "-")}
        d["daily"].update({k: round(float(v), 2) for k, v in days.items()})
        save(d)
        print(f"{month}: {len(days)} days, total {sum(map(float, days.values())):,.2f}")
    elif argv[:1] == ["through"] and len(argv) == 2:
        d["through"] = argv[1]
        save(d)
        print(f"official realized through {argv[1]}: {len(d['daily'])} days")
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
