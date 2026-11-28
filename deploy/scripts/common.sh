#!/usr/bin/env bash
# Shared by bounce.sh and kill.sh. Sourced, not run.

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
MODULE="$(cd "$HERE/../.." && pwd)"
PYTHON="${TP_PYTHON:-$MODULE/../.venv/bin/python}"
GRACE="${TP_GRACE_SECONDS:-20}"

load_env_file() {
  local file="$1" line key value
  [ -f "$file" ] || return 0
  while IFS= read -r line || [ -n "$line" ]; do
    case "$line" in ''|'#'*) continue ;; esac
    key="${line%%=*}"
    value="${line#*=}"
    export "$key=$value"
  done < "$file"
}

port_of_default_yaml() {
  awk -F: '/^port:/ {gsub(/[ "]/, "", $2); print $2; exit}' "$MODULE/default.yaml"
}

load_env_file "$HERE/run.env"
PORT="${TP_PORT:-$(port_of_default_yaml)}"
INSTANCE="${TP_INSTANCE:-tp-$PORT}"
load_env_file "$HERE/run.$INSTANCE.env"

RUN_DIR="$MODULE/run"
LOG_DIR="$MODULE/logs"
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
