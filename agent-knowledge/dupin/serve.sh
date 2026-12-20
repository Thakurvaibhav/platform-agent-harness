#!/bin/bash
# dupin operator CLI: start | stop | status | logs | restart

DUPIN_HOME="$(cd "$(dirname "$0")" && pwd)"

# The environment outranks the conf (CONTRACT.md) even if a conf assigns plainly, and
# these are exported because dupin.py derives the same three paths from the environment.
_env_port="$DUPIN_PORT"
_env_cache="$DUPIN_CACHE_DIR"
_env_collect="$DUPIN_COLLECT_DIR"
if [ -f "${HARNESS_HOME:-$HOME/.agent-knowledge}/env.sh" ]; then . "${HARNESS_HOME:-$HOME/.agent-knowledge}/env.sh"; fi
CONF="${HARNESS_HOME:-$HOME/.agent-knowledge}/orgs/${ACTIVE_ORG:-default}/dupin.conf"
if [ -f "$CONF" ]; then . "$CONF"; fi
export DUPIN_PORT="${_env_port:-${DUPIN_PORT:-8787}}"
export DUPIN_CACHE_DIR="${_env_cache:-${DUPIN_CACHE_DIR:-$DUPIN_HOME/.cache}}"
export DUPIN_COLLECT_DIR="${_env_collect:-${DUPIN_COLLECT_DIR:-$DUPIN_HOME/collect}}"

CACHE_DIR="$DUPIN_CACHE_DIR"
PANEL_DIR="$CACHE_DIR/panels"
PID_FILE="$CACHE_DIR/dupin.pid"
LOG_FILE="$CACHE_DIR/dupin.log"
URL="http://127.0.0.1:$DUPIN_PORT"

HEALTH_TIMEOUT=15   # seconds to wait for /healthz on start, polled 4x a second
STOP_TIMEOUT=10     # seconds to wait for TERM before KILL, polled 4x a second

usage() {
  echo "usage: serve.sh [start|stop|status|logs [tail args]|restart]"
}

# Prints the pid only when the pid file names a live dupin.py; a pid recycled by
# another process must not be signalled.
running_pid() {
  local pid
  [ -f "$PID_FILE" ] || return 1
  pid="$(cat "$PID_FILE" 2>/dev/null)"
  case "$pid" in
    ''|*[!0-9]*) return 1 ;;
  esac
  kill -0 "$pid" 2>/dev/null || return 1
  ps -o command= -p "$pid" 2>/dev/null | grep -q 'dupin\.py' || return 1
  echo "$pid"
}

# Gives up the moment the process is gone, so a server that dies on startup reports
# right away instead of after the full health timeout.
wait_healthy() {
  local pid="$1" i=0
  while [ "$i" -lt $((HEALTH_TIMEOUT * 4)) ]; do
    curl -fsS --max-time 1 "$URL/healthz" >/dev/null 2>&1 && return 0
    kill -0 "$pid" 2>/dev/null || return 1
    sleep 0.25
    i=$((i + 1))
  done
  return 1
}

cmd_start() {
  local pid newpid
  mkdir -p "$CACHE_DIR" || return 1
  pid="$(running_pid)"
  if [ -n "$pid" ]; then
    echo "dupin already running (pid $pid) on $URL"
    open "$URL" >/dev/null 2>&1
    return 0
  fi
  rm -f "$PID_FILE"
  nohup /usr/bin/python3 "$DUPIN_HOME/dupin.py" >>"$LOG_FILE" 2>&1 &
  newpid=$!
  echo "$newpid" >"$PID_FILE"
  if wait_healthy "$newpid"; then
    echo "dupin started (pid $newpid) on $URL"
    open "$URL" >/dev/null 2>&1
    return 0
  fi
  echo "dupin did not answer $URL/healthz within ${HEALTH_TIMEOUT}s" >&2
  echo "--- tail of $LOG_FILE ---" >&2
  tail -n 20 "$LOG_FILE" >&2 2>/dev/null
  kill "$newpid" 2>/dev/null
  rm -f "$PID_FILE"
  return 1
}

cmd_stop() {
  local pid i=0
  pid="$(running_pid)"
  if [ -z "$pid" ]; then
    if [ -f "$PID_FILE" ]; then
      rm -f "$PID_FILE"
      echo "dupin not running (removed stale pid file)"
    else
      echo "dupin not running"
    fi
    return 0
  fi
  kill "$pid" 2>/dev/null
  while [ "$i" -lt $((STOP_TIMEOUT * 4)) ]; do
    kill -0 "$pid" 2>/dev/null || break
    sleep 0.25
    i=$((i + 1))
  done
  if kill -0 "$pid" 2>/dev/null; then
    kill -9 "$pid" 2>/dev/null
    echo "dupin (pid $pid) ignored TERM, killed"
  else
    echo "dupin stopped (pid $pid)"
  fi
  rm -f "$PID_FILE"
}

cmd_status() {
  local pid
  pid="$(running_pid)"
  if [ -n "$pid" ]; then
    echo "state:      running (pid $pid, up $(ps -o etime= -p "$pid" 2>/dev/null | tr -d ' '))"
  elif [ -f "$PID_FILE" ]; then
    echo "state:      not running (stale pid file at $PID_FILE)"
  else
    echo "state:      not running"
  fi
  echo "url:        $URL"
  echo "log:        $LOG_FILE"
  echo "collectors:"
  /usr/bin/python3 - "$PANEL_DIR" <<'PY'
import json, os, signal, sys, time

signal.signal(signal.SIGPIPE, signal.SIG_DFL)  # `dupin status | head` must not traceback

cache = sys.argv[1]
names = []
if os.path.isdir(cache):
    names = sorted(f[:-5] for f in os.listdir(cache) if f.endswith(".json"))

def rel(ts):
    if not ts:
        return "never"
    d = max(0, int(time.time() - ts))
    if d < 60:
        return "%ds ago" % d
    if d < 3600:
        return "%dm ago" % (d // 60)
    if d < 86400:
        return "%dh ago" % (d // 3600)
    return "%dd ago" % (d // 86400)

if not names:
    print("  (nothing cached yet)")
for name in names:
    try:
        with open(os.path.join(cache, name + ".json")) as fh:
            state = json.load(fh)
    except (OSError, ValueError) as exc:
        print("  %-14s unreadable cache (%s)" % (name, exc))
        continue
    line = "  %-14s %-5s last success %s" % (
        name, "ok" if state.get("ok") else "FAIL", rel(state.get("last_success_ts")))
    if not state.get("ok"):
        line += "   error: %s" % (state.get("error") or "unknown")
    print(line)
PY
}

cmd_logs() {
  if [ ! -f "$LOG_FILE" ]; then
    echo "no log yet at $LOG_FILE" >&2
    return 1
  fi
  if [ $# -gt 0 ]; then
    tail "$@" "$LOG_FILE"
  else
    tail -n 50 "$LOG_FILE"
  fi
}

cmd="${1:-start}"
[ $# -gt 0 ] && shift

case "$cmd" in
  start)   cmd_start ;;
  stop)    cmd_stop ;;
  status)  cmd_status ;;
  logs)    cmd_logs "$@" ;;
  restart) cmd_stop && cmd_start ;;
  help|-h|--help) usage ;;
  *) echo "unknown command: $cmd" >&2; usage >&2; exit 2 ;;
esac
