#!/bin/bash
# ui-design プラグインの機械検査スクリプト回帰テスト。
# 使い方: bash plugins/ui-design/tests/run.sh

set -uo pipefail

SCRIPT_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
ROOT=$(cd "$SCRIPT_DIR/.." && pwd)
CHECK="$ROOT/scripts/ui_check.py"
FIX="$SCRIPT_DIR/fixtures"

pass=0
fail=0

run_check() {
  local desc="$1" want_rc="$2" want_text="$3"
  shift 3
  local out rc
  out=$(python3 "$CHECK" "$@" 2>&1)
  rc=$?
  if [[ "$rc" != "$want_rc" ]]; then
    fail=$((fail + 1))
    echo "FAIL $desc (終了コード $rc。期待は $want_rc)"
    echo "$out"
    return
  fi
  if [[ -n "$want_text" ]] && ! grep -qF -- "$want_text" <<< "$out"; then
    fail=$((fail + 1))
    echo "FAIL $desc (出力に「$want_text」が含まれません)"
    echo "$out"
    return
  fi
  pass=$((pass + 1))
  echo "PASS $desc"
}

run_check "UI-1 clean_admin.tsx は --strict で 0" 0 "OK:" --strict "$FIX/clean_admin.tsx"
run_check "UI-2 clean_page.html は --strict で 0" 0 "OK:" --strict "$FIX/clean_page.html"
run_check "UI-3 clean_design.md は --strict で 0" 0 "OK:" --strict "$FIX/clean_design.md"
run_check "UI-4 slop_dashboard.tsx は 1 かつ UI005 検出" 1 '"rule_id": "UI005"' --format json "$FIX/slop_dashboard.tsx"
run_check "UI-5 slop_landing.html は 1 かつ UI006 検出" 1 '"rule_id": "UI006"' --format json "$FIX/slop_landing.html"
run_check "UI-6 slop_design.md は 1 かつ UI016 検出" 1 '"rule_id": "UI016"' --format json "$FIX/slop_design.md"
run_check "UI-7 存在しないパスは 2" 2 "対象が見つかりません" "$FIX/no-such-file.tsx"

if python3 -m pytest "$SCRIPT_DIR" -q; then
  pass=$((pass + 1))
  echo "PASS UI-8 pytest 単体テスト全通過"
else
  fail=$((fail + 1))
  echo "FAIL UI-8 pytest 単体テストに失敗"
fi

echo "PASS: $pass, FAIL: $fail"
[[ "$fail" -eq 0 ]]
