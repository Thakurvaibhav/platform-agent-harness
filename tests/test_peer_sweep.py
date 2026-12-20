#!/usr/bin/env python3
"""Regression gate for agent-knowledge/scripts/peer-sweep.sh against a fake `herdr`.

    python3 tests/test_peer_sweep.py
    PEER_SWEEP_PATH=/tmp/peer-sweep-mutant.sh python3 tests/test_peer_sweep.py
"""
import os
import subprocess
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SWEEP = os.environ.get("PEER_SWEEP_PATH") or os.path.join(
    HERE, os.pardir, "agent-knowledge", "scripts", "peer-sweep.sh")

FAKE = """#!/bin/sh
if [ "$1 $2" = "agent list" ]; then
  echo '{"result":{"agents":[{"pane_id":"p1","terminal_title_stripped":"Lost","agent_status":"idle"},
  {"pane_id":"p2","terminal_title_stripped":"Fine","agent_status":"idle"}]}}'
  exit 0
fi
[ "$3" = p2 ] && { echo "12% 30k/200k"; exit 0; }
exit 1
"""


def sweep(*args):
    d = tempfile.mkdtemp()
    with open(os.path.join(d, "herdr"), "w") as fh:
        fh.write(FAKE)
    os.chmod(os.path.join(d, "herdr"), 0o755)
    env = dict(os.environ, PATH=d + os.pathsep + os.environ.get("PATH", ""), HERDR_PANE_ID="me")
    return subprocess.run(["bash", SWEEP] + list(args), env=env, capture_output=True,
                          text=True, timeout=30).stdout


class PeerSweep(unittest.TestCase):
    def test_an_unreadable_peer_is_flagged_not_nominal(self):
        out = sweep()
        self.assertIn("Lost", out)
        self.assertIn("unreadable", out)
        self.assertNotIn("nominal", out)

    def test_a_readable_idle_peer_stays_quiet(self):
        self.assertNotIn("Fine", sweep())


if __name__ == "__main__":
    print("module under test: %s" % SWEEP)
    unittest.main()
