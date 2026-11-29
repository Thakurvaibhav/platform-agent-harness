#!/usr/bin/python3
"""Codex Stop hook: learning-capture gate (parity with the generic SubagentStop gate).

Blocks the stop ONCE when a session did substantive work and persisted nothing.
  substantive = any mutation/commit/PR, or >= LEARN_TOOLUSE_READONLY tool calls.
  captured    = `bd remember` / `bd comments add` / `learn.sh`, or a write to a
                learnings-*.md or orgs/**.md file.
  unmeasurable != pass. A transcript that parses but carries no line in a
                recognised AGENT shape (tool call, patch, or assistant message)
                is UNMEASURABLE, not empty: all-zero counters are
                indistinguishable from a worker that did nothing, and zero is
                the reassuring direction. Developer and user messages do not
                count, matching the generic gate, which recognises only
                `assistant` entries. The rollout format has changed under this
                gate before, so the next change blocks every worker once rather
                than passing them all silently, and
                metrics/learning-gate-unmeasurable.jsonl is how that gets
                noticed, since a headless `codex exec` has no one reading stderr.
                The `item_completed` cross-check is an independent surface, not
                the same field twice: it counts individual commands where a
                tool-call line counts model turns, so activity with zero
                readable tool calls means the tool-call SHAPE was renamed.
POLICY IS SHARED with core/hooks/generic/learning-gate.py: change both together.

Stdin: transcript_path, stop_hook_active. Stdout: {"continue":true} to allow,
{"decision":"block","reason":...} to block once. `reason` must be non-empty or
codex rejects the block ("hook returned decision:block without a non-empty
reason"); `continue:false` + `stopReason` is the turn-KILLING family and is never
what this gate wants. Kill switch: LEARN_GATE_DISABLE=1, which also skips the
unmeasurable record; LEARN_METRICS_DISABLE=1 skips the record alone.
Wiring: a Stop entry in ~/.codex/hooks.json, see adapters/codex-cli/README.md.

Detection reads ONLY tool-invocation fields, never message or tool-OUTPUT lines:
session-prime injects the protocol text, so a naive grep sees "captured" in EVERY
session. Headless `codex exec` SKIPS untrusted hooks, so after editing
~/.codex/hooks.json run `codex` interactively once or this is a no-op. The .sh name
and the /usr/bin/python3 pin (3.9-compatible) are load-bearing: hooks.json and the
adapter docs reference this path, and a Stop hook runs with a bare PATH.
"""

import json
import os
import re
import sys
import time

ALLOW = json.dumps({"continue": True})
METRICS_DIR = os.environ.get(
    "HARNESS_METRICS", os.path.expanduser("~/.agent-knowledge/metrics"))
UNMEASURABLE_LOG = os.path.join(METRICS_DIR, "learning-gate-unmeasurable.jsonl")


def out(s):
    print(s)
    sys.exit(0)


def block(reason):
    # `continue: false` only sets should_stop and kills the turn, feeding the worker
    # nothing (codex-rs/hooks/src/events/stop.rs).
    out(json.dumps({"decision": "block", "reason": reason}))


def envint(name, default):
    try:
        return int(os.environ.get(name, default))
    except ValueError:
        return default


DETAIL = {
    "unreadable": "could not read your transcript",
    "unparseable": "read your transcript but could not parse any of its lines",
    "unrecognised": "read your transcript but recognised none of its entries as agent activity",
    "tool-shape-missing": "saw commands run in your transcript but could not read a single"
                          " tool call, so its format has almost certainly changed",
}


def record_unmeasurable(cause, path, session):
    if os.environ.get("LEARN_METRICS_DISABLE") == "1":
        return
    try:
        os.makedirs(os.path.dirname(UNMEASURABLE_LOG), exist_ok=True)
        with open(UNMEASURABLE_LOG, "a") as fh:
            fh.write(json.dumps({
                "runtime": "codex", "cause": cause, "ts": int(time.time()),
                "transcript": os.path.basename(path or ""), "session": session,
            }) + "\n")
    except Exception:
        # A metrics failure must never suppress the verdict.
        pass


def unmeasurable(cause, path, session):
    record_unmeasurable(cause, path, session)
    block(
        "Learning-capture gate: it %s, so whether you persisted anything is "
        "unverified, do not read that as a pass. This may be a harness defect "
        "rather than anything you did. If you discovered anything non-obvious, run "
        "`agent-knowledge/scripts/learn.sh \"<insight>\" <domain>/<category>/<topic>` "
        "now, or state \"No ingestible insight\" with a one-line reason."
        % DETAIL.get(cause, DETAIL["unreadable"])
    )

