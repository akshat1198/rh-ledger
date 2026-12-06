"""Double-click launcher logic for RH Ledger (Mac: Ledger.command, Windows: Ledger.bat).

Every run: update from GitHub (if installed with git), set up or refresh the Python environment,
make sure the Robinhood login file exists, (re)start the server in the background, open the page.
Standard library only: it runs before the app's own packages are installed.

Several people can each run their own copy on one computer (separate accounts on a shared Mac):
every copy has a random id in `.instance`, the server reports it at /api/instance, and the launcher
reuses the port where its own copy runs, or else takes the first free one from 8788. It never stops
or opens a ledger that isn't its own.

Env: PORT (use only this port), LEDGER_NO_BROWSER=1 (don't open the page), LEDGER_NO_UPDATE=1
(skip git pull; ledger_up.sh sets it).
"""
from __future__ import annotations

import json
import os
import secrets
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent
WINDOWS = os.name == "nt"
DEFAULT_PORT = 8788
PORTS = [int(os.environ["PORT"])] if os.environ.get("PORT") else list(range(DEFAULT_PORT, DEFAULT_PORT + 10))
VENV_PY = ROOT / ".venv" / ("Scripts/python.exe" if WINDOWS else "bin/python")
MARKER = ROOT / ".venv" / "requirements.installed"   # copy of requirements.txt as last installed
PIDFILE = ROOT / "ledger.pid"                        # "<pid> <port>" of the server this copy started
INSTANCE = ROOT / ".instance"                       # this copy's random id (never in git)
MIN_PY = (3, 11)


def say(msg: str = "") -> None:
    print(msg, flush=True)


def fail(msg: str) -> None:
    say(f"\nProblem: {msg}")
    sys.exit(1)


# ----------------------------- small pure helpers (tested) ---------------------
def needs_install(requirements: bytes, installed: bytes | None) -> bool:
    """Reinstall packages only when requirements.txt changed since the last install."""
    return installed != requirements


def env_is_filled(text: str) -> bool:
    """Both ROBINHOOD_USERNAME and ROBINHOOD_PASSWORD have a value."""
    vals = {}
    for line in text.splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            k, v = line.split("=", 1)
            vals[k.strip()] = v.strip().strip('"').strip("'")
    return bool(vals.get("ROBINHOOD_USERNAME")) and bool(vals.get("ROBINHOOD_PASSWORD")) \
        and vals.get("ROBINHOOD_USERNAME") != "you@example.com"


def pick_port(seen: dict[int, str | None], mine: str) -> tuple[int | None, bool]:
    """seen: port -> the ledger id answering there, "?" for anything else answering, None if free.
    Returns (port, already_running): our own server wherever it is, else the first free port."""
    for port, who in seen.items():
        if who == mine:
            return port, True
    for port, who in seen.items():
        if who is None:
            return port, False
    return None, False


def parse_pidfile(text: str) -> tuple[int, int] | None:
    """(pid, port). Older versions wrote only the pid, always on 8788."""
    parts = text.split()
    try:
        return int(parts[0]), int(parts[1]) if len(parts) > 1 else DEFAULT_PORT
    except (IndexError, ValueError):
        return None


# ----------------------------- steps ------------------------------------------
def update() -> bool:
    """git pull if this folder came from git. Returns True if the code changed."""
    if os.environ.get("LEDGER_NO_UPDATE") == "1":
        return False
    if not (ROOT / ".git").exists():
        say("Not installed with git, so it can't update itself (see README).")
        return False
    if not shutil.which("git"):
        say("git isn't installed, so skipping the update check.")
        return False
    head = lambda: subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    before = head()
    say("Checking for updates…")
    r = subprocess.run(["git", "pull", "--ff-only", "-q"], cwd=ROOT, capture_output=True, text=True)
    if r.returncode != 0:
        say("Couldn't update (offline, or local changes). Using the version you have.")
        return False
    changed = head() != before
    say("Updated to the latest version." if changed else "Already up to date.")
    return changed


def setup_python() -> None:
    if sys.version_info < MIN_PY:
        fail(f"RH Ledger needs Python {MIN_PY[0]}.{MIN_PY[1]} or newer (this is {sys.version.split()[0]}). "
             "Install it from https://www.python.org/downloads/ and run the launcher again.")
    if not VENV_PY.exists():
        say("First run: setting up (a minute or two)…")
        if subprocess.run([sys.executable, "-m", "venv", str(ROOT / ".venv")]).returncode != 0:
            fail("couldn't create the Python environment (.venv).")
    req = (ROOT / "requirements.txt").read_bytes()
    if needs_install(req, MARKER.read_bytes() if MARKER.exists() else None):
        say("Installing packages…")
        r = subprocess.run([str(VENV_PY), "-m", "pip", "install", "-q", "--disable-pip-version-check",
                            "-r", str(ROOT / "requirements.txt")])
        if r.returncode != 0:
            fail("installing packages failed (are you online?). Run the launcher again to retry.")
        MARKER.write_bytes(req)


