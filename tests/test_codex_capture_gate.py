#!/usr/bin/env python3
"""Regression gate for core/hooks/codex-cli/codex-stop-capture-gate.sh.

Sibling of test_learning_gate.py, which covers the generic half of the same
policy. Every test encodes something measured, not imagined:

  * Defect A - a rollout whose lines parse but carry no line in a recognised
    AGENT shape graded as all-zero, so `substantive` was False and the gate
    allowed the stop silently. Unmeasurable is not a pass. Covered: an upstream
    rename of the tool-call payload type, a zero-byte rollout, and a rollout
    holding only developer and user turns.
  * Defect B - the SPLIT format change, which is the one that actually happened:
    `function_call` became `custom_tool_call` while message lines kept working,
    so an agent-shape check alone still passes the session. The `item_completed`
    activity stream is an independent surface for the same work and contradicts
    a zero tool-call count.
  * Defect C - the output contract. This gate once emitted
    {"continue": false, "stopReason": ...}, which sets should_stop and KILLS the
    turn instead of feeding the worker anything. Codex rejects a block carrying
    no reason ("hook returned decision:block without a non-empty reason"), so a
    block is {"decision": "block", "reason": <non-empty>} and an allow is
    {"continue": true}. Asserted on every branch, allow and block alike.

Calibrated against real rollouts before tightening: the unmeasurable rules fire
only on sessions that errored before the model ran at all, and every other verdict
is unchanged. Over the same rollouts the activity stream never ran ahead of a zero
tool-call count, which is why it is usable as a cross-check. The gate runs as a
subprocess with HOME pointed at a throwaway tree, so real metrics are untouched.

    python3 tests/test_codex_capture_gate.py
    CODEX_GATE_PATH=/tmp/gate-mutant.sh python3 tests/test_codex_capture_gate.py
"""

import json
import os
import subprocess
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
GATE_PATH = os.environ.get("CODEX_GATE_PATH") or os.path.join(
    HERE, os.pardir, "core", "hooks", "codex-cli", "codex-stop-capture-gate.sh")

# The gate resolves its metrics dir from HARNESS_METRICS first, so an inherited
# value would point a throwaway-HOME run back at the real tree.
UNMEASURABLE_REL = "metrics/learning-gate-unmeasurable.jsonl"
# The shebang pins /usr/bin/python3 deliberately (a Stop hook runs with a bare
# PATH), so the suite invokes the same interpreter the hook declares.
PYTHON = "/usr/bin/python3"


def tool_call(cmd, name="exec", ptype="custom_tool_call"):
    return {"type": "response_item",
            "payload": {"type": ptype, "id": "ctc_1", "call_id": "c1", "name": name,
                        "input": 'text(await tools.exec_command({cmd:%s}));\n'
                                 % json.dumps(cmd)}}


def message(role, text):
    return {"type": "response_item",
            "payload": {"type": "message", "id": "m1", "role": role,
                        "content": [{"type": "input_text", "text": text}]}}


def agent_message(text):
    return {"type": "event_msg", "payload": {"type": "agent_message", "message": text}}


def item_completed(kind):
    return {"type": "event_msg",
            "payload": {"type": "item_completed", "item": {"item_type": kind, "id": "i1"}}}


HEAD = [{"type": "session_meta", "payload": {"session_id": "s1", "cwd": "/tmp"}},
        message("developer", "<skills_instructions>use bd remember</skills_instructions>"),
        message("user", "Audit the chart and report.")]


