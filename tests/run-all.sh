#!/usr/bin/env bash
# Every regression gate in this directory. Each suite also runs standalone and
# takes a <NAME>_PATH env var pointing at the file under test, so a mutant copy
# can be checked against the same assertions.
set -uo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
rc=0

for t in "$HERE"/test_*.py; do
  echo "=== $(basename "$t") ==="
  python3 "$t" || rc=1
done

for t in "$HERE"/test_*.sh; do
  echo "=== $(basename "$t") ==="
  bash "$t" || rc=1
done

[ "$rc" = 0 ] && echo "ALL SUITES PASSED" || echo "SOME SUITES FAILED"
exit $rc
