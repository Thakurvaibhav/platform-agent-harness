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


def parse(tasks):
    fd, path = tempfile.mkstemp(suffix="-tasks.json")
    with os.fdopen(fd, "w") as fh:
        json.dump(tasks, fh)
    try:
        # A throwaway HOME and HARNESS_HOME keep the collector off any real config.
        home = tempfile.mkdtemp()
        env = {"PATH": os.environ.get("PATH", ""), "HOME": home, "HARNESS_HOME": home}
        p = subprocess.run(["bash", BENCH, "parse", path], env=env,
                           capture_output=True, text=True, timeout=30)
    finally:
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


if __name__ == "__main__":
    print("module under test: %s" % BENCH)
    unittest.main()
