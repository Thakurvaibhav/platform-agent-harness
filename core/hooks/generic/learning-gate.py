#!/usr/bin/env python3
"""
Learning-capture enforcement + measurement (portable hook).

Wired to two events (names follow the Claude-Code convention; map them to your
runtime's equivalents — see core/hooks/README.md):

  * SubagentStop     -> HARD gate. If a sub-agent did substantive work but
                        persisted nothing, block its stop exactly once and tell
                        it to `bd remember` / `learn.sh` (or explicitly say
                        nothing was non-obvious). A `stop_hook_active`-style
                        flag guards against blocking loops. NOTE the transcript
                        to grade on this event is `agent_transcript_path`, not
                        `transcript_path` (which is the PARENT session) --
                        see `subagent_transcript`.
  * UserPromptSubmit -> SOFT nudge for the long-lived MAIN session. If work has
                        outpaced persistence since the last nudge, inject a
                        one-line reminder (never blocks). Main-session citations
                        are also logged here.

Both paths record three usage signals under ${HARNESS_METRICS:-~/.agent-knowledge/metrics}:
  * READ frequency (primary) -- per-file counts in learning-reads.json whenever a
    learnings-*.md file is Read. Reads are the truer usage proxy.
  * CITATIONS (secondary) -- per-entry `[learnings-<file>.md#<N>]` counts in
    learning-usage.json when an agent cites an entry.
  * QUERIES -- the text each knowledge-search was given, in search-queries.jsonl,
    keyed by transcript so a query joins to the files that session then opened.
Consolidation uses these ONLY for ranking and gap-detection -- NEVER to prune or
archive learnings (recall >> precision; a rarely-read entry may hold a critical
once-a-year gotcha). See templates/commands/consolidate.md.

UNMEASURABLE IS NOT A PASS. A transcript that parses but carries no entry in the
recognised assistant shape is UNMEASURABLE, not empty: all-zero stats are
indistinguishable from a worker that did nothing, and zero is the reassuring
direction. An upstream transcript-format change therefore blocks every worker once
rather than passing them all silently, and learning-gate-unmeasurable.jsonl is how
that gets noticed, because a hook's stderr reaches nobody.

Metric-record schema: every record carries `"i"`, the item's zero-based position
within its own transcript, so a lost /tmp marker can no longer inflate a log. The
writer recovers its position from the log itself, and a reader can dedupe on
(transcript, i). Records written without `"i"` are NOT de-dupable: a replayed
transcript appends its whole history again, so treat any such record as an upper
bound rather than a count, and never compare volumes across that boundary.

Config (env):
  LEARN_GATE_DISABLE=1     -> no gating/nudging (logging still runs)
  LEARN_METRICS_DISABLE=1  -> no citation/read logging
  LEARN_TOOLUSE_READONLY (default 20) -> tool-use count that counts as "substantive"
                                         when nothing was mutated. LEARN_TOOLUSE_MIN is the
                                         former name and is still honoured if set.
  LEARN_MAIN_GAP     (default 2)  -> work-minus-persist gap that triggers the soft nudge
  HARNESS_METRICS                 -> metrics dir (default ~/.agent-knowledge/metrics)
  HARNESS_REFS                    -> learnings dir (default ~/.agent-knowledge/references)
  HARNESS_ORGS                    -> org tier dir (default ~/.agent-knowledge/orgs)

PORTABILITY NOTE: this parser targets Claude-Code-style JSONL transcripts
(one JSON object per line; assistant turns carry message.content[] blocks with
`type` in {"text","tool_use"}). Other runtimes shape their transcripts
differently — the parser is written defensively (skips unparseable lines,
tolerates missing keys) but you may need a small tweak to `parse_transcript`
(e.g. different role/content field names) for your runtime. Stdlib only.
"""
import hashlib
import json
import os
import re
import sys
import time

