#!/usr/bin/env bash
# One line per peer; --all lists every peer, the default only those needing attention.
set -uo pipefail
ALL=0; [ "${1:-}" = "--all" ] && ALL=1
CTX_WARN="${PEER_CTX_WARN:-80}"

herdr agent list 2>/dev/null | ALL="$ALL" CTX_WARN="$CTX_WARN" python3 -c '
import json, os, re, subprocess, sys, time
try:
    agents = json.load(sys.stdin)["result"]["agents"]
except Exception:
    print("peer-sweep: herdr agent list unavailable"); sys.exit(2)

me = os.environ.get("HERDR_PANE_ID", "")
warn = int(os.environ.get("CTX_WARN", "80"))
show_all = os.environ.get("ALL") == "1"
rows = []
for a in agents:
    pid = a.get("pane_id", "")
    if pid == me:
        continue
    name = (a.get("terminal_title_stripped") or "").strip("\"")
    try:
        p = subprocess.run(["herdr", "pane", "read", pid], capture_output=True,
                           text=True, timeout=15)
        out = p.stdout if p.returncode == 0 else ""
    except Exception:
        out = ""
    ctx = None
    m = re.findall(r"(\d+)%\s+(\d+)k/(\d+)k", out)
    if m:
        ctx = int(m[-1][0])
    last = ""
    lm = re.findall(r"done (\d{1,2}:\d{2} [AP]M)", out)
    if lm:
        last = lm[-1]
    bg = len(re.findall(r"(\d+) background task", out))
    flags = [] if out.strip() else ["unreadable"]
    if ctx is not None and ctx >= warn: flags.append("CTX %d%%" % ctx)
    if bg: flags.append("bg tasks")
    if a.get("agent_status") == "working": flags.append("working")
    rows.append((name, pid, ctx, last, a.get("agent_status", "?"), flags))

shown = 0
for name, pid, ctx, last, st, flags in sorted(rows, key=lambda r: -(r[2] or 0)):
    if not show_all and not flags:
        continue
    shown += 1
    print("  %-24s %-7s ctx=%-5s %-7s %-10s %s" %
          (name[:24], pid, ("%d%%" % ctx) if ctx is not None else "?", st, last, " ".join(flags)))
if shown == 0:
    print("  all %d peers nominal (use --all to list)" % len(rows))
elif not show_all:
    print("  (%d of %d peers flagged; --all for the rest)" % (shown, len(rows)))
'
