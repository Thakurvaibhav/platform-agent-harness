#!/bin/bash
# dupin collector: the bd task graph; the tracker is enrichment and never fails the panel.

case "${1:-}" in
  meta) echo '{"name":"bench","title":"bd bench","tier":2,"order":25}'; exit 0 ;;
  run|parse|query) ;;
  *) echo "usage: $0 meta|run|parse <tasks.json> [<linear-response.json>]|query <tasks.json>" >&2; exit 2 ;;
esac

. "$(dirname "$0")/_lib.bash" || exit 1
dupin_config

# `parse` runs saved payloads through the `run` path offline, with neither bd nor a key.
# The key reaches python via the environment only: never argv, never a file.
BEADS_DB="${BEADS_DB:-}" \
TRACKER_BASE_URL="${TRACKER_BASE_URL:-}" \
DUPIN_LINEAR_API_KEY="${DUPIN_LINEAR_API_KEY:-}" \
DUPIN_LINEAR_TEAM="${DUPIN_LINEAR_TEAM:-}" \
exec /usr/bin/python3 -I - "$@" <<'PYEOF'
import json, os, re, subprocess, sys, urllib.request, urllib.error
from datetime import datetime, timezone

CAP = 15
TITLE_MAX = 60
# Closed work shows only if it finished recently, on the same 30-day window
# linear.sh gives its Done band.
CLOSED_WINDOW_DAYS = 30
BD_TIMEOUT = 10
LINEAR_URL = "https://api.linear.app/graphql"
LINEAR_TIMEOUT = 8
LIVE_GROUPS = [{"key": "ready", "label": "Ready", "hidden": True},
               {"key": "blocked", "label": "Blocked", "hidden": True},
               {"key": "deferred", "label": "Deferred", "hidden": True}]
DONE_GROUP = {"key": "closed", "label": "Closed", "hidden": True}
# Keyed on the epic id, never its title or position: the page remembers a
# group's open state under "<panel>/<key>", so a key that moves loses the toggle.
EPIC_KEY = "epic:%s"
# The row shape has no nesting, so a subtask says so in its own label. Leading
# spaces would not survive the renderer's white-space collapsing; a glyph does.
CHILD = "↳ "
# A tracker identifier is a team key, a hyphen and a number. The team half must be a key the
# hive itself uses, so a CVE or RFC number in a description is not a ticket.
REF_RE = re.compile(r"\b([A-Z][A-Z0-9]{1,9}-[0-9]+)\b")
TEAM_RE = re.compile(r"^[A-Z][A-Z0-9]{1,9}$")
TICKET_CLOSED = ("completed", "canceled")


def out(obj):
    sys.stdout.write(json.dumps(obj, ensure_ascii=False) + "\n")
    sys.exit(0)


def fail(msg, **extra):
    out(dict({"ok": False, "error": msg, "rows": []}, **extra))


def load_tasks():
    db = os.environ.get("BEADS_DB", "")
    if not db:
        fail("BEADS_DB not set: add it to ~/.agent-knowledge/env.sh")
    hive = os.path.dirname(db.rstrip("/")) or "/"
    if not os.path.isdir(hive):
        fail("bd: hive directory not found (%s)" % hive)
    try:
        p = subprocess.run(["bd", "list", "--all", "--json", "--no-pager", "--limit", "0"],
                           cwd=hive, stdout=subprocess.PIPE,
                           stderr=subprocess.PIPE, timeout=BD_TIMEOUT)
    except FileNotFoundError:
        fail("bd: not installed")
    except subprocess.TimeoutExpired:
        fail("bd: list timed out after %ds" % BD_TIMEOUT, light="crit")
    except OSError as e:
        fail("bd: could not run (%s)" % type(e).__name__)
    if p.returncode != 0:
        why = p.stderr.decode("utf-8", "replace").strip().replace("\n", " ")
        fail("bd: list failed (%s)" % (why[:120] or "exit %d" % p.returncode), light="crit")
    try:
        tasks = json.loads(p.stdout.decode("utf-8", "replace"))
    except ValueError:
        fail("bd: list returned unparseable JSON")
    if not isinstance(tasks, list):
        fail("bd: unexpected list shape")
    return tasks


def id_prefix(tasks):
    counts = {}
    for t in tasks:
        k = str(t.get("id", "")).split("-", 1)[0]
        counts[k] = counts.get(k, 0) + 1
    return max(counts, key=lambda k: counts[k]) if counts else ""


