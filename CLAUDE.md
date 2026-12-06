# RH Ledger

Minimal, read-only yearly money tracker for one Robinhood account (2025 onward).
It shows deposits/withdrawals, portfolio value, growth with deposits removed,
realized P&L (week/month/period), margin in use and interest, and net realized,
for last year, this year and Since 2025 (tabs roll over on Jan 1; Since 2025 has a money-weighted average per year).
Setup and updates for people: `README.md`. Personal notes, if any: `CLAUDE.local.md` (gitignored).

## Run
**Default: `/ledger` in a Claude Code session** (skill in `skill/ledger/`, installed as a symlink at
`~/.claude/skills/ledger`). It runs `./ledger_up.sh` (= `launch.py` without the self-update: reuses or starts this copy's server
detached, opens the page, prints the URL) AND syncs realized P&L. Without Claude: `./ledger_up.sh` (detached) or `./run.sh`
(foreground, Ctrl-C to stop). It reuses the cached robin_stocks session (`~/.tokens/robinhood.pickle`);
approve a phone push only when that session has expired. `.env` holds ROBINHOOD_USERNAME/PASSWORD
(chmod 600, gitignored; see `.env.example`). The first load takes about 20s (full order history), then a
10-min cache; balances use a 30s cache. Code changes to *.py need a server restart; static files don't.

## Tests
`.venv/bin/python -m pytest -q`: ledger math, FIFO pnl, API fail-soft (all offline).
The money math is TDD'd with known-value fixtures; keep it that way.

## Architecture
- `ledger.py`: PURE math (normalizers, periods, `summarize`, `annualized`). Read its docstring for the growth formulas.
- `pnl.py`: signed-FIFO realized P&L (books expired/assigned option lots at expiry).
- `data.py`: robin_stocks fetchers. `app.py`: `/api/summary?period=` with per-source fail-soft, `/api/account`
  (which account the ledger reads; the skill syncs that one), and the page (asset URLs carry `?v=<mtime>`
  so Safari never serves stale copies).
- `static/`: vanilla page. The hero is the equation *portfolio = money put in ± growth*.
- `skill/ledger/SKILL.md`: the `/ledger` Claude Code skill.
- `launch.py` + `Ledger.command` (Mac) / `Ledger.bat` (Windows, CRLF via .gitattributes): double-click launchers for
  non-technical users. Stdlib only; git pull, .venv refresh when requirements.txt changes, .env prompt, restart on
  update (ledger.pid = "<pid> <port>"), open page. The Windows path can't be tested on this Mac beyond `tests/test_launch.py`.
  Several copies can run on one computer (one per OS account): each has a random id in `.instance` (gitignored),
  served at `/api/instance`; the launcher reuses the port answering with its id, else takes the first free one in
  8788–8797, and only ever stops its own pid. So never hardcode 8788 in tooling.

## Data-source gotchas (verified live 2026-10-30)
- **Deposits = `unified_transfers`, paginated by hand.** robin_stocks never pages it. `ach/transfers`
  misses instant transfers, and its pagination 404s. `pull` = deposit, `push` = withdrawal, completed only.
  Recurring deposits are `is_visible_in_history=false` but real.
- **`get_historical_portfolio` returns 404.** Growth comes from the app's deposit-adjusted performance chart
  (`bonfire…/portfolio/performance/{acct}`). The line is anchored to live equity, so only
  *differences* are stable. Never store its absolute values. Monthly 1st-of-month points = prior close;
  `merge_perf` keeps daily data and monthly data from colliding on the same date key.
- **Realized P&L = Robinhood's official daily figures** (`official_realized.json`, gitignored) through
  its `through` date, then a FIFO estimate (`pnl.py`) for the days after (`ledger.merge_official`).
  FIFO alone is wrong on specific-lot sells and on option-assignment timing.
  The official API isn't reachable from this app: the web app has no P&L endpoint, so the P&L hub is
  mobile-only. Only the Robinhood connector in Claude can read it.
- **Two IDs for one account.** robin_stocks' `account_number` (alphanumeric) ≠ the connector's
  `rhs_account_number` (numeric), which `get_realized_pnl` needs. Map them via the connector's `get_accounts`.
- Margin in use = −`margin_balances.portfolio_cash` (= market value − equity).

## Sync (Claude, via the Robinhood connector)
The `/ledger` skill does this automatically. Manually, follow the docstring in `sync_official.py`: call
`get_realized_pnl` (the ledger account's `rhs_account_number`) per calendar month, which returns daily
buckets, store each month with `sync_official.py month`, check the printed total against `total_returns`,
then `sync_official.py through <today>`. Normally only the previous and current month need re-syncing.
No server restart is needed.
