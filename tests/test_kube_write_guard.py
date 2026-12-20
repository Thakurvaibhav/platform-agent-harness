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


def run_hook(command, allowed=""):
    env = dict(os.environ, KUBE_WRITE_ALLOWED_CONTEXTS=allowed)
    if allowed is None:
        del env["KUBE_WRITE_ALLOWED_CONTEXTS"]
    p = subprocess.run([sys.executable, HOOK], input=json.dumps({"tool_input": {"command": command}}),
                       env=env, capture_output=True, text=True, timeout=10)
    if p.returncode != 0:
        raise AssertionError("hook exited %d: %s" % (p.returncode, p.stderr))
    return json.loads(p.stdout)["hookSpecificOutput"] if p.stdout.strip() else None


def decide(command, allowed=""):
    out = run_hook(command, allowed)
    return out["permissionDecision"] if out else None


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

    def test_a_repeated_context_flag_cannot_smuggle_another_target(self):
        self.assertEqual(decide("kubectl --context dev-1 apply -f x.yaml --context prod-1", "dev-1"), "deny")
        self.assertEqual(decide("helm upgrade r ./c --kube-context dev-1 --kube-context=prod-1", "dev-1"), "deny")

    def test_flags_that_redirect_an_allowlisted_context_are_denied(self):
        for extra in ("--cluster prod", "--server=https://10.0.0.1", "--kubeconfig /p", "-s https://10.0.0.1"):
            self.assertEqual(decide("kubectl --context dev-1 %s delete ns x" % extra, "dev-1"), "deny", extra)
        self.assertEqual(decide("helm --kube-apiserver https://10.0.0.1 upgrade r ./c --kube-context dev-1", "dev-1"), "deny")

    def test_wrapped_and_nested_writes_are_still_judged(self):
        for cmd in ("KUBECONFIG=/p kubectl --context dev-1 delete ns x",
                    "env A=1 kubectl --context prod-1 delete ns x",
                    "timeout 30 kubectl --context prod-1 delete ns x",
                    "sh -c 'kubectl --context prod-1 delete ns x'",
                    "kubectl -v 6 --context prod-1 delete ns x",
                    "kubectl --context prod-1 run x --image=y",
                    "helm test r --kube-context prod-1"):
            self.assertEqual(decide(cmd, "dev-1"), "deny", cmd)
        self.assertIsNone(decide("timeout 30 kubectl --context dev-1 delete ns x", "dev-1"))

    def test_a_hidden_second_command_cannot_ride_an_allow(self):
        for tail in (" > >(kubectl --context prod-1 delete ns y)",
                     " # note\nkubectl --context prod-1 delete ns y",
                     " $\\\n(kubectl --context prod-1 delete ns y)"):
            cmd = "kubectl --context dev-1 apply -f x.yaml" + tail
            self.assertEqual(decide(cmd, "dev-1"), "deny", cmd)

    def test_unset_allowlist_denies_every_write(self):
        self.assertEqual(decide("kubectl --context dev-1 apply -f x.yaml", None), "deny")

    def test_any_listed_name_is_honoured(self):
        self.assertEqual(decide("kubectl --context sbx-9 apply -f x.yaml", "sbx-9"), "allow")

    def test_a_context_must_match_exactly(self):
        self.assertEqual(decide("kubectl --context dev-10 apply -f x.yaml", "dev-1"), "deny")
        self.assertEqual(decide("kubectl --context dev apply -f x.yaml", "dev-1"), "deny")

    def test_the_equals_form_of_the_kubectl_context_is_read(self):
        self.assertEqual(decide("kubectl --context=dev-1 apply -f x.yaml", "dev-1"), "allow")

    def test_an_absolute_path_is_still_judged(self):
        self.assertEqual(decide("/usr/local/bin/kubectl --context prod-1 delete ns x", "dev-1"), "deny")

    def test_a_non_kube_segment_withholds_the_allow(self):
        self.assertIsNone(decide("kubectl --context dev-1 apply -f x.yaml && curl -s example.invalid", "dev-1"))

    def test_rtk_prefixed_writes_are_judged(self):
        self.assertEqual(decide("rtk kubectl --context prod-1 delete ns x", "dev-1"), "deny")

    def test_patch_is_a_write(self):
        self.assertEqual(decide("kubectl --context prod-1 patch deploy x -p '{}'", "dev-1"), "deny")

    def test_the_decision_names_its_hook_event(self):
        self.assertEqual(run_hook("kubectl --context prod-1 delete ns x", "dev-1")["hookEventName"], "PreToolUse")

    def test_substitution_never_earns_an_allow(self):
        self.assertIsNone(decide("kubectl --context dev-1 apply -f $(ls x.yaml)", "dev-1"))


if __name__ == "__main__":
    print("module under test: %s" % HOOK)
    unittest.main()
