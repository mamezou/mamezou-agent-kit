"""task-check.py および sdd-init 設定雛形の回帰検査。

実行: python3 -m pytest plugins/sdd/tests/test_task_check.py
Python 3.9 以上の標準ライブラリと pytest を使い、ネットワークには一切接続しない。
"""

from pathlib import Path
import contextlib
import importlib.util
import io
import json
import os
import re
import socket
import subprocess
import sys
import time

import pytest


TESTS = Path(__file__).resolve().parent
PLUGIN = TESTS.parent
TASK_SKILL = PLUGIN / "skills" / "task-planner"
INIT_SKILL = PLUGIN / "skills" / "sdd-init"

CHECK = TASK_SKILL / "scripts" / "task-check.py"
SAMPLE = TASK_SKILL / "samples" / "booking-tasks-sample.md"
TEMPLATE = TASK_SKILL / "templates" / "tasks.md"
BAD = TESTS / "fixtures" / "tasks-bad.md"

SDD_JSON_TEMPLATE = INIT_SKILL / "templates" / "sdd.json"
HARNESS_SNIPPET = INIT_SKILL / "references" / "harness-sdd-snippet.json"
GHA_WORKFLOW = INIT_SKILL / "references" / "github-actions-sdd.yml"

NG_LINE = re.compile(r"\[NG\] (?:[0-9]+行目: )?(.*)")
FRONTMATTER = re.compile(r"\A---[ \t]*\r?\n(.*?)\r?\n---[ \t]*(?:\r?\n|\Z)", re.DOTALL)


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    """検査中のネットワーク接続を禁止する。"""

    def refuse(*args, **kwargs):
        raise AssertionError("このテストはネットワークに接続してはならない")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket.socket, "connect_ex", refuse)
    monkeypatch.setattr(socket, "create_connection", refuse)
    monkeypatch.setattr(socket, "getaddrinfo", refuse)


def load_module(path=CHECK):
    spec = importlib.util.spec_from_file_location(path.stem.replace("-", "_"), path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def load_json_no_duplicates(path):
    """JSON を読み、重複キーがあれば ValueError にする。"""

    def no_duplicates(pairs):
        keys = [k for k, _ in pairs]
        duplicated = sorted({k for k in keys if keys.count(k) > 1})
        if duplicated:
            raise ValueError(f"{path}: キーが重複しています: {duplicated}")
        return dict(pairs)

    return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=no_duplicates)


MODULE = load_module()


def run(path):
    """(終了コード, 行番号を除いた [NG] 文言一覧, 出力全文) を返す。"""
    stdout, stderr = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
        code = MODULE.main([str(CHECK), str(path)])
    out_text = stdout.getvalue()
    messages = [m.group(1) for m in map(NG_LINE.fullmatch, out_text.splitlines()) if m]
    return code, messages, out_text + stderr.getvalue()


def run_text(tmp_path, text):
    path = tmp_path / "tasks.md"
    path.write_text(text, encoding="utf-8")
    return run(path)


def sample_text():
    return SAMPLE.read_text(encoding="utf-8")


def sample_with(old, new):
    text = sample_text()
    assert text.count(old) == 1, f"サンプルに「{old}」が1回だけあるはず (実際: {text.count(old)}回)"
    return text.replace(old, new)


# ---- 完成サンプル・テンプレート・Bad fixture ----


def test_sample_passes_and_covers_all_booking_ids():
    code, messages, output = run(SAMPLE)
    assert (code, messages) == (0, []), output
    lines = output.splitlines()
    assert lines[-2] == "タスク: 6件 (完了: 3件)", output
    assert lines[-1] == "NG: 0件", output

    text = sample_text()
    expected_reqs = {f"REQ-00{i}" for i in range(1, 7)}
    expected_acs = {
        "AC-001-01", "AC-001-02",
        "AC-002-01", "AC-002-02", "AC-002-03",
        "AC-003-01", "AC-003-02", "AC-003-03",
        "AC-004-01", "AC-004-02",
        "AC-005-01", "AC-005-02",
        "AC-006-01", "AC-006-02",
    }
    expected_designs = (
        {f"CMP-00{i}" for i in range(1, 5)}
        | {f"FLW-00{i}" for i in range(1, 4)}
        | {f"TBL-00{i}" for i in range(1, 5)}
        | {"STM-001", "ADR-0002", "ADR-0003"}
        | {f"API-00{i}" for i in range(1, 9)}
    )
    for token in sorted(expected_reqs | expected_acs | expected_designs):
        assert token in text, f"サンプルに必須 ID {token} が含まれていません"
    assert "ADR-0001" not in text, "置き換え済みの ADR-0001 を参照してはならない"
    assert not re.search(r"コンテナ(?!ー)", text), "表記は「コンテナー」に統一すること"
    assert "〜" not in text, "サンプル内で範囲省略記法 (〜) を使わないこと"


def test_template_has_valid_structure_and_only_reports_placeholders():
    code, messages, output = run(TEMPLATE)
    assert code == 1, output
    assert any(m.startswith("未記入の印") for m in messages), output
    assert any(m.startswith("テンプレートの書き方の説明") for m in messages), output
    assert all(
        m.startswith("未記入の印") or m.startswith("テンプレートの書き方の説明")
        for m in messages
    ), output


