#!/usr/bin/env python3
"""Regression gate for core/hooks/generic/learning-gate.py.

Every test here encodes a defect that was measured, not imagined:

  * Defect A - a transcript whose lines parse but match no recognised assistant
    shape yielded all-zero stats, so `substantive` was False and the hook allowed
    the stop silently. The hook's own policy says unmeasurable is not a pass.
    Three real reproductions are covered: `type:"assistant_message"`, a string
    `message.content`, and a zero-byte file.
  * Defect B - the /tmp dedupe marker was the only record of how much of a
    transcript had been logged, so losing it replayed the whole transcript into
    learning-citations.jsonl. Measured against a real metrics log, one replayed
    transcript supplied most of the records in it and inverted a harness
    diagnosis drawn from those counts.

The hook is run as a subprocess with HOME pointed at a throwaway tree, so real
metrics are never touched. TMP markers are the one thing the hook hard-codes to
/tmp; each test uses a unique transcript path (the marker name is a hash of it)
and removes its own markers.

    python3 tests/test_learning_gate.py
    LEARNING_GATE_PATH=/tmp/gate-mutant.py python3 tests/test_learning_gate.py
"""

import glob
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
GATE_PATH = os.environ.get("LEARNING_GATE_PATH") or os.path.join(
    HERE, os.pardir, "core", "hooks", "generic", "learning-gate.py")

# The hook resolves its dirs from HARNESS_* first, so an inherited value would
# point a throwaway-HOME run back at the real tree.
HARNESS_ENV = ("HARNESS_METRICS", "HARNESS_REFS", "HARNESS_ORGS",
               "HARNESS_ROUTER_FILES")


def assistant(blocks):
    return {"type": "assistant", "message": {"content": blocks}}


def tool_use(name, **inp):
    return {"type": "tool_use", "name": name, "input": inp}


def write_jsonl(path, entries):
    with open(path, "w") as f:
        for e in entries:
            f.write(json.dumps(e) + "\n")


def markers_for(path):
    h = hashlib.sha1(path.encode()).hexdigest()[:12]
    return glob.glob("/tmp/learn-*-%s.json" % h)


def run_gate(payload, home=None):
    env = dict(os.environ)
    for k in ("LEARN_GATE_DISABLE", "LEARN_METRICS_DISABLE") + HARNESS_ENV:
        env.pop(k, None)
    if home:
        env["HOME"] = home
    else:
        env["LEARN_METRICS_DISABLE"] = "1"
    p = subprocess.run([sys.executable, GATE_PATH], input=json.dumps(payload),
                       capture_output=True, text=True, env=env)
    return p.returncode, p.stdout.strip(), p.stderr


def stop_payload(path):
    return {"hook_event_name": "SubagentStop", "agent_transcript_path": path,
            "session_id": "test-session"}


def decision(out):
    if not out:
        return None
    return json.loads(out).get("decision")


class UnmeasurableIsNotAPass(unittest.TestCase):
    """Defect A: every shape the gate cannot read must block, never pass."""

    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="lg-defect-a-")
        self.path = os.path.join(self.dir, "agent-defect-a.jsonl")

    def tearDown(self):
        for m in markers_for(self.path):
            os.unlink(m)

    def assert_blocked_as_unmeasurable(self):
        rc, out, _ = run_gate(stop_payload(self.path))
        self.assertEqual(rc, 0)
        self.assertEqual(decision(out), "block",
                         "unmeasurable transcript was allowed to stop silently")
        self.assertIn("do not read that as a pass", json.loads(out)["reason"])

    def test_unrecognised_entry_type_blocks(self):
        write_jsonl(self.path, [
            {"type": "assistant_message",
             "message": {"content": [tool_use("Edit", file_path="/tmp/x%d" % i)]}}
            for i in range(40)])
        self.assert_blocked_as_unmeasurable()

    def test_string_message_content_blocks(self):
        write_jsonl(self.path, [
            {"type": "assistant", "message": {"content": "edited /tmp/x%d" % i}}
            for i in range(40)])
        self.assert_blocked_as_unmeasurable()

    def test_zero_byte_transcript_blocks(self):
        open(self.path, "w").close()
        self.assert_blocked_as_unmeasurable()

    def test_missing_transcript_still_blocks(self):
        rc, out, _ = run_gate(stop_payload(os.path.join(self.dir, "absent.jsonl")))
        self.assertEqual(rc, 0)
        self.assertEqual(decision(out), "block")

    def test_unmeasurable_block_is_distinct_from_the_capture_block(self):
        # Both block; conflating them hides a format change behind a normal nudge.
        write_jsonl(self.path, [{"type": "assistant_message", "message": {}}])
        _, unmeasurable, _ = run_gate(stop_payload(self.path))
        control = os.path.join(self.dir, "agent-control-distinct.jsonl")
        write_jsonl(control, [assistant([tool_use("Read", file_path="/tmp/a")])] * 40)
        _, captured, _ = run_gate(stop_payload(control))
        for m in markers_for(control):
            os.unlink(m)
        self.assertEqual(decision(unmeasurable), "block")
        self.assertEqual(decision(captured), "block")
        self.assertNotEqual(json.loads(unmeasurable)["reason"],
                            json.loads(captured)["reason"])
        self.assertIn("recognised none of its entries",
                      json.loads(unmeasurable)["reason"])

    def test_stop_hook_active_prevents_a_loop(self):
        write_jsonl(self.path, [{"type": "assistant_message", "message": {}}])
        payload = stop_payload(self.path)
        payload["stop_hook_active"] = True
        rc, out, _ = run_gate(payload)
        self.assertEqual(rc, 0)
        self.assertEqual(out, "", "a blocked-once worker must be allowed to stop")


