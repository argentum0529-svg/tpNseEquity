#!/usr/bin/env bash
# Stop the tickerplant. SIGTERM lets it flush the open recording segment, and finalize the
# day's file when the market has closed; SIGKILL follows only after the grace period.
set -euo pipefail
. "$(dirname "${BASH_SOURCE[0]}")/common.sh"

take_lock
trap drop_lock EXIT
stop_instance
log "stopped"
