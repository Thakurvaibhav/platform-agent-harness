"""Session search (funes) numbers for harness.sh. Not *.sh, so the server sees no panel here.

Reads new transcript lines on each run and keeps counts only, never query or result text.
"""
import glob, json, os, re, shutil, time
from collections import Counter
from datetime import datetime

HOME = os.path.expanduser("~")
AK = os.environ.get("HARNESS_HOME") or os.path.join(HOME, ".agent-knowledge")
CACHE = os.environ.get("DUPIN_CACHE_DIR") or os.path.join(AK, "dupin", ".cache")
STATE = os.path.join(CACHE, "funes-state.json")
STORE = os.environ.get("FUNES_HOME") or os.path.join(HOME, ".funes")
NOW = float(os.environ.get("DUPIN_FUNES_NOW") or time.time())

HOUR, DAY = 3600, 86400
KEEP_DAYS = 9
READ_BUDGET = 2.5
ACTIVE_CALLS = 20
INDEX_GRACE = 600
BLIND_LINES = 2000
GB = 1e9
SIZE_LIMIT = 20 * GB
VERSION = 1

VERBS = ("recall", "get", "scan", "sketch")
UUID = r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
SID = r"(?:%s|agent-[0-9a-f]{8,})" % UUID
HIT_RE = re.compile("\u2192 get (%s)" % SID)
SID_RE = re.compile(SID)
CMD_START = r"(?:^|[;&|(\n%s]|\\n)\s*(?:\w+=\S*\s+)*(?:(?:nice|time|bash|sh|timeout\s+\S+)\s+)*"
FUNES_CMD = r"(?:[\w~$./{}-]*/)?funes\s+(recall|get|scan|sketch)\s+([^\n;&|]*)"
FUNES_SH = re.compile(CMD_START % "" + FUNES_CMD)
FUNES_JS = re.compile(CMD_START % "\"'\x60" + FUNES_CMD)
MCP_JS = re.compile(r"funes__(recall|get|scan|sketch)\s*\(([^)]*)\)")


def installed():
    return bool(shutil.which("funes")) or os.path.isfile(os.path.join(HOME, ".local", "bin", "funes"))


def load(path):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


def save(path, obj):
    tmp = "%s.%d.tmp" % (path, os.getpid())
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(obj, fh)
    os.replace(tmp, path)


def day_of(t):
    return datetime.fromtimestamp(t).strftime("%Y-%m-%d")


def stamp(value):
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()
    except (AttributeError, ValueError):
        return 0.0


def text_of(content):
    if isinstance(content, str):
        return content
    if not isinstance(content, list):
        return ""
    return "\n".join(b["text"] for b in content if isinstance(b, dict) and isinstance(b.get("text"), str))


def new_state():
    return {"v": VERSION, "files": {}, "calls": {}, "kinds": {}, "searches": {},
            "ended": {}, "unindexed": {}, "blind": {}}


