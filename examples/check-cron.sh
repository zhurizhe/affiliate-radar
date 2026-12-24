#!/bin/sh
# Single-shot local check for a user-installed cron/launchd timer.
# Runs in the foreground and exits; it never daemonizes, installs timers or sends messages.
# Offline by default (RADAR_OFFLINE=1). Set RADAR_ONLINE=1 only for an explicitly enabled Klibon rule.
#
# Example crontab entry (daily at 07:30 local time; adjust paths):
#   30 7 * * * RADAR_HOME=/path/to/work RADAR_DB=/path/to/work/radar.sqlite3 \
#     RADAR_RULE=/path/to/work/rule.json RADAR_STATE=/path/to/work/state.json \
#     RADAR_INPUT=/path/to/work/latest.json /path/to/examples/check-cron.sh
#
# Optional environment:
#   RADAR_CMD     radar executable (default: radar)
#   RADAR_PYTHON  python3 used to read a pending report path (default: python3)
#   RADAR_INPUT   standard CSV/JSON snapshot for a file rule
#   RADAR_ONLINE  1 adds --online for a saved Klibon rule (still requires RADAR_OFFLINE=0)
set -u
: "${RADAR_HOME:?set RADAR_HOME}"
: "${RADAR_DB:?set RADAR_DB}"
: "${RADAR_RULE:?set RADAR_RULE}"
: "${RADAR_STATE:?set RADAR_STATE}"
RADAR_CMD=${RADAR_CMD:-radar}
export RADAR_OFFLINE=${RADAR_OFFLINE:-1}
reports="$RADAR_HOME/reports"
logs="$RADAR_HOME/logs"
mkdir -p "$reports" "$logs" || exit 3
pending="$RADAR_STATE.pending"
output=""
if [ -f "$pending" ]; then
  # Reuse the pending report's original output path so a failed write recovers on the next run.
  output=$("${RADAR_PYTHON:-python3}" -c 'import json, sys; print(json.load(open(sys.argv[1], encoding="utf-8"))["output"])' "$pending" 2>/dev/null) || output=""
fi
if [ -z "$output" ]; then
  stamp=$(date -u +%Y%m%dT%H%M%SZ)
  output="$reports/check-$stamp.json"
  if [ -e "$output" ]; then
    output="$reports/check-$stamp-$$.json"
  fi
fi
set -- --db "$RADAR_DB" check --rule "$RADAR_RULE" --state "$RADAR_STATE" --output "$output"
if [ -n "${RADAR_INPUT:-}" ]; then
  set -- "$@" --input "$RADAR_INPUT"
fi
if [ "${RADAR_ONLINE:-0}" = "1" ]; then
  set -- "$@" --online
fi
if "$RADAR_CMD" "$@" >>"$logs/check.log" 2>&1; then
  echo "$output"
  exit 0
else
  status=$?
  echo "check failed with exit $status; see $logs/check.log" >&2
  exit "$status"
fi
