#!/bin/bash
# Starts LedgerMind with CSV upload. Double-click it, or run: bash start.command
cd "$(dirname "$0")" || exit 1

if ! python3 -c 'import sys; sys.exit(sys.version_info < (3, 9))' 2>/dev/null; then
  echo "LedgerMind needs Python 3.9 or newer. Get it from https://www.python.org/downloads/"
  exit 1
fi

exec python3 -m ledgermind.server
