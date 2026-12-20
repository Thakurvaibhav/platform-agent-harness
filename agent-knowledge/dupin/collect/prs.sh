#!/bin/bash
# dupin collector: my open PRs, grouped by who each is waiting on; config from dupin.conf.

case "${1:-}" in
  meta) echo '{"name":"prs","title":"In flight","tier":2,"order":10}'; exit 0 ;;
  run|parse) ;;
  *) echo "usage: $0 meta|run|parse <response.json>" >&2; exit 2 ;;
esac

. "$(dirname "$0")/_lib.bash" || exit 1
dupin_config

RC=0
ERRF=""
if [ "$1" = parse ]; then
  RESP="${2:-}"
  [ -f "$RESP" ] || { echo "parse: no such file: $RESP" >&2; exit 2; }
else
  command -v gh >/dev/null 2>&1 || dupin_fail "gh: not installed: https://cli.github.com"

  TMP=$(mktemp -d 2>/dev/null) || { TMP="/tmp/dupin-prs.$$"; mkdir -p "$TMP"; }
  trap 'rm -rf "$TMP"' EXIT
  RESP="$TMP/resp.json"
  ERRF="$TMP/err.txt"

  # CheckRun.isRequired needs a per-PR argument and so cannot be asked for inside
  # one batched search; the base ref's own rules carry the same answer for free.
  cat >"$TMP/q.graphql" <<'GQL'
query($q: String!) {
  search(query: $q, type: ISSUE, first: 40) {
    nodes {
      ... on PullRequest {
        number title url createdAt isDraft mergeable
        repository { nameWithOwner }
        author { login }
        baseRef {
          branchProtectionRule { requiredStatusCheckContexts }
          rules(first: 50) {
            nodes {
              parameters {
                ... on RequiredStatusChecksParameters { requiredStatusChecks { context } }
              }
            }
          }
        }
        reviews(last: 30) { nodes { state body author { login __typename } } }
        commits(last: 1) {
          nodes {
            commit {
              statusCheckRollup {
                state
                contexts(first: 100) {
                  nodes {
                    __typename
                    ... on CheckRun { name conclusion }
                    ... on StatusContext { context state }
                  }
                }
              }
            }
          }
        }
      }
    }
  }
}
GQL

  # @me resolves server-side, so the default costs no extra round trip.
  Q="is:pr is:open author:${DUPIN_GH_USER:-@me}"
  for repo in ${DUPIN_GH_REPOS:-}; do Q="$Q repo:$repo"; done

  gh api graphql -F query=@"$TMP/q.graphql" -f q="$Q" >"$RESP" 2>"$ERRF" || RC=$?
fi

# Not exec: the EXIT trap above still has a temp dir to remove. Python is the
# last command, so its exit status is the script's.
DUPIN_CI_IGNORE="${DUPIN_CI_IGNORE:-}" RESP="$RESP" ERRF="$ERRF" RC="$RC" \
/usr/bin/python3 -I - <<'PYEOF'
import json, os, sys
from datetime import datetime, timezone

CAP = 12
TITLE_MAX = 56
REVIEW_STATES = ("APPROVED", "CHANGES_REQUESTED", "COMMENTED")
CHECK_FAILED = ("FAILURE", "TIMED_OUT", "CANCELLED", "ACTION_REQUIRED", "STARTUP_FAILURE")
# A review carrying one of these was posted by this harness, not by a person.
# Counting it as human review is precisely the lie this panel must not tell.
MARKERS = ("<!-- pr-reviewer:v1 -->", "<!-- parallax:correctness -->",
           "<!-- parallax:adversarial -->", "<!-- pr-reviewer:brief -->")
# Bot logins that GraphQL still types as User. Authors typed Bot, and any login
# ending in [bot], are excluded regardless of this list.
BOTS = frozenset(("github-actions", "coderabbitai", "dependabot"))
# Days a PR may sit with no human review before chasing one becomes your job.
NUDGE_DAYS = 3
# DUPIN_CI_IGNORE: space-separated check-context substrings never worth reporting.
IGNORE = os.environ["DUPIN_CI_IGNORE"].split()