def blocked_ids(live):
    # `dependency_count` counts satisfied blocks-edges too, so it cannot answer
    # this; a blocker outside the live set is one that has been closed.
    ids = set(t.get("id") for t in live)
    out_ids = set()
    for t in live:
        if t.get("status") == "blocked":
            out_ids.add(t.get("id"))
        for d in t.get("dependencies") or []:
            if d.get("type") == "blocks" and d.get("depends_on_id") in ids:
                out_ids.add(t.get("id"))
                break
    return out_ids


def deferred_ids(live, refs, states, now):
    # Not workable yet: bd says so (status deferred, or a defer_until still in
    # the future), or the ticket sits in the tracker's backlog.
    out_ids = set()
    for t in live:
        until = age_days(t.get("defer_until"), now)
        state = states.get(refs.get(t.get("id")) or "")
        if (t.get("status") == "deferred" or (until is not None and until < 0)
                or (state and state["state"]["type"] == "backlog")):
            out_ids.add(t.get("id"))
    return out_ids


def external_ref(task):
    # Authoritative, and carries either a bare identifier or a full issue URL;
    # the surrounding URL is lowercase, so one search normalises both.
    m = REF_RE.search(task.get("external_ref") or "")
    return m.group(1) if m else ""


def fallback_ref(task, teams):
    for field in ("title", "description"):
        for m in REF_RE.findall(task.get(field) or ""):
            if m.split("-")[0] in teams:
                return m
    return ""


def refs_of(tasks):
    teams = set()
    refs = {}
    for t in tasks:
        refs[t.get("id")] = external_ref(t)
        if refs[t.get("id")]:
            teams.add(refs[t.get("id")].split("-")[0])
    env_team = os.environ.get("DUPIN_LINEAR_TEAM", "").strip()
    if TEAM_RE.match(env_team):
        teams.add(env_team)
    teams.discard(id_prefix(tasks))
    for t in tasks:
        if not refs[t.get("id")]:
            refs[t.get("id")] = fallback_ref(t, teams)
    return refs


def query_for(idents):
    by_team = {}
    for i in idents:
        team, num = i.rsplit("-", 1)
        by_team.setdefault(team, []).append(num)
    # Linear's `or:` silently drops a nested `number` comparator and matches the
    # whole team, so group by team and use `number: { in: [...] }` instead.
    blocks = " ".join(
        't%d: issues(first: %d, filter: { team: { key: { eq: "%s" } }, '
        'number: { in: [%s] } }) { nodes { identifier url state { name type } } }'
        % (n, len(nums), team, ",".join(nums))
        for n, (team, nums) in enumerate(sorted(by_team.items())))
    return "query { %s }" % blocks


def states_from(resp):
    """(states, error): GraphQL errors arrive with HTTP 200, so they are checked here."""
    states = {}
    for block in (resp.get("data") or {}).values():
        for node in (block or {}).get("nodes") or []:
            states[node["identifier"]] = node
    errs = resp.get("errors") or []
    return states, ("linear: GraphQL error: %s" % str(errs[0].get("message", ""))[:80] if errs else "")


def idents_to_fetch(tasks, refs, now):
    # Only tickets a row can show, and only the configured team's: the rest of the hive stays local.
    def renders(t):
        days = age_days(t.get("closed_at"), now)
        return t.get("status") != "closed" or (days is not None and days <= CLOSED_WINDOW_DAYS)
    shown = [t for t in tasks if renders(t)]
    team = os.environ.get("DUPIN_LINEAR_TEAM", "").strip()
    idents = set(refs.get(t.get("id")) for t in shown) - {"", None}
    if TEAM_RE.match(team):
        idents = set(i for i in idents if i.split("-")[0] == team)
    return sorted(idents)