class Reader:
    def __init__(self, state, since):
        self.s = state
        self.since = since

    def count_call(self, key, kind, t):
        if t >= self.since:
            day = self.s["calls"].setdefault(day_of(t), {})
            day[key] = day.get(key, 0) + 1
            self.s["kinds"][key] = kind

    def answer(self, cid, t, text):
        for n in range(4):
            hit = self.s["searches"].get("%s#%d" % (cid, n))
            if hit and hit["ms"] is None:
                hit["ms"] = max(0, int((t - hit["t"]) * 1000))
                hit["ids"] = sorted(set(HIT_RE.findall(text)))

    def mark_used(self, key, text):
        for hit in self.s["searches"].values():
            if hit["key"] != key or hit["used"] or not hit["ids"]:
                continue
            if set(SID_RE.findall(text)).intersection(hit["ids"]) or any(
                    re.search(r"(?<![0-9a-f-])%s(?![0-9a-f])" % i[:8], text)
                    for i in hit["ids"] if not i.startswith("agent-")):
                hit["used"] = True

    def verb(self, cid, key, t, verb, args, n):
        if verb != "recall":
            self.mark_used(key, args)
            return 0
        cid = "%s#%d" % (cid, n)
        if t >= self.since and cid not in self.s["searches"]:
            self.s["searches"][cid] = {"t": t, "key": key, "ids": [], "used": False, "ms": None}
        return 1

    def shell(self, cid, key, t, command, script=False):
        if "funes" not in command:
            return
        n = 0
        for verb, args in (MCP_JS.findall(command) + FUNES_JS.findall(command) if script
                           else FUNES_SH.findall(command)):
            n += self.verb(cid, key, t, verb, args, n)

    def finished(self, tool, t):
        self.s["ended"][tool] = max(self.s["ended"].get(tool, 0), t)

    def waiting(self, key):
        return any(h["key"] == key and h["ms"] is None for h in self.s["searches"].values())

    def claude(self, raw, key, sub):
        if b'"type":"assistant"' not in raw and not (
                b'"type":"tool_result"' in raw and self.waiting(key)):
            return
        try:
            rec = json.loads(raw)
        except ValueError:
            return
        if not isinstance(rec, dict):
            return
        t = stamp(rec.get("timestamp"))
        msg = rec.get("message") if isinstance(rec.get("message"), dict) else {}
        blocks = [b for b in msg.get("content") or [] if isinstance(b, dict)] \
            if isinstance(msg.get("content"), list) else []
        if rec.get("type") == "user":
            for b in blocks:
                if b.get("type") == "tool_result":
                    self.answer(str(b.get("tool_use_id")), t, text_of(b.get("content")))
            return
        if rec.get("type") != "assistant":
            return
        if t and blocks:
            self.s["blind"]["claude"] = 0
        for b in blocks:
            if b.get("type") == "text" and msg.get("stop_reason") == "end_turn":
                self.mark_used(key, b.get("text") or "")
                if not sub:
                    self.finished("claude", t)
            if b.get("type") != "tool_use":
                continue
            name, args, cid = str(b.get("name")), b.get("input") or {}, str(b.get("id"))
            self.count_call(key, "sub" if sub else "main", t)
            verb = name.rsplit("__", 1)[-1]
            if "funes__" in name and verb in VERBS:
                self.verb(cid, key, t, verb, str(args.get("session_id") or ""), 0)
            elif name == "Bash":
                self.shell(cid, key, t, str(args.get("command") or ""))

    def codex(self, raw, key):
        if not any(k in raw for k in (b"tool_call", b"function_call", b"session_meta", b"task_complete")):
            return
        try:
            rec = json.loads(raw)
        except ValueError:
            return
        p = rec.get("payload") if isinstance(rec, dict) else None
        if not isinstance(p, dict):
            return
        t, kind = stamp(rec.get("timestamp")), p.get("type")
        if t:
            self.s["blind"]["codex"] = 0
        if rec.get("type") == "session_meta":
            self.s["kinds"][key] = "sub" if p.get("originator") == "codex_exec" else "main"
        elif kind == "task_complete":
            self.finished("codex", t)
            self.mark_used(key, str(p.get("last_agent_message") or ""))
        elif kind in ("custom_tool_call", "function_call"):
            cid, text = str(p.get("call_id")), str(p.get("input") or p.get("arguments") or "")
            self.count_call(key, self.s["kinds"].get(key, "sub"), t)
            verb = str(p.get("name") or "").rsplit("__", 1)[-1]
            if "funes" in "%s__%s" % (p.get("namespace"), p.get("name")) and verb in VERBS:
                self.verb(cid, key, t, verb, text, 0)
            else:
                self.shell(cid, key, t, text, True)
        elif kind in ("custom_tool_call_output", "function_call_output"):
            self.answer(str(p.get("call_id")), t, text_of(p.get("output")))


