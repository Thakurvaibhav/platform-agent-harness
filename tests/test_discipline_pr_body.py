#!/usr/bin/env python3
"""Regression gate for the pr-body kind of core/hooks/generic/discipline.py.

    python3 tests/test_discipline_pr_body.py
    DISCIPLINE_PATH=/tmp/discipline-mutant.py python3 tests/test_discipline_pr_body.py
"""
import os
import subprocess
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
GATE = os.environ.get("DISCIPLINE_PATH") or os.path.join(
    HERE, os.pardir, "core", "hooks", "generic", "discipline.py")


def gate(body):
    env = dict(os.environ, MAX_BODY_LINES="40")
    return subprocess.run([sys.executable, GATE, "pr-body", "-"], input=body, env=env,
                          capture_output=True, text=True, timeout=30).returncode


def block(name, n):
    return "<!-- %s -->\n%s\n<!-- /%s -->\n" % (name, "\n".join("line %d" % i for i in range(n)), name)


class PrBodyBotBlocks(unittest.TestCase):
    def test_a_cursor_summary_block_is_not_billed(self):
        self.assertEqual(gate("what changed\n" + block("CURSOR_SUMMARY", 41)), 0)

    def test_an_author_written_paired_block_is_billed(self):
        self.assertEqual(gate("what changed\n" + block("NOTES", 41)), 1)


if __name__ == "__main__":
    print("module under test: %s" % GATE)
    unittest.main()