def fetch_states(idents):
    key = os.environ.get("DUPIN_LINEAR_API_KEY", "")
    if not key or not idents:
        return {}, ""
    req = urllib.request.Request(
        LINEAR_URL, data=json.dumps({"query": query_for(idents)}).encode(),
        method="POST",
        # Personal API keys take the raw key in Authorization (no Bearer prefix).
        headers={"Authorization": key, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=LINEAR_TIMEOUT) as r:
            return states_from(json.load(r))
    except urllib.error.HTTPError as e:
        # Report the status only; never the request. Enrichment, so never fatal.
        return {}, "linear: HTTP %d" % e.code
    except Exception as e:
        return {}, "linear: unavailable (%s)" % type(e).__name__


def age_days(ts, now):
    try:
        t = datetime.strptime((ts or "")[:19], "%Y-%m-%dT%H:%M:%S")
    except ValueError:
        return None
    return (now - t.replace(tzinfo=timezone.utc)).days


def prio(task):
    p = task.get("priority")
    return p if isinstance(p, int) else 3


def short(title):
    title = " ".join(title.split())
    if len(title) <= TITLE_MAX:
        return title
    cut = title[:TITLE_MAX - 1].rsplit(" ", 1)[0]
    return (cut if len(cut) > TITLE_MAX // 2 else title[:TITLE_MAX - 1]) + "…"


def label_of(tid, title, ident):
    title = " ".join((title or "").split())
    if ident and re.match(re.escape(ident) + r"(?![0-9A-Za-z])", title):
        title = title[len(ident):].lstrip(" :-\u2014")
    return ("%s %s" % (tid, short(title))).rstrip()


def value_of(pri, status, ident, state):
    parts = ["P%d" % pri]
    # The visible band and an epic's dropdown hold work that is not all
    # in-progress and say so nowhere else; the ticket's state would read as the task's.
    if status:
        parts.append(status)
    if not ident:
        parts.append("no ticket")
    elif not state:
        parts.append(ident)
    else:
        # Only a CLOSED ticket changes what to do about the task; otherwise the
        # identifier alone, since a second state would read as the task's.
        st = state["state"]
        # Name the subject: a bare "closed" beside a task id reads as the TASK
        # being closed, which is the opposite of why the row is flagged.
        parts.append("ticket %s closed" % ident if st["type"] in TICKET_CLOSED
                     else ident)
    return " · ".join(parts)


def href_of(task, ident, state, base):
    if state and state.get("url"):
        return state["url"]
    raw = (task.get("external_ref") or "").strip()
    if "://" in raw:
        return raw
    return "%s/issue/%s" % (base.rstrip("/"), ident) if ident and base else ""


def visible_ids(live, by_id, refs):
    # In-progress work brings its live subtasks and parent along. Untracked work
    # always shows: hidden behind a toggle, nobody goes looking for it.
    ids = set()
    for t in live:
        if not refs.get(t.get("id")):
            ids.add(t.get("id"))
        if t.get("status") == "in_progress":
            ids.add(t.get("id"))
            ids.update(c.get("id") for c in live if c.get("parent") == t.get("id"))
    while True:
        more = set(by_id[i].get("parent") for i in ids
                   if by_id[i].get("parent") in by_id) - ids
        if not more:
            return ids
        ids |= more


def clusters(ids, by_id, key):
    kids = {}
    for i in sorted(ids, key=lambda i: key(by_id[i])):
        parent = by_id[i].get("parent")
        kids.setdefault(parent if parent in ids else None, []).append(i)
    seen = set()
    units = []
    for root in kids.get(None, []):
        chain, queue = [root], list(kids.get(root, []))
        seen.add(root)
        while queue:
            n = queue.pop(0)
            if n in seen:
                continue
            seen.add(n)
            chain.append(n)
            queue.extend(kids.get(n, []))
        units.append(chain)
    # A cluster sits where its hottest member would, so an epic that is merely
    # open does not drag its in-progress children to the bottom of the band.
    units.sort(key=lambda u: min(key(by_id[i]) for i in u))
    return units


def build_rows(tasks, refs, states, base, now):
    live = [t for t in tasks if t.get("status") != "closed"]
    closed = []
    for t in tasks:
        if t.get("status") != "closed":
            continue
        days = age_days(t.get("closed_at"), now)
        if days is not None and days <= CLOSED_WINDOW_DAYS:
            closed.append((days, t))
    if not live and not closed:
        return [{"status": "ok", "label": "Bench clear", "value": "no tasks"}], []
    by_id = dict((t.get("id"), t) for t in live)
    blocked = blocked_ids(live)
    deferred = deferred_ids(live, refs, states, now) - blocked
    shown = visible_ids(live, by_id, refs)
    # Parentage comes from the `parent` field, never from a dotted id: the hive
    # holds both dotted ids with no parent and undotted children of an epic.
    kids_of = {}
    for t in live:
        kids_of.setdefault(t.get("parent"), []).append(t)

    def key(t):
        # Set iteration is hash-randomised per process, so without the id tiebreak
        # equal-ranked rows reorder between polls and the page rebuilds its grid.
        return (0 if t.get("status") == "in_progress" else 1, prio(t),
                -(age_days(t.get("created_at"), now) or 0), str(t.get("id")))

    def state_word(task, grp):
        # Ready/Blocked/Closed name their rows' state in the toggle; the visible
        # band and an epic's dropdown do not, so those rows carry it themselves.
        if grp in ("ready", "blocked", "deferred", DONE_GROUP["key"]):
            return ""
        if task.get("status") == "in_progress":
            return ""
        if task.get("id") in blocked:
            return "blocked"
        if task.get("id") in deferred:
            return "deferred"
        return "ready" if task.get("status") == "open" else str(task.get("status") or "")

    def make(task, grp, prefix=""):
        tid = task.get("id")
        ident = refs.get(tid) or ""
        state = states.get(ident)
        # Two hygiene faults on a LIVE task: pointing at a shipped ticket, or at no
        # ticket at all. Emphasis only: see `urgent` below.
        live_task = task.get("status") != "closed"
        stale = live_task and bool(state) and state["state"]["type"] in TICKET_CLOSED
        untracked = live_task and not ident
        row = {"status": "warn" if (stale or untracked) else "ok",
               "label": prefix + label_of(tid, task.get("title"), ident),
               "value": value_of(prio(task), state_word(task, grp), ident, state)}
        href = href_of(task, ident, state, base)
        if href:
            row["href"] = href
        if grp:
            row["group"] = grp
        # No row here ever sets urgent: bd does not claim the summary line.
        return row

    banded = {None: []}
    seen_order = []
    for chain in clusters(shown, by_id, key):
        banded[None].append(make(by_id[chain[0]], None))
        seen_order.append(chain[0])
        for i in chain[1:]:
            banded[None].append(make(by_id[i], None, CHILD))
            seen_order.append(i)

    # A parent showing in-progress children inline puts the REST of its children
    # behind a dropdown of its own, next to the cluster they belong to.
    epic_groups = []
    claimed = set(shown)
    for i in seen_order:
        rest_kids = sorted((c for c in kids_of.get(i, [])
                            if c.get("id") not in shown), key=key)
        if not rest_kids:
            continue
        gkey = EPIC_KEY % i
        # The count the page appends is the rows behind the toggle, which is the
        # epic's children minus the in-progress ones already on screen above.
        epic_groups.append({"key": gkey, "label": str(i), "hidden": True,
                            "count": len(kids_of.get(i, []))})
        # Same marker as the inline children: these belong to the epic above,
        # whether they are on screen or behind its toggle.
        banded[gkey] = [make(c, gkey, CHILD) for c in rest_kids]
        claimed.update(c.get("id") for c in rest_kids)

    rest = sorted((t for t in live if t.get("id") not in claimed), key=key)
    def bucket(t):
        tid = t.get("id")
        return "blocked" if tid in blocked else "deferred" if tid in deferred else "ready"
    for grp in ("ready", "blocked", "deferred"):
        banded[grp] = [make(t, grp) for t in rest if bucket(t) == grp]
    banded[DONE_GROUP["key"]] = [make(t, DONE_GROUP["key"]) for _, t in
                                 sorted(closed, key=lambda c: (c[0], prio(c[1]),
                                                               str(c[1].get("id"))))]

    groups = epic_groups + LIVE_GROUPS + [DONE_GROUP]
    # Each bucket capped separately so a long band can never push the visible
    # one into "+N more".
    rows = []
    for grp in [None] + [g["key"] for g in groups]:
        b = banded[grp]
        if len(b) > CAP:
            more = {"status": "ok", "label": "+%d more" % (len(b) - CAP), "value": ""}
            if grp:
                more["group"] = grp
            b = b[:CAP] + [more]
        rows += b
    if not banded[None]:
        rows.insert(0, {"status": "ok", "label": "Bench clear",
                        "value": "nothing in progress"})
    return rows, [g for g in groups if banded[g["key"]]]


now = datetime.now(timezone.utc)
if sys.argv[1] in ("parse", "query"):
    with open(sys.argv[2]) as f:
        tasks = json.load(f)
    refs = refs_of(tasks)
    if sys.argv[1] == "query":
        out(idents_to_fetch(tasks, refs, now))
    states, tracker_err = {}, ""
    if len(sys.argv) > 3:
        with open(sys.argv[3]) as f:
            states, tracker_err = states_from(json.load(f))
else:
    tasks = load_tasks()
    refs = refs_of(tasks)
    states, tracker_err = fetch_states(idents_to_fetch(tasks, refs, now))
rows, groups = build_rows(tasks, refs, states,
                          os.environ.get("TRACKER_BASE_URL", ""), now)
if tracker_err:
    rows.insert(0, {"status": "warn", "label": "Tracker unavailable",
                    "value": "%s; backlog tickets may show as Ready" % tracker_err})
res = {"ok": True, "rows": rows}
if groups:
    res["groups"] = groups
if sys.argv[1] == "run":
    res["light"] = "ok"
out(res)
PYEOF
