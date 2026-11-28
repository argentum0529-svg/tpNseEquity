#!/usr/bin/env bash
# Stop the running tickerplant (if any) and start a fresh one with the settings in run.env.
# A page file can be passed with TP_PAGE=/path/page.yaml.
set -euo pipefail
. "$(dirname "${BASH_SOURCE[0]}")/common.sh"

[ -x "$PYTHON" ] || { log "missing python at $PYTHON; run the deploy script first"; exit 1; }

take_lock
trap drop_lock EXIT
stop_instance

cd "$MODULE"
export RUN_MODE TICKS RECORD
if [ -n "${TP_PAGE:-}" ]; then
  nohup "$PYTHON" main.py "$TP_PAGE" >> "$LOG_DIR/$INSTANCE.out" 2>&1 &
else
  nohup "$PYTHON" main.py >> "$LOG_DIR/$INSTANCE.out" 2>&1 &
fi
pid=$!
echo "$pid" > "$PID_FILE"
sleep 2
if ! alive "$pid"; then
  rm -f "$PID_FILE"
  log "exited right after start; see $LOG_DIR/$INSTANCE.out"
  exit 1
fi
log "started pid $pid (RUN_MODE=${RUN_MODE:-} TICKS=${TICKS:-} RECORD=${RECORD:-})"