METRICS_DIR = os.environ.get(
    "HARNESS_METRICS", os.path.expanduser("~/.agent-knowledge/metrics")
)
REFS_DIR = os.environ.get(
    "HARNESS_REFS", os.path.expanduser("~/.agent-knowledge/references")
)
# Optional per-organization knowledge tier: `orgs/<org>/<file>.md`. Dormant
# until such a directory exists — the predicates below simply never match.
ORGS_DIR = os.environ.get(
    "HARNESS_ORGS", os.path.expanduser("~/.agent-knowledge/orgs")
)
CIT_LOG = os.path.join(METRICS_DIR, "learning-citations.jsonl")
USAGE_JSON = os.path.join(METRICS_DIR, "learning-usage.json")
READS_JSON = os.path.join(METRICS_DIR, "learning-reads.json")
READS_LOG = os.path.join(METRICS_DIR, "learning-reads.jsonl")
QUERY_LOG = os.path.join(METRICS_DIR, "search-queries.jsonl")
UNMEASURABLE_LOG = os.path.join(METRICS_DIR, "learning-gate-unmeasurable.jsonl")
CIT_RE = re.compile(r"(?:orgs/[\w.\-]+/[\w.\-]+|learnings-[\w.\-]+)\.md#P?\d+[a-z]?")
LEARN_FILE_RE = re.compile(r"learnings-[\w.\-]+\.md")
# Org files live outside REFS_DIR without the `learnings-` prefix. Match only in
# PATH-QUALIFIED form: bare `istio.md` would match half the markdown in a repo.
ORG_FILE_RE = re.compile(r"orgs/[\w.\-]+/[\w.\-]+\.md")
# The startup checklist names the router files by path — the index every agent routes
# through and the protocol files it reads first — yet none of them matched the
# `learnings-*` shape, so "was the startup checklist actually followed?" had no answer.
# READ TRACKING ONLY: these names are deliberately absent from the capture branch below.
# Editing a protocol file is not persisting a learning, and counting it would let an
# agent satisfy the hard gate by touching the rules it is being graded against.
ROUTER_FILES = tuple(
    x.strip()
    for x in os.environ.get(
        "HARNESS_ROUTER_FILES", "index.md,bd-and-memory.md,code-quality.md"
    ).split(",")
    if x.strip()
)
# Match with any leading path, so a shell read of `core/protocols/code-quality.md`
# resolves against the real file; the metrics key stays the basename.
ROUTER_FILE_RE = re.compile(
    r"(?:[\w.~/-]*/)?(?:%s)"
    % "|".join(re.escape(os.path.splitext(n)[0]) for n in ROUTER_FILES)
    + r"\.md\b"
)
# A search *for* a filename is not a read of it: `grep 'learnings-foo.md' *.md`
# looks for the name inside other files, and counting it ranks phantoms.
SEARCH_RE = re.compile(r"\b(?:grep|rg|ag|ack|fgrep|egrep)\b")
KSEARCH_RE = re.compile(r"knowledge-search\.sh\s+([^\"'|;&\n]{2,160})")
QUOTED_RE = re.compile(r"""'[^']*'|"[^"]*\"""")
TMP = "/tmp"


def citable_reads(stats):
    """Distinct files this worker opened that CAN carry a `#N` citation.

    The router files and the search script are read constantly and have no entry
    numbers, so counting them would make every worker look like it owed a citation.
    """
    return set(stats["learnings_reads"]) - set(ROUTER_FILES) - {"knowledge-search.sh"}


def _envint(name, default):
    try:
        return int(os.environ.get(name, default))
    except (TypeError, ValueError):
        return default


def is_real_learnings_file(name, path=""):
    """Outcome check: the referenced learnings file must actually EXIST.

    A `Read` tool_use is emitted even when the read FAILED because the file was
    not there, so counting the intent credits reads that never happened. Prefer
    the literal path the agent used — layouts differ (in-repo
    `agent-knowledge/references/` vs the `$HARNESS_REFS` home) — and fall back to
    REFS_DIR for the bare names extracted from a shell command.
    """
    if path and os.path.isfile(os.path.expanduser(path)):
        return True
    return bool(name) and os.path.isfile(os.path.join(REFS_DIR, os.path.basename(name)))


def is_real_org_file(rel, path=""):
    """Same outcome check for the org tier: `orgs/<org>/<file>.md` must exist."""
    if path and os.path.isfile(os.path.expanduser(path)):
        return True
    return bool(rel) and os.path.isfile(
        os.path.join(ORGS_DIR, rel.split("orgs/", 1)[-1])
    )


