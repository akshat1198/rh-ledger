#!/usr/bin/env bash
# Make sure RH Ledger is running, then open it (what /ledger runs). Same logic as the double-click
# launchers (launch.py), minus the self-update: reuses this copy's server if it's up, otherwise starts
# it detached on 8788, or the next free port if someone else's ledger has 8788. Prints the URL.
set -euo pipefail
cd "$(dirname "$0")"
[ -x .venv/bin/python ] || { echo "No venv. Run: python3 -m venv .venv && .venv/bin/pip install -r requirements.txt"; exit 1; }
LEDGER_NO_UPDATE=1 exec .venv/bin/python launch.py