def test_bad_fixture_fails_with_expected_errors():
    code, messages, output = run(BAD)
    assert code == 1, output
    expected = [
        "必須の章「ブロッカー・未確認事項」がありません",
        "対象スコープに指定された「REQ-005」がどのタスクの「対応要件・条件ID」にも割り当てられていません",
        "タスクの依存関係に循環依存があります: TASK-001 → TASK-002 → TASK-001",
        "タスク「TASK-001」は状態が「完了」ですが、依存タスク「TASK-002」が完了していません（状態: 未着手）",
        "タスク「TASK-002」の関連設計IDが「なし」だけです。関連する設計要素がない場合は「なし (理由)」の形式で書く",
        "タスク一覧の「TASK-002」に対応する詳細節「### TASK-002 検索インデックスの調整」がありません",
        "詳細節「TASK-001」に「検証コマンド:」の行がありません",
        "詳細節「TASK-001」のタスク名「別のタスク名になっている見出し」がタスク一覧のタスク名「備品検索の改修」と一致しません",
        "未記入の印「TODO」が残っています",
        "詳細節「TASK-001」の「完了条件:」が「未定」です。具体的な内容を書く",
    ]
    assert sorted(messages) == sorted(expected), output
    assert output.splitlines()[-2] == "タスク: 2件 (完了: 1件)", output
    assert output.splitlines()[-1] == f"NG: {len(expected)}件", output


# ---- CLI 引数・入出力エラー ----


def test_cli_exit_code_2_on_bad_args_or_missing_file(tmp_path):
    no_arg = subprocess.run([sys.executable, str(CHECK)], capture_output=True, text=True)
    assert no_arg.returncode == 2

    missing = subprocess.run(
        [sys.executable, str(CHECK), str(tmp_path / "does-not-exist.md")],
        capture_output=True,
        text=True,
    )
    assert missing.returncode == 2


# ---- タスク一覧とタスク詳細の 1:1 整合・見出し語検査 ----


def test_task_list_and_detail_mismatch_detected(tmp_path):
    # 1. 詳細節のタスク名が一覧と不一致
    text = sample_with(
        "### TASK-004 予約一覧・詳細参照とロール別スコープ制御の実装",
        "### TASK-004 予約一覧のみ実装",
    )
    code, messages, output = run_text(tmp_path, text)
    assert code == 1, output
    assert any("詳細節「TASK-004」のタスク名" in m and "一致しません" in m for m in messages), output

    # 2. 一覧にない TASK-099 の詳細節が存在する
    extra_detail = (
        sample_text()
        + "\n"
    )
    extra_detail = extra_detail.replace(
        "## 統合検証チェック",
        "### TASK-099 一覧にない追加タスク\n\n"
        "変更対象: `src/extra.py`\n\n"
        "実装内容: 追加処理\n\n"
        "検証コマンド: `pytest`\n\n"
        "完了条件: PASS すること\n\n"
        "## 統合検証チェック",
    )
    code, messages, output = run_text(tmp_path, extra_detail)
    assert code == 1, output
    assert "詳細節の「TASK-099」がタスク一覧に存在しません" in messages, output

    # 3. 一覧にある TASK-006 の詳細節が欠落している
    dropped = re.sub(
        r"### TASK-006 .*?(?=^## 統合検証チェック)",
        "",
        sample_text(),
        flags=re.MULTILINE | re.DOTALL,
    )
    code, messages, output = run_text(tmp_path, dropped)
    assert code == 1, output
    assert any("タスク一覧の「TASK-006」に対応する詳細節" in m for m in messages), output


@pytest.mark.parametrize("label", ["変更対象", "実装内容", "検証コマンド", "完了条件"])
def test_detail_missing_or_unset_label_fails(tmp_path, label):
    # 必須見出し語の欠落
    pattern = rf"^{label}: .*$"
    removed = re.sub(pattern, "", sample_text(), count=1, flags=re.MULTILINE)
    code, messages, output = run_text(tmp_path, removed)
    assert code == 1, output
    assert f"詳細節「TASK-001」に「{label}:」の行がありません" in messages, output

    # 必須見出し語が「未定」
    unset = re.sub(pattern, f"{label}: 未定", sample_text(), count=1, flags=re.MULTILINE)
    code, messages, output = run_text(tmp_path, unset)
    assert code == 1, output
    assert f"詳細節「TASK-001」の「{label}:」が「未定」です。具体的な内容を書く" in messages, output


# ---- DAG 循環依存・自己参照・未存在参照 ----