def org_key(rel):
    """Metrics key for an org file: `orgs/<org>/<file>.md`, NOT the basename.

    Org files deliberately share basenames ACROSS organizations
    (`orgs/org-a/istio.md` vs `orgs/org-b/istio.md`), so a basename key would
    merge two organizations' read counts into one meaningless number.
    """
    return "orgs/" + rel.split("orgs/", 1)[-1]


def learnings_reads_in_cmd(cmd):
    """Learnings files READ by a shell command, excluding search patterns and phantoms."""
    quoted = [m.span() for m in QUOTED_RE.finditer(cmd)] if SEARCH_RE.search(cmd) else []
    out = []
    for m in ROUTER_FILE_RE.finditer(cmd):
        if any(qs < m.start() < qe for qs, qe in quoted):
            continue
        base = os.path.basename(m.group(0))
        if base in ROUTER_FILES and is_real_learnings_file(base, m.group(0)):
            out.append(base)
    for m in LEARN_FILE_RE.finditer(cmd):
        if any(qs < m.start() < qe for qs, qe in quoted):
            continue  # inside a search pattern, not a path being read
        if is_real_learnings_file(m.group(0)):
            out.append(m.group(0))
    for m in ORG_FILE_RE.finditer(cmd):
        if any(qs < m.start() < qe for qs, qe in quoted):
            continue
        if is_real_org_file(m.group(0)):
            out.append(org_key(m.group(0)))
    return out


def parse_transcript(path):
    """Single pass: tally tool use, mutations, persistence, citations, and reads.

    Returns (stats, matched), where `matched` counts entries carrying the recognised
    assistant shape, or None if the file could not be read. A caller that treats
    matched == 0 as an empty transcript has reintroduced the pass-on-unmeasurable bug.
    """
    tool_uses = mutations = commits_prs = bd_remembers = learnings_writes = 0
    matched = 0
    citations = []
    learnings_reads = []  # files read (for read-frequency tracking)
    queries = []  # the text each knowledge-search was given
    try:
        with open(path) as f:
            lines = f.readlines()
    except OSError:
        return None
    for line in lines:
        try:
            o = json.loads(line)
        except (json.JSONDecodeError, ValueError):
            continue
        if not isinstance(o, dict) or o.get("type") != "assistant":
            continue
        content = o.get("message", {}).get("content", []) if isinstance(o.get("message"), dict) else []
        if not isinstance(content, list):
            continue
        matched += 1
        for b in content:
            if not isinstance(b, dict):
                continue
            bt = b.get("type")
            if bt == "text":
                citations.extend(CIT_RE.findall(b.get("text", "")))
            elif bt == "tool_use":
                tool_uses += 1
                name = b.get("name", "")
                inp = b.get("input", {}) if isinstance(b.get("input"), dict) else {}
                if name == "Read":
                    fp = str(inp.get("file_path", ""))
                    base = os.path.basename(fp)
                    if (base.startswith("learnings-") and base.endswith(".md")
                            and is_real_learnings_file(base, fp)):
                        learnings_reads.append(base)
                    elif base in ROUTER_FILES and is_real_learnings_file(base, fp):
                        learnings_reads.append(base)
                    else:
                        om = ORG_FILE_RE.search(fp)
                        if om and is_real_org_file(om.group(0), fp):
                            learnings_reads.append(org_key(om.group(0)))
                elif name in ("Edit", "Write", "NotebookEdit", "MultiEdit", "Create"):
                    mutations += 1
                    fp = str(inp.get("file_path", ""))
                    # Any recognized knowledge store counts as persistence:
                    # shared learnings files, the org tier, or a runtime-native
                    # project memory file. Writing an org file IS capture.
                    if (("learnings-" in fp and fp.endswith(".md"))
                            or (ORG_FILE_RE.search(fp) and fp.endswith(".md"))
                            or ("/memory/" in fp and fp.endswith(".md"))):
                        learnings_writes += 1
                elif name in ("Bash", "Execute"):
                    cmd = str(inp.get("command", ""))
                    # `learn.sh` wraps `bd remember`, so match it too.
                    is_persist = ("bd remember" in cmd or "bd comments add" in cmd
                                  or "learn.sh" in cmd)
                    if is_persist:
                        bd_remembers += 1
                    if re.search(r"\bgit commit\b", cmd) or "gh pr create" in cmd:
                        commits_prs += 1
                    # knowledge-search.sh spans every learnings file: one layer consult.
                    if "knowledge-search.sh" in cmd:
                        learnings_reads.append("knowledge-search.sh")
                        # `grep -n knowledge-search.sh AGENTS.md` mentions the script,
                        # it does not run it: the same trap the read counter guards.
                        for qm in ([] if SEARCH_RE.search(cmd)
                                   else KSEARCH_RE.finditer(cmd)):
                            q = re.split(r"\s+[0-9]?[<>]", qm.group(1))[0].strip().strip("\"'")
                            if q:
                                queries.append(q)
                    # Shell reads (cat/less/awk/...), per file. Skip persist commands:
                    # a `bd remember` body QUOTES a filename as a citation, not a read.
                    if not is_persist:
                        learnings_reads.extend(learnings_reads_in_cmd(cmd))
    return {
        "tool_uses": tool_uses, "mutations": mutations, "commits_prs": commits_prs,
        "bd_remembers": bd_remembers, "learnings_writes": learnings_writes,
        "citations": citations, "learnings_reads": learnings_reads,
        "queries": queries,
    }, matched


