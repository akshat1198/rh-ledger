# RH Ledger

A small, read-only dashboard for your Robinhood account that answers one question honestly: **how much has my money actually grown, with deposits taken out?** It runs on your own computer at http://127.0.0.1:8788. Nothing is sent anywhere except to Robinhood itself.

It shows, for last year, this year and since 2025 (a new year's tab appears on January 1 by itself):

- **Portfolio = money put in ± growth.** Deposits never count as gains.
- **Total growth vs realized, side by side.** Realized is what closed trades and dividends locked in, after margin interest. Total also includes the paper change on positions you still hold.
- **Average per year** (since 2025), money-weighted: each deposit only counts for the time it was in the account.
- Realized profit this week, this month and for the period; margin in use and margin interest; a month-by-month table.

It never places, changes or cancels anything in Robinhood. It only reads.

> **For AI agents:** if you're setting this up for someone, follow **Setup** in order, and ask the human for anything marked *(you)*. Don't read, print or store their Robinhood password yourself: they type it into `.env`.

## What you need

- A Mac or Linux computer with **Python 3.11+** (`python3 --version`) and **git**.
- A **Robinhood** account and the Robinhood app on your phone (to approve the first login).
- *Optional, recommended:* **Claude Code** with the **Robinhood connector** enabled for your Claude account. That gives you the `/ledger` command and Robinhood's exact realized P&L. Without it, realized P&L is a first-in-first-out estimate from your order history, which can be off when you sell specific lots or options get assigned.

## Setup

```bash
# 1. Get the code
git clone https://github.com/akshat1198/rh-ledger.git ~/Projects/rh_ledger
cd ~/Projects/rh_ledger

# 2. Install it (into a private Python environment in this folder)
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt

# 3. Your Robinhood login (you)
cp .env.example .env
chmod 600 .env
open -e .env        # or any editor: fill in ROBINHOOD_USERNAME and ROBINHOOD_PASSWORD, then save

# 4. Start it
./ledger_up.sh
```

The first start logs in to Robinhood: **approve the login in the Robinhood app on your phone** *(you)*. The page opens at http://127.0.0.1:8788. The first load takes about 20 seconds while it reads your order history. After that the login is remembered (in `~/.tokens/robinhood.pickle`), so you only approve again when Robinhood expires the session.

If you use an authenticator app for Robinhood's two-factor login, also put its setup key in `ROBINHOOD_TOTP_SECRET`. Most people leave it blank and approve on their phone.

### Add the `/ledger` command to Claude Code (optional)

```bash
mkdir -p ~/.claude/skills
ln -s ~/Projects/rh_ledger/skill/ledger ~/.claude/skills/ledger
```

It's a link into this folder, not a copy, so updating the repo updates the command too. Start a new Claude Code session and type `/ledger`. It starts the dashboard, syncs Robinhood's official realized P&L for the account the dashboard shows (through the Robinhood connector), and gives you a one-line summary.

If you cloned somewhere other than `~/Projects/rh_ledger`, use that path in the `ln -s` command; the skill finds the folder through the link.

## Everyday use

- **With Claude Code:** type `/ledger`.
- **Without:** run `./ledger_up.sh` in the folder. It starts the server in the background if it isn't running, then opens the page.
- Press **Refresh** on the page for the latest numbers. To stop the server: `kill $(lsof -ti tcp:8788)`.

## Updates

```bash
cd ~/Projects/rh_ledger
git pull
.venv/bin/pip install -r requirements.txt     # only matters if requirements.txt changed; harmless otherwise
kill $(lsof -ti tcp:8788) 2>/dev/null; ./ledger_up.sh
```

The `/ledger` command updates with the `git pull` because it's linked. Your `.env`, your saved login and your synced realized numbers (`official_realized.json`) are never in git, so pulling never touches them.

Or ask Claude: "update my ledger". It can run the three lines above.

## Troubleshooting

- **The page doesn't change after an update:** reload without the browser's cache, Option+Cmd+R in Safari or Cmd+Shift+R in Chrome.
- **"Server didn't come up":** read the end of `ledger.log` in the folder. Usually `.venv` or `.env` is missing, or something else is using port 8788 (start on another port with `PORT=8789 ./ledger_up.sh`).
- **It's waiting forever:** check your phone for a Robinhood login approval.
- **A section says "Couldn't load …":** Robinhood didn't answer for that part. Press Refresh. Numbers that depend on missing data are hidden rather than guessed.
- **Several Robinhood accounts:** the ledger shows your default account. `/ledger` syncs realized P&L for that same account.

## Privacy and safety

- Your password lives only in `.env` on your computer (readable only by you after `chmod 600`). It's gitignored, so it can't be committed by accident.
- The server listens only on 127.0.0.1, so other devices on your network can't open it.
- It talks to Robinhood through [robin_stocks](https://github.com/jmfernandes/robin_stocks), an unofficial library, the same way the Robinhood website does. Robinhood could change things and break it; if a section stops loading after a Robinhood change, pull updates.
- It's a personal tracker, not tax or financial advice.

## For developers

Tests: `.venv/bin/python -m pytest -q` (all offline). How it works, and the Robinhood data quirks it handles: `CLAUDE.md`.

## License

MIT (see `LICENSE`). Provided as is, with no warranty: check important numbers against Robinhood.