def test_dag_cycle_detection_two_and_three_nodes(tmp_path):
    # 2ノード循環: TASK-001 -> TASK-002 -> TASK-001 (状態を未着手に揃えて純粋に循環を検査)
    two_cycle = (
        sample_text()
        .replace(
            "| TASK-001 | スキーマ基盤・OIDC認証認可と備品検索・詳細参照の実装 | REQ-001, AC-001-01, AC-001-02 | CMP-001, CMP-002, TBL-001, TBL-002, API-001, API-002, ADR-0002 | なし | 完了 |",
            "| TASK-001 | スキーマ基盤・OIDC認証認可と備品検索・詳細参照の実装 | REQ-001, AC-001-01, AC-001-02 | CMP-001, CMP-002, TBL-001, TBL-002, API-001, API-002, ADR-0002 | TASK-002 | 未着手 |",
        )
        .replace("| TASK-001 | 完了 |", "| TASK-001 | 未着手 |")
        .replace("| TASK-001, TASK-002 | 完了 |", "| TASK-001, TASK-002 | 未着手 |")
    )
    code, messages, output = run_text(tmp_path, two_cycle)
    assert code == 1, output
    assert "タスクの依存関係に循環依存があります: TASK-001 → TASK-002 → TASK-001" in messages, output

    # 3ノード循環: TASK-004 -> TASK-005 -> TASK-006 -> TASK-004
    three_cycle = (
        sample_text()
        .replace(
            "| TASK-004 | 予約一覧・詳細参照とロール別スコープ制御の実装 | REQ-004, AC-004-01, AC-004-02 | CMP-001, CMP-003, TBL-001, TBL-003, API-004, API-006, ADR-0002 | TASK-003 | 進行中 |",
            "| TASK-004 | 予約一覧・詳細参照とロール別スコープ制御の実装 | REQ-004, AC-004-01, AC-004-02 | CMP-001, CMP-003, TBL-001, TBL-003, API-004, API-006, ADR-0002 | TASK-005 | 未着手 |",
        )
        .replace(
            "| TASK-005 | 予約期間変更と版照合による楽観排他の実装 | REQ-005, AC-005-01, AC-005-02 | CMP-003, FLW-002, TBL-003, API-007 | TASK-003 | 未着手 |",
            "| TASK-005 | 予約期間変更と版照合による楽観排他の実装 | REQ-005, AC-005-01, AC-005-02 | CMP-003, FLW-002, TBL-003, API-007 | TASK-006 | 未着手 |",
        )
        .replace(
            "| TASK-006 | 予約取消と状態遷移の冪等保証・統合検証の実装 | REQ-006, AC-006-01, AC-006-02 | CMP-003, FLW-003, TBL-003, STM-001, API-008 | TASK-004, TASK-005 | 未着手 |",
            "| TASK-006 | 予約取消と状態遷移の冪等保証・統合検証の実装 | REQ-006, AC-006-01, AC-006-02 | CMP-003, FLW-003, TBL-003, STM-001, API-008 | TASK-004 | 未着手 |",
        )
    )
    code, messages, output = run_text(tmp_path, three_cycle)
    assert code == 1, output
    assert "タスクの依存関係に循環依存があります: TASK-004 → TASK-005 → TASK-006 → TASK-004" in messages, output


def test_self_dependency_and_unknown_dependency_fail(tmp_path):
    self_dep = sample_with(
        "| TASK-005 | 予約期間変更と版照合による楽観排他の実装 | REQ-005, AC-005-01, AC-005-02 | CMP-003, FLW-002, TBL-003, API-007 | TASK-003 | 未着手 |",
        "| TASK-005 | 予約期間変更と版照合による楽観排他の実装 | REQ-005, AC-005-01, AC-005-02 | CMP-003, FLW-002, TBL-003, API-007 | TASK-005 | 未着手 |",
    )
    code, messages, output = run_text(tmp_path, self_dep)
    assert code == 1, output
    assert "タスク「TASK-005」の依存タスクに自分自身「TASK-005」は指定できません" in messages, output

    unknown_dep = sample_with(
        "| TASK-005 | 予約期間変更と版照合による楽観排他の実装 | REQ-005, AC-005-01, AC-005-02 | CMP-003, FLW-002, TBL-003, API-007 | TASK-003 | 未着手 |",
        "| TASK-005 | 予約期間変更と版照合による楽観排他の実装 | REQ-005, AC-005-01, AC-005-02 | CMP-003, FLW-002, TBL-003, API-007 | TASK-999 | 未着手 |",
    )
    code, messages, output = run_text(tmp_path, unknown_dep)
    assert code == 1, output
    assert "タスク「TASK-005」の依存タスク「TASK-999」がタスク一覧に存在しません" in messages, output


# ---- 完了状態と依存順序の矛盾 ----


