#!/usr/bin/env python3
"""Regression gate for agent-knowledge/dupin/collect/harness.sh and _funes.py, on fixtures.

    python3 tests/test_dupin_harness.py
    DUPIN_HARNESS_PATH=/tmp/collect/harness.sh python3 tests/test_dupin_harness.py
"""
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from datetime import datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
HARNESS = os.environ.get("DUPIN_HARNESS_PATH") or os.path.join(
    HERE, os.pardir, "agent-knowledge", "dupin", "collect", "harness.sh")
TZ = timezone(timedelta(hours=-7))
NOW = datetime(2027, 1, 2, 12, tzinfo=TZ).timestamp()
MAIN = "11111111-2222-4333-8444-555555555555"
OLD = "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee"
SEARCHES = "Past sessions searched"
NEXT = "Next consolidation"
NOTES = "Notes search found a match"


def iso(t):
    return datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")


def use(cid, name, args, t, stop="tool_use"):
    return {"type": "assistant", "timestamp": iso(t), "message": {"stop_reason": stop, "content": [
        {"type": "tool_use", "id": cid, "name": name, "input": args}]}}


def result(cid, text, t):
    return {"type": "user", "timestamp": iso(t), "message": {"content": [
        {"type": "tool_result", "tool_use_id": cid, "content": [{"type": "text", "text": text}]}]}}


def reply(text, t, stop="end_turn"):
    return {"type": "assistant", "timestamp": iso(t), "message": {
        "stop_reason": stop, "content": [{"type": "text", "text": text}]}}


def recall(cid, t, query="how did we fix it", tool="mcp__funes__recall"):
    return [use(cid, tool, {"query": query}, t),
            result(cid, "[2026] claude x\n  \u2192 get %s --from 1 --to 9\nSECRETBODY" % OLD, t + 2)]


class Fixture(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.home, True)
        self.write(".local/bin/funes", "")
        self.write(".agent-knowledge/references/learnings-x.md", "1. one\n2. two\ntext\n")
        self.write("hive/db", "")
        self.memories(3)
        self.drift()

    def path(self, rel):
        full = os.path.join(self.home, rel)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        return full

    def write(self, rel, text, mode="w"):
        with open(self.path(rel), mode) as fh:
            fh.write(text)

    def program(self, rel, body):
        self.write(rel, "#!/bin/sh\n" + body)
        os.chmod(self.path(rel), 0o755)

    def memories(self, days, count=5):
        day = datetime.fromtimestamp(NOW - days * 86400, TZ).strftime("%Y-%m-%d")
        found = {"k%d" % n: "x" for n in range(count - 1)}
        found["platform/meta/last-consolidation"] = "last consolidation: %s, promoted 2" % day
        self.write("memories.json", json.dumps(found))
        self.program("bin/bd", 'cat "$HOME/memories.json"\n')

    def drift(self, *warnings):
        self.program(".agent-knowledge/scripts/drift-check.sh", "".join(
            "echo '- DRIFT: %s'\n" % w for w in warnings) + "exit %d\n" % bool(warnings))

    def indexed(self, minutes, tool="claude", extra="", ended=15):
        at = lambda t: datetime.fromtimestamp(t, TZ).strftime("%Y-%m-%dT%H:%M:%S-0700")
        self.write({"claude": ".funes/agents/claude/p/funes-sync.log",
                    "codex": ".codex/plugins/data/funes-x/funes-sync.log"}[tool],
                   "%s index[%s]: ok\n%s" % (at(NOW - minutes * 60), tool, extra.replace("@", at(NOW - 60))))
        if tool == "claude":
            self.session([reply("done", NOW - ended * 60)])
        else:
            self.write(".codex/sessions/rollout-y.jsonl", json.dumps(
                {"type": "event_msg", "timestamp": iso(NOW - ended * 60),
                 "payload": {"type": "task_complete"}}) + "\n")

    def session(self, records, name=MAIN, project="-proj", mode="a"):
        self.write(".claude/projects/%s/%s.jsonl" % (project, name),
                   "".join(json.dumps(r, separators=(",", ":")) + "\n" for r in records), mode)

    def run_panel(self, now=NOW, **env):
        base = {"PATH": self.home + "/bin:/usr/bin:/bin", "HOME": self.home, "TZ": "UTC+7",
                "BEADS_DB": self.home + "/hive/db", "DUPIN_CACHE_DIR": self.home + "/cache",
                "DUPIN_FUNES_NOW": str(now)}
        p = subprocess.run(["/bin/bash", HARNESS, "run"], capture_output=True, text=True,
                           timeout=30, env=dict(base, **env))
        self.assertEqual((p.returncode, p.stderr), (0, ""))
        res = json.loads(p.stdout)
        self.assertTrue(res["ok"], res)
        return res["rows"]

    def rows(self, now=NOW):
        return {r["label"]: r for r in self.run_panel(now)}

    def value(self, label):
        return self.rows()[label]["value"]

    def problems(self):
        return [(r["status"], r["label"], r["value"]) for r in self.run_panel() if r["status"] != "ok"]


