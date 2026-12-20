#!/bin/bash
# dupin collector: harness health (tier 1, local only). Contract: ../CONTRACT.md.

case "${1:-}" in
  meta) echo '{"name":"harness","title":"Harness health","tier":1,"order":30}'; exit 0 ;;
  run) ;;
  *) echo "usage: $0 meta|run" >&2; exit 2 ;;
esac

. "$(dirname "$0")/_lib.bash" || exit 1
dupin_config

AK="${HARNESS_HOME:-$HOME/.agent-knowledge}"
CACHE="$AK/dupin/.cache"
mkdir -p "$CACHE" 2>/dev/null

MEM_JSON="$(mktemp 2>/dev/null || echo /tmp/dupin-harness.$$)"
DRIFT_TMP="$MEM_JSON.drift"
trap 'rm -f "$MEM_JSON" "$DRIFT_TMP"' EXIT

# drift-check costs ~1s and spawns bd, for numbers that move over days, so a 15s
# tier-1 poll serves it from cache until the cache ages out.
DRIFT_CACHE="$CACHE/drift.out"
DRIFT_RC_FILE="$CACHE/drift.rc"
DRIFT_TTL="${DUPIN_DRIFT_TTL:-300}"
DRIFT_PID=""
_drift_age="$DRIFT_TTL"
if [ -f "$DRIFT_CACHE" ] && [ -f "$DRIFT_RC_FILE" ]; then
  _m=$(/usr/bin/stat -f %m "$DRIFT_CACHE" 2>/dev/null || echo 0)
  _drift_age=$(( $(date +%s) - _m ))
fi
if [ "$_drift_age" -lt "$DRIFT_TTL" ]; then
  DRIFT_OUT="$DRIFT_CACHE"
  DRIFT_RC=""
  read -r DRIFT_RC <"$DRIFT_RC_FILE" || :
else
  # Still overlapped with the bd call below, so a cold run costs ~1s, not ~2s.
  DRIFT_OUT="$DRIFT_TMP"
  "$AK/scripts/drift-check.sh" >"$DRIFT_OUT" 2>/dev/null &
  DRIFT_PID=$!
fi

if [ -n "${BEADS_DB:-}" ] && [ -e "$BEADS_DB" ]; then
  (cd "$(dirname "$BEADS_DB")" && bd memories --json) >"$MEM_JSON" 2>/dev/null || : >"$MEM_JSON"
else
  : >"$MEM_JSON"
fi

if [ -n "$DRIFT_PID" ]; then
  wait $DRIFT_PID
  DRIFT_RC=$?
  cat "$DRIFT_OUT" >"$DRIFT_CACHE" 2>/dev/null
  printf '%s\n' "$DRIFT_RC" >"$DRIFT_RC_FILE" 2>/dev/null
fi

AK="$AK" CACHE="$CACHE" MEM_JSON="$MEM_JSON" DRIFT_OUT="$DRIFT_OUT" DRIFT_RC="$DRIFT_RC" \
BD_MEMORY_THRESHOLD="${BD_MEMORY_THRESHOLD:-300}" \
DUPIN_HEAT_WINDOW="${DUPIN_HEAT_WINDOW:-500}" \
DUPIN_HEAT_COLD_READS="${DUPIN_HEAT_COLD_READS:-20}" \
/usr/bin/python3 - <<'PY'
import collections, glob, json, math, os, re, sqlite3, time
from datetime import date, datetime

E = os.environ
AK, CACHE = E["AK"], E["CACHE"]
ORG = E.get("ACTIVE_ORG", "")
METRICS = os.path.join(AK, "metrics")
HEAT_WINDOW = int(E.get("DUPIN_HEAT_WINDOW") or 500)
COLD_READS = int(E.get("DUPIN_HEAT_COLD_READS") or 20)
rows = []
groups = []


