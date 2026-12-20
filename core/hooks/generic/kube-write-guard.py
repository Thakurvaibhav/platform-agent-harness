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
    "annotate", "label", "taint", "cordon", "uncordon", "drain", "run", "expose", "autoscale",
}
KUBECTL_READS = {
    "get", "describe", "logs", "top", "explain", "diff", "auth", "wait", "events", "version",
    "config", "api-resources", "api-versions", "cluster-info", "kustomize", "port-forward",
    "exec", "cp", "attach", "proxy", "debug", "plugin", "completion", "options", "help",
}
HELM_WRITES = {"install", "upgrade", "uninstall", "rollback", "delete", "test"}
HELM_READS = {
    "template", "lint", "list", "ls", "status", "get", "history", "show", "inspect", "search",
    "repo", "dependency", "dep", "version", "env", "pull", "package", "verify", "plugin",
    "registry", "completion", "create", "help",
}
READONLY_ROLLOUT = {"status", "history"}
# Global flags whose value is a separate token, so it is not mistaken for the subcommand.
VALUE_FLAGS = {
    "--context", "--kube-context", "-n", "--namespace", "--kubeconfig", "--cluster", "--user",
    "-s", "--server", "--token", "--as", "--repo", "--version", "-f", "--values", "--timeout",
    "--kube-apiserver",
}
# Flags and env assignments that point an allowlisted context name at another cluster.
REDIRECT_FLAGS = {
    "kubectl": ("--kubeconfig", "--cluster", "--server", "-s"),
    "helm": ("--kubeconfig", "--kube-apiserver"),
}
REDIRECT_ENV = {"KUBECONFIG", "HELM_KUBEAPISERVER"}
WRAPPERS = {"env", "command", "exec", "nice", "nohup", "sudo", "timeout", "time", "xargs", "rtk"}
SHELLS = {"sh", "bash", "zsh", "dash", "ksh"}
ASSIGN_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")

SUBST_RE = re.compile(r"\$\(|`|\$\{|[<>]\(")

def segments(command):
    # Tokenize before splitting so operators inside quotes (jq/grep patterns) stay literal.
    lexer = shlex.shlex(command.replace("\n", ";"), posix=True, punctuation_chars=";&|")
    lexer.whitespace_split = True
    lexer.commenters = ""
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


def values_of(tokens, flag):
    # Every occurrence: kubectl and helm both honour the LAST one.
    out = []
    for i, tok in enumerate(tokens):
        if tok == flag and i + 1 < len(tokens):
            out.append(tokens[i + 1])
        elif tok.startswith(flag + "="):
            out.append(tok.split("=", 1)[1])
    return out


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


def base(tok):
    return tok.rsplit("/", 1)[-1]


def shell_inner(tokens):
    """Worst verdict of a `sh -c '<script>'` body; an inner allow is only no-opinion."""
    i = next((i for i, t in enumerate(tokens[:-1]) if re.match(r"^-[a-z]*c[a-z]*$", t)), None)
    if i is None:
        return None
    inner = [check(s) for s in segments(tokens[i + 1])]
    denied = [r for r in inner if r is not None and not r[0]]
    return denied[0] if denied else None


def check(tokens):
    """Return None if not a write, else (allowed, reason)."""
    verdict = classify(tokens)
    # A wrapper can change the kubeconfig (sudo) or append arguments (xargs): deny only.
    wrapped = tokens and base(tokens[0]) not in ("kubectl", "helm", "rtk")
    if verdict and verdict[0] and wrapped:
        return None
    return verdict


def classify(tokens):
    n = next((i for i, t in enumerate(tokens) if not ASSIGN_RE.match(t)), len(tokens))
    env, rest = [t.split("=", 1)[0] for t in tokens[:n]], tokens[n:]
    if not rest:
        return None
    if base(rest[0]) in SHELLS:
        return shell_inner(rest)
    if base(rest[0]) in WRAPPERS:
        start = next((i for i, t in enumerate(rest) if base(t) in ("kubectl", "helm")), None)
        if start is None:
            return None
        env += [t.split("=", 1)[0] for t in rest[:start] if ASSIGN_RE.match(t)]
        rest = rest[start:]
    tokens, tool = rest, base(rest[0])
    if tool == "kubectl":
        known, writes, ctx_flag = KUBECTL_WRITES | KUBECTL_READS, KUBECTL_WRITES, "--context"
    elif tool == "helm":
        known, writes, ctx_flag = HELM_WRITES | HELM_READS, HELM_WRITES, "--kube-context"
    else:
        return None
    pos = positional(tokens)
    sub_cmd = next((a for a in pos if a in known), None)
    if sub_cmd not in writes:
        return None
    after = pos[pos.index(sub_cmd) + 1:]
    if tool == "kubectl" and sub_cmd == "rollout" and after and after[0] in READONLY_ROLLOUT:
        return None
    ctxs = values_of(tokens, ctx_flag)
    verb = f"{tool} {sub_cmd}"
    if not ctxs:
        return False, f"{verb} without an explicit context flag is blocked; name an allowlisted context"
    redirects = [f for f in REDIRECT_FLAGS[tool] if values_of(tokens, f)]
    redirects += [v for v in env if v in REDIRECT_ENV]
    if redirects:
        return False, f"{verb} with {', '.join(redirects)} is blocked; the context alone must select the cluster"
    denied = [c for c in ctxs if c not in ALLOWED_CONTEXTS]
    if denied:
        return False, f"{verb} on context '{denied[0]}' is blocked; only KUBE_WRITE_ALLOWED_CONTEXTS may be written"
    return True, f"{verb} on {ctxs[-1]} (allowlisted)"


def main():
    payload = json.load(sys.stdin)
    command = payload.get("tool_input", {}).get("command", "").replace("\\\n", "")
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
