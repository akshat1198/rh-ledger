#!/usr/bin/env bash
# Make sure RH Ledger is running, then open it. Starts the server detached
# (nohup), so it outlives the terminal / Claude session that launched it.
# Safe to run repeatedly: if it's already up, it just opens the browser.
set -euo pipefail
cd "$(dirname "$0")"
PORT="${PORT:-8788}"
URL="http://127.0.0.1:${PORT}"

if curl -s -o /dev/null --max-time 2 "${URL}/"; then
  echo "RH Ledger already running → ${URL}"
else
  [ -x .venv/bin/python ] || { echo "No venv. Run: python3 -m venv .venv && .venv/bin/pip install -r requirements.txt"; exit 1; }
  nohup .venv/bin/python -m uvicorn app:app --host 127.0.0.1 --port "${PORT}" >> ledger.log 2>&1 &
  disown
  # wait (up to ~20s) for the server to accept connections
  curl -s -o /dev/null --retry 20 --retry-connrefused --retry-delay 1 --max-time 25 "${URL}/" \
    || { echo "Server didn't come up; see $(pwd)/ledger.log"; exit 1; }
  echo "RH Ledger started → ${URL}  (log: $(pwd)/ledger.log)"
fi
command -v open >/dev/null && open "${URL}"