def logged_floor(log_path, transcript):
    """How many items this transcript already contributed, read back from the log.

    max(record count, highest `i` + 1) because a record written without a position
    carries none: counting those by volume over-estimates an already-replayed
    transcript, and over-estimating can only suppress an append, never cause one.
    """
    n = hi = 0
    try:
        with open(log_path) as f:
            for line in f:
                try:
                    o = json.loads(line)
                except (json.JSONDecodeError, ValueError):
                    continue
                if not isinstance(o, dict) or o.get("transcript") != transcript:
                    continue
                n += 1
                if isinstance(o.get("i"), int):
                    hi = max(hi, o["i"] + 1)
    except OSError:
        return 0
    return max(n, hi)


def log_growth(path, items, source, marker_key, log_path, field, usage_path=None,
               extra=None):
    """Append the items of this transcript that are not in `log_path` yet.

    The /tmp marker is a cache, not the source of truth: when it is missing the
    position is recovered from the log, because treating a lost marker as position
    zero replays the whole transcript and silently inflates every downstream count.
    """
    if os.environ.get("LEARN_METRICS_DISABLE") == "1" or not items:
        return
    transcript = os.path.basename(path)
    h = hashlib.sha1(path.encode()).hexdigest()[:12]
    marker = os.path.join(TMP, f"learn-{marker_key}-{h}.json")
    try:
        with open(marker) as f:
            already = int(json.load(f).get("n", 0))
    except (OSError, json.JSONDecodeError, ValueError):
        already = logged_floor(log_path, transcript)
    new = list(enumerate(items))[already:]
    if not new:
        return
    try:
        os.makedirs(METRICS_DIR, exist_ok=True)
        with open(log_path, "a") as f:
            for i, item in new:
                rec = {field: item, "i": i, "source": source, "transcript": transcript}
                if extra:
                    rec.update(extra)
                f.write(json.dumps(rec) + "\n")
        if usage_path:
            usage = {}
            try:
                with open(usage_path) as f:
                    usage = json.load(f)
            except (OSError, json.JSONDecodeError):
                usage = {}
            if not isinstance(usage, dict):
                usage = {}
            for _, item in new:
                usage[item] = int(usage.get(item, 0)) + 1
            with open(usage_path, "w") as f:
                json.dump(usage, f, indent=2, sort_keys=True)
        with open(marker, "w") as f:
            json.dump({"n": len(items)}, f)
    except OSError as e:
        _warn("could not log %s: %s" % (field, e))


def log_new_citations(path, citations, source):
    """Secondary telemetry: `[learnings-<file>.md#<N>]` citations, for ranking only."""
    log_growth(path, citations, source, "cited", CIT_LOG, "cite", USAGE_JSON)


