#!/usr/bin/env bash
# Daily DEU DOOR lecture sync (macOS / Linux). macOS twin of run_daily.bat:
# every run appends one block to logs/agent.log, ending with exit=<code>.
# Point the launchd LaunchAgent (macos-task.plist) at this script.
set -u

cd "$(dirname "$0")" || exit 1
mkdir -p logs
LOG="$PWD/logs/agent.log"
stamp() { date '+%Y-%m-%d %H:%M:%S'; }

printf '\n===== %s start =====\n' "$(stamp)" >> "$LOG"

PY="./venv/bin/python"
if [ ! -x "$PY" ]; then
  echo "venv/bin/python not found. Create it first:" >> "$LOG"
  echo "  python3.11 -m venv venv && venv/bin/pip install -r requirements.txt" >> "$LOG"
  echo "  venv/bin/python -m playwright install chromium" >> "$LOG"
  printf '===== %s exit=1 =====\n' "$(stamp)" >> "$LOG"
  exit 1
fi

"$PY" -X utf8 agent.py >> "$LOG" 2>&1
RC=$?
printf '===== %s exit=%s =====\n' "$(stamp)" "$RC" >> "$LOG"
exit "$RC"
