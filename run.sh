#!/usr/bin/env bash
# Start Minecraft Mod Studio. The first run sets up a private Python environment;
# later runs reinstall packages only when requirements.txt changed (after an update).
set -e
cd "$(dirname "$0")"
if [ ! -d .venv ]; then
  echo "First run: setting up (this takes a minute)..."
  python3 -m venv .venv
  .venv/bin/pip install --upgrade pip >/dev/null
fi
STAMP=.venv/.requirements-installed
if ! cmp -s requirements.txt "$STAMP" 2>/dev/null; then
  echo "Installing or updating Python packages..."
  .venv/bin/pip install -r requirements.txt
  cp requirements.txt "$STAMP"
fi
exec .venv/bin/python -m modstudio "$@"
