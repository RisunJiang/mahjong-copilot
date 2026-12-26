#!/usr/bin/env bash
# Mahjong Copilot - start game (Ubuntu). Run install-ubuntu.sh once first.
set -u
cd "$(dirname "$0")"
echo "============================================"
echo " Mahjong Copilot - start game (Ubuntu)"
echo "============================================"
echo
if [ ! -x .venv/bin/python ]; then
  echo "Not installed yet. Please run: bash install-ubuntu.sh"
  echo "once first, then use this start script every time."
  exit 1
fi
echo "Starting. Open http://127.0.0.1:8765/ in your browser."
echo "Copilot is detected automatically: if it is not connected,"
echo "the Copilot options in the page are greyed out."
echo "Keep this terminal open while playing. Press Ctrl+C to stop."
echo
.venv/bin/python bridge.py
