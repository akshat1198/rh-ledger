"""Double-click launcher logic for RH Ledger (Mac: Ledger.command, Windows: Ledger.bat).

Every run: update from GitHub (if installed with git), set up or refresh the Python environment,
make sure the Robinhood login file exists, (re)start the server in the background, open the page.
Standard library only: it runs before the app's own packages are installed.

Env: PORT (default 8788), LEDGER_NO_BROWSER=1 (don't open the page; for tests).
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time
import urllib.request
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent
WINDOWS = os.name == "nt"
PORT = int(os.environ.get("PORT", "8788"))
URL = f"http://127.0.0.1:{PORT}"
VENV_PY = ROOT / ".venv" / ("Scripts/python.exe" if WINDOWS else "bin/python")
MARKER = ROOT / ".venv" / "requirements.installed"   # copy of requirements.txt as last installed
PIDFILE = ROOT / "ledger.pid"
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


def listening_pids_windows(netstat: str, port: int) -> set[int]:
    """PIDs listening on 127.0.0.1:<port> in `netstat -ano -p TCP` output."""
    pids = set()
    for line in netstat.splitlines():
        parts = line.split()
        if len(parts) >= 5 and parts[1] == f"127.0.0.1:{port}" and parts[3] == "LISTENING":
            pids.add(int(parts[4]))
    return pids


# ----------------------------- steps ------------------------------------------
def update() -> bool:
    """git pull if this folder came from git. Returns True if the code changed."""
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


def is_up() -> bool:
    try:
        urllib.request.urlopen(URL + "/", timeout=2)
        return True
    except Exception:
        return False


def stop_server() -> None:
    pids = set()
    if PIDFILE.exists():
        try:
            pids.add(int(PIDFILE.read_text().strip()))
        except ValueError:
            pass
    if WINDOWS:
        out = subprocess.run(["netstat", "-ano", "-p", "TCP"], capture_output=True, text=True).stdout
        pids |= listening_pids_windows(out, PORT)
        for pid in pids:
            subprocess.run(["taskkill", "/pid", str(pid), "/t", "/f"], capture_output=True)
    else:
        if shutil.which("lsof"):
            out = subprocess.run(["lsof", "-ti", f"tcp:{PORT}"], capture_output=True, text=True).stdout
            pids |= {int(p) for p in out.split()}
        for pid in pids:
            try:
                os.kill(pid, 15)
            except OSError:
                pass
    PIDFILE.unlink(missing_ok=True)
    for _ in range(20):
        if not is_up():
            return
        time.sleep(0.25)


def start_server() -> None:
    log = open(ROOT / "ledger.log", "ab")
    kw = {"cwd": ROOT, "stdout": log, "stderr": subprocess.STDOUT, "stdin": subprocess.DEVNULL}
    if WINDOWS:   # keeps running after this window closes, with no window of its own
        kw["creationflags"] = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
    else:
        kw["start_new_session"] = True
    p = subprocess.Popen([str(VENV_PY), "-m", "uvicorn", "app:app", "--host", "127.0.0.1", "--port", str(PORT)], **kw)
    PIDFILE.write_text(str(p.pid))
    for _ in range(60):
        if is_up():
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
    if is_up() and changed:
        say("Restarting with the new version…")
        stop_server()
    if is_up():
        say("Already running.")
    else:
        say("Starting… If this is the first time (or it's been a while), approve the login")
        say("in the Robinhood app on your phone. The first load takes about 20 seconds.")
        start_server()
    if os.environ.get("LEDGER_NO_BROWSER") != "1":
        webbrowser.open(URL)
    say(f"\nOpen at {URL}. You can close this window; the ledger keeps running.")


if __name__ == "__main__":
    main()