class BlindnessIsRecorded(unittest.TestCase):
    """stderr from a hook reaches nobody, so blindness needs a durable trace."""

    def setUp(self):
        self.home = tempfile.mkdtemp(prefix="lg-home-rec-")
        self.dir = tempfile.mkdtemp(prefix="lg-record-")
        self.log = os.path.join(self.home, ".agent-knowledge", "metrics",
                                "learning-gate-unmeasurable.jsonl")

    def blind(self, name):
        path = os.path.join(self.dir, name)
        write_jsonl(path, [{"type": "assistant_message", "message": {}}] * 5)
        self.addCleanup(lambda: [os.unlink(m) for m in markers_for(path)])
        return path

    def events(self):
        if not os.path.isfile(self.log):
            return []
        with open(self.log) as f:
            return [json.loads(l) for l in f if l.strip()]

    def test_causes_are_distinguishable(self):
        run_gate(stop_payload(self.blind("agent-rec-blind.jsonl")), home=self.home)
        run_gate(stop_payload(os.path.join(self.dir, "gone.jsonl")), home=self.home)
        self.assertEqual([e["cause"] for e in self.events()],
                         ["unrecognised", "unreadable"])
        first = self.events()[0]
        self.assertEqual(first["transcript"], "agent-rec-blind.jsonl")
        self.assertEqual(first["session"], "test-session")
        self.assertIsInstance(first["ts"], int)

    def test_a_measurable_session_records_nothing(self):
        path = os.path.join(self.dir, "agent-rec-ok.jsonl")
        write_jsonl(path, [assistant([tool_use("Bash", command="echo hi")])] * 3)
        self.addCleanup(lambda: [os.unlink(m) for m in markers_for(path)])
        run_gate(stop_payload(path), home=self.home)
        self.assertEqual(self.events(), [])


class RecognisedTranscriptsAreUnchanged(unittest.TestCase):
    """The control: detection logic was never the bug, so it must not move."""

    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="lg-control-")
        self.paths = []

    def tearDown(self):
        for p in self.paths:
            for m in markers_for(p):
                os.unlink(m)

    def transcript(self, name, entries):
        path = os.path.join(self.dir, name)
        self.paths.append(path)
        write_jsonl(path, entries)
        return path

    def test_substantive_without_capture_still_blocks(self):
        path = self.transcript("agent-substantive.jsonl", [
            assistant([tool_use("Edit", file_path="/tmp/x%d" % i)]) for i in range(40)])
        rc, out, _ = run_gate(stop_payload(path))
        self.assertEqual(rc, 0)
        self.assertEqual(decision(out), "block")
        self.assertIn("recorded no learning", json.loads(out)["reason"])

    def test_substantive_with_capture_passes(self):
        entries = [assistant([tool_use("Bash", command="echo %d" % i)])
                   for i in range(39)]
        entries.append(assistant([tool_use(
            "Bash", command='bd remember "x" --key harness/lesson/x')]))
        path = self.transcript("agent-captured.jsonl", entries)
        rc, out, _ = run_gate(stop_payload(path))
        self.assertEqual(rc, 0)
        self.assertEqual(out, "", "a worker that captured must stop cleanly")

    def test_reading_without_citing_does_not_block(self):
        entries = [assistant([tool_use("Read", file_path=os.path.expanduser(
            "~/.agent-knowledge/references/learnings-istio.md"))]) for _ in range(25)]
        entries.append(assistant([tool_use(
            "Bash", command='bd remember "x" --key harness/lesson/x')]))
        rc, out, _ = run_gate(stop_payload(self.transcript("agent-uncited.jsonl", entries)))
        self.assertEqual((rc, out), (0, ""))

    def test_trivial_read_only_worker_passes(self):
        path = self.transcript("agent-trivial.jsonl", [
            assistant([tool_use("Bash", command="echo %d" % i)]) for i in range(3)])
        rc, out, _ = run_gate(stop_payload(path))
        self.assertEqual(rc, 0)
        self.assertEqual(out, "")