@pytest.mark.parametrize("incomplete_state", ["未着手", "進行中", "保留"])
def test_completed_task_depending_on_incomplete_task_fails(tmp_path, incomplete_state):
    # TASK-006 は TASK-004 (進行中) と TASK-005 (未着手) に依存する。
    # TASK-004 を各未完了状態に変え、TASK-006 を「完了」にすると NG になる
    text = (
        sample_text()
        .replace(
            "| TASK-004 | 予約一覧・詳細参照とロール別スコープ制御の実装 | REQ-004, AC-004-01, AC-004-02 | CMP-001, CMP-003, TBL-001, TBL-003, API-004, API-006, ADR-0002 | TASK-003 | 進行中 |",
            f"| TASK-004 | 予約一覧・詳細参照とロール別スコープ制御の実装 | REQ-004, AC-004-01, AC-004-02 | CMP-001, CMP-003, TBL-001, TBL-003, API-004, API-006, ADR-0002 | TASK-003 | {incomplete_state} |",
        )
        .replace(
            "| TASK-005 | 予約期間変更と版照合による楽観排他の実装 | REQ-005, AC-005-01, AC-005-02 | CMP-003, FLW-002, TBL-003, API-007 | TASK-003 | 未着手 |",
            "| TASK-005 | 予約期間変更と版照合による楽観排他の実装 | REQ-005, AC-005-01, AC-005-02 | CMP-003, FLW-002, TBL-003, API-007 | TASK-003 | 完了 |",
        )
        .replace(
            "| TASK-006 | 予約取消と状態遷移の冪等保証・統合検証の実装 | REQ-006, AC-006-01, AC-006-02 | CMP-003, FLW-003, TBL-003, STM-001, API-008 | TASK-004, TASK-005 | 未着手 |",
            "| TASK-006 | 予約取消と状態遷移の冪等保証・統合検証の実装 | REQ-006, AC-006-01, AC-006-02 | CMP-003, FLW-003, TBL-003, STM-001, API-008 | TASK-004, TASK-005 | 完了 |",
        )
    )
    code, messages, output = run_text(tmp_path, text)
    assert code == 1, output
    assert (
        f"タスク「TASK-006」は状態が「完了」ですが、依存タスク「TASK-004」が完了していません（状態: {incomplete_state}）"
        in messages
    ), output


# ---- 個別スコープ (REQ-001, REQ-005) と仕様変更なしスコープ ----


def test_partial_scope_req_coverage(tmp_path):
    # REQ-001 と REQ-005 が両方タスクに存在する場合は合格
    valid_partial = sample_with("| 対象スコープ | 全体 |", "| 対象スコープ | REQ-001, REQ-005 |")
    code, messages, output = run_text(tmp_path, valid_partial)
    assert (code, messages) == (0, []), output

    # REQ-005 の割り当てを TASK-005 から外すと割り当て漏れとして NG になる
    missing_req5 = valid_partial.replace(
        "REQ-005, AC-005-01, AC-005-02",
        "REQ-004, AC-004-01",
    )
    code, messages, output = run_text(tmp_path, missing_req5)
    assert code == 1, output
    assert (
        "対象スコープに指定された「REQ-005」がどのタスクの「対応要件・条件ID」にも割り当てられていません"
        in messages
    ), output


def test_no_spec_change_scope_requires_concrete_reason(tmp_path):
    # 対象スコープが「仕様変更なし」なのに理由が「該当なし」のままなら NG
    bad_no_spec = sample_with("| 対象スコープ | 全体 |", "| 対象スコープ | 仕様変更なし |")
    code, messages, output = run_text(tmp_path, bad_no_spec)
    assert code == 1, output
    assert any("対象スコープが「仕様変更なし」ですが" in m and "該当なし" in m for m in messages), output

    # 対象スコープが「仕様変更なし」なのに理由が空欄なら NG
    empty_reason = bad_no_spec.replace("| 仕様変更なし理由 | 該当なし |", "| 仕様変更なし理由 |  |")
    code, messages, output = run_text(tmp_path, empty_reason)
    assert code == 1, output
    assert any("対象スコープが「仕様変更なし」ですが" in m and "空です" in m for m in messages), output

    # 具体的な理由を書き、対応要件・条件ID を「なし」・関連設計ID を「なし (理由)」にしたリファクタリング計画は合格
    valid_no_spec = (
        bad_no_spec.replace(
            "| 仕様変更なし理由 | 該当なし |",
            "| 仕様変更なし理由 | リポジトリ層の重複クエリ共通化のみで外部 API 契約と DB スキーマの変更を伴わないため |",
        )
        .replace("REQ-001, AC-001-01, AC-001-02", "なし")
        .replace(
            "CMP-001, CMP-002, TBL-001, TBL-002, API-001, API-002, ADR-0002",
            "なし (内部クエリヘルパーの整理のみのため)",
        )
    )
    code, messages, output = run_text(tmp_path, valid_no_spec)
    assert (code, messages) == (0, []), output

    # 逆に通常スコープ (全体) なのに仕様変更なし理由に「該当なし」以外を書くと NG
    unexpected_reason = sample_with(
        "| 仕様変更なし理由 | 該当なし |",
        "| 仕様変更なし理由 | リファクタリングのため |",
    )
    code, messages, output = run_text(tmp_path, unexpected_reason)
    assert code == 1, output
    assert any("対象スコープが「仕様変更なし」以外のときは" in m for m in messages), output


def test_blockers_section_accepts_nashi(tmp_path):
    text = re.sub(
        r"(^## ブロッカー・未確認事項\n).*\Z",
        r"\1\nなし\n",
        sample_text(),
        flags=re.MULTILINE | re.DOTALL,
    )
    code, messages, output = run_text(tmp_path, text)
    assert (code, messages) == (0, []), output


@pytest.mark.parametrize(
    "section_name",
    ["実装順序と方針", "タスク一覧", "タスク詳細と完了条件", "統合検証チェック", "ブロッカー・未確認事項"],
)
def test_missing_required_section_fails(tmp_path, section_name):
    dropped = re.sub(
        rf"^## {re.escape(section_name)}\n.*?(?=^## |\Z)",
        "",
        sample_text(),
        flags=re.MULTILINE | re.DOTALL,
    )
    code, messages, output = run_text(tmp_path, dropped)
    assert code == 1, output
    assert f"必須の章「{section_name}」がありません" in messages, output


