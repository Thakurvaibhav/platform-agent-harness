#!/bin/bash
# dupin collector: open Linear issues assigned to the key's owner; config from dupin.conf.

case "${1:-}" in
  meta) echo '{"name":"linear","title":"My tickets","tier":2,"order":20}'; exit 0 ;;
  run|parse) ;;
  *) echo "usage: $0 meta|run|parse <response.json>" >&2; exit 2 ;;
esac

. "$(dirname "$0")/_lib.bash" || exit 1
dupin_config

# `parse` feeds a saved GraphQL response to the same code path as `run`
# (offline verification); it needs no key.
if [ "$1" = run ] && [ -z "${DUPIN_LINEAR_API_KEY:-}" ]; then
  dupin_fail "DUPIN_LINEAR_API_KEY not set: add it to orgs/${ACTIVE_ORG:-default}/dupin.conf"
fi

# The key reaches python via the environment only: never argv, never a file.
DUPIN_LINEAR_API_KEY="${DUPIN_LINEAR_API_KEY:-}" \
DUPIN_LINEAR_USER_EMAIL="${DUPIN_LINEAR_USER_EMAIL:-}" \
DUPIN_LINEAR_TEAM="${DUPIN_LINEAR_TEAM:-}" \
exec /usr/bin/python3 -I - "$@" <<'PYEOF'
import json, os, sys, urllib.request, urllib.error
from datetime import datetime, timezone

URL = "https://api.linear.app/graphql"
CAP = 25
STALE_DAYS = 7
TITLE_MAX = 60
GROUPS = [{"key": "backlog", "label": "Backlog", "hidden": True},
          {"key": "done", "label": "Done", "hidden": True}]

FIELDS = "identifier title url priority updatedAt state { name type }"
# Completed work shows only if it finished recently (an ISO 8601 duration).
DONE_WINDOW = "-P30D"
# canceled/duplicate are noise and never shown. Completed issues are fetched
# too (for the Done group) but bounded in the query, not by discarding after.
NOISE = '["canceled", "duplicate"]'
NOT_STALE_DONE = ('{ or: [ { state: { type: { neq: "completed" } } }, '
                  '{ completedAt: { gt: "%s" } } ] }' % DONE_WINDOW)
# Optional: restrict to one team by key (e.g. PLAT). Unset means every team.
_team = os.environ.get("DUPIN_LINEAR_TEAM", "").strip()
TEAM = ' team: { key: { eq: "%s" } },' % _team if _team else ""
OPEN = "{%s state: { type: { nin: %s } }, and: [%s] }" % (TEAM, NOISE, NOT_STALE_DONE)
QUERY = ("query { viewer { email assignedIssues(first: 100, filter: %s) "
         "{ nodes { %s } } } }" % (OPEN, FIELDS))
# Override only: select by email instead of the key's owner.
QUERY_BY_EMAIL = ("query($e: String!) { issues(first: 100, filter: { assignee: "
                  "{ email: { eq: $e } },%s state: { type: { nin: %s } }, "
                  "and: [%s] }) { nodes { %s } } }"
                  % (TEAM, NOISE, NOT_STALE_DONE, FIELDS))


def out(obj):
    sys.stdout.write(json.dumps(obj, ensure_ascii=False) + "\n")
    sys.exit(0)


def fail(msg):
    out({"ok": False, "error": msg, "rows": []})


