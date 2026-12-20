#!/usr/bin/env bash
# Stop the running tickerplant (if any) and start a fresh one with the recorded instance config.
# Without a recorded config, start-configs/default.yaml is used.
set -euo pipefail
. "$(dirname "${BASH_SOURCE[0]}")/common.sh"

[ -x "$MODULE/execute" ] || { log "missing execute at $MODULE/execute; run the deploy script first"; exit 1; }
[ -f "$CONFIG" ] || { log "missing config $CONFIG"; exit 1; }

take_lock
trap drop_lock EXIT
stop_instance

cd "$MODULE"
nohup "$MODULE/execute" "$CONFIG" >> "$LOG_DIR/$INSTANCE.out" 2>&1 &
pid=$!
echo "$pid" > "$PID_FILE"
sleep 2
if ! alive "$pid"; then
  rm -f "$PID_FILE"
  log "exited right after start; see $LOG_DIR/$INSTANCE.out"
  exit 1
fi
log "started pid $pid with $CONFIG"