def human(n):
    for unit, size in (("B", 1e9), ("M", 1e6), ("k", 1e3)):
        if n >= size:
            return "%.1f%s" % (n / size, unit)
    return str(int(n))

def row(status, label, value, urgent=False, group=None):
    r = {"status": status, "label": label, "value": value}
    if urgent:
        r["urgent"] = True
    if group:
        r["group"] = group
    rows.append(r)

def unavailable(label, why):
    row("warn", label, "unavailable: " + why)

mem = None
try:
    with open(E["MEM_JSON"]) as f:
        mem = json.load(f)
    if not isinstance(mem, dict):
        mem = None
except (OSError, ValueError):
    mem = None

# 1-4: the knowledge base. The hive is only the unconsolidated write buffer, so
# its size is shown apart from the curated tiers.
ENTRY_RE = re.compile(r"^\d+\.")
ENTRY_NUM_RE = re.compile(r"^(\d+)\.")


def entry_numbers(path):
    """Entry numbers in file order; empty when the file carries none."""
    try:
        with open(path, encoding="utf-8") as fh:
            return [int(m.group(1)) for m in
                    (ENTRY_NUM_RE.match(line) for line in fh) if m]
    except (OSError, ValueError):
        return []


def count_entries(paths):
    """Numbered entries and files that hold at least one."""
    entries, files = 0, 0
    for path in paths:
        try:
            with open(path, encoding="utf-8") as fh:
                n = sum(1 for line in fh if ENTRY_RE.match(line))
        except (OSError, ValueError):
            continue
        if n:
            entries += n
            files += 1
    return entries, files


# Scanned once: these lists feed the entry counts, the heat map and the
# never-read band below.
reference_files = sorted(glob.glob(os.path.join(AK, "references", "*.md")))
org_files = sorted(glob.glob(os.path.join(AK, "orgs", ORG, "*.md"))) if ORG else []
learnings_files = [p for p in reference_files
                   if os.path.basename(p).startswith("learnings-")]

portable, portable_files = count_entries(learnings_files)
instance, instance_files = count_entries(org_files)

if mem is None:
    unavailable("Memories · unconsolidated", "bd memories --json failed")
    n = None
else:
    n = len(mem)
    limit = int(E.get("BD_MEMORY_THRESHOLD") or 300)
    row("warn" if n > limit else "ok", "Memories · unconsolidated",
        "%d of %d before consolidation" % (n, limit))

# One row, not three. Portable and instance sizes answer the same question and
# neither is actionable on its own; the split stays in the value.
_split = "%s portable · %s %s" % ("{:,}".format(portable), "{:,}".format(instance), ORG) if ORG \
    else "%s portable" % "{:,}".format(portable)

total = (n or 0) + portable + instance

hist = os.path.join(CACHE, "hive-history.jsonl")
samples = []
try:
    with open(hist) as f:
        for line in f:
            try:
                sample = json.loads(line)
                samples.append((float(sample["ts"]), sample.get("total")))
            except (ValueError, KeyError, TypeError):
                pass
except OSError:
    pass
now = time.time()
today = date.fromtimestamp(now)
# Also append when today's sample predates the total field, or the one-per-day
# guard would block the first total from ever being written.
if not samples or date.fromtimestamp(samples[-1][0]) != today or samples[-1][1] is None:
    try:
        with open(hist, "a") as f:
            f.write(json.dumps({"ts": int(now), "count": n, "total": total}) + "\n")
        samples.append((now, total))
    except OSError:
        pass

# Older samples predate the total and carry None; they cannot anchor a rate.
dated = [x for x in samples if isinstance(x[1], int)]
growth = ""
if len(dated) >= 2:
    days = (dated[-1][0] - dated[0][0]) / 86400.0
    if days >= 0.5:
        growth = " · %+.1f/day over %.0fd" % ((dated[-1][1] - dated[0][1]) / days, days)
