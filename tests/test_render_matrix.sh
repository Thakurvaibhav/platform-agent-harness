#!/usr/bin/env bash
# render-matrix.sh must never report success for a run it did not perform.
set -uo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
RM="${RM_SCRIPT:-$HERE/../agent-knowledge/scripts/render-matrix.sh}"
command -v helm >/dev/null 2>&1 || { echo "SKIP: helm not on PATH"; exit 0; }
[ -f "$RM" ] || { echo "FAIL: no script at $RM"; exit 1; }

TMP="$(mktemp -d)"; trap 'rm -rf "$TMP"' EXIT
fails=0

mkchart() {
  local r="$TMP/$1" ext="$2" nest="${3:-}" c
  mkdir -p "$r/charts/demo/templates" "$r/charts/demo/values/$nest"
  git -C "$r" init -q -b main
  printf 'apiVersion: v2\nname: demo\nversion: 0.1.0\n' > "$r/charts/demo/Chart.yaml"
  printf 'tier: default\nextraLabel: ""\n' > "$r/charts/demo/values.yaml"
  printf 'apiVersion: v1\nkind: ConfigMap\nmetadata:\n  name: demo\n  labels:\n    tier: {{ .Values.tier }}\n' \
    > "$r/charts/demo/templates/cm.yaml"
  for c in env-one env-two; do
    [ -n "$ext" ] && printf 'tier: %s\n' "$c" > "$r/charts/demo/values/$nest/$c.$ext"
  done
  git -C "$r" add -A -f
  git -C "$r" -c user.email=t@t -c user.name=t commit -qm base
  git -C "$r" checkout -qb feature
  printf 'extraLabel: on\n' >> "$r/charts/demo/values.yaml"
  git -C "$r" add -A
  git -C "$r" -c user.email=t@t -c user.name=t commit -qm change
}

mkdepfail() {
  local r="$TMP/depfail"
  mkchart depfail yaml
  mkdir -p "$r/charts/demo/charts/sub/templates"
  printf 'apiVersion: v2\nname: demo\nversion: 0.1.0\ndependencies:\n  - name: sub\n    version: 2.0.0\n    repository: file://../../vendor/sub\n' \
    > "$r/charts/demo/Chart.yaml"
  printf 'apiVersion: v2\nname: sub\nversion: 1.0.0\n' > "$r/charts/demo/charts/sub/Chart.yaml"
  printf 'apiVersion: v1\nkind: ConfigMap\nmetadata:\n  name: stale\n' > "$r/charts/demo/charts/sub/templates/cm.yaml"
  git -C "$r" add -A -f
  git -C "$r" -c user.email=t@t -c user.name=t commit -qm depfail
}

# check <name> <want-rc> <repo> [want-pattern] [deny-pattern] [values-dir]
check() {
  local name="$1" want="$2" repo="$3" want_pat="${4:-}" deny_pat="${5:-}" vd="${6:-}" out rc
  out="$(cd "$TMP/$repo" && BASE_REF=main RENDER_VALUES_DIR="$vd" bash "$RM" charts/demo 2>&1)"; rc=$?
  if [ "$rc" != "$want" ]; then
    echo "FAIL $name: exit $rc, want $want"; fails=$((fails + 1)); return
  fi
  if [ -n "$want_pat" ] && ! printf '%s' "$out" | grep -q "$want_pat"; then
    echo "FAIL $name: output does not mention '$want_pat'"; fails=$((fails + 1)); return
  fi
  if [ -n "$deny_pat" ] && printf '%s' "$out" | grep -qE "$deny_pat"; then
    echo "FAIL $name: output still carries a verdict matching '$deny_pat'"; fails=$((fails + 1)); return
  fi
  echo "ok   $name"
}

mkchart normal   yaml
mkchart ymlonly  yml
mkchart emptydir ""
mkchart nested   yaml prod
mkdepfail

check "a real multi-environment render still succeeds"  0 normal   '2 environments'
check ".yml-only values dir is not a pass"              2 ymlonly  'NOTHING MATCHED'
check "empty values dir is not a pass"                  2 emptydir 'NOTHING MATCHED'
check "values nested one level deeper is not a pass"    2 nested   'NOTHING MATCHED'
check "failed helm dep build renders no verdict"        2 depfail  'dep build FAILED' '(un)?changed'
# The other half of the nesting contract: RENDER_VALUES_DIR is what makes a nested
# layout work, so the guard above must be reporting a real miss, not refusing nesting.
check "RENDER_VALUES_DIR reaches a nested values dir"   0 nested   '2 environments' '' \
      charts/demo/values/prod

[ "$fails" -eq 0 ] || { echo "$fails check(s) failed"; exit 1; }
echo "all checks passed"