def test_section_order_and_blocker_validation(tmp_path):
    # 統合検証チェックとブロッカー・未確認事項の順序を入れ替えると NG
    m_verify = re.search(
        r"(^## 統合検証チェック\n.*?)(?=^## ブロッカー・未確認事項)",
        sample_text(),
        flags=re.MULTILINE | re.DOTALL,
    )
    m_blocker = re.search(
        r"(^## ブロッカー・未確認事項\n.*\Z)",
        sample_text(),
        flags=re.MULTILINE | re.DOTALL,
    )
    swapped = (
        sample_text()[: m_verify.start()]
        + m_blocker.group(1)
        + "\n"
        + m_verify.group(1)
    )
    code, messages, output = run_text(tmp_path, swapped)
    assert code == 1, output
    assert any(m.startswith("必須の章の順が違います") for m in messages), output

    # ブロッカーの番号形式・種別・期限違反
    bad_blocker = sample_with(
        "| Q-001 | 未確認 | 退職後 30 日以内の利用者データ削除バッチ実行時に、集計用の予約履歴を匿名化して残すか同時削除するかを確認する | 総務部備品管理チーム | 2027-01-15 | 確認中 |",
        "| X-01 | 懸念 | 退職後 30 日以内の利用者データ削除バッチ実行時に、集計用の予約履歴を匿名化して残すか同時削除するかを確認する | 総務部備品管理チーム | 2027-02-30 | 確認中 |",
    )
    code, messages, output = run_text(tmp_path, bad_blocker)
    assert code == 1, output
    assert any("B-001 または Q-001 の形式で書く" in m for m in messages), output
    assert any("種別「懸念」" in m for m in messages), output
    assert any("2027-02-30" in m for m in messages), output


# ---- sdd-init JSON テンプレート2本・フロントマター・ポータビリティ検査 ----


def test_sdd_json_template_is_valid_and_complete():
    data = load_json_no_duplicates(SDD_JSON_TEMPLATE)
    assert data["version"] == 1
    assert isinstance(data["system"], str) and data["system"].strip()
    assert data["tier"] == "standard"

    expected_spec_keys = {
        "requirements",
        "nfr",
        "design",
        "data",
        "api",
        "adrDir",
        "threatModel",
        "observability",
        "systemTest",
        "performanceTest",
        "cutover",
        "runbook",
    }
    assert set(data["specs"].keys()) == expected_spec_keys
    assert isinstance(data["activeTasks"], list) and data["activeTasks"]

    code_sync = data["codeSync"]
    assert set(code_sync.keys()) == {
        "sourceGlobs",
        "testGlobs",
        "contractBoundaries",
        "generalCodeSeverity",
    }
    assert isinstance(code_sync["sourceGlobs"], list) and code_sync["sourceGlobs"]
    assert isinstance(code_sync["testGlobs"], list) and code_sync["testGlobs"]
    assert isinstance(code_sync["contractBoundaries"], list) and code_sync["contractBoundaries"]
    for rule in code_sync["contractBoundaries"]:
        assert isinstance(rule, dict)
        assert isinstance(rule.get("codeGlob"), str) and rule["codeGlob"]
        assert isinstance(rule.get("requiredSpecs"), list) and rule["requiredSpecs"]
        assert rule.get("severity") in ("error", "warn")
    assert isinstance(code_sync["generalCodeSeverity"], str) and code_sync["generalCodeSeverity"]


def test_harness_sdd_snippet_json_is_valid():
    data = load_json_no_duplicates(HARNESS_SNIPPET)
    assert "requireReading" in data
    rules = data["requireReading"]["rules"]
    assert isinstance(rules, list) and len(rules) >= 2
    patterns = " ".join(r.get("requiredReadPattern", "") for r in rules)
    assert "docs/requirements/" in patterns
    assert "docs/tasks/" in patterns
    assert all("src/" in r.get("target", "") for r in rules)

    assert "sddGate" in data
    assert isinstance(data["sddGate"], dict)
    assert data["sddGate"].get("enabled") is True
    assert isinstance(data["sddGate"].get("checkScript"), str)
    assert "docs/sdd.json" in data["sddGate"].get("args", [])


def test_github_actions_reference_and_frontmatter_conventions():
    workflow = GHA_WORKFLOW.read_text(encoding="utf-8")
    assert "sdd-check.py" in workflow
    assert "docs/sdd.json" in workflow
    assert "--code" in workflow
    assert "--diff origin/main" in workflow

    for skill_dir in (TASK_SKILL, INIT_SKILL):
        skill_md = (skill_dir / "SKILL.md").read_text(encoding="utf-8")
        m = FRONTMATTER.match(skill_md)
        assert m, f"{skill_dir.name}/SKILL.md にフロントマターがありません"
        fm_lines = dict(
            line.split(":", 1) for line in m.group(1).splitlines() if ":" in line
        )
        assert fm_lines["name"].strip() == skill_dir.name
        desc_raw = fm_lines["description"].strip()
        assert desc_raw.startswith('"') and desc_raw.endswith('"'), (
            f"{skill_dir.name}/SKILL.md の description は二重引用符で囲むこと"
        )

    script_source = CHECK.read_text(encoding="utf-8")
    assert "# Skill は単独でコピーして使うため、共通化しない" in script_source


