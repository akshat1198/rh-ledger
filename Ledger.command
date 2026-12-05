#!/bin/bash
# RH Ledger for Mac: double-click to open it. The first time, it sets everything up.
# Every time, it checks for updates first. Keep this file inside the ledger folder.
cd "$(dirname "$0")" || exit 1
ok() { "$1" -c 'import sys; sys.exit(sys.version_info < (3, 11))' >/dev/null 2>&1; }
for py in .venv/bin/python python3.14 python3.13 python3.12 python3.11 \
          /Library/Frameworks/Python.framework/Versions/Current/bin/python3 \
          /opt/homebrew/bin/python3 /usr/local/bin/python3; do
  if command -v "$py" >/dev/null 2>&1 && ok "$py"; then
    "$py" launch.py
    exit $?
  fi
done
echo "RH Ledger needs Python 3.11 or newer."
echo "Install it from https://www.python.org/downloads/ (the big yellow Download button),"
echo "then double-click Ledger.command again."
exit 1
