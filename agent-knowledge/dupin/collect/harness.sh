#!/bin/bash
# dupin collector: the harness on one panel, problems first (tier 2, local only).
# Contract: ../CONTRACT.md. Session search numbers come from _funes.py.

case "${1:-}" in
  meta) echo '{"name":"harness","title":"Harness","tier":2,"order":30}'; exit 0 ;;
  run) ;;
  *) echo "usage: $0 meta|run" >&2; exit 2 ;;
esac

. "$(dirname "$0")/_lib.bash" || exit 1
dupin_config

HERE="$(cd "$(dirname "$0")" && pwd)"
AK="${HARNESS_HOME:-$HOME/.agent-knowledge}"
# Run from a clone with nothing installed, the knowledge home is the one this file ships in.
[ -d "$AK/references" ] || AK="$(cd "$HERE/../.." && pwd)"

HARNESS_HOME="$AK" BEADS_DB="${BEADS_DB:-}" BD_MEMORY_THRESHOLD="${BD_MEMORY_THRESHOLD:-300}" \
exec /usr/bin/python3 -I -B - "$HERE" <<'PYEOF'
import glob, json, os, re, shutil, signal, subprocess, sys, tempfile, time
from datetime import datetime

sys.path.insert(0, sys.argv[1])
import _funes as funes

AK, NOW = funes.AK, funes.NOW
WAIT = 12
CONSOLIDATE_DAYS = 7
MEMORY_LIMIT = int(os.environ["BD_MEMORY_THRESHOLD"])
STARTED = time.time()
MIN_SEARCHES = 30
MATCH_FLOOR = 75
QUERY_MAX = 40
SECRET = re.compile(
    r"(?i)\b(?:sk|pk|rk|xox[a-z]|gh[pousr]|github_pat|glpat|hf|lin_api|glsa|AKIA|ASIA|AIza|eyJ)[-_]?[\w.+/=-]{8,}"
    r"|\b(?:bearer|basic)\s+\S+"
    r"|\b(?:password|passwd|secret|token|api[-_ ]?key)\s*[=:]\s*\S+"
    r"|://[^/\s:@]+:[^@\s]+@"
    r"|\b(?=[\w+/=-]*\d)(?=[\w+/=-]*[A-Za-z])[\w+/=-]{28,}")


class Command:
    def __init__(self, args, cwd=None):
        self.out = tempfile.TemporaryFile()
        try:
            self.proc = subprocess.Popen(args, cwd=cwd, stdin=subprocess.DEVNULL, stdout=self.out,
                                         stderr=subprocess.DEVNULL, start_new_session=True)
        except OSError:
            self.proc = None

    def result(self):
        if self.proc is None:
            return None, ""
        try:
            code = self.proc.wait(max(0.1, STARTED + WAIT - time.time()))
        except subprocess.TimeoutExpired:
            os.killpg(self.proc.pid, signal.SIGKILL)
            return None, ""
        self.out.seek(0)
        return code, self.out.read().decode("utf-8", "replace")


def read_memories(command):
    code, text = command.result()
    try:
        found = json.loads(text) if code == 0 else None
    except ValueError:
        found = None
    return found if isinstance(found, dict) else None


def consolidation(memories):
    """Returns (overdue problem or "", next-run text)."""
    if memories is None:
        return "", "unknown, bd is not answering"
    waiting = "%d memories waiting" % len(memories)
    runs = [re.search(r"\d{4}-\d\d-\d\d", str(v)) for k, v in memories.items()
            if k.endswith("meta/last-consolidation")]
    last = max((m.group(0) for m in runs if m), default="")
    if not last:
        return "no last run recorded, run /consolidate", ""
    days = (datetime.fromtimestamp(NOW) - datetime.strptime(last, "%Y-%m-%d")).days
    if days >= CONSOLIDATE_DAYS:
        return "last run %d days ago, run /consolidate" % days, ""
    if len(memories) >= MEMORY_LIMIT:
        return waiting + ", run /consolidate", ""
    left = CONSOLIDATE_DAYS - days
    return "", "in %d day%s \u00b7 %s" % (left, "" if left == 1 else "s", waiting)


