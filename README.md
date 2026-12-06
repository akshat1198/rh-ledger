# RH Ledger

A small, read-only dashboard for your Robinhood account that answers one question honestly: **how much has my money actually grown, with deposits taken out?** It runs on your own computer at http://127.0.0.1:8788 (or the next port up, if someone else on the same computer already runs theirs). Nothing is sent anywhere except to Robinhood itself.

It shows, for last year, this year and since 2025 (a new year's tab appears on January 1 by itself):

- **Portfolio = money put in ± growth.** Deposits never count as gains.
- **Total growth vs realized, side by side.** Realized is what closed trades and dividends locked in, after margin interest. Total also includes the paper change on positions you still hold.
- **Average per year** (since 2025), money-weighted: each deposit only counts for the time it was in the account.
- Realized profit this week, this month and for the period; margin in use and margin interest; a month-by-month table.

It never places, changes or cancels anything in Robinhood. It only reads.

> **For AI agents:** if you're setting this up for someone, follow **Setup** in order, and ask the human for anything marked *(you)*. Don't read, print or store their Robinhood password yourself: they type it into `.env`.

## What you need

- A Mac, Windows or Linux computer with **Python 3.11+** and **git**. The easy setup below walks through installing both.
- A **Robinhood** account and the Robinhood app on your phone (to approve the first login).
- *Optional, recommended:* **Claude Code** with the **Robinhood connector** enabled for your Claude account. That gives you the `/ledger` command and Robinhood's exact realized P&L. Without it, realized P&L is a first-in-first-out estimate from your order history, which can be off when you sell specific lots or options get assigned.
- Not an iPad or phone: the ledger runs as a small program on a computer.

## Easy setup: double-click (Mac or Windows)

For anyone who'd rather not use the Terminal day to day. Someone comfortable with computers may want to sit with you for the first run.

### Mac

1. **Install Python** (once): go to https://www.python.org/downloads/, press the yellow Download button, and run the installer. (The Python that comes with macOS is too old.)
2. **Get the ledger** (once): open the **Terminal** app, paste this line and press Return:
   ```
   git clone https://github.com/akshat1198/rh-ledger.git ~/rh-ledger && open ~/rh-ledger
   ```
   If your Mac asks to install "command line developer tools", click **Install**, wait for it to finish, then paste the line again.
3. **Double-click `Ledger.command`** in the folder that opened. The first time it sets itself up (a minute or two), then opens a TextEdit window: type your Robinhood email and password after `ROBINHOOD_USERNAME=` and `ROBINHOOD_PASSWORD=`, save, close TextEdit, and press Return in the Terminal window.
4. **Approve the login** in the Robinhood app on your phone. The ledger opens in your browser.

From then on, **double-click `Ledger.command`** whenever you want your numbers. Tip: drag it to the right side of the Dock to keep it handy. Each time, it checks for updates first and installs them, so you never have to.

### Windows

1. **Install Git and Python, and get the ledger** (once): open **Command Prompt** (Start menu, type `cmd`, press Enter), paste this one line and press Enter:
   ```
   winget install -e --id Git.Git --accept-package-agreements --accept-source-agreements & winget install -e --id Python.Python.3.13 --accept-package-agreements --accept-source-agreements & "%ProgramFiles%\Git\cmd\git.exe" clone https://github.com/akshat1198/rh-ledger.git "%USERPROFILE%\rh-ledger" && explorer "%USERPROFILE%\rh-ledger"
   ```
   If Windows asks "Do you want to allow this app to make changes?", click **Yes**. It's fine if it says Git or Python is already installed; it carries on. When it's done, the `rh-ledger` folder opens.

   <details><summary>If that line doesn't work (for example "winget is not recognized" on an older Windows 10)</summary>

   - **Python:** download it from https://www.python.org/downloads/ and, in the installer, **tick "Add python.exe to PATH"** before clicking Install.
   - **Git:** download it from https://git-scm.com/download/win and install with the default options. It's what lets the ledger update itself.
   - Then open a **new** Command Prompt and paste:
     ```
     git clone https://github.com/akshat1198/rh-ledger.git "%USERPROFILE%\rh-ledger" && explorer "%USERPROFILE%\rh-ledger"
     ```
   </details>

2. **Double-click `Ledger.bat`** in the folder that opened. If Windows says it protected your PC, click **More info**, then **Run anyway** (once). The first time it sets itself up (a minute or two), then opens Notepad: type your Robinhood email and password after `ROBINHOOD_USERNAME=` and `ROBINHOOD_PASSWORD=`, save, and close Notepad.
3. **Approve the login** in the Robinhood app on your phone. The ledger opens in your browser.

From then on, **double-click `Ledger.bat`** whenever you want your numbers (right-click it, then "Pin to Start" or create a desktop shortcut, to keep it handy). Each time, it checks for updates first and installs them.

The black window can be closed once the page opens; the ledger keeps running in the background until you restart the computer.

### Sharing one computer

Each person needs **their own account on the computer** (Mac: System Settings → Users & Groups → Add User; Windows: Settings → Accounts → Other users), then follows the steps above while signed in as themselves. On a Mac, Python only needs installing once per computer; on Windows, each person runs the one-line install in their own account. Each account keeps its own copy, login and numbers, and each person's ledger runs separately: the first one started gets port 8788, the next 8789, and so on. The launcher always opens the right one, so you never need to know which.

## Setup (Terminal, Mac or Linux)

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

The first start logs in to Robinhood: **approve the login in the Robinhood app on your phone** *(you)*. The page opens at http://127.0.0.1:8788 (or the next free port; the script prints which). The first load takes about 20 seconds while it reads your order history. After that the login is remembered (in `~/.tokens/robinhood.pickle`), so you only approve again when Robinhood expires the session.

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
- **Without Claude:** double-click `Ledger.command` (Mac) or `Ledger.bat` (Windows), or run `./ledger_up.sh` in the folder. They start the server in the background if it isn't running, then open the page.
- Press **Refresh** on the page for the latest numbers. To stop the server: `kill $(cut -d" " -f1 ledger.pid)`.

## Updates

**Double-click launchers update by themselves** every time you open them. For a Terminal setup:

```bash
cd ~/Projects/rh_ledger
git pull
.venv/bin/pip install -r requirements.txt     # only matters if requirements.txt changed; harmless otherwise
kill $(cut -d" " -f1 ledger.pid) 2>/dev/null; ./ledger_up.sh
```

The `/ledger` command updates with the `git pull` because it's linked. Your `.env`, your saved login and your synced realized numbers (`official_realized.json`) are never in git, so pulling never touches them.

Or ask Claude: "update my ledger". It can run the three lines above.

## Troubleshooting

- **The page doesn't change after an update:** reload without the browser's cache, Option+Cmd+R in Safari or Cmd+Shift+R in Chrome.
- **Windows: "Python was not found" or it opens the Microsoft Store:** install Python from python.org and tick "Add python.exe to PATH", then double-click `Ledger.bat` again.
- **"Server didn't come up":** read the end of `ledger.log` in the folder. Usually `.venv` or `.env` is missing. If another program is using port 8788, the ledger takes the next free one by itself; to pick one, start it with `PORT=8795 ./ledger_up.sh`.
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