# ---- クロスレビュー回帰検査 (ReDoS・区切り行・バックスラッシュ・日本語型引数・1000件DFS・分割表・スコープ・範囲省略・BOM・CI YAML) ----


def test_heading_with_2000_spaces_finishes_under_50ms_and_preserves_hash_titles(tmp_path):
    module = load_module()
    assert module.heading_text("実装順序と方針" + " " * 2000) == "実装順序と方針"
    assert module.heading_text("実装順序と方針   ##  ") == "実装順序と方針"
    assert module.heading_text("TASK-001 C#対応   ") == "TASK-001 C#対応"
    assert module.heading_text("###   ") == "###"

    padded = sample_with("## 実装順序と方針\n", "## 実装順序と方針" + " " * 2000 + "\n")
    path = tmp_path / "long_heading.md"
    path.write_text(padded, encoding="utf-8")
    t0 = time.perf_counter()
    problems = module.TaskPlan(str(path)).run()
    elapsed = time.perf_counter() - t0
    assert problems == []
    assert elapsed < 0.05, f"見出し解析が遅すぎます: {elapsed:.4f}s"


@pytest.mark.parametrize("bad_sep, expected_cols", [
    ("|---|", 1),
    ("|---|---|---|", 3),
])
def test_separator_row_column_count_mismatch_fails_once(tmp_path, bad_sep, expected_cols):
    text = sample_with("| 項目 | 内容 |\n|---|---|", f"| 項目 | 内容 |\n{bad_sep}")
    code, messages, output = run_text(tmp_path, text)
    assert code == 1, output
    matching = [
        m for m in messages
        if f"表の区切り行の列数 ({expected_cols}) が見出しの列数 (2) と一致していません" in m
    ]
    assert len(matching) == 1, output

    # ブロッカー表でも重複出力されないことを確認する
    blocker_mismatch = sample_with(
        "| 番号 | 種別 | 内容 | 確認先 | 期限 | 状態 |\n|---|---|---|---|---|---|",
        "| 番号 | 種別 | 内容 | 確認先 | 期限 | 状態 |\n|---|---|---|---|---|",
    )
    code, messages, output = run_text(tmp_path, blocker_mismatch)
    assert code == 1, output
    assert messages.count("表の区切り行の列数 (5) が見出しの列数 (6) と一致していません") == 1, output


def test_cells_consecutive_backslashes_and_table_overflow(tmp_path):
    module = load_module()
    assert module.cells(r"| A \| B | C |") == ["A | B", "C"]
    assert module.cells(r"| A \\| B | C |") == ["A \\", "B", "C"]
    assert module.cells(r"| A \\\| B | C |") == ["A \\| B", "C"]
    assert module.cells(r"| A | B \\|") == ["A", "B \\"]

    escaped_pipe = sample_with("| 版 | 1.0 |", r"| 版 | 1.0 \| 初版 |")
    code, messages, output = run_text(tmp_path, escaped_pipe)
    assert (code, messages) == (0, []), output

    escaped_backslash = sample_with("| 版 | 1.0 |", r"| 版 | 1.0 \\| 余分 |")
    code, messages, output = run_text(tmp_path, escaped_backslash)
    assert code == 1, output
    assert any("見出しの列数 (2) より多い行があります" in m for m in messages), output


def test_japanese_type_arguments_pass_while_real_placeholders_fail(tmp_path):
    safe = sample_with(
        "## タスク一覧\n",
        "\n補足: List<顧客>、Map<種別, 件数>、task_queue<予約> を扱う。\n\n## タスク一覧\n",
    )
    code, messages, output = run_text(tmp_path, safe)
    assert (code, messages) == (0, []), output

    for bad_mark in ("<サービス名>", "（<対象名>）"):
        bad = sample_with(
            "## タスク一覧\n",
            f"\n補足: {bad_mark}\n\n## タスク一覧\n",
        )
        code, messages, output = run_text(tmp_path, bad)
        assert code == 1, output
        assert any("未記入の印" in m for m in messages), output