def log_new_queries(path, queries, source):
    """The text each knowledge-search was given, keyed by transcript.

    The transcript is the join key: it pairs a query with the files that session
    went on to open, which is the only ground truth about whether a ranking helped.
    """
    log_growth(path, queries, source, "query", QUERY_LOG, "q",
               extra={"backend": os.environ.get("SEARCH_BACKEND", "default")})


def log_learnings_reads(path, reads, source):
    """Per-file read counts: the PRIMARY usage signal, for ranking and gap-detection."""
    log_growth(path, reads, source, "read", READS_LOG, "read", READS_JSON)


def handle_subagent_stop(data, stats):
    """Hard gate: block once if substantive work was done but nothing persisted."""
    if os.environ.get("LEARN_GATE_DISABLE") == "1":
        return
    if data.get("stop_hook_active"):   # we already blocked once -> let it stop
        return
    persisted = stats["bd_remembers"] > 0 or stats["learnings_writes"] > 0
    substantive = (stats["mutations"] > 0 or stats["commits_prs"] > 0
                   or stats["tool_uses"] >= _envint(
                       "LEARN_TOOLUSE_READONLY", _envint("LEARN_TOOLUSE_MIN", 20)))
    if substantive and not persisted:
        reason = (
            f"You completed substantive work ({stats['mutations']} file edit(s), "
            f"{stats['commits_prs']} commit/PR action(s), {stats['tool_uses']} tool call(s)) "
            "but recorded no learning. Per the Learning Capture Protocol: if you discovered "
            "anything non-obvious — a gotcha, a non-obvious fix, or a decision and its "
            "rationale that would save a future agent real time and is not already in "
            "learnings — persist it NOW with `agent-knowledge/scripts/learn.sh \"<insight>\" "
            "<domain>/<category>/<topic>` (or `bd remember`, or append to the matching "
            "agent-knowledge/references/learnings-*.md). If nothing was genuinely "
            "non-obvious, state that explicitly in one line, then finish."
        )
        print(json.dumps({"decision": "block", "reason": reason}))
        return

    # Reading the corpus without ever pointing at it is why entry coverage sits at a
    # few percent. 1, not 3: measured on one estate, half of all worker sessions open
    # ZERO topic files and only a fifth open three, so 3 could never fire for most.
    opened = citable_reads(stats)
    cite_min = _envint("LEARN_CITE_MIN", 1)
    if substantive and len(opened) >= cite_min and not stats["citations"]:
        shown = ", ".join(sorted(opened)[:3])
        reason = (
            f"You read {len(opened)} knowledge file(s) ({shown}) and cited nothing. "
            "Cite the entries you actually used as `[learnings-<file>.md#<N>]` (or "
            "`[orgs/<org>/<file>.md#<N>]`) in your final report and build on them rather "
            "than re-deriving: the citation is what lets the next agent find the same "
            "answer, and what ranks an entry as worth keeping. Citations never prune. "
            "Add them now. If nothing you read actually informed this task, say so in one "
            "line, then finish."
        )
        print(json.dumps({"decision": "block", "reason": reason}))


def handle_main_prompt(data, path, stats):
    """Soft, debounced reminder for the long-lived main session."""
    if os.environ.get("LEARN_GATE_DISABLE") == "1":
        return
    session_id = data.get("session_id", "")
    if not session_id:
        return
    marker = os.path.join(TMP, f"learn-main-{session_id}.json")
    last_mut = 0
    try:
        with open(marker) as f:
            last_mut = int(json.load(f).get("mut", 0))
    except (OSError, json.JSONDecodeError, ValueError):
        pass
    work = stats["mutations"] + stats["commits_prs"]
    persist = stats["bd_remembers"] + stats["learnings_writes"]
    gap = _envint("LEARN_MAIN_GAP", 2)
    # New work since last nudge, and persistence is lagging by a margin.
    if work > last_mut and (work - persist) >= gap:
        try:
            with open(marker, "w") as f:
                json.dump({"mut": work}, f)
        except OSError:
            pass
        msg = ("[learning-capture] Recent direct work hasn't been persisted. If anything "
               "non-obvious came up, jot it now: `agent-knowledge/scripts/learn.sh "
               "\"<insight>\" <domain>/<category>/<topic>` (or `bd remember`) — don't batch "
               "it to task end.")
        print(json.dumps({"hookSpecificOutput": {
            "hookEventName": "UserPromptSubmit", "additionalContext": msg}}))