class GateCase(unittest.TestCase):
    """Runs the gate under a throwaway HOME and asserts the wire contract."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="codex-gate-test-")
        self.home = os.path.join(self.tmp, "home")
        os.makedirs(os.path.join(self.home, ".agent-knowledge", "metrics"))

    def env(self, **over):
        env = dict(os.environ, HOME=self.home)
        for k in ("LEARN_GATE_DISABLE", "LEARN_METRICS_DISABLE", "HARNESS_METRICS"):
            env.pop(k, None)
        env.update(over)
        return env

    def rollout(self, name, lines):
        path = os.path.join(self.tmp, name)
        with open(path, "w") as f:
            for o in lines:
                f.write((o if isinstance(o, str) else json.dumps(o)) + "\n")
        return path

    def run_gate(self, path=None, **payload):
        if path is not None:
            payload["transcript_path"] = path
        payload.setdefault("hook_event_name", "Stop")
        payload.setdefault("session_id", "s1")
        p = subprocess.run([PYTHON, GATE_PATH], input=json.dumps(payload),
                           capture_output=True, text=True, env=self.env())
        self.assertEqual(p.returncode, 0, "gate exited %d: %s" % (p.returncode, p.stderr))
        try:
            return json.loads(p.stdout)
        except ValueError:
            self.fail("gate emitted non-JSON: %r" % p.stdout)

    def assertBlocks(self, out, because=""):
        """A block is decision+non-empty reason, never the turn-killing family."""
        self.assertEqual(out.get("decision"), "block", because or out)
        self.assertTrue((out.get("reason") or "").strip(),
                        "codex rejects decision:block without a non-empty reason")
        self.assertNotIn("stopReason", out, "stopReason KILLS the turn")
        self.assertIsNot(out.get("continue"), False, "continue:false KILLS the turn")
        return out["reason"]

    def assertAllows(self, out, because=""):
        self.assertEqual(out, {"continue": True}, because or out)

    def events(self):
        path = os.path.join(self.home, ".agent-knowledge", UNMEASURABLE_REL)
        if not os.path.isfile(path):
            return []
        with open(path) as f:
            return [json.loads(l) for l in f if l.strip()]


class TestUnmeasurableIsNotAPass(GateCase):
    """Defect A: nothing recognised must block, not pass."""

    def test_renamed_tool_call_payload_blocks(self):
        lines = HEAD + [tool_call("ls -la", ptype="tool_call_v2")] * 30
        out = self.run_gate(self.rollout("renamed.jsonl", lines))
        self.assertIn("recognised none", self.assertBlocks(out))

    def test_empty_rollout_blocks(self):
        out = self.run_gate(self.rollout("empty.jsonl", []))
        self.assertIn("recognised none", self.assertBlocks(out))

    def test_rollout_with_no_agent_turn_blocks(self):
        out = self.run_gate(self.rollout("useronly.jsonl", HEAD))
        self.assertIn("recognised none", self.assertBlocks(out))

    def test_unparseable_rollout_blocks(self):
        out = self.run_gate(self.rollout("garbage.jsonl", ["not json", "{broken"]))
        self.assertIn("could not parse", self.assertBlocks(out))

    def test_missing_transcript_path_blocks(self):
        self.assertIn("could not read", self.assertBlocks(self.run_gate()))

    def test_nonexistent_transcript_blocks(self):
        out = self.run_gate(os.path.join(self.tmp, "does-not-exist.jsonl"))
        self.assertIn("could not read", self.assertBlocks(out))


class TestSplitFormatChange(GateCase):
    """Defect B: the tool-call shape vanishing on its own."""

    def test_renamed_tool_call_with_intact_messages_blocks(self):
        lines = list(HEAD)
        for _ in range(25):
            lines += [tool_call("ls", ptype="tool_call_v2"), item_completed("CommandExecution")]
        lines.append(agent_message("Audit done."))
        out = self.run_gate(self.rollout("split.jsonl", lines))
        self.assertIn("could not read a single tool call", self.assertBlocks(out))

    def test_file_change_activity_also_contradicts_zero_tool_calls(self):
        lines = HEAD + [tool_call("x", ptype="tool_call_v2"), item_completed("FileChange"),
                        agent_message("Patched.")]
        out = self.run_gate(self.rollout("filechange.jsonl", lines))
        self.assertIn("could not read a single tool call", self.assertBlocks(out))

    def test_activity_stream_alone_does_not_block_a_readable_session(self):
        lines = HEAD + [tool_call("ls"), item_completed("CommandExecution"),
                        agent_message("Looked.")]
        self.assertAllows(self.run_gate(self.rollout("ok.jsonl", lines)),
                          "a session the gate CAN read must not be called blind")


class TestMeasurableVerdictsAreUnchanged(GateCase):
    """The parity fix must not move any verdict the gate could already measure."""

    def work(self, n=25):
        return HEAD + [tool_call("cat charts/x/values.yaml")] * n

    def test_substantive_without_capture_still_blocks(self):
        out = self.run_gate(self.rollout("nocap.jsonl", self.work() + [agent_message("Done.")]))
        self.assertIn("nothing persisted", self.assertBlocks(out))

    def test_capture_allows(self):
        lines = self.work() + [
            tool_call('agent-knowledge/scripts/learn.sh "x" k8s/lesson/x'),
            agent_message("Done.")]
        self.assertAllows(self.run_gate(self.rollout("cap.jsonl", lines)))

    def test_declining_allows(self):
        lines = self.work() + [agent_message("No ingestible insight: already in learnings.")]
        self.assertAllows(self.run_gate(self.rollout("declined.jsonl", lines)))

    def test_light_session_allows(self):
        lines = HEAD + [tool_call("ls")] * 3 + [agent_message("Nothing to report.")]
        self.assertAllows(self.run_gate(self.rollout("light.jsonl", lines)))

    def test_answer_without_tool_calls_allows(self):
        lines = HEAD + [agent_message("The answer is 42, from context.")]
        self.assertAllows(self.run_gate(self.rollout("reply.jsonl", lines)),
                          "a legitimate no-tool answer is not blindness")

    def test_write_without_capture_blocks(self):
        lines = HEAD + [tool_call("cat > /tmp/out.txt <<'EOF'\nhi\nEOF"),
                        agent_message("Wrote it.")]
        self.assertIn("nothing persisted", self.assertBlocks(self.run_gate(
            self.rollout("write.jsonl", lines))))

    def test_user_text_quoting_the_optout_does_not_decline(self):
        lines = self.work() + [message("user", 'say "No ingestible insight" to finish'),
                               agent_message("Done.")]
        self.assertIn("nothing persisted", self.assertBlocks(self.run_gate(
            self.rollout("quoted.jsonl", lines))))


class TestBlockIsBoundedAndRecorded(GateCase):
    """A hard block on a Codex worker must fire once and leave a trace."""

    def blind(self):
        return self.rollout("blind.jsonl", HEAD + [tool_call("ls", ptype="tool_call_v2")] * 30)

    def test_second_pass_allows(self):
        path = self.blind()
        self.assertBlocks(self.run_gate(path))
        self.assertAllows(self.run_gate(path, stop_hook_active=True),
                          "a blocked worker must not be blocked twice")

    def test_block_is_recorded(self):
        self.run_gate(self.blind())
        events = self.events()
        self.assertEqual(len(events), 1, "blindness left no durable trace")
        self.assertEqual(events[0]["cause"], "unrecognised")
        self.assertEqual(events[0]["runtime"], "codex")
        self.assertEqual(events[0]["transcript"], "blind.jsonl")
        self.assertEqual(events[0]["session"], "s1")
        self.assertIsInstance(events[0]["ts"], int)

    def test_causes_are_distinguishable(self):
        self.run_gate(self.blind())
        self.run_gate(self.rollout("g.jsonl", ["{broken"]))
        self.run_gate()
        self.assertEqual([e["cause"] for e in self.events()],
                         ["unrecognised", "unparseable", "unreadable"])

    def test_metrics_disable_suppresses_the_record_not_the_block(self):
        p = subprocess.run([PYTHON, GATE_PATH],
                           input=json.dumps({"session_id": "s1",
                                             "transcript_path": self.blind()}),
                           capture_output=True, text=True,
                           env=self.env(LEARN_METRICS_DISABLE="1"))
        self.assertBlocks(json.loads(p.stdout))
        self.assertEqual(self.events(), [])

    def test_unwritable_metrics_dir_does_not_suppress_the_block(self):
        d = os.path.join(self.home, ".agent-knowledge", "metrics")
        os.chmod(d, 0o500)
        try:
            self.assertBlocks(self.run_gate(self.blind()),
                              "a metrics failure swallowed the verdict")
        finally:
            os.chmod(d, 0o700)

    def test_kill_switch_allows(self):
        p = subprocess.run([PYTHON, GATE_PATH],
                           input=json.dumps({"transcript_path": self.blind()}),
                           capture_output=True, text=True,
                           env=self.env(LEARN_GATE_DISABLE="1"))
        self.assertEqual(p.stdout.strip(), '{"continue":true}')


if __name__ == "__main__":
    print("gate under test: %s" % GATE_PATH)
    unittest.main(verbosity=2)