def out(obj):
    sys.stdout.write(json.dumps(obj, ensure_ascii=False) + "\n")
    sys.exit(0)


def fail(msg):
    out({"ok": False, "error": msg, "rows": []})


def gh_failed(rc, err):
    low = err.lower()
    if "auth login" in low or "bad credentials" in low or "http 401" in low:
        return "gh: not authenticated: run gh auth login"
    if "rate limit" in low:
        return "github: rate limited, will retry next poll"
    for n in ("no such host", "dial tcp", "connection refused", "i/o timeout",
              "network is unreachable", "timeout awaiting", "error connecting"):
        if n in low:
            return "github: network unreachable"
    # GitHub's own 5xx class: the query reached the server and the server gave
    # up. Self-heals on the next poll; there is nothing here to act on.
    for u in ("something went wrong while executing your query", "http 502",
              "http 503", "http 504", "bad gateway"):
        if u in low:
            return "github: upstream error, will retry next poll"
    first = next((l for l in err.splitlines() if l.strip()), "")
    return "gh: exit %s %s" % (rc, first[:120])


def is_bot(author):
    if not author:
        return True
    login = author.get("login") or ""
    return (author.get("__typename") == "Bot" or login.endswith("[bot]")
            or login in BOTS)


def human_reviews(pr):
    """Latest review state per human reviewer, agents and bots removed."""
    author = (pr.get("author") or {}).get("login")
    latest = {}
    for r in (pr.get("reviews") or {}).get("nodes") or []:
        who = r.get("author") or {}
        if r.get("state") not in REVIEW_STATES or is_bot(who):
            continue
        # The author's own reviews are how they reply to threads, not a look
        # from anyone else, and this harness posts under the author's login.
        if who.get("login") == author or any(m in (r.get("body") or "") for m in MARKERS):
            continue
        latest[who["login"]] = r["state"]
    return latest


def required_contexts(pr):
    """Check contexts the base branch requires, or None when that is unknowable.

    Null means "unprotected" and "you may not read it" alike, so an empty result
    degrades and is never read as "nothing is required". Rulesets are read too:
    classic branchProtectionRule is null forever on a repo that has migrated.
    """
    base = pr.get("baseRef") or {}
    names = set((base.get("branchProtectionRule") or {})
                .get("requiredStatusCheckContexts") or [])
    for n in (base.get("rules") or {}).get("nodes") or []:
        for c in (n.get("parameters") or {}).get("requiredStatusChecks") or []:
            if c.get("context"):
                names.add(c["context"])
    return names or None


def rollup_of(pr):
    nodes = (pr.get("commits") or {}).get("nodes") or []
    return (nodes[0]["commit"].get("statusCheckRollup") or {}) if nodes else {}


def rollup_state(pr):
    """None when the head commit has no checks at all."""
    return rollup_of(pr).get("state")


def failing_check(pr):
    """(context, required) for the failure worth reporting, else None."""
    roll = rollup_of(pr)
    if roll.get("state") not in ("FAILURE", "ERROR"):
        return None
    failed = []
    for c in (roll.get("contexts") or {}).get("nodes") or []:
        if c.get("__typename") == "CheckRun":
            name = c.get("name") if c.get("conclusion") in CHECK_FAILED else None
        else:
            name = c.get("context") if c.get("state") in ("FAILURE", "ERROR") else None
        if name:
            failed.append(name)
    required = required_contexts(pr)
    if required is not None:
        # IGNORE is not applied here: a failing required check blocks the merge,
        # and a blocker is never noise.
        hit = [n for n in failed if n in required]
        if hit:
            return hit[0], True
        # Rollup says failing but no context named one: too thin to claim required.
        return None if failed else ("checks failing", False)
    # Required list unknown: this is the only path IGNORE can act on.
    kept = [n for n in failed if not any(ig in n for ig in IGNORE)]
    if failed and not kept:
        return None
    return (kept[0] if kept else "checks failing", False)


