#!/usr/bin/env python3
"""Regression gate for core/hooks/generic/kube-write-guard.py.

The hook under test is selected by KUBE_WRITE_GUARD_PATH so this suite can be
pointed at a mutant copy:

    python3 tests/test_kube_write_guard.py
"""
import json
import os
import subprocess
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
HOOK = os.environ.get("KUBE_WRITE_GUARD_PATH") or os.path.join(
    HERE, os.pardir, "core", "hooks", "generic", "kube-write-guard.py")


def decide(command, allowed=""):
    env = dict(os.environ, KUBE_WRITE_ALLOWED_CONTEXTS=allowed)
    p = subprocess.run([sys.executable, HOOK], input=json.dumps({"tool_input": {"command": command}}),
                       env=env, capture_output=True, text=True, timeout=10)
    if p.returncode != 0:
        raise AssertionError("hook exited %d: %s" % (p.returncode, p.stderr))
    return json.loads(p.stdout)["hookSpecificOutput"]["permissionDecision"] if p.stdout.strip() else None


class KubeWriteGuard(unittest.TestCase):
    def test_reads_are_left_to_the_normal_flow(self):
        self.assertIsNone(decide("kubectl get pods -A", "dev-1"))
        self.assertIsNone(decide("kubectl rollout status deploy/x --context prod-1"))
        self.assertIsNone(decide("helm template r ./chart"))

    def test_empty_allowlist_denies_every_write(self):
        self.assertEqual(decide("kubectl --context dev-1 apply -f x.yaml"), "deny")

    def test_implicit_context_is_denied_even_when_allowlisted(self):
        self.assertEqual(decide("kubectl apply -f x.yaml", "dev-1"), "deny")

    def test_allowlisted_context_is_allowed_for_both_tools(self):
        self.assertEqual(decide("kubectl --context dev-1 apply -f x.yaml", "dev-1, stg-1"), "allow")
        self.assertEqual(decide("helm upgrade r ./c --kube-context=stg-1", "dev-1,stg-1"), "allow")

    def test_one_denied_segment_denies_the_whole_command(self):
        cmd = "kubectl --context dev-1 apply -f a.yaml && kubectl --context prod-1 delete pod x"
        self.assertEqual(decide(cmd, "dev-1"), "deny")

    def test_operators_inside_quotes_do_not_split_a_segment(self):
        cmd = "kubectl --context prod-1 get pods | grep 'a;kubectl delete'"
        self.assertIsNone(decide(cmd, "dev-1"))

    def test_substitution_never_earns_an_allow(self):
        self.assertIsNone(decide("kubectl --context dev-1 apply -f $(ls x.yaml)", "dev-1"))


if __name__ == "__main__":
    print("module under test: %s" % HOOK)
    unittest.main()
