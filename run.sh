#!/usr/bin/env bash
# Launch RH Ledger. Reuses the cached Robinhood session (approve a phone push
# only if it has expired). Ctrl-C to stop.
set -euo pipefail
cd "$(dirname "$0")"
PORT="${PORT:-8788}"
if [ ! -x ".venv/bin/python" ]; then
  echo "No venv. Run: python3 -m venv .venv && .venv/bin/pip install -r requirements.txt"; exit 1
fi
echo "RH Ledger → http://127.0.0.1:${PORT}"
( sleep 2; command -v open >/dev/null && open "http://127.0.0.1:${PORT}" || true ) &
exec .venv/bin/python -m uvicorn app:app --host 127.0.0.1 --port "${PORT}"
