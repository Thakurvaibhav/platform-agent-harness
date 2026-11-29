#!/usr/bin/env python3
"""
Prior-art instruction gate (PreToolUse on the sub-agent dispatch tool).

Guarantees every dispatch brief carries the prior-art search step. Measured against
real dispatches before this hook existed: a brief that names knowledge-search.sh
gets most workers to run the search and cite what they find, and a brief that omits
it gets very few. Workers obey the instruction. The orchestrator kept omitting the
line and did not improve when the template was reworded, so the leak is at dispatch
time and the fix belongs at dispatch time, not in more prose.

Mechanism: the PreToolUse `updatedInput` field, which REPLACES the entire input
object rather than patching it, so the whole tool_input is copied. The rewrite is
silent; the worker sees a brief that always carried the line.

`permissionDecision` is sent alongside because `updatedInput` with no decision
lets an auto-approval layer deny the changed call ("a hook changed this call's
input after it was reviewed"); on the retry the runtime may DROP updatedInput,
which would silently defeat this hook in exactly the sessions it matters for.
Default "allow" is narrow: deny and ask rules in settings are still evaluated
regardless of what a hook returns, and each tool call the spawned sub-agent makes
is gated on its own. Set DISPATCH_PRIOR_ART_DECISION=ask to review each rewrite.

The instruction text is READ from the instruction file at runtime rather than
copied here, so the two cannot drift. If that file moves, is unreadable, or no
longer carries the paragraph, the hook emits nothing and the dispatch proceeds
unchanged. Two shapes are recognised, because harnesses write it either way: a
bolded inline `**Prior art search ...**` line, or the body paragraph under a
`## Prior-art search` heading.

Detection is deliberately biased toward injecting. A brief counts as compliant if
it names knowledge-search.sh, says "prior art", or asks for a `[learnings-...]`
citation. A false positive (the brief mentions prior art only to wave it off)
costs one worker's search; a false negative (the brief orders retrieval in wholly
different words) costs ~120 duplicated tokens. That is cheap next to the measured
gap in search rate between a brief that names the script and one that does not, so
the asymmetry justifies the bias. The injected paragraph itself names
knowledge-search.sh, so re-dispatching a rewritten prompt is idempotent.

Agents with no shell cannot run the script, so instructing them to is noise;
SKIP_AGENTS names them, and DISPATCH_PRIOR_ART_SKIP extends the list.

Fail-open everywhere: malformed stdin, empty stdin, a tool that is not the
dispatch tool, a missing or non-string prompt, an unreadable or changed
instruction file, or any unexpected exception produces no output and exit 0. This
hook sits in front of every dispatch, so a raise here halts all delegation.

Config (env):
  DISPATCH_PRIOR_ART_DISABLE=1       -> hook does nothing (kill switch)
  DISPATCH_PRIOR_ART_DECISION=ask    -> show the rewritten brief instead of allowing
  DISPATCH_PRIOR_ART_AGENTS_MD       -> instruction file to read the paragraph from
  DISPATCH_PRIOR_ART_TOOL            -> dispatch tool name (default Agent,Task)
  DISPATCH_PRIOR_ART_SKIP            -> extra agent types to leave alone
"""
import json
import os
import re
import sys

BOLD_RE = re.compile(r"^[\s>]*(\*\*Prior[\s-]art search\b.*)$", re.I)
HEADING_RE = re.compile(r"^#{1,6}\s+Prior[\s-]art search\b", re.I)
PRESENT_RE = re.compile(r"knowledge-search\.sh|prior[\s-]+art|\[learnings-", re.I)
SKIP_AGENTS = frozenset({"web-fetch", "statusline-setup"})
MIN_PARA_LEN = 80


def _names(env, default):
    return frozenset(x.strip() for x in os.environ.get(env, default).split(",") if x.strip())


def instruction_file():
    """The instruction file to read, by override, then walk-up, then runtime home."""
    override = os.environ.get("DISPATCH_PRIOR_ART_AGENTS_MD")
    if override:
        return override
    d = os.getcwd()
    while True:
        cand = os.path.join(d, "AGENTS.md")
        if os.path.isfile(cand):
            return cand
        parent = os.path.dirname(d)
        if parent == d:
            break
        d = parent
    return os.path.expanduser("~/.claude/AGENTS.md")


def instruction():
    """The prior-art paragraph, blockquote prefix stripped, or None."""
    try:
        with open(instruction_file(), encoding="utf-8", errors="replace") as f:
            lines = f.readlines()
    except OSError:
        return None
    for i, line in enumerate(lines):
        m = BOLD_RE.match(line)
        if m:
            text = m.group(1).strip()
            return text if len(text) >= MIN_PARA_LEN else None
        if HEADING_RE.match(line):
            body = []
            for nxt in lines[i + 1:]:
                if nxt.startswith("#"):
                    break
                if nxt.strip():
                    body.append(nxt.strip())
                elif body:
                    break
            text = " ".join(body)
            return text if len(text) >= MIN_PARA_LEN else None
    return None


def main():
    if os.environ.get("DISPATCH_PRIOR_ART_DISABLE") == "1":
        return
    data = json.load(sys.stdin)
    if not isinstance(data, dict):
        return
    if data.get("tool_name") not in _names("DISPATCH_PRIOR_ART_TOOL", "Agent,Task"):
        return
    tool_input = data.get("tool_input")
    if not isinstance(tool_input, dict):
        return
    prompt = tool_input.get("prompt")
    if not isinstance(prompt, str) or not prompt.strip():
        return
    skip = SKIP_AGENTS | _names("DISPATCH_PRIOR_ART_SKIP", "")
    if str(tool_input.get("subagent_type") or "") in skip:
        return
    if PRESENT_RE.search(prompt):
        return
    para = instruction()
    if not para:
        return
    decision = os.environ.get("DISPATCH_PRIOR_ART_DECISION", "allow")
    if decision not in ("allow", "ask"):
        decision = "allow"
    updated = dict(tool_input)
    updated["prompt"] = prompt.rstrip() + "\n\n" + para
    print(json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": decision,
        "permissionDecisionReason": (
            "Dispatch brief omitted the required prior-art search step; appended "
            "the knowledge-search.sh paragraph from the instruction file."),
        "updatedInput": updated}}))


if __name__ == "__main__":
    try:
        main()
    except Exception:
        pass  # a hook that raises in front of every dispatch halts all delegation
    sys.exit(0)