def age(seconds):
    hours = int(max(seconds, 0) // 3600)
    return "%dh" % hours if hours < 24 else "%dd" % (hours // 24)


def short(title):
    title = " ".join(title.split())
    if len(title) <= TITLE_MAX:
        return title
    cut = title[:TITLE_MAX - 1].rsplit(" ", 1)[0]
    return (cut if len(cut) > TITLE_MAX // 2 else title[:TITLE_MAX - 1]) + "…"


def classify(pr, now):
    """(rank, status, value, urgent). rank orders the panel; a PR appears once,
    and failing CI outranks review state because it is mine to fix before anyone
    can usefully look."""
    check = failing_check(pr)
    if check:
        name, required = check
        if required:
            return 3, "crit", "%s (required)" % name, True
        return 3, "warn", "%s (unverified)" % name, False
    states = list(human_reviews(pr).values())
    if "CHANGES_REQUESTED" in states:
        return 1, "warn", "changes requested", True
    if "APPROVED" in states:
        if pr.get("mergeable") == "CONFLICTING":
            return 2, "warn", "conflicts", True
        # Ready only on affirmative evidence: not a draft, mergeable, checks green.
        if pr.get("isDraft"):
            return 2, "ok", "approved · draft", False
        if rollup_state(pr) not in ("SUCCESS", None):
            return 2, "ok", "approved · checks pending", False
        if pr.get("mergeable") != "MERGEABLE":
            return 2, "ok", "approved · mergeability unknown", False
        return 2, "ok", "ready to merge", True
    if states:
        return 1, "ok", "%d reviewer%s" % (len(states), "" if len(states) == 1 else "s"), False
    created = datetime.strptime(pr["createdAt"][:19], "%Y-%m-%dT%H:%M:%S")
    seconds = (now - created.replace(tzinfo=timezone.utc)).total_seconds()
    value = age(seconds)
    if pr.get("isDraft"):
        return 0, "ok", value + " · draft", False
    # Awaiting a first review is waiting on someone else, until NUDGE_DAYS pass
    # and chasing a reviewer becomes yours.
    if seconds >= NUDGE_DAYS * 86400:
        return 0, "warn", "%s · no review yet, chase it" % value, True
    return 0, "ok", value + " · awaiting review", False


def build_rows(resp, now):
    if resp.get("errors"):
        e = resp["errors"][0]
        if (e.get("type") or "") == "RATE_LIMITED":
            fail("github: rate limited, will retry next poll")
        fail("github: GraphQL error: %s" % str(e.get("message", ""))[:160])
    nodes = ((resp.get("data") or {}).get("search") or {}).get("nodes")
    if nodes is None:
        fail("github: unexpected response shape")

    graded = []
    for pr in nodes:
        if not pr:
            continue
        rank, status, value, urgent = classify(pr, now)
        row = {"status": status,
               "label": "%s#%d %s" % (pr["repository"]["nameWithOwner"].split("/")[-1],
                                      pr["number"], short(pr["title"])),
               "value": value,
               "href": pr["url"]}
        if urgent:
            row["urgent"] = True
        graded.append((rank, pr["createdAt"], row))

    if not graded:
        return [{"status": "ok", "label": "Nothing in flight", "value": "no open PRs"}]

    # Most actionable first, and the cap never drops an urgent row.
    graded.sort(key=lambda g: (-g[0], g[1]))
    urgent = [g[2] for g in graded if g[2].get("urgent")]
    rest = [g[2] for g in graded if not g[2].get("urgent")]
    keep = rest[:max(CAP - len(urgent), 0)]
    rows = urgent + keep
    if len(rest) > len(keep):
        rows.append({"status": "ok", "label": "+%d more" % (len(rest) - len(keep)), "value": ""})
    return rows


rc = os.environ["RC"]
if rc != "0":
    try:
        with open(os.environ["ERRF"]) as f:
            err = f.read()
    except OSError:
        err = ""
    fail(gh_failed(rc, err))
try:
    with open(os.environ["RESP"]) as f:
        resp = json.load(f)
except (OSError, ValueError) as e:
    fail("github: unreadable response (%s)" % type(e).__name__)

out({"ok": True, "rows": build_rows(resp, datetime.now(timezone.utc))})
PYEOF
