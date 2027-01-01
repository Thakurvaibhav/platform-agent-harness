#!/usr/bin/env python3
"""Regression gate for agent-knowledge/dupin/collect/bench.sh, through its offline
`parse` mode, which needs neither bd nor a tracker key.

    python3 tests/test_dupin_bench.py
    DUPIN_BENCH_PATH=/tmp/bench-mutant.sh python3 tests/test_dupin_bench.py
"""
import json
import os
import subprocess
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
BENCH = os.environ.get("DUPIN_BENCH_PATH") or os.path.join(
    HERE, os.pardir, "agent-knowledge", "dupin", "collect", "bench.sh")

TASKS = [
    {"id": "hv-1", "title": "In flight", "status": "in_progress", "priority": 1,
     "external_ref": "PLAT-1"},
    {"id": "hv-2", "title": "Workable now", "status": "open", "priority": 2,
     "external_ref": "PLAT-2"},
    {"id": "hv-3", "title": "Parked by bd", "status": "deferred", "priority": 2,
     "external_ref": "PLAT-3"},
    {"id": "hv-4", "title": "Waits on hv-2", "status": "open", "priority": 2,
     "external_ref": "PLAT-4",
     "dependencies": [{"type": "blocks", "depends_on_id": "hv-2"}]},
]


def dump(obj):
    fd, path = tempfile.mkstemp(suffix=".json")
    with os.fdopen(fd, "w") as fh:
        json.dump(obj, fh)
    return path


def parse(tasks, linear=None, mode="parse", team=""):
    paths = [dump(tasks)] + ([dump(linear)] if linear is not None else [])
    try:
        # A throwaway HOME and HARNESS_HOME keep the collector off any real config.
        home = tempfile.mkdtemp()
        env = {"PATH": os.environ.get("PATH", ""), "HOME": home, "HARNESS_HOME": home,
               "DUPIN_LINEAR_TEAM": team}
        p = subprocess.run(["bash", BENCH, mode] + paths, env=env,
                           capture_output=True, text=True, timeout=30)
    finally:
        for path in paths:
            os.unlink(path)
    if p.returncode != 0:
        raise AssertionError("bench.sh exited %d: %s" % (p.returncode, p.stderr))
    return json.loads(p.stdout)


def group_of(res, title):
    for row in res["rows"]:
        if title in row["label"]:
            return row.get("group")
    raise AssertionError("no row for %r in %s" % (title, res["rows"]))


class BenchGroups(unittest.TestCase):
    def setUp(self):
        self.res = parse(TASKS)

    def test_parse_succeeds_and_renders_rows(self):
        self.assertTrue(self.res["ok"])
        self.assertTrue(self.res["rows"])

    def test_deferred_task_lands_in_its_own_group(self):
        self.assertEqual(group_of(self.res, "Parked by bd"), "deferred")
        self.assertIn("deferred", [g["key"] for g in self.res.get("groups", [])])

    def test_ready_and_blocked_are_not_deferred(self):
        self.assertEqual(group_of(self.res, "Workable now"), "ready")
        self.assertEqual(group_of(self.res, "Waits on hv-2"), "blocked")

    def test_in_progress_stays_in_the_visible_band(self):
        self.assertIsNone(group_of(self.res, "In flight"))


class TrackerAndStatus(unittest.TestCase):
    def test_a_stored_blocked_status_is_blocked_without_an_edge(self):
        res = parse([{"id": "hv-9", "title": "Stuck", "status": "blocked", "priority": 2,
                      "external_ref": "PLAT-9"}])
        self.assertEqual(group_of(res, "Stuck"), "blocked")

    def test_tracker_errors_are_shown_not_swallowed(self):
        res = parse(TASKS, {"data": None, "errors": [{"message": "boom"}]})
        self.assertTrue(res["ok"])
        warn = [r for r in res["rows"] if r["label"] == "Tracker unavailable"]
        self.assertTrue(warn and warn[0]["status"] == "warn" and "boom" in warn[0]["value"])

    def test_a_good_tracker_response_adds_no_warning(self):
        res = parse(TASKS, {"data": {"t0": {"nodes": []}}})
        self.assertNotIn("Tracker unavailable", [r["label"] for r in res["rows"]])

    def test_only_renderable_tickets_of_the_configured_team_are_queried(self):
        tasks = TASKS + [
            {"id": "hv-5", "title": "Other team", "status": "open", "external_ref": "OPS-5"},
            {"id": "hv-6", "title": "Old", "status": "closed", "external_ref": "PLAT-6",
             "closed_at": "2000-01-01T00:00:00Z"}]
        self.assertEqual(parse(tasks, mode="query", team="PLAT"),
                         ["PLAT-1", "PLAT-2", "PLAT-3", "PLAT-4"])

    def test_light_follows_whether_bd_answers(self):
        for script, light in (("echo '[]'", "ok"), ("echo unreachable >&2; exit 1", "crit")):
            home = tempfile.mkdtemp()
            fake = os.path.join(home, "bd")
            with open(fake, "w") as fh:
                fh.write("#!/bin/sh\n%s\n" % script)
            os.chmod(fake, 0o755)
            env = {"PATH": home + ":/usr/bin:/bin", "HOME": home, "HARNESS_HOME": home,
                   "BEADS_DB": os.path.join(home, ".beads")}
            p = subprocess.run(["bash", BENCH, "run"], env=env,
                               capture_output=True, text=True, timeout=30)
            self.assertEqual(json.loads(p.stdout).get("light"), light)

    def test_a_ticket_prefix_needs_a_boundary(self):
        res = parse([{"id": "hv-7", "title": "PLAT-10 body", "status": "open",
                      "external_ref": "PLAT-1"}])
        self.assertIn("hv-7 PLAT-10 body", [r["label"] for r in res["rows"]])


if __name__ == "__main__":
    print("module under test: %s" % BENCH)
    unittest.main()
