#!/usr/bin/env python3
"""Every repo path a SCRIPT names must exist.

The index gate validates markdown links, so a path that only ever appears inside
a script string is checked by nothing. That is how three references to a file
this repository does not have survived in a hook, one of them inside a `print()`
a user sees when the gate it belongs to fails.

Scans *.py, *.sh and *.yml for repo-relative paths under the top-level
directories and fails on any that does not resolve. Placeholders (`<name>`,
globs, and the fixture names listed in ALLOW) are skipped: a test fixture is
written at runtime and is not expected on disk.

    python3 sanitization/check-script-paths.py [root]
"""
import os
import re
import sys

TOP = ("agent-knowledge", "core", "skills", "templates", "sanitization",
       "adapters", "domain-packs", "tools", "installation", "tests", "docs")
PATH_RE = re.compile(
    r"(?<![\w./-])((?:%s)/[\w./-]*\.(?:md|py|sh|json|yml|yaml|txt))" % "|".join(TOP))
# Bare `references/...` is the private tree's layout; this repo has no such dir.
STALE_RE = re.compile(r"(?<![\w./-])(references/[\w./-]*\.md)")
ALLOW = frozenset()


def scan(root):
    bad = []
    for dirpath, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if d not in (".git", "__pycache__", "node_modules")]
        for f in files:
            if not f.endswith((".py", ".sh", ".yml", ".yaml")):
                continue
            p = os.path.join(dirpath, f)
            rel_self = os.path.relpath(p, root)
            try:
                lines = open(p, encoding="utf-8", errors="replace").read().splitlines()
            except OSError:
                continue
            for n, line in enumerate(lines, 1):
                for m in list(PATH_RE.finditer(line)) + list(STALE_RE.finditer(line)):
                    ref = m.group(1)
                    if ref in ALLOW or "<" in ref or "*" in ref:
                        continue
                    if not os.path.exists(os.path.join(root, ref)):
                        bad.append((rel_self, n, ref))
    return bad


def main():
    root = sys.argv[1] if len(sys.argv) > 1 else "."
    bad = scan(root)
    for f, n, ref in bad:
        print("::error file=%s,line=%d::script names a path that does not exist: %s"
              % (f, n, ref))
    if bad:
        print("\n%d dangling path reference(s) in scripts" % len(bad))
        return 1
    print("check-script-paths: ok")
    return 0


if __name__ == "__main__":
    sys.exit(main())