def test_1000_linear_tasks_and_1000_node_cycle_run_without_recursion_error(tmp_path):
    module = load_module()
    header = (
        "# 実装タスク計画書: 大規模直列依存テスト\n\n"
        "| 項目 | 内容 |\n"
        "|---|---|\n"
        "| 計画名 | 大規模直列依存テスト |\n"
        "| 対象システム | テストシステム |\n"
        "| 対象スコープ | 全体 |\n"
        "| 仕様変更なし理由 | 該当なし |\n"
        "| 計画責任者 | 開発チーム |\n"
        "| 最終更新日 | 2026-12-26 |\n\n"
        "## 実装順序と方針\n\n基盤から順に実装する。\n\n"
        "## タスク一覧\n\n"
        "| タスクID | タスク名 | 対応要件・条件ID | 関連設計ID | 依存タスク | 状態 |\n"
        "|---|---|---|---|---|---|\n"
    )
    rows = []
    details = []
    for idx in range(1000):
        tid = f"TASK-{idx:03d}"
        dep = f"TASK-{idx + 1:03d}" if idx < 999 else "なし"
        rows.append(f"| {tid} | タスク{idx:03d} | REQ-001 | CMP-001 | {dep} | 未着手 |")
        details.append(
            f"### {tid} タスク{idx:03d}\n\n"
            f"変更対象: `src/m_{idx:03d}.py`\n"
            "実装内容: 処理を実装する\n"
            "検証コマンド: `pytest`\n"
            "完了条件: テストが通ること\n"
        )
    tail = (
        "\n## タスク詳細と完了条件\n\n"
        + "\n".join(details)
        + "\n## 統合検証チェック\n\n1. 全テストを実行する。\n\n"
        "## ブロッカー・未確認事項\n\nなし\n"
    )
    linear_path = tmp_path / "tasks_1000.md"
    linear_path.write_text(header + "\n".join(rows) + tail, encoding="utf-8")
    plan = module.TaskPlan(str(linear_path))
    assert plan.run() == []
    assert plan.total_tasks == 1000

    # TASK-999 -> TASK-000 で長さ 1,000 の循環を作っても RecursionError にならず検出できること
    rows[-1] = "| TASK-999 | タスク999 | REQ-001 | CMP-001 | TASK-000 | 未着手 |"
    cycle_path = tmp_path / "tasks_1000_cycle.md"
    cycle_path.write_text(header + "\n".join(rows) + tail, encoding="utf-8")
    cycle_problems = module.TaskPlan(str(cycle_path)).run()
    assert len(cycle_problems) == 1
    assert "タスクの依存関係に循環依存があります: TASK-000 → TASK-001 →" in cycle_problems[0][1]


def test_split_task_table_missing_column_is_detected_while_auxiliary_table_ignored(tmp_path):
    # 補助表 (必須列と重ならない列のみ) は無視される
    with_aux = sample_with(
        "## タスク一覧\n",
        "## タスク一覧\n\n| フェーズ区分 | 目標マイルストーン |\n|---|---|\n| Phase 1 | 基盤完了 |\n",
    )
    code, messages, output = run_text(tmp_path, with_aux)
    assert (code, messages) == (0, []), output

    # 2つ目の分割表で必須列「状態」が欠落している場合は無視せず NG を出す
    split_missing_col = sample_with(
        "| TASK-004 | 予約一覧・詳細参照とロール別スコープ制御の実装 | REQ-004, AC-004-01, AC-004-02 | CMP-001, CMP-003, TBL-001, TBL-003, API-004, API-006, ADR-0002 | TASK-003 | 進行中 |",
        "\n### 後半タスク\n\n"
        "| タスクID | タスク名 | 対応要件・条件ID | 関連設計ID | 依存タスク |\n"
        "|---|---|---|---|---|\n"
        "| TASK-004 | 予約一覧・詳細参照とロール別スコープ制御の実装 | REQ-004, AC-004-01, AC-004-02 | CMP-001, CMP-003, TBL-001, TBL-003, API-004, API-006, ADR-0002 | TASK-003 |",
    )
    code, messages, output = run_text(tmp_path, split_missing_col)
    assert code == 1, output
    assert "章「タスク一覧」の表に必須の列「状態」がありません" in messages, output


def test_scope_req_covered_by_child_ac_and_direct_ac_scope_supported(tmp_path):
    # 対象スコープ REQ-001 に対し、タスク側に REQ-001 自体が無くても AC-001-01 があれば充足と判定する
    ac_only_covers_req = (
        sample_with("| 対象スコープ | 全体 |", "| 対象スコープ | REQ-001 |")
        .replace("REQ-001, AC-001-01, AC-001-02", "AC-001-01, AC-001-02")
    )
    code, messages, output = run_text(tmp_path, ac_only_covers_req)
    assert (code, messages) == (0, []), output

    # 対象スコープに AC-001-01, AC-005-02 を直接指定できる
    direct_ac_scope = sample_with("| 対象スコープ | 全体 |", "| 対象スコープ | AC-001-01, AC-005-02 |")
    code, messages, output = run_text(tmp_path, direct_ac_scope)
    assert (code, messages) == (0, []), output

    # 直接指定した AC-005-02 が外れると (親 REQ-005 が残っていても) 割り当て漏れ NG になる
    missing_ac = direct_ac_scope.replace("REQ-005, AC-005-01, AC-005-02", "REQ-005, AC-005-01")
    code, messages, output = run_text(tmp_path, missing_ac)
    assert code == 1, output
    assert (
        "対象スコープに指定された「AC-005-02」がどのタスクの「対応要件・条件ID」にも割り当てられていません"
        in messages
    ), output