def ensure_env() -> None:
    env = ROOT / ".env"
    if not env.exists():
        shutil.copy(ROOT / ".env.example", env)
        if not WINDOWS:
            env.chmod(0o600)
    if env_is_filled(env.read_text()):
        return
    say("\nType your Robinhood username (email) and password into the file that just opened,")
    say("next to ROBINHOOD_USERNAME= and ROBINHOOD_PASSWORD=, then save and close it.")
    say("It stays on this computer only.")
    if WINDOWS:
        subprocess.run(["notepad.exe", str(env)])            # waits until Notepad is closed
    else:
        subprocess.run(["open", "-e", str(env)])
        input("Press Return here after you've saved it… ")
    if not env_is_filled(env.read_text()):
        fail("the login file (.env) still has no username or password. Run the launcher again to retry.")


def instance_id() -> str:
    if not INSTANCE.exists():
        INSTANCE.write_text(secrets.token_hex(8))
    return INSTANCE.read_text().strip()


def probe(port: int) -> str | None:
    """Which ledger answers on this port: its id, "?" for anything else, None if nothing does."""
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/instance", timeout=2) as r:
            return json.load(r).get("id") or "?"
    except urllib.error.HTTPError:
        return "?"                      # something answers, but not a ledger (or an older version)
    except (urllib.error.URLError, OSError, ValueError):
        return None


def stop_own_server() -> None:
    """Stop the server this copy started (after an update), by the pid it saved. Only ever this
    copy's own process: it never stops whatever else is listening on a port."""
    saved = parse_pidfile(PIDFILE.read_text()) if PIDFILE.exists() else None
    PIDFILE.unlink(missing_ok=True)
    if not saved or probe(saved[1]) is None:
        return
    pid, port = saved
    if WINDOWS:
        subprocess.run(["taskkill", "/pid", str(pid), "/t", "/f"], capture_output=True)
    else:
        try:
            os.kill(pid, 15)
        except OSError:                 # already gone, or not ours
            return
    for _ in range(20):
        if probe(port) is None:
            return
        time.sleep(0.25)


def start_server(port: int, mine: str) -> None:
    log = open(ROOT / "ledger.log", "ab")
    kw = {"cwd": ROOT, "stdout": log, "stderr": subprocess.STDOUT, "stdin": subprocess.DEVNULL}
    if WINDOWS:   # keeps running after this window closes, with no window of its own
        kw["creationflags"] = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
    else:
        kw["start_new_session"] = True
    p = subprocess.Popen([str(VENV_PY), "-m", "uvicorn", "app:app", "--host", "127.0.0.1", "--port", str(port)], **kw)
    PIDFILE.write_text(f"{p.pid} {port}")
    for _ in range(60):
        if probe(port) == mine:
            return
        if p.poll() is not None:
            break
        time.sleep(0.5)
    fail(f"the ledger didn't start. The end of {ROOT / 'ledger.log'} says why.")


def main() -> None:
    os.chdir(ROOT)
    say("RH Ledger")
    changed = update()
    setup_python()
    ensure_env()
    mine = instance_id()
    if changed:
        stop_own_server()               # restart below with the new version
    port, running = pick_port({p: probe(p) for p in PORTS}, mine)
    if port is None:
        fail(f"port {PORTS[0]} is in use by another program." if len(PORTS) == 1 else
             f"ports {PORTS[0]}–{PORTS[-1]} are all in use. Restart the computer and try again.")
    if running:
        say("Already running.")
    else:
        if port != DEFAULT_PORT and not os.environ.get("PORT"):
            say(f"Someone else's ledger (or another program) is using port {DEFAULT_PORT}; yours gets {port}.")
        say("Starting… If this is the first time (or it's been a while), approve the login")
        say("in the Robinhood app on your phone. The first load takes about 20 seconds.")
        start_server(port, mine)
    url = f"http://127.0.0.1:{port}"
    if os.environ.get("LEDGER_NO_BROWSER") != "1":
        webbrowser.open(url)
    say(f"\nOpen at {url}. You can close this window; the ledger keeps running.")


if __name__ == "__main__":
    main()