if not growth:
    growth = " · rate collecting (%d sample%s)" % (len(dated), "" if len(dated) == 1 else "s")
row("ok", "Knowledge base", "%s entries%s · %s" % ("{:,}".format(total), growth, _split))

# 5: is the knowledge used? Keys match learning-gate.py: basename for a reference,
# root-relative path for an org file, so two orgs' counts never merge.
def doc_key(path):
    return (os.path.relpath(path, AK) if "/orgs/" in path
            else os.path.basename(path))


def short(key):
    """Panel labels, not filenames: the prefix and suffix repeat on every row."""
    base = key[len("orgs/"):] if key.startswith("orgs/") else key
    if base.endswith(".md"):
        base = base[:-3]
    return base.replace("learnings-", "", 1)


def distinct_transcripts(name):
    """Sessions that produced at least one event in a per-event log."""
    seen = set()
    with open(os.path.join(METRICS, name)) as fh:
        for line in fh:
            try:
                t = json.loads(line).get("transcript")
            except ValueError:
                continue
            if t:
                seen.add(t)
    return seen


def load_metric(name):
    with open(os.path.join(METRICS, name)) as f:
        data = json.load(f)
    if not isinstance(data, dict):
        raise ValueError("not a JSON object")
    return data


# Every doc can be never-read; only the learnings and org tiers can be cited,
# so the citation rows deliberately ignore protocols, playbooks and templates.
doc_keys = [doc_key(p) for p in reference_files + org_files]

# A file that repeats entry numbers can never carry a citation, so counting it
# would only manufacture a dark row.
entries_of = {}
for _p in learnings_files + org_files:
    _nums = entry_numbers(_p)
    if _nums and len(set(_nums)) == len(_nums):
        entries_of[doc_key(_p)] = len(_nums)
knowledge_keys = [k for k in (doc_key(p) for p in learnings_files + org_files)
                  if k in entries_of]

reads = cites = None
try:
    reads = load_metric("learning-reads.json")
    cites = load_metric("learning-usage.json")
except (OSError, ValueError) as exc:
    reads = cites = None
    unavailable("Citation rate", "learning metrics: %s" % type(exc).__name__)

if reads is not None:
    read_of = dict((k, int(reads.get(k, 0))) for k in knowledge_keys)
    cite_of = collections.Counter()
    for key, count in cites.items():
        base = key.split("#", 1)[0]
        if base in read_of:
            cite_of[base] += count

    total_reads = sum(read_of.values())
    total_cites = sum(cite_of.values())
    # Citations are secondary telemetry (reads are the primary signal), so this rate is
    # shown collapsed and never warns: a low number is not a score being failed.
    if total_reads:
        groups.append({"key": "cites", "label": "Citation telemetry", "hidden": True})
        row("ok", "Citations logged", "%s refs / %s reads · %.0f%%"
            % ("{:,}".format(total_cites), "{:,}".format(total_reads),
               100.0 * total_cites / total_reads), group="cites")
    # The behavioural number, and the one that should move. Entry coverage below
    # deflates by construction: consolidation grows the denominator every pass.
    sessions = cite_sessions = None
    try:
        sessions = distinct_transcripts("learning-reads.jsonl")
        cite_sessions = distinct_transcripts("learning-citations.jsonl")
    except OSError:
        pass
    if sessions:
        row("ok", "Sessions citing", "%d of %d · %.0f%%"
            % (len(cite_sessions), len(sessions),
               100.0 * len(cite_sessions) / len(sessions)), group="cites")

    row("ok", "Files cited", "%d of %d"
        % (sum(1 for k in knowledge_keys if cite_of[k]), len(knowledge_keys)), group="cites")

    # The rate above is reads-shaped and cannot reach 100%; this one is the
    # honest coverage question -- how much of what we wrote has ever been used.
    cited_entries = sum(1 for k in cites if k.split("#", 1)[0] in entries_of)
    corpus_entries = sum(entries_of.values())
    if corpus_entries:
        row("ok", "Entry coverage", "%s of %s entries ever cited · %.0f%%"
            % ("{:,}".format(cited_entries), "{:,}".format(corpus_entries),
               100.0 * cited_entries / corpus_entries))

    # Opened often, never quoted: a gap in the file, not a reason to prune it.
    # Citations rank and gap-detect; they never retire a learning.
    dark = sorted((k for k in knowledge_keys if read_of[k] >= COLD_READS and not cite_of[k]),
                  key=lambda k: (-read_of[k], k))
    if dark:
        # Count then two examples, the same shape the drift row uses. A third
        # name overflows the value column, and "+N" only restates the count.
        row("warn", "Read, never cited", "%d: %s" % (len(dark), ", ".join(
            "%s (%d)" % (short(k), read_of[k]) for k in dark[:2])))
    else:
        row("ok", "Read, never cited", "none above %d reads" % COLD_READS)