def drift_problem(command):
    code, text = command.result()
    if code not in (0, 1):
        return "drift-check.sh did not finish, run it by hand"
    # Memory count and consolidation age have their own line here.
    found = [w for w in re.findall(r"^- (?:DRIFT: )?(.*)", text, re.M)
             if not re.search(r"bd memor|consolidation", w, re.I)]
    if not found:
        return ""
    first = re.sub(r"\s*[\u2013\u2014]\s*", ", ", found[0])
    return first + (" (and %d more)" % (len(found) - 1) if len(found) > 1 else "")


def short_query(text):
    clean = SECRET.sub("[redacted]", " ".join(str(text).split()))
    return clean if len(clean) <= QUERY_MAX else clean[:QUERY_MAX - 3].rstrip() + "..."


def notes_search():
    searches = []
    try:
        with open(os.path.join(AK, "metrics", "search-queries.jsonl"), encoding="utf-8", errors="replace") as fh:
            for line in fh:
                try:
                    row = json.loads(line)
                except ValueError:
                    continue
                # Rows before v2 were logged only when the search missed.
                if isinstance(row, dict) and row.get("v", 0) >= 2:
                    searches.append(row)
    except OSError:
        pass
    if len(searches) < MIN_SEARCHES:
        return "ok", "counting, %d of %d searches needed" % (len(searches), MIN_SEARCHES)
    recent, window = [r for r in searches if r.get("ts", 0) >= NOW - 7 * 86400], "all time"
    if len(recent) >= MIN_SEARCHES:
        searches, window = recent, "this week"
    missed = [r for r in searches if r.get("weak")]
    matched = 100.0 * (len(searches) - len(missed)) / len(searches)
    value = "%d%% of %s searches, %s" % (matched, "{:,}".format(len(searches)), window)
    if matched >= MATCH_FLOOR:
        return "ok", value
    gaps = list(dict.fromkeys(short_query(r.get("q") or "") for r in reversed(missed)))[:2]
    return "warn", value + " \u00b7 gaps: " + ", ".join(gaps)


def knowledge_size(memories):
    paths = glob.glob(os.path.join(AK, "references", "learnings-*.md"))
    paths += glob.glob(os.path.join(AK, "orgs", "*", "*.md"))
    total = len(memories or {})
    for path in paths:
        with open(path, encoding="utf-8", errors="replace") as fh:
            total += sum(1 for line in fh if re.match(r"\d+\.", line))
    return "{:,} entries".format(total) + (", memories not counted" if has_bd and memories is None else "")


hive = os.path.dirname(os.environ["BEADS_DB"].rstrip("/"))
has_bd = bool(shutil.which("bd")) and os.path.isdir(hive)
memories_cmd = Command(["bd", "memories", "--json"], hive) if has_bd else None
drift_cmd = Command([os.path.join(AK, "scripts", "drift-check.sh")])
problems, lines, details = funes.report()
lines = [("ok",) + line for line in lines]
match = notes_search()
lines.insert(0, (match[0], "Notes search found a match", match[1]))
memories = read_memories(memories_cmd) if has_bd else None
overdue, upcoming = consolidation(memories) if has_bd else ("", "")
drift = drift_problem(drift_cmd)
if drift:
    problems.append(("warn", "Setup needs a fix", drift))
if overdue:
    problems.append(("warn", "Consolidation overdue", overdue))
if has_bd and memories is None:
    problems.append(("warn", "Next consolidation", upcoming))
elif upcoming:
    lines.insert(0, ("ok", "Next consolidation", upcoming))
details += [("Knowledge base", knowledge_size(memories))]
if not has_bd:
    details += [("Memories", "bd is not set up (optional here)")]

rows = [{"status": s, "label": l, "value": v, "urgent": s == "crit"} for s, l, v in problems]
if not problems and match[0] == "ok":
    rows = [{"status": "ok", "label": "All healthy", "value": ""}]
rows += [{"status": s, "label": l, "value": v} for s, l, v in lines]
rows += [{"status": "ok", "label": l, "value": v, "group": "details"} for l, v in details]
print(json.dumps({"ok": True, "rows": rows,
                  "groups": [{"key": "details", "label": "Details", "hidden": True}]}))
PYEOF