def transcripts():
    for tool, root in (("claude", ".claude/projects"), ("codex", ".codex/sessions")):
        for base, _, names in os.walk(os.path.join(HOME, root)):
            for n in names:
                if n.endswith(".jsonl") and n != "journal.jsonl":
                    yield os.path.join(base, n), tool, "/subagents/" in base + "/"


def read_new(state, since, deadline):
    """Reads what was appended since the last run. False when the time budget ran out first."""
    reader, files, seen, pending = Reader(state, since), state["files"], set(), []
    for path, tool, sub in transcripts():
        seen.add(path)
        try:
            st = os.stat(path)
        except OSError:
            continue
        old = files.get(path)
        if (st.st_mtime < since) if old is None else (old == [st.st_ino, st.st_size]):
            continue
        pending.append((st.st_mtime, path, tool, sub, st))
    for path in [p for p in files if p not in seen]:
        del files[path]
    for _, path, tool, sub, st in sorted(pending, key=lambda p: p[0]):
        if time.time() > deadline:
            return False
        key = os.path.basename(path)[:-len(".jsonl")]
        ino, offset = files.get(path) or (st.st_ino, 0)
        if ino != st.st_ino or offset > st.st_size:
            offset = 0
            for day in state["calls"].values():
                day.pop(key, None)
        try:
            with open(path, "rb") as fh:
                fh.seek(offset)
                for n, line in enumerate(fh):
                    if not line.endswith(b"\n") or (n % 200 == 199 and time.time() > deadline):
                        break
                    state["blind"][tool] = state["blind"].get(tool, 0) + 1
                    if tool == "claude":
                        reader.claude(line, key, sub)
                    else:
                        reader.codex(line, key)
                    offset += len(line)
        except OSError:
            continue
        files[path] = [st.st_ino, offset]
    return time.time() <= deadline


def prune(state):
    floor = NOW - KEEP_DAYS * DAY
    state["searches"] = {k: v for k, v in state["searches"].items() if v["t"] >= floor}
    state["calls"] = {d: v for d, v in state["calls"].items() if d >= day_of(floor)}
    live = set(os.path.basename(p)[:-len(".jsonl")] for p in state["files"])
    state["kinds"] = {k: v for k, v in state["kinds"].items() if k in live}


def reach(state, searched):
    totals = Counter()
    for day, keys in state["calls"].items():
        if day >= day_of(NOW - 7 * DAY):
            totals.update(keys)
    counts = []
    for kind in ("main", "sub"):
        busy = set(k for k, n in totals.items()
                   if n > ACTIVE_CALLS and state["kinds"].get(k, "sub") == kind)
        counts += [len(busy & searched), len(busy)]
    return tuple(counts)


def store_size():
    total = 0
    for base, _, names in os.walk(STORE):
        for n in names:
            try:
                total += os.lstat(os.path.join(base, n)).st_blocks * 512
            except OSError:
                pass
    return total


def index_health(tool):
    """When funes last indexed this agent's sessions, and how many runs failed or waited in a day."""
    patterns = {"claude": (".claude/plugins/cache/*/funes/*/scripts/funes-sync.log",),
                "codex": (".codex/plugins/data/funes*/funes-sync.log",
                          ".codex/plugins/cache/*/funes/*/scripts/funes-sync.log")}[tool]
    paths = [p for g in patterns for p in glob.glob(os.path.join(HOME, g))]
    paths += glob.glob(os.path.join(STORE, "agents", tool, "**", "funes-sync.log"), recursive=True)
    last, failures, busy = 0, 0, 0
    for path in set(paths):
        try:
            with open(path, "rb") as fh:
                fh.seek(max(0, os.path.getsize(path) - 4000000))
                lines = fh.read().decode("utf-8", "replace").splitlines()
        except OSError:
            continue
        previous = ""
        for line in lines:
            m = re.match(r"(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)([+-]\d\d)(\d\d) (.*)", line)
            when = stamp("%s%s:%s" % m.groups()[:3]) if m else 0
            if m and re.search(r"index\[\w+\]: ok", m.group(4)):
                last = max(last, when)
            elif when >= NOW - DAY and re.search(r"(?:index\[\w+\]|convert): FAILED|\bABORT\b", m.group(4)):
                if re.search(r"\block|\bbusy\b|operation is in progress", previous, re.I):
                    busy += 1
                else:
                    failures += 1
            previous = line
    return {"last": last, "failures": failures, "busy": busy}