# 5b: did search fail, and on what: the only signal for what is MISSING. Rows that
# predate the `weak` flag carry no such key and stay out of the denominator.
_wq = []
try:
    with open(os.path.join(METRICS, "search-queries.jsonl")) as f:
        for line in f:
            try:
                d = json.loads(line)
            except ValueError:
                continue
            # v2 rows log EVERY search. Rows without `v` are weak-only and would
            # make any rate 100% by construction, so they never enter the denominator.
            if d.get("v", 0) >= 2:
                _wq.append(d)
except OSError:
    pass

# A rate over a handful of queries is noise: below the floor the row reports the
# count and never warns.
WEAK_MIN_N = int(E.get("DUPIN_WEAK_MIN_N") or 30)
if _wq:
    _weak = [d for d in _wq if d.get("weak")]
    _pct = 100.0 * len(_weak) / len(_wq)
    if len(_wq) < WEAK_MIN_N:
        row("ok", "Search · weak", "%d uncovered of %d searched (needs %d to rate)"
            % (len(_weak), len(_wq), WEAK_MIN_N))
    else:
        row("warn" if _pct >= 25 else "ok",
            "Search · weak", "%d uncovered of %d searched · %.0f%%" % (len(_weak), len(_wq), _pct))
    if _weak:
        # What to write next, most recent first: today's gap is likelier to recur.
        # Two names; a third overflows.
        _seen, _recent = set(), []
        for d in reversed(_weak):
            q = " ".join(str(d.get("q", "")).split())[:48]
            if q and q not in _seen:
                _seen.add(q)
                _recent.append(q)
            if len(_recent) == 2:
                break
        row("warn", "Uncovered queries", " · ".join(_recent), group="gaps")
        groups.append({"key": "gaps", "label": "Uncovered queries", "hidden": True})
else:
    row("ok", "Search · weak", "no flagged queries logged yet")

if reads is not None:
    # The read log has no timestamp but is append-only, so its tail IS the recent
    # window, with no extra state to keep.
    recent = collections.Counter()
    try:
        with open(os.path.join(METRICS, "learning-reads.jsonl")) as f:
            for line in collections.deque(f, maxlen=HEAT_WINDOW):
                try:
                    recent[json.loads(line)["read"]] += 1
                except (ValueError, KeyError):
                    pass
    except OSError:
        pass  # no log yet: every file reads as idle, which is true

    # Heat map ordered by what the bar draws; log-scaled because reads are
    # long-tailed. Collapsed: a thing you go and look at.
    opened = [k for k in knowledge_keys if read_of[k]]
    if opened:
        groups.append({"key": "heat", "label": "Heat map", "hidden": True})
        scale = math.log1p(max(read_of[k] for k in opened))
        for k in sorted(opened, key=lambda k: (-read_of[k], k)):
            cells = max(1, int(round(10 * math.log1p(read_of[k]) / scale))) if scale else 1
            r, c = read_of[k], cite_of[k]
            value = "%s %s read%s · %d cite%s" % (
                "\u2588" * cells + "\u2591" * (10 - cells),
                "{:,}".format(r), "" if r == 1 else "s", c, "" if c == 1 else "s")
            if not recent[k]:
                value += " · idle"
            row("warn" if r >= COLD_READS and not c else "ok", short(k), value, group="heat")

