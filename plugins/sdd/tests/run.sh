#!/bin/bash
# sdd プラグインの同梱スクリプト一括スモーク・回帰検査。
# 各スキルの完成サンプルが終了コード 0 で合格し、テンプレートと tests/fixtures/*-bad.md が
# 終了コード 1 で不合格になること、および pytest 回帰テスト全件を検証する。
#
# 使い方: bash plugins/sdd/tests/run.sh

set -uo pipefail

SCRIPT_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
PLUGIN_ROOT=$(cd "$SCRIPT_DIR/.." && pwd)
REPO_ROOT=$(cd "$PLUGIN_ROOT/../.." && pwd)

pass=0
fail=0

expect_exit() {
  local desc="$1" want="$2"
  shift 2
  local out rc
  out=$("$@" 2>&1)
  rc=$?
  if [[ "$rc" -eq "$want" ]]; then
    pass=$((pass + 1))
    echo "PASS $desc"
  else
    fail=$((fail + 1))
    echo "FAIL $desc (expected exit $want, got $rc)"
    echo "$out" | sed 's/^/  /'
  fi
}

REQ_CHECK="$PLUGIN_ROOT/skills/req-writer/scripts/req-check.py"
DESIGN_CHECK="$PLUGIN_ROOT/skills/design-writer/scripts/design-check.py"
DATA_CHECK="$PLUGIN_ROOT/skills/data-design-writer/scripts/data-design-check.py"
TASK_CHECK="$PLUGIN_ROOT/skills/task-planner/scripts/task-check.py"
SDD_CHECK="$PLUGIN_ROOT/skills/sdd-check/scripts/sdd-check.py"

expect_exit "req-writer sample passes" 0 python3 "$REQ_CHECK" "$PLUGIN_ROOT/skills/req-writer/samples/booking-req-sample.md"
expect_exit "req-writer template fails" 1 python3 "$REQ_CHECK" "$PLUGIN_ROOT/skills/req-writer/templates/req.md"
expect_exit "req-writer bad fixture fails" 1 python3 "$REQ_CHECK" "$SCRIPT_DIR/fixtures/req-bad.md"

expect_exit "design-writer light sample passes" 0 python3 "$DESIGN_CHECK" "$PLUGIN_ROOT/skills/design-writer/samples/booking-design-light-sample.md"
expect_exit "design-writer full sample passes" 0 python3 "$DESIGN_CHECK" "$PLUGIN_ROOT/skills/design-writer/samples/booking-design-full-sample.md"
expect_exit "design-writer light template fails" 1 python3 "$DESIGN_CHECK" "$PLUGIN_ROOT/skills/design-writer/templates/design-light.md"
expect_exit "design-writer full template fails" 1 python3 "$DESIGN_CHECK" "$PLUGIN_ROOT/skills/design-writer/templates/design-full.md"
expect_exit "design-writer bad fixture fails" 1 python3 "$DESIGN_CHECK" "$SCRIPT_DIR/fixtures/design-bad.md"

expect_exit "data-design-writer sample passes" 0 python3 "$DATA_CHECK" "$PLUGIN_ROOT/skills/data-design-writer/samples/booking-data-sample.md"
expect_exit "data-design-writer template fails" 1 python3 "$DATA_CHECK" "$PLUGIN_ROOT/skills/data-design-writer/templates/data-design.md"
expect_exit "data-design-writer bad fixture fails" 1 python3 "$DATA_CHECK" "$SCRIPT_DIR/fixtures/data-design-bad.md"

expect_exit "task-planner sample passes" 0 python3 "$TASK_CHECK" "$PLUGIN_ROOT/skills/task-planner/samples/booking-tasks-sample.md"
expect_exit "task-planner template fails" 1 python3 "$TASK_CHECK" "$PLUGIN_ROOT/skills/task-planner/templates/tasks.md"
expect_exit "task-planner bad fixture fails" 1 python3 "$TASK_CHECK" "$SCRIPT_DIR/fixtures/tasks-bad.md"

expect_exit "sdd-check lite sample passes" 0 python3 "$SDD_CHECK" "$PLUGIN_ROOT/skills/sdd-check/samples/lite-booking"
expect_exit "sdd-check enterprise sample passes (--release)" 0 python3 "$SDD_CHECK" "$PLUGIN_ROOT/skills/sdd-check/samples/enterprise-booking/sdd.json" --release

if python3 -m pytest "$SCRIPT_DIR" >/dev/null; then
  pass=$((pass + 1))
  echo "PASS pytest plugins/sdd/tests"
else
  fail=$((fail + 1))
  echo "FAIL pytest plugins/sdd/tests"
fi

echo "PASS: $pass, FAIL: $fail"
[[ "$fail" -eq 0 ]]