class ReplayCannotInflateTheLog(unittest.TestCase):
    """Defect B: a lost /tmp marker must not re-log a transcript."""

    CITES = ["learnings-agent-workflow.md#1", "learnings-code-review.md#7",
             "orgs/org-a/clusters.md#3"]

    def setUp(self):
        self.home = tempfile.mkdtemp(prefix="lg-home-")
        self.dir = tempfile.mkdtemp(prefix="lg-replay-")
        self.path = os.path.join(self.dir, "agent-replay.jsonl")
        entries = [assistant([tool_use("Bash", command="echo %d" % i)])
                   for i in range(39)]
        entries.append(assistant([
            {"type": "text", "text": " ".join("[%s]" % c for c in self.CITES)},
            tool_use("Bash", command='bd remember "x" --key harness/lesson/x')]))
        write_jsonl(self.path, entries)
        self.log = os.path.join(self.home, ".agent-knowledge/metrics",
                                "learning-citations.jsonl")
        self.usage = os.path.join(self.home, ".agent-knowledge/metrics",
                                  "learning-usage.json")

    def tearDown(self):
        for m in markers_for(self.path):
            os.unlink(m)

    def records(self):
        with open(self.log) as f:
            return [json.loads(l) for l in f if l.strip()]

    def test_lost_marker_does_not_replay(self):
        run_gate(stop_payload(self.path), home=self.home)
        first = self.records()
        self.assertEqual([r["cite"] for r in first], self.CITES)
        self.assertEqual([r["i"] for r in first], [0, 1, 2])

        for m in markers_for(self.path):
            os.unlink(m)
        run_gate(stop_payload(self.path), home=self.home)

        self.assertEqual(self.records(), first, "lost marker replayed the transcript")
        with open(self.usage) as f:
            self.assertEqual(sorted(json.load(f).values()), [1, 1, 1])

    def test_growth_after_a_lost_marker_still_logs_only_the_new_tail(self):
        run_gate(stop_payload(self.path), home=self.home)
        for m in markers_for(self.path):
            os.unlink(m)
        with open(self.path, "a") as f:
            f.write(json.dumps(assistant(
                [{"type": "text", "text": "[learnings-helm-ci.md#9]"}])) + "\n")
        run_gate(stop_payload(self.path), home=self.home)
        cites = [r["cite"] for r in self.records()]
        self.assertEqual(cites, self.CITES + ["learnings-helm-ci.md#9"])
        self.assertEqual([r["i"] for r in self.records()], [0, 1, 2, 3])

    def test_records_without_i_are_not_replayed(self):
        # Older records carry no position, so the floor has to fall back to volume.
        os.makedirs(os.path.dirname(self.log), exist_ok=True)
        with open(self.log, "w") as f:
            for c in self.CITES:
                f.write(json.dumps({"cite": c, "source": "subagent",
                                    "transcript": "agent-replay.jsonl"}) + "\n")
        run_gate(stop_payload(self.path), home=self.home)
        self.assertEqual(len(self.records()), len(self.CITES),
                         "records without `i` were re-logged")

    def test_usage_json_keeps_its_flat_shape(self):
        run_gate(stop_payload(self.path), home=self.home)
        with open(self.usage) as f:
            usage = json.load(f)
        self.assertEqual(sorted(usage), sorted(self.CITES))
        self.assertTrue(all(isinstance(v, int) for v in usage.values()))


if __name__ == "__main__":
    print("hook under test: %s" % GATE_PATH)
    unittest.main(verbosity=2)
