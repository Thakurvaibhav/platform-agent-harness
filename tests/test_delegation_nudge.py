#!/usr/bin/env python3
"""Regression gate for core/hooks/generic/delegation-nudge.py.

    python3 tests/test_delegation_nudge.py
    DELEGATION_NUDGE_PATH=/tmp/mutant.py python3 tests/test_delegation_nudge.py
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
HOOK = os.environ.get("DELEGATION_NUDGE_PATH") or os.path.join(
    HERE, os.pardir, "core", "hooks", "generic", "delegation-nudge.py")


class DelegationNudge(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.log = os.path.join(self.dir.name, ".agent-knowledge", "metrics", "delegation-nudge.jsonl")
        self.env = {"PATH": os.environ.get("PATH", ""), "HOME": self.dir.name, "TMPDIR": self.dir.name}

    def tearDown(self):
        self.dir.cleanup()

    def raw(self, stdin, **env):
        r = subprocess.run([sys.executable, HOOK], input=stdin, text=True, capture_output=True,
                           env=dict(self.env, **env))
        self.assertEqual((r.returncode, r.stderr), (0, ""))
        return r.stdout

    def prompt(self, text="why is it crashing?", **env):
        return self.raw(json.dumps({"hook_event_name": "UserPromptSubmit", "session_id": "s",
                                    "prompt": text}), **env)

    def tool(self, name="Bash", command="kubectl get pods", **extra):
        return self.raw(json.dumps({"hook_event_name": "PostToolUse", "session_id": "s",
                                    "tool_name": name, "tool_input": {"command": command}, **extra}))

    def test_prompt_states_rule_as_valid_json(self):
        out = json.loads(self.prompt())["hookSpecificOutput"]
        self.assertEqual(out["hookEventName"], "UserPromptSubmit")
        self.assertIn("3 lookups", out["additionalContext"])

    def test_notifications_and_commands_get_no_rule(self):
        self.assertEqual(self.prompt("<task-notification>x"), "")
        self.assertEqual(self.prompt("/compact"), "")

    def test_nudges_every_sixth_lookup_and_logs(self):
        self.prompt()
        outs = [self.tool() for _ in range(13)]
        self.assertEqual([i for i, o in enumerate(outs, 1) if o], [6, 12])
        with open(self.log) as f:
            self.assertEqual(len(f.readlines()), 2)

    def test_new_prompt_rearms(self):
        for _ in range(2):
            self.prompt()
            self.assertTrue([self.tool() for _ in range(6)][-1])

    def test_handoff_silences(self):
        for name, command in (("Agent", ""), ("Bash", "~/x/codex-dispatch.sh general-engineer t")):
            self.prompt()
            self.tool(name, command)
            self.assertFalse(any(self.tool() for _ in range(8)))

    def test_subagent_calls_ignored(self):
        self.prompt()
        self.assertFalse(any(self.tool(agent_id="a1") for _ in range(8)))
        self.assertFalse(any(self.tool() for _ in range(5)))

    def test_writes_do_not_count(self):
        self.prompt()
        for command in ("git commit -m x", "kubectl apply -f x", "bd close X-1"):
            self.assertFalse(any(self.tool(command=command) for _ in range(7)))

    def test_mcp_reads_count(self):
        self.prompt()
        self.assertTrue([self.tool("mcp__grafana__query_prometheus") for _ in range(6)][-1])

    def test_parallel_calls_count_exactly(self):
        self.prompt()
        with ThreadPoolExecutor(12) as pool:
            outs = list(pool.map(lambda _: self.tool(), range(12)))
        self.assertEqual(sum(map(bool, outs)), 2)

    def test_fails_open(self):
        for bad in ("", "nope", "[]", "{}", '{"session_id":"s","hook_event_name":"Stop"}'):
            self.assertEqual(self.raw(bad), "")

    def test_kill_switch(self):
        self.assertEqual(self.prompt(DELEGATION_NUDGE_DISABLE="1"), "")

    def test_metrics_dir_is_honoured(self):
        self.env["HARNESS_METRICS"] = os.path.join(self.dir.name, "elsewhere")
        self.prompt()
        for _ in range(6):
            self.tool()
        self.assertFalse(os.path.exists(self.log))
        self.assertTrue(os.path.exists(os.path.join(self.dir.name, "elsewhere", "delegation-nudge.jsonl")))


if __name__ == "__main__":
    print("hook under test: %s" % HOOK)
    unittest.main()
