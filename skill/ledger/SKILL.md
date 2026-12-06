---
name: ledger
description: Launch the RH Ledger dashboard (local, usually http://127.0.0.1:8788) and sync its realized P&L with Robinhood's official figures. Use when the user types /ledger or says "open/launch my ledger", "sync my ledger", "check my portfolio numbers", or "how's my portfolio doing this year".
---

# RH Ledger: launch + sync

The user's default way to check their yearly Robinhood numbers. Do both steps every time. Start
step 1 first (the server pre-warms order history for about 20s), then do step 2 while it warms.
**Read-only: never place, change, or cancel anything in Robinhood.**

Find the ledger folder first. This skill is installed as a symlink into the repo, so:
`LEDGER="$(dirname "$(dirname "$(python3 -c 'import os;print(os.path.realpath(os.path.expanduser("~/.claude/skills/ledger")))')")")"`
Every path below is relative to `$LEDGER`.

## 1. Launch (always)
Run `$LEDGER/ledger_up.sh`. It's idempotent: it reuses this copy's server if it's up, otherwise starts it detached,
then opens the page. Its last line is `Open at <URL>`: use that URL as `$URL` below. It's usually
http://127.0.0.1:8788, but another port when someone else on this computer runs their own ledger, so never assume 8788.
If it says the server didn't start, read the tail of `$LEDGER/ledger.log` and fix it (usually a missing `.venv` or `.env`). If the log shows Robinhood
waiting for verification, tell the user to approve the login in the Robinhood app on their phone.
If `.venv` or `.env` doesn't exist, the ledger isn't set up yet: follow `$LEDGER/README.md` (Setup) with the user.

## 2. Sync realized P&L (when the Robinhood connector is available)
Robinhood's official realized P&L is mobile-only, and the app can't fetch it. Only the Robinhood connector's
`get_realized_pnl` can. Without the sync the page still works, using a FIFO estimate.

0. Get the account the ledger shows: `curl -s $URL/api/account` → `account_number`
   (retry for up to ~30s while the server logs in). Then call the connector's `get_accounts` and pick the entry
   whose `account_number` equals it; `get_realized_pnl` takes that entry's **`rhs_account_number`** (a different ID
   for the same account). Always use this account, even if `get_accounts` lists others.
1. Find the gap: `python3 -c "import json;print(json.load(open('$LEDGER/official_realized.json')).get('through'))"`.
   Sync every month from the month of that date through the current month. If the file is missing, start at 2025-01.
2. For each month, call `get_realized_pnl(account_number=<the rhs_account_number>, start_date=<1st>, end_date=<last day>)`
   (send the calls in parallel). A one-month window returns **daily** buckets: the date is `start_time[:10]`.
   Skip `null` buckets; keep `"0"` buckets that had trades.
3. Store each month (this replaces the whole month):
   `cd $LEDGER && .venv/bin/python sync_official.py month YYYY-MM '{"YYYY-MM-DD": gain, ...}'`
   The printed total **must equal** that response's `total_returns`. If it doesn't, re-check before continuing.
4. `.venv/bin/python sync_official.py through <today, America/New_York>`.
No restart is needed: the app re-reads the file on every request. If the connector isn't available in this
session, skip the sync, say the page shows the FIFO estimate after the last sync date, and still launch.

## 3. Report (short)
Give the URL, which months were synced and that their totals matched, and a one-line pulse for the
current year from `curl -s "$URL/api/summary?period=$(date +%Y)"`: portfolio value,
money put in, total growth $/%, and net realized YTD. Numbers only. No trading advice.

Details: `$LEDGER/CLAUDE.md`. Updating: `$LEDGER/README.md` (Updates).