class Health(Fixture):
    def test_healthy_is_four_lines(self):
        self.indexed(10)
        rows = self.run_panel()
        self.assertEqual([r["label"] for r in rows if "group" not in r],
                         ["All healthy", NEXT, NOTES, SEARCHES])
        self.assertEqual(self.value(NEXT), "in 4 days \u00b7 5 memories waiting")
        self.assertEqual(self.value("Knowledge base"), "7 entries")

    def test_missing_funes_is_one_quiet_detail_row(self):
        os.unlink(os.path.join(self.home, ".local/bin/funes"))
        rows = self.rows()
        self.assertEqual((rows["Past sessions"]["status"], rows["Past sessions"]["group"]), ("ok", "details"))
        self.assertIn("not installed", rows["Past sessions"]["value"])
        self.assertIn("All healthy", rows)
        self.assertNotIn(SEARCHES, rows)
        self.assertFalse(os.path.exists(os.path.join(self.home, "cache")))

    def test_missing_bd_is_one_quiet_detail_row(self):
        os.unlink(os.path.join(self.home, "bin/bd"))
        rows = self.rows()
        self.assertIn("not set up", rows["Memories"]["value"])
        self.assertIn("All healthy", rows)
        self.assertNotIn(NEXT, rows)

    def test_stale_index(self):
        for tool in ("claude", "codex"):
            for minutes, ended, status in ((45, 15, None), (90, 15, "warn"), (200, 15, "crit"),
                                           (200, 5, None), (200, 300, None)):
                with self.subTest(tool=tool, minutes=minutes, ended=ended):
                    self.setUp()
                    self.indexed(minutes, tool, ended=ended)
                    found = [r for r in self.run_panel() if r["status"] != "ok"]
                    self.assertEqual([(r["status"], r["urgent"]) for r in found],
                                     [(status, status == "crit")] if status else [])
                    if found:
                        self.assertEqual(found[0]["label"], tool.title() + " sessions not indexed")
                        self.assertIn("run: funes index --harness " + tool, found[0]["value"])

    def test_an_agent_funes_was_never_added_to_is_not_a_fault(self):
        self.session([reply("done", NOW - 9 * 3600)])
        self.assertEqual(self.problems(), [])
        self.assertIn("Claude never", self.value("Index last updated"))

    def test_failed_or_waiting_runs_are_only_counted(self):
        self.indexed(1, extra="@ index[claude]: FAILED (exit 1)\nError: another funes memory operation "
                              "is in progress\n@ index[claude]: FAILED (exit 75)\n")
        self.assertEqual(self.problems(), [])
        self.assertIn("1 failed and 1 waited", self.value("Index last updated"))

    def test_drift_shows_the_first_warning_and_skips_what_has_its_own_line(self):
        self.drift("Last consolidation was 9d ago", "400 bd memories")
        self.assertEqual(self.problems(), [])
        self.drift("400 bd memories", "graph is old \u2014 rebuild it", "other")
        self.assertEqual(self.problems(), [("warn", "Setup needs a fix", "graph is old, rebuild it (and 1 more)")])
        self.program(".agent-knowledge/scripts/drift-check.sh", "exit 7\n")
        self.assertIn("did not finish", self.problems()[0][2])

    def test_consolidation(self):
        for days, count, text in ((6, 299, None), (7, 5, "last run 7 days ago, run /consolidate"),
                                  (3, 300, "300 memories waiting, run /consolidate")):
            self.memories(days, count)
            self.assertEqual(self.problems(), [("warn", "Consolidation overdue", text)] if text else [])
            self.assertEqual(NEXT in self.rows(), text is None)

    def log_searches(self, rows):
        self.write(".agent-knowledge/metrics/search-queries.jsonl", "".join(json.dumps(r) + "\n" for r in rows))

    def test_notes_search_rate(self):
        rows = [{"v": 2, "q": "gap %d" % n, "weak": n < 10} for n in range(39)]
        self.log_searches(rows[:29] + [{"q": "before v2", "weak": True}] * 50)
        self.assertEqual(self.value(NOTES), "counting, 29 of 30 searches needed")
        self.log_searches(rows + [{"v": 2, "q": "fine", "weak": False}])
        self.assertEqual(self.value(NOTES), "75% of 40 searches, all time")
        self.log_searches(rows + [{"v": 2, "q": "why does token=abc123 fail " + "x " * 30, "weak": True}])
        self.assertEqual(self.problems(), [("warn", NOTES, "72% of 40 searches, all time \u00b7 gaps: "
                                            "why does [redacted] fail x x x x x x..., gap 9")])
        self.assertNotIn("All healthy", self.rows())

    def test_notes_search_prefers_the_last_week(self):
        rows = [{"v": 2, "q": "old", "weak": True, "ts": NOW - 8 * 86400}] * 40
        rows += [{"v": 2, "q": "new", "weak": False, "ts": NOW - 60}] * 30
        self.log_searches(rows[:-1])
        self.assertIn("of 69 searches, all time", self.value(NOTES))
        self.log_searches(rows)
        self.assertEqual(self.value(NOTES), "100% of 30 searches, this week")

    def test_hive_down_keeps_the_rest(self):
        self.program("bin/bd", "exit 1\n")
        self.assertEqual(self.problems(), [("warn", NEXT, "unknown, bd is not answering")])
        self.assertEqual(self.value("Knowledge base"), "2 entries, memories not counted")

    def test_unreadable_transcripts_say_so_instead_of_zero(self):
        self.session([{"kind": "new-format"}] * 2100)
        self.assertEqual([p[1] for p in self.problems()], ["Past sessions"])
        self.assertNotIn(SEARCHES, self.rows())


