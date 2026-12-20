#!/usr/bin/env python3
"""Regression gate for agent-knowledge/dupin/collect/prs.sh, through its offline `parse` mode.

    python3 tests/test_dupin_prs.py
    DUPIN_PRS_PATH=/tmp/prs-mutant.sh python3 tests/test_dupin_prs.py
"""
import json
import os
import subprocess
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
PRS = os.environ.get("DUPIN_PRS_PATH") or os.path.join(
    HERE, os.pardir, "agent-knowledge", "dupin", "collect", "prs.sh")


def pr(n, draft=False, approved=False, mergeable="MERGEABLE", rollup="SUCCESS", failing=None):
    checks = [{"__typename": "CheckRun", "name": failing, "conclusion": "FAILURE"}] if failing else []
    return {"number": n, "title": "pr %d" % n, "url": "https://example.invalid/%d" % n,
            "createdAt": "2026-01-01T00:00:%02dZ" % (n % 60), "isDraft": draft,
            "mergeable": mergeable, "repository": {"nameWithOwner": "o/r"},
            "author": {"login": "me"},
            "baseRef": {"branchProtectionRule": {"requiredStatusCheckContexts": ["ci"]}},
            "reviews": {"nodes": [{"state": "APPROVED", "body": "",
                                   "author": {"login": "peer", "__typename": "User"}}]
                        if approved else []},
            "commits": {"nodes": [{"commit": {"statusCheckRollup": {
                "state": "FAILURE" if failing else rollup,
                "contexts": {"nodes": checks}}}}]}}


def rows(prs):
    fd, path = tempfile.mkstemp(suffix=".json")
    with os.fdopen(fd, "w") as fh:
        json.dump({"data": {"search": {"nodes": prs}}}, fh)
    try:
        home = tempfile.mkdtemp()
        env = {"PATH": os.environ.get("PATH", ""), "HOME": home, "HARNESS_HOME": home}
        p = subprocess.run(["bash", PRS, "parse", path], env=env,
                           capture_output=True, text=True, timeout=30)
    finally:
        os.unlink(path)
    if p.returncode != 0:
        raise AssertionError("prs.sh exited %d: %s" % (p.returncode, p.stderr))
    return json.loads(p.stdout)["rows"]


class ReadyToMerge(unittest.TestCase):
    def test_approved_green_mergeable_is_ready(self):
        self.assertEqual(rows([pr(1, approved=True)])[0]["value"], "ready to merge")

    def test_an_approved_draft_is_not_ready(self):
        row = rows([pr(2, approved=True, draft=True)])[0]
        self.assertNotEqual(row["value"], "ready to merge")
        self.assertNotIn("urgent", row)

    def test_approved_with_checks_pending_is_not_ready(self):
        self.assertNotEqual(rows([pr(3, approved=True, rollup="PENDING")])[0]["value"],
                            "ready to merge")

    def test_approved_with_unknown_mergeability_is_not_ready(self):
        self.assertNotEqual(rows([pr(4, approved=True, mergeable="UNKNOWN")])[0]["value"],
                            "ready to merge")


class Truncation(unittest.TestCase):
    def test_a_failing_required_check_survives_the_cap(self):
        out = rows([pr(i, draft=True) for i in range(10, 22)] + [pr(5, failing="ci")])
        failing = [r for r in out if r["label"].startswith("r#5 ")]
        self.assertTrue(failing and failing[0].get("urgent") and failing[0]["status"] == "crit")


if __name__ == "__main__":
    print("module under test: %s" % PRS)
    unittest.main()