@pytest.mark.parametrize(
    "old, new, expected_fragment",
    [
        (
            "| 対象スコープ | 全体 |",
            "| 対象スコープ | REQ-001〜REQ-003 |",
            "対象スコープに範囲省略記法「REQ-001〜REQ-003」は使えません",
        ),
        (
            "REQ-001, AC-001-01, AC-001-02",
            "REQ-001〜REQ-003, AC-001-01",
            "対応要件・条件IDに範囲省略記法「REQ-001〜REQ-003」は使えません",
        ),
        (
            "REQ-002, AC-002-01, AC-002-02, AC-002-03",
            "REQ-002, AC-002-01〜03",
            "対応要件・条件IDに範囲省略記法「AC-002-01〜03」は使えません",
        ),
        (
            "CMP-001, CMP-002, TBL-001, TBL-002, API-001, API-002, ADR-0002",
            "CMP-001, CMP-002, TBL-001, TBL-002, API-001〜API-002, ADR-0002",
            "関連設計IDに範囲省略記法「API-001〜API-002」は使えません",
        ),
        (
            "| TASK-001, TASK-002 | 完了 |",
            "| TASK-001〜TASK-002 | 完了 |",
            "依存タスクに範囲省略記法「TASK-001〜TASK-002」は使えません",
        ),
    ],
)
def test_range_omission_notations_are_rejected(tmp_path, old, new, expected_fragment):
    text = sample_with(old, new)
    code, messages, output = run_text(tmp_path, text)
    assert code == 1, output
    assert any(expected_fragment in m for m in messages), output


def test_utf8_bom_file_including_table_at_line_one_passes(tmp_path):
    bom_path = tmp_path / "tasks-bom.md"
    bom_path.write_bytes(b"\xef\xbb\xbf" + SAMPLE.read_bytes())
    code, messages, output = run(bom_path)
    assert (code, messages) == (0, []), output

    no_h1 = "\n".join(sample_text().splitlines()[2:]) + "\n"
    bom_table_first = tmp_path / "tasks-table-first-bom.md"
    bom_table_first.write_bytes(b"\xef\xbb\xbf" + no_h1.encode("utf-8"))
    code, messages, output = run(bom_table_first)
    assert (code, messages) == (0, []), output


def test_github_actions_python_snippet_handles_str_list_and_none_specs(tmp_path):
    workflow_text = GHA_WORKFLOW.read_text(encoding="utf-8")
    m = re.search(r"python3 - <<'PY'\n(.*?)\n[ \t]*PY\b", workflow_text, flags=re.DOTALL)
    assert m, "github-actions-sdd.yml から Python スニペットを抽出できません"
    import textwrap
    snippet = textwrap.dedent(m.group(1))

    docs_dir = tmp_path / "docs"
    docs_dir.mkdir(parents=True)
    req_sample = PLUGIN / "skills" / "req-writer" / "samples" / "booking-req-sample.md"
    design_sample = PLUGIN / "skills" / "design-writer" / "samples" / "booking-design-light-sample.md"
    req_a = docs_dir / "req-a.md"
    req_b = docs_dir / "req-b.md"
    req_a.write_bytes(req_sample.read_bytes())
    req_b.write_bytes(req_sample.read_bytes())

    # 1. specs の値が配列 (複数ファイル)・単一文字列・None 混在、かつ activeTasks も配列で全件 PASS
    manifest_path = docs_dir / "sdd.json"
    manifest_path.write_text(
        json.dumps(
            {
                "version": 1,
                "system": "備品予約サービス (架空)",
                "tier": "lite",
                "specs": {
                    "requirements": ["docs/req-a.md", "docs/req-b.md"],
                    "design": str(design_sample),
                    "data": None,
                    "threatModel": None,
                },
                "activeTasks": [str(SAMPLE)],
            }
        ),
        encoding="utf-8",
    )
    env = {**os.environ, "SDD_SKILLS_DIR": str(PLUGIN / "skills"), "PYTHONIOENCODING": "utf-8"}
    res_ok = subprocess.run(
        [sys.executable, "-c", snippet],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    assert res_ok.returncode == 0, res_ok.stdout + res_ok.stderr

    # 2. activeTasks が空配列 [] (完了後アーカイブ状態) でもクラッシュせず PASS
    manifest_Data = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest_Data["activeTasks"] = []
    manifest_path.write_text(json.dumps(manifest_Data), encoding="utf-8")
    res_empty_tasks = subprocess.run(
        [sys.executable, "-c", snippet],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    assert res_empty_tasks.returncode == 0, res_empty_tasks.stdout + res_empty_tasks.stderr

    # 3. 配列の 2 要素目に違反ファイルがある場合は見逃さず終了コード 1 を返す
    req_b.write_bytes((TESTS / "fixtures" / "req-bad.md").read_bytes())
    res_ng = subprocess.run(
        [sys.executable, "-c", snippet],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    assert res_ng.returncode == 1, res_ng.stdout + res_ng.stderr


def test_sdd_init_and_task_planner_docs_consistency():
    sdd_json = load_json_no_duplicates(SDD_JSON_TEMPLATE)
    assert sdd_json["specs"]["requirements"] == "docs/requirements/req-<system>.md"

    init_md = (INIT_SKILL / "SKILL.md").read_text(encoding="utf-8")
    assert "EARS 指針の `REQ-*`" in init_md
    assert "Given/When/Then 形式の `AC-*`" in init_md
    assert "EARS 形式の `AC-*`" not in init_md
    assert "activeTasks: []" in init_md
    assert "--allow-spec-unchanged" in init_md
    assert ".agents/skills/" in init_md

    task_md = (TASK_SKILL / "SKILL.md").read_text(encoding="utf-8")
    assert "docs/tasks/archive/" in task_md
    assert "<skill>/scripts/task-check.py" in task_md
    assert "plugins/sdd/skills/task-planner/scripts/" not in task_md
