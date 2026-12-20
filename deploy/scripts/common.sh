#!/usr/bin/env bash
# Shared by bounce.sh and kill.sh. Sourced, not run.

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
MODULE="$(cd "$HERE/../.." && pwd)"
PYTHON="${TP_PYTHON:-$MODULE/../.venv/bin/python}"
GRACE="${TP_GRACE_SECONDS:-20}"

yaml_value() {
  local key="$1" file="$2"
  awk -F: -v key="$key" '
    $1 == key {
      sub(/^[^:]*:[[:space:]]*/, "")
      gsub(/^["'\'']|["'\'']$/, "")
      print
      exit
    }
  ' "$file"
}

resolve_dir() {
  local value="$1"
  case "$value" in
    /*) printf '%s\n' "$value" ;;
    *) printf '%s\n' "$MODULE/$value" ;;
  esac
}

ACTIVE="$MODULE/start-configs/active"
if [ -f "$ACTIVE" ]; then
  CONFIG_NAME="$(tr -d '[:space:]' < "$ACTIVE")"
else
  CONFIG_NAME="default.yaml"
fi
CONFIG="$MODULE/start-configs/$CONFIG_NAME"
PORT="$(yaml_value port "$CONFIG")"
INSTANCE="${TP_INSTANCE:-tp-$PORT}"
LOGS_VALUE="$(yaml_value logs_dir "$CONFIG")"
LOG_DIR="$(resolve_dir "${LOGS_VALUE:-logs}")"

RUN_DIR="$MODULE/run"
PID_FILE="$RUN_DIR/$INSTANCE.pid"
LOCK_DIR="$RUN_DIR/$INSTANCE.lock"
mkdir -p "$RUN_DIR" "$LOG_DIR"

log() { printf '[tpNseEquity %s] %s\n' "$INSTANCE" "$*" >&2; }

alive() { kill -0 "$1" 2>/dev/null; }

is_ours() {
  # Guard against a recycled pid: the command line must be this module's main.py.
  ps -p "$1" -o command= 2>/dev/null | grep -q "main.py"
}

take_lock() {
  local tries=0 holder
  while ! mkdir "$LOCK_DIR" 2>/dev/null; do
    holder="$(cat "$LOCK_DIR/pid" 2>/dev/null || true)"
    if [ -n "$holder" ] && ! alive "$holder"; then
      rm -r "$LOCK_DIR"
      continue
    fi
    tries=$((tries + 1))
    if [ "$tries" -gt 60 ]; then
      log "another bounce or kill is running (pid ${holder:-unknown})"
      return 1
    fi
    sleep 1
  done
  echo $$ > "$LOCK_DIR/pid"
}

drop_lock() { rm -r "$LOCK_DIR" 2>/dev/null || true; }

stop_instance() {
  local pid waited=0
  pid="$(cat "$PID_FILE" 2>/dev/null || true)"
  if [ -z "$pid" ] || ! alive "$pid" || ! is_ours "$pid"; then
    [ -n "$pid" ] && log "no running process for pid $pid; clearing the pid file"
    rm -f "$PID_FILE"
    return 0
  fi
  log "stopping pid $pid"
  kill -TERM "$pid"
  while alive "$pid" && [ "$waited" -lt "$GRACE" ]; do
    sleep 1
    waited=$((waited + 1))
  done
  if alive "$pid"; then
    log "pid $pid ignored SIGTERM for ${GRACE}s; sending SIGKILL"
    kill -KILL "$pid"
  fi
  rm -f "$PID_FILE"
}