class Usage(Fixture):
    def test_recall_then_get_raises_useful(self):
        self.assertEqual(self.value(SEARCHES), "0 times this week \u00b7 0 led to something used")
        self.session(recall("t1", NOW - 60, tool="mcp__plugin_funes_funes__recall"))
        rows = self.rows()
        self.assertEqual(rows[SEARCHES]["value"], "1 time this week \u00b7 0 led to something used")
        self.assertEqual(rows["Typical search time"]["value"], "2.0 s")
        self.session([use("t2", "mcp__funes__get", {"session_id": OLD, "from": 1}, NOW - 50)])
        self.assertIn("1 led to", self.value(SEARCHES))

    def test_get_of_another_session_is_not_useful(self):
        self.session(recall("t1", NOW - 60) + [use("t2", "mcp__funes__get", {"session_id": MAIN}, NOW - 50)])
        self.assertIn("0 led to", self.value(SEARCHES))

    def test_only_a_final_reply_naming_the_session_counts(self):
        self.session(recall("t1", NOW - 60) + [reply("looking at " + OLD, NOW - 40, "tool_use")])
        self.assertIn("0 led to", self.value(SEARCHES))
        self.session([reply("From session %s: yes." % OLD[:8], NOW - 30)])
        self.assertIn("1 led to", self.value(SEARCHES))

    def test_shell_and_codex_searches(self):
        self.session([
            use("b1", "Bash", {"command": "cd /x && ~/.local/bin/funes recall -k 3 \"queue fix\" | head"}, NOW - 60),
            use("b2", "Bash", {"command": "grep 'funes recall' notes.md"}, NOW - 50)])
        call = {"type": "custom_tool_call", "call_id": "c1", "name": "exec",
                "input": "text(await tools.mcp__funes__recall({query:\"codex question\"}))"}
        done = {"type": "custom_tool_call_output", "call_id": "c1",
                "output": [{"type": "input_text", "text": "\u2192 get %s --from 1" % OLD}]}
        end = {"type": "task_complete", "last_agent_message": "See %s." % OLD}
        self.write(".codex/sessions/2027/01/02/rollout-x.jsonl", "".join(
            json.dumps({"type": "response_item", "timestamp": iso(NOW - 20 + n), "payload": p}) + "\n"
            for n, p in enumerate((call, done, end))))
        self.assertEqual(self.value(SEARCHES), "2 times this week \u00b7 1 led to something used")

    def test_reach_counts_only_busy_sessions(self):
        busy = [use("n%d" % n, "Read", {}, NOW - 500 + n) for n in range(21)]
        self.session(busy + recall("t1", NOW - 60))
        self.session(busy, name="agent-abcdef1234", project="-proj/%s/subagents" % MAIN)
        self.session(busy[:5], name=OLD)
        self.assertEqual(self.value("Busy sessions that searched"), "main 1 of 1, subagents 0 of 1")

    def test_query_and_result_text_are_never_stored(self):
        self.session(recall("t1", NOW - 60, query="SECRETQUERY"))
        self.run_panel()
        with open(os.path.join(self.home, "cache", "funes-state.json")) as fh:
            self.assertNotRegex(fh.read(), "SECRET(BODY|QUERY)")


class Incremental(Fixture):
    def test_half_written_line_is_read_once_when_finished(self):
        self.session(recall("t1", NOW - 90))
        self.run_panel()
        line = json.dumps(recall("t2", NOW - 60)[0], separators=(",", ":"))
        rel = ".claude/projects/-proj/%s.jsonl" % MAIN
        self.write(rel, line[:80], "a")
        self.assertIn("1 time ", self.value(SEARCHES))
        self.write(rel, line[80:] + "\n", "a")
        self.assertIn("2 times", self.value(SEARCHES))
        self.assertIn("2 times", self.value(SEARCHES))

    def test_truncated_file_is_reread_without_double_counting(self):
        busy = [use("n%d" % n, "Read", {}, NOW - 500 + n) for n in range(15)]
        self.session(busy + recall("t1", NOW - 90))
        self.run_panel()
        self.session(busy, mode="w")
        rows = self.rows()
        self.assertIn("main 0 of 0", rows["Busy sessions that searched"]["value"])
        self.assertIn("1 time ", rows[SEARCHES]["value"])


class Contract(unittest.TestCase):
    def test_meta(self):
        p = subprocess.run(["/bin/bash", HARNESS, "meta"], capture_output=True, text=True, timeout=10)
        meta = json.loads(p.stdout)
        self.assertEqual((meta["name"], meta["title"], meta["tier"]), ("harness", "Harness", 2))


if __name__ == "__main__":
    print("collector under test: %s" % HARNESS)
    unittest.main()