def ago(t):
    minutes = int(max(0, NOW - t) // 60)
    if not t:
        return "never"
    if minutes < 120:
        return "%d min ago" % minutes
    return "%d h ago" % (minutes // 60) if minutes < 2880 else "%d days ago" % (minutes // 1440)


def refresh(health):
    os.makedirs(CACHE, exist_ok=True)
    state = load(STATE)
    if not isinstance(state, dict) or state.get("v") != VERSION:
        state = new_state()
    caught_up = read_new(state, NOW - KEEP_DAYS * DAY, time.time() + READ_BUDGET)
    prune(state)
    for tool, h in health.items():
        ended = state["ended"].get(tool, 0)
        # No successful run ever means funes was not added to this agent, which is not a fault.
        if h["last"] and ended > h["last"] + 60:
            state["unindexed"].setdefault(tool, ended)
        else:
            state["unindexed"].pop(tool, None)
    save(STATE, state)
    return state, caught_up


def index_problems(health, state):
    found = []
    for tool, since in sorted(state["unindexed"].items()):
        last = health[tool]["last"]
        # The grace covers a turn that just ended after a quiet spell and is being indexed now.
        if NOW - last > HOUR and NOW - since > INDEX_GRACE:
            found.append(("crit" if NOW - last > 3 * HOUR else "warn", "%s sessions not indexed" % tool.title(),
                          "last %s, run: funes index --harness %s" % (ago(last), tool)))
    return found


def report():
    """Returns (problems, visible lines, detail rows) for the panel."""
    if not installed():
        return [], [], [("Past sessions", "funes is not installed (optional)")]
    health = {tool: index_health(tool) for tool in ("claude", "codex")}
    size = store_size()
    problems, details = [], [
        ("Index last updated", "Claude %s, Codex %s, %d failed and %d waited in 24 h" % (
            ago(health["claude"]["last"]), ago(health["codex"]["last"]),
            sum(h["failures"] for h in health.values()), sum(h["busy"] for h in health.values()))),
        ("Session index on disk", "%.1f GB" % (size / GB))]
    if size > SIZE_LIMIT:
        problems.append(("warn", "Session index is large",
                         "%.1f GB, over %d GB, run: funes compact" % (size / GB, SIZE_LIMIT / GB)))
    try:
        state, caught_up = refresh(health)
    except Exception as e:
        problems.append(("warn", "Past sessions", "could not be read (%s)" % type(e).__name__))
        return problems, [], details
    problems += index_problems(health, state)
    blind = [tool.title() for tool, n in sorted(state["blind"].items()) if n > BLIND_LINES]
    if blind:
        problems.append(("warn", "Past sessions", "%s transcripts could not be read, format changed?"
                         % " and ".join(blind)))
        return problems, [], details
    found = [s for s in state["searches"].values() if s["t"] >= NOW - 7 * DAY]
    times = sorted(s["ms"] for s in found if s["ms"] is not None)
    details += [
        ("Typical search time", "%.1f s" % (times[len(times) // 2] / 1000.0) if times else "no searches yet"),
        ("Busy sessions that searched", "main %d of %d, subagents %d of %d"
         % reach(state, set(s["key"] for s in found)))]
    return problems, [("Past sessions searched", "%d time%s this week \u00b7 %d led to something used%s" % (
        len(found), "" if len(found) == 1 else "s", sum(s["used"] for s in found),
        "" if caught_up else " \u00b7 still counting"))], details
