#!/usr/bin/env bash
# One-command start for macOS / Linux:  bash run.sh   (extra arguments go to run.py)
set -e
cd "$(dirname "$0")"
PY="$(command -v python3 || command -v python || true)"
if [ -z "$PY" ]; then echo "Python 3.10 or newer is required (https://www.python.org/downloads/)."; exit 1; fi
if [ ! -d .venv ]; then
  echo "Creating virtual environment (first run only)..."
  "$PY" -m venv .venv
fi
.venv/bin/python -m pip install -q -r requirements.txt
exec .venv/bin/python run.py "$@"