# 6: consolidation age
if mem is None:
    unavailable("Days since consolidation", "hive unreadable")
else:
    body = mem.get("k8s/meta/last-consolidation")
    m = re.match(r"\s*last consolidation:\s*(\d{4}-\d{2}-\d{2})", body) if isinstance(body, str) else None
    if not m:
        why = ("no k8s/meta/last-consolidation memory recorded" if not isinstance(body, str)
               else "k8s/meta/last-consolidation present but unparseable: it must start "
                    "'last consolidation: YYYY-MM-DD' (consolidation-workflow.md step 11)")
        row("warn", "Days since consolidation", why, True)
    else:
        d = (date.today() - datetime.strptime(m.group(1), "%Y-%m-%d").date()).days
        st = "crit" if d >= 14 else "warn" if d >= 7 else "ok"
        row(st, "Days since consolidation", "%dd (%s)" % (d, m.group(1)), d >= 7)

# 7: drift warnings
try:
    with open(E["DRIFT_OUT"]) as f:
        warns = [l[2:].strip() for l in f if l.startswith("- ")]
except OSError:
    warns = None
rc = E["DRIFT_RC"]
if warns is None or rc not in ("0", "1"):
    unavailable("Drift warnings", "drift-check.sh did not run (rc=%s)" % rc)
elif not warns:
    row("ok", "Drift warnings", "none")
else:
    first = [re.sub(r"^DRIFT:\s*", "", w)[:70] for w in warns[:2]]
    st = "crit" if len(warns) >= 5 else "warn"
    row(st, "Drift warnings", "%d: %s" % (len(warns), "; ".join(first)), True)

# 8: docs never opened are undiscoverable or dead. ACTIVE org only: another org's
# files are unread by design and would bury a regression.
if reads is None:
    unavailable("Never read", "learning-reads.json unreadable")
else:
    unread = sorted((k for k in doc_keys if not reads.get(k)), key=short)
    if unread:
        groups.append({"key": "unread", "label": "Never read", "hidden": True})
        for k in unread:
            row("warn", short(k), "never read", group="unread")
    else:
        row("ok", "Never read", "0 of %d docs" % len(doc_keys))

# 9: rtk token savings. The db is WAL, so mode=ro fails while rtk is idle;
# connect normally and only ever SELECT.
try:
    db = os.path.expanduser("~/Library/Application Support/rtk/history.db")
    if not os.path.exists(db):
        unavailable("rtk savings", "no history.db")
    else:
        con = sqlite3.connect(db, timeout=0.5)
        try:
            # SUM(saved)/SUM(input), not AVG(savings_pct): an unweighted mean gives a
            # tiny command the same vote as a 40k-token render.
            n, saved, inp = con.execute(
                "SELECT COUNT(*), COALESCE(SUM(saved_tokens),0), COALESCE(SUM(input_tokens),0) "
                "FROM commands WHERE timestamp >= datetime('now','-30 days')").fetchone()
        finally:
            con.close()
        if n:
            cut = (100.0 * saved / inp) if inp else 0.0
            row("ok", "rtk savings (30d)",
                "%s tokens saved · %.0f%% of input · %s cmds"
                % (human(saved), cut, "{:,}".format(n)))
        else:
            row("ok", "rtk savings (30d)", "no commands in the last 30 days")
except Exception as e:
    unavailable("rtk savings", "history.db: %s" % type(e).__name__)

out = {"ok": True, "rows": rows}
if groups:
    out["groups"] = groups
print(json.dumps(out))
PY
