#!/usr/bin/env python3
"""Steer main-session investigations to sub-agents. Never blocks; fails open.

A weak backstop to the written rule in core/protocols/delegation.md, not a substitute.

UserPromptSubmit: reset the turn and restate the rule in one line.
PostToolUse: after every LIMIT direct lookups in a turn with no handoff, nudge.
Subagent calls carry agent_id and are ignored.
Nudges are logged to ${HARNESS_METRICS:-~/.agent-knowledge/metrics}/delegation-nudge.jsonl.
Env: DELEGATION_NUDGE_DISABLE=1, DELEGATION_NUDGE_LIMIT (default 6), DELEGATION_NUDGE_LOG.
"""
import fcntl
import json
import os
import re
import sys
import tempfile
import time

RULE = ("[delegation] Standing rule: a question needing more than about 3 lookups goes to "
        "read-only agents at the start of the turn, one per independent cause, system or target, "
        "launched in one message; a single-thread question still goes to one agent. Watching a "
        "rollout, queue or CI goes to one background agent. Quick checks stay here.")
NUDGE = ("[delegation] {n} direct lookups this turn and no handoff, past the limit of about 3. "
         "This is a handoff point, not a reason to wrap up early: list what is still unchecked "
         "(history over the last day, other causes, other systems) and send it to read-only agents "
         "now, one each in one message, briefed with what is already known. Answer directly only if "
         "nothing is left to check.")
READ_CMD = re.compile(r"\b(kubectl|argocd|aws|gcloud|terraform|gh|git|grep|rg|cat|sed|find|ls|"
                      r"head|tail|jq|helm|curl|psql)\b")
WRITE_CMD = re.compile(r"\b(git (commit|push|add|rebase|merge|checkout|worktree)|"
                       r"gh pr (create|merge|edit|ready|comment)|"
                       r"kubectl (apply|patch|scale|delete|annotate|rollout restart)|"
                       r"bd (close|create|update|remember))\b")
READ_MCP = re.compile(r"^mcp__.*(get|list|query|search|fetch|read|find)", re.I)
READ_TOOLS = {"Read", "Grep", "Glob", "WebSearch", "WebFetch"}


def classify(tool, tool_input):
    command = str(tool_input.get("command", ""))
    if tool in ("Agent", "Workflow") or "codex-dispatch.sh" in command:
        return "handoff"
    if tool in READ_TOOLS or READ_MCP.match(tool):
        return "lookup"
    if tool == "Bash" and READ_CMD.search(command) and not WRITE_CMD.search(command):
        return "lookup"
    return "other"


def emit(event, text):
    print(json.dumps({"hookSpecificOutput": {"hookEventName": event, "additionalContext": text}}))


def log(session, count):
    metrics = os.environ.get("HARNESS_METRICS") or os.path.expanduser("~/.agent-knowledge/metrics")
    path = os.environ.get("DELEGATION_NUDGE_LOG") or os.path.join(metrics, "delegation-nudge.jsonl")
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "a") as f:
        f.write(json.dumps({"ts": int(time.time()), "session": session, "lookups": count}) + "\n")


def main():
    data = json.load(sys.stdin)
    session = re.sub(r"[^\w-]", "", str(data.get("session_id") or ""))
    if os.environ.get("DELEGATION_NUDGE_DISABLE") == "1" or data.get("agent_id") or not session:
        return
    event = data.get("hook_event_name")
    if event not in ("UserPromptSubmit", "PostToolUse"):
        return
    path = os.path.join(tempfile.gettempdir(), f"claude-delegation-{session}.json")
    # Parallel tool calls run this hook concurrently.
    with open(path, "a+") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        f.seek(0)
        try:
            state = json.load(f)
        except ValueError:
            state = {"lookups": 0, "done": False}
        nudge = False
        if event == "UserPromptSubmit":
            state = {"lookups": 0, "done": False}
        else:
            kind = classify(str(data.get("tool_name") or ""), data.get("tool_input") or {})
            if kind == "handoff":
                state["done"] = True
            elif kind == "lookup":
                state["lookups"] += 1
                limit = int(os.environ.get("DELEGATION_NUDGE_LIMIT", 6))
                nudge = state["lookups"] % limit == 0 and not state["done"]
        f.seek(0)
        f.truncate()
        json.dump(state, f)
    if event == "UserPromptSubmit":
        # Slash commands and system or peer notifications are not questions from the user.
        if not str(data.get("prompt") or "").lstrip().startswith(("/", "<")):
            emit(event, RULE)
    elif nudge:
        emit(event, NUDGE.format(n=state["lookups"]))
        log(session, state["lookups"])


if __name__ == "__main__":
    try:
        main()
    except Exception:
        pass
