#!/bin/sh
# Single-shot daily sync for a user-installed cron or launchd timer.
# Runs in the foreground and exits with the sync command's exit code.
# It never installs timers, daemonizes, retries or sends messages.
# Sync updates source observations only; saved-rule checks remain separate (check-cron.sh).
#
# Required absolute paths (example values):
#   RADAR_PYTHON=/opt/homebrew/bin/python3.11
#   RADAR_SRC=/ABSOLUTE/PATH/affiliate-radar/src
#   RADAR_DB=/ABSOLUTE/PATH/radar-data/radar.sqlite3
#   RADAR_LOG_DIR=/ABSOLUTE/PATH/radar-data/logs
# Optional:
#   RADAR_SOURCE=klibon   same as sync --source klibon; omit to use every enabled source
set -u

check_abs() {
  case "$2" in
    /*) ;;
    *) echo "sync-daily: set $1 to an absolute path" >&2; exit 2 ;;
  esac
}

check_abs RADAR_PYTHON "${RADAR_PYTHON:-}"
check_abs RADAR_SRC "${RADAR_SRC:-}"
check_abs RADAR_DB "${RADAR_DB:-}"
check_abs RADAR_LOG_DIR "${RADAR_LOG_DIR:-}"
case "${RADAR_SOURCE:-}" in
  ""|klibon|openaffiliate) ;;
  *) echo "sync-daily: RADAR_SOURCE must be klibon or openaffiliate" >&2; exit 2 ;;
esac

cd / || exit 3
umask 077
mkdir -p "$RADAR_LOG_DIR" || { echo "sync-daily: cannot create log directory" >&2; exit 3; }
stamp=$(date -u +%Y%m%dT%H%M%SZ) || exit 3
log="$RADAR_LOG_DIR/sync-$stamp-$$.log"
# One new file per run: a later failure never replaces an earlier log.
(set -C; printf 'started_at=%s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" >"$log") 2>/dev/null ||
  { echo "sync-daily: cannot write log" >&2; exit 3; }

set -- --db "$RADAR_DB" sync
if [ -n "${RADAR_SOURCE:-}" ]; then
  set -- "$@" --source "$RADAR_SOURCE"
fi
RADAR_OFFLINE=0 PYTHONPATH="$RADAR_SRC" "$RADAR_PYTHON" -B -m affiliate_radar "$@" >>"$log" 2>&1
status=$?
if ! printf 'finished_at=%s\nexit_code=%s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$status" >>"$log" 2>/dev/null; then
  echo "sync-daily: cannot append to log" >&2
  exit 3
fi
if [ "$status" -ne 0 ]; then
  echo "sync-daily: sync exited $status; see $log" >&2
fi
exit "$status"