def _warn(msg):
    """Degradation has to be visible somewhere -- never a silent clean exit."""
    print("[learning-gate] " + msg, file=sys.stderr)


def subagent_transcript(data):
    """(path, source) for a SubagentStop payload.

    On this event `transcript_path` is the PARENT session; the stopped worker's own
    record is `agent_transcript_path` (Claude Code resolves it to
    <session>/subagents/agent-<agent_id>.jsonl). Reading `transcript_path` here graded
    main-session activity instead, which inverts the gate in BOTH directions, and
    mislabelled those reads as source "subagent". If your runtime names the sub-agent
    transcript differently, this is the one place to map it.
    """
    path = data.get("agent_transcript_path", "")
    if path:
        return path, "subagent"
    _warn("SubagentStop payload carries no agent_transcript_path; falling back to the "
          "parent transcript -- this verdict is NOT about the sub-agent.")
    return data.get("transcript_path", ""), "subagent-fallback"


def record_unmeasurable(data, path, cause):
    """Durable count of gate blindness.

    A transcript-format change makes `unrecognised` fire for every worker at once,
    and the stderr warning reaches no one; this file is what makes that visible.
    """
    if os.environ.get("LEARN_METRICS_DISABLE") == "1":
        return
    try:
        os.makedirs(METRICS_DIR, exist_ok=True)
        with open(UNMEASURABLE_LOG, "a") as f:
            f.write(json.dumps({"cause": cause, "ts": int(time.time()),
                                "transcript": os.path.basename(path),
                                "session": data.get("session_id", "")}) + "\n")
    except OSError:
        pass


def handle_unmeasurable(data, path, cause):
    """A gate that could not measure must not render as a pass."""
    _warn(f"sub-agent transcript {path!r} is {cause} -- capture is unverified")
    record_unmeasurable(data, path, cause)
    if os.environ.get("LEARN_GATE_DISABLE") == "1" or data.get("stop_hook_active"):
        return
    detail = ("could NOT read your transcript" if cause == "unreadable" else
              "read your transcript but recognised none of its entries")
    reason = (
        f"The learning-capture gate {detail} "
        f"({path or 'no path in payload'}), so it cannot tell whether you persisted "
        "anything -- do not read that as a pass. If you discovered anything non-obvious, "
        "persist it NOW with `agent-knowledge/scripts/learn.sh \"<insight>\" "
        "<domain>/<category>/<topic>` (or `bd remember`). If nothing was genuinely "
        "non-obvious, state that explicitly in one line, then finish."
    )
    print(json.dumps({"decision": "block", "reason": reason}))


def main():
    try:
        data = json.load(sys.stdin)
    except (json.JSONDecodeError, ValueError):
        sys.exit(0)
    if not isinstance(data, dict):
        sys.exit(0)
    event = data.get("hook_event_name", "")
    if event == "SubagentStop":
        path, source = subagent_transcript(data)
    else:
        path, source = data.get("transcript_path", ""), "main"
    parsed = parse_transcript(path) if path and os.path.isfile(path) else None
    if parsed is None:
        if event == "SubagentStop":
            handle_unmeasurable(data, path, "unreadable")
        sys.exit(0)
    stats, matched = parsed
    # The main path has a legitimate zero (first prompt of a session), so only the
    # gate treats "nothing recognised" as blindness; falling through costs nothing.
    if matched == 0 and event == "SubagentStop":
        handle_unmeasurable(data, path, "unrecognised")
        sys.exit(0)

    if event in ("SubagentStop", "UserPromptSubmit"):
        log_learnings_reads(path, stats["learnings_reads"], source)
        log_new_queries(path, stats["queries"], source)
        log_new_citations(path, stats["citations"], source)
    if event == "SubagentStop":
        handle_subagent_stop(data, stats)
    elif event == "UserPromptSubmit":
        handle_main_prompt(data, path, stats)
    sys.exit(0)


if __name__ == "__main__":
    main()