def fetch():
    email = os.environ.get("DUPIN_LINEAR_USER_EMAIL", "")
    body = ({"query": QUERY_BY_EMAIL, "variables": {"e": email}} if email
            else {"query": QUERY})
    req = urllib.request.Request(
        URL, data=json.dumps(body).encode(), method="POST",
        # Personal API keys take the raw key in Authorization (no Bearer prefix).
        headers={"Authorization": os.environ["DUPIN_LINEAR_API_KEY"],
                 "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        # Report the status only; never the request.
        if e.code == 401:
            fail("linear: HTTP 401 — DUPIN_LINEAR_API_KEY is invalid or revoked")
        if e.code == 429:
            fail("linear: HTTP 429 — rate limited, will retry next poll")
        try:  # Linear returns GraphQL errors (incl. RATELIMITED) with 4xx
            msg = json.load(e)["errors"][0]["message"]
        except Exception:
            msg = ""
        fail("linear: HTTP %d %s" % (e.code, msg[:120]))
    except urllib.error.URLError as e:
        fail("linear: network error (%s)" % type(e.reason).__name__)
    except Exception as e:
        fail("linear: request failed (%s)" % type(e).__name__)


def age_days(ts, now):
    t = datetime.strptime(ts[:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc)
    return (now - t).days


def short(title):
    title = " ".join(title.split())
    if len(title) <= TITLE_MAX:
        return title
    cut = title[:TITLE_MAX - 1].rsplit(" ", 1)[0]
    return (cut if len(cut) > TITLE_MAX // 2 else title[:TITLE_MAX - 1]) + "…"


def build_rows(resp, now):
    if resp.get("errors"):
        e = resp["errors"][0]
        if (e.get("extensions") or {}).get("code") == "RATELIMITED":
            fail("linear: rate limited, will retry next poll")
        fail("linear: GraphQL error: %s" % str(e.get("message", ""))[:160])
    data = resp.get("data") or {}
    nodes = ((data.get("viewer") or {}).get("assignedIssues") or data.get("issues")
             or {}).get("nodes")
    if nodes is None:
        fail("linear: unexpected response shape")
    if not nodes:
        return [{"status": "ok", "label": "Queue clear", "value": "nothing assigned"}], []

    # Linear state.type -> display group. started/unstarted (In Progress,
    # Todo) stay ungrouped and always visible.
    group_of = {"backlog": "backlog", "completed": "done"}
    buckets = {None: [], "backlog": [], "done": []}
    for n in nodes:
        state = n["state"]["name"]
        grp = group_of.get(n["state"]["type"])
        days = age_days(n["updatedAt"], now)
        # Urgency and staleness only mean something on live work; a backlog
        # or done row never claims attention.
        live = grp is None
        stale = live and days > STALE_DAYS
        # Only Linear's Urgent claims the summary line. High is important, not
        # blocked-on-you: it gets a band so it reads hot, and stays quiet.
        crit = live and n["priority"] == 1
        warn = live and (n["priority"] == 2 or (stale and state.lower() == "in progress"))
        row = {"status": "crit" if crit else "warn" if warn else "ok",
               "label": "%s %s" % (n["identifier"], short(n["title"])),
               "value": "%s · %dd stale" % (state, days) if stale else state}
        if n.get("url"):
            row["href"] = n["url"]
        if crit:
            row["urgent"] = True
        if grp:
            row["group"] = grp
        # In Progress before Todo, then priority (1 urgent .. 4 low, 0 last), then
        # oldest-touched first: among equals, the one left alone longest is at risk.
        srank = 0 if n["state"]["type"] == "started" else 1
        buckets[grp].append(((srank, n["priority"] or 9, -days), row))
    # Ungrouped first, each bucket capped separately so a backlog pile can
    # never push Todo / In Progress into "+N more".
    rows = []
    for grp in (None, "backlog", "done"):
        b = [r for _, r in sorted(buckets[grp], key=lambda r: r[0])]
        if len(b) > CAP:
            more = {"status": "ok", "label": "+%d more" % (len(b) - CAP), "value": ""}
            if grp:
                more["group"] = grp
            b = b[:CAP] + [more]
        rows += b
    if not buckets[None]:
        rows.insert(0, {"status": "ok", "label": "Queue clear", "value": "no Todo / In Progress"})
    return rows, [g for g in GROUPS if buckets[g["key"]]]


if sys.argv[1] == "parse":
    with open(sys.argv[2]) as f:
        resp = json.load(f)
else:
    resp = fetch()
rows, groups = build_rows(resp, datetime.now(timezone.utc))
res = {"ok": True, "rows": rows}
if groups:
    res["groups"] = groups
out(res)
PYEOF
