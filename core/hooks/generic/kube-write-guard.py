#!/usr/bin/env python3
"""PreToolUse(Bash) guard: allow helm/kubectl writes only against allowlisted contexts.

Writes must name the context explicitly (--kube-context / --context); relying on the
current context, or targeting any other context, is denied. Commands with no helm/kubectl
write are left to the normal permission flow. The allowlist is KUBE_WRITE_ALLOWED_CONTEXTS
(comma-separated); unset or empty denies every write.
"""
import json
import os
import re
import shlex
import sys

ALLOWED_CONTEXTS = {
    c.strip() for c in os.environ.get("KUBE_WRITE_ALLOWED_CONTEXTS", "").split(",") if c.strip()
}
KUBECTL_WRITES = {
    "apply", "create", "delete", "patch", "replace", "edit", "scale", "rollout", "set",
    "annotate", "label", "taint", "cordon", "uncordon", "drain",
}
HELM_WRITES = {"install", "upgrade", "uninstall", "rollback", "delete"}
READONLY_ROLLOUT = {"status", "history"}
# Global flags whose value is a separate token, so it is not mistaken for the subcommand.
VALUE_FLAGS = {
    "--context", "--kube-context", "-n", "--namespace", "--kubeconfig", "--cluster", "--user",
    "-s", "--server", "--token", "--as", "--repo", "--version", "-f", "--values", "--timeout",
}

SUBST_RE = re.compile(r"\$\(|`|\$\{|<\(")

def segments(command):
    # Tokenize before splitting so operators inside quotes (jq/grep patterns) stay literal.
    lexer = shlex.shlex(command.replace("\n", ";"), posix=True, punctuation_chars=";&|")
    lexer.whitespace_split = True
    try:
        tokens = list(lexer)
    except ValueError:
        tokens = command.split()
    current = []
    for tok in tokens:
        if tok and set(tok) <= set(";&|"):
            if current:
                yield current
            current = []
        else:
            current.append(tok)
    if current:
        yield current


def context_of(tokens, flag):
    for i, tok in enumerate(tokens):
        if tok == flag and i + 1 < len(tokens):
            return tokens[i + 1]
        if tok.startswith(flag + "="):
            return tok.split("=", 1)[1]
    return None


def positional(tokens):
    out, skip = [], False
    for tok in tokens[1:]:
        if skip:
            skip = False
            continue
        if tok in VALUE_FLAGS:
            skip = True
            continue
        if tok.startswith("-"):
            continue
        out.append(tok)
    return out


def check(tokens):
    """Return None if not a write, else (allowed, reason)."""
    tool = tokens[0].rsplit("/", 1)[-1]
    if tool == "rtk" and len(tokens) > 1:
        tokens, tool = tokens[1:], tokens[1].rsplit("/", 1)[-1]
    args = positional(tokens)
    if tool == "kubectl":
        if not args or args[0] not in KUBECTL_WRITES:
            return None
        if args[0] == "rollout" and len(args) > 1 and args[1] in READONLY_ROLLOUT:
            return None
        ctx = context_of(tokens, "--context")
    elif tool == "helm":
        if not args or args[0] not in HELM_WRITES:
            return None
        ctx = context_of(tokens, "--kube-context")
    else:
        return None
    verb = f"{tool} {args[0]}"
    if ctx is None:
        return False, f"{verb} without an explicit context flag is blocked; name an allowlisted context"
    if ctx in ALLOWED_CONTEXTS:
        return True, f"{verb} on {ctx} (allowlisted)"
    return False, f"{verb} on context '{ctx}' is blocked; only KUBE_WRITE_ALLOWED_CONTEXTS may be written"


def main():
    payload = json.load(sys.stdin)
    command = payload.get("tool_input", {}).get("command", "")
    verdicts = [check(t) for t in segments(command)]
    results = [r for r in verdicts if r is not None]
    if not results:
        return
    denied = [reason for ok, reason in results if not ok]
    if not denied and SUBST_RE.search(command):
        return
    if not denied and len(results) != len(verdicts):
        return
    decision = "deny" if denied else "allow"
    reason = "; ".join(denied) if denied else "; ".join(reason for _, reason in results)
    print(json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": decision,
        "permissionDecisionReason": reason,
    }}))


if __name__ == "__main__":
    main()