BLOCKED = (
    "Learning-capture gate: substantive work, nothing persisted. Before stopping, run "
    "`agent-knowledge/scripts/learn.sh \"<insight>\" <domain>/<category>/<topic>` "
    "(or `bd remember ... --key ...`) for each non-obvious finding, or state "
    "\"No ingestible insight\" with a one-line reason. Bar: durable and reusable, "
    "not a restatement of the task."
)

# The redirect arm excludes comparison, arrow and fd-dup forms, or every read-only
# command would grade as a mutation.
MUTATE = re.compile(
    r"""apply_patch|git\s+commit\b|gh\s+pr\s+create|\btee\b|\bsed\s+-i\b"""
    r"""|(?<![-=<>!+*/%&0-9])>>?\s*(?!/dev/null)[~./$\w'"]""", re.I)
CAPTURE = re.compile(r"\bbd\s+remember\b|\bbd\s+comments\s+add\b|learn\.sh", re.I)
KNOWLEDGE = re.compile(r"learnings-[\w.\-]+\.md|orgs/[\w.\-]+/[\w.\-]+\.md")
# A second, independently-named surface for the same work: it counts individual
# commands where a tool-call line counts model turns, so it is not a rename.
ACTIVITY = ("CommandExecution", "FileChange", "CollabAgentToolCall")


def main():
    # Compact form, no space after the colon: byte-for-byte the shell early exit this
    # replaces, and the fixtures compare stdout byte-for-byte.
    if os.environ.get("LEARN_GATE_DISABLE", "0") == "1":
        print('{"continue":true}')
        return

    try:
        payload = json.load(sys.stdin)
    except Exception:
        out(ALLOW)

    if payload.get("stop_hook_active"):
        out(ALLOW)

    path = payload.get("transcript_path") or ""
    session = str(payload.get("session_id") or "")
    if not path:
        unmeasurable("unreadable", path, session)

    tool_calls = mutated = captured = 0
    declined = False
    seen = parsed = tool_shape = agent_msgs = activity = 0

    try:
        with open(path, errors="ignore") as fh:
            for line in fh:
                if not line.strip():
                    continue
                seen += 1
                try:
                    d = json.loads(line)
                except Exception:
                    continue
                parsed += 1
                p = d.get("payload", d)
                t = str(p.get("type", ""))

                # Codex records writes as patch_apply_end, not function_call.
                if t == "patch_apply_end":
                    mutated += 1
                    tool_shape += 1
                    continue

                if t in ("function_call", "custom_tool_call"):
                    tool_calls += 1
                    tool_shape += 1
                    name = str(p.get("name", ""))
                    cmd = ""
                    args = p.get("arguments")
                    if isinstance(args, str):
                        try:
                            cmd = str(json.loads(args).get("cmd", ""))
                        except Exception:
                            cmd = args
                    elif isinstance(args, dict):
                        cmd = str(args.get("cmd", ""))
                    # Rollouts put the script in `input`, older tools in `arguments`.
                    if isinstance(p.get("input"), str):
                        cmd = cmd + " " + p["input"]
                    probe = name + " " + cmd
                    is_write = name == "apply_patch" or bool(MUTATE.search(probe))
                    if is_write:
                        mutated += 1
                    # invocation only, never output
                    if CAPTURE.search(probe) or (is_write and KNOWLEDGE.search(probe)):
                        captured += 1

                # Role-checked: a `message` also carries user text quoting the opt-out.
                elif t in ("message", "assistant", "agent_message"):
                    if t == "message" and str(p.get("role", "")) != "assistant":
                        continue
                    agent_msgs += 1
                    blob = json.dumps(p)
                    if "no ingestible insight" in blob.lower():
                        declined = True

                elif t == "item_completed":
                    item = p.get("item")
                    if isinstance(item, dict) and str(
                            item.get("item_type") or item.get("type") or "") in ACTIVITY:
                        activity += 1
    except Exception:
        unmeasurable("unreadable", path, session)

    if seen and not parsed:
        unmeasurable("unparseable", path, session)

    if not tool_shape and not agent_msgs:
        unmeasurable("unrecognised", path, session)

    if activity and not tool_shape:
        unmeasurable("tool-shape-missing", path, session)

    substantive = mutated >= 1 or tool_calls >= envint("LEARN_TOOLUSE_READONLY", 20)

    if substantive and captured == 0 and not declined:
        block(BLOCKED)

    out(ALLOW)


if __name__ == "__main__":
    main()
