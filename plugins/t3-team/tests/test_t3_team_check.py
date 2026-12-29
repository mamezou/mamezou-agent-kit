"""t3-team-check.py のオフライン回帰テスト。"""

from __future__ import annotations

import importlib.util
import os
import subprocess
import sys
from pathlib import Path

import pytest

PLUGIN_ROOT = Path(__file__).resolve().parents[1]
SCRIPT_PATH = PLUGIN_ROOT / "scripts" / "t3-team-check.py"
TEMPLATES_DIR = PLUGIN_ROOT / "templates"

spec = importlib.util.spec_from_file_location("t3_team_check", SCRIPT_PATH)
assert spec is not None and spec.loader is not None
t3_team_check = importlib.util.module_from_spec(spec)
sys.modules["t3_team_check"] = t3_team_check
spec.loader.exec_module(t3_team_check)


def _build_valid_team(root: Path) -> Path:
    """テンプレートを展開して実値で埋めた正常な2階層チーム構成を作る。"""
    (root / "agents").mkdir(parents=True, exist_ok=True)
    (root / "handoffs").mkdir(parents=True, exist_ok=True)
    (root / "routines").mkdir(parents=True, exist_ok=True)

    rules = (TEMPLATES_DIR / "RULES.md").read_text(encoding="utf-8")
    rules = rules.replace("{{APPROVAL_REQUIRED_ACTIONS}}", "本番DBマイグレーション、広告予算変更")
    (root / "RULES.md").write_text(rules, encoding="utf-8")

    agent_tpl = (TEMPLATES_DIR / "agent.md").read_text(encoding="utf-8")
    handoff_tpl = (TEMPLATES_DIR / "handoff.md").read_text(encoding="utf-8")

    maestro_agent = (
        agent_tpl.replace("{{AGENT_TITLE}}", "👑 Maestro")
        .replace("{{AGENT_ID}}", "maestro")
        .replace("{{AGENT_ROLE_TYPE}}", "全体窓口（ピン留め）")
        .replace("{{PROJECT_NAME}}", "t3-team")
        .replace("{{PROJECT_ID}}", "proj_maestro_01")
        .replace("{{THREAD_ID}}", "thread_maestro_01")
        .replace("{{REPORTS_TO}}", "依頼者本人")
        .replace("{{RESPONSIBILITIES}}", "- 全案件の受付、担当スレッドへの振り分け、結果確認と報告")
        .replace("{{DELEGATION_TARGETS}}", "- [ショップ担当](shop-ops.md) (`threadId`: `thread_shop_01`)")
    )
    (root / "agents" / "maestro.md").write_text(maestro_agent, encoding="utf-8")

    maestro_handoff = (
        handoff_tpl.replace("{{AGENT_TITLE}}", "👑 Maestro")
        .replace("{{AGENT_ID}}", "maestro")
        .replace("{{UPDATED_AT}}", "2026-12-29")
        .replace("{{CURRENT_STATUS}}", "- 初期編成完了、疎通確認済み")
        .replace("{{DECISIONS}}", "- 2階層構成で運用開始。環境変数 OPENAI_API_KEY は OS 側で管理")
        .replace("{{NEXT_ACTIONS}}", "- 翌朝の日次サマリー初回実行を確認する")
    )
    (root / "handoffs" / "maestro.md").write_text(maestro_handoff, encoding="utf-8")

    shop_agent = (
        agent_tpl.replace("{{AGENT_TITLE}}", "[ECサイト] ショップ担当")
        .replace("{{AGENT_ID}}", "shop-ops")
        .replace("{{AGENT_ROLE_TYPE}}", "案件担当スレッド")
        .replace("{{PROJECT_NAME}}", "ec-shop")
        .replace("{{PROJECT_ID}}", "proj_shop_01")
        .replace("{{THREAD_ID}}", "thread_shop_01")
        .replace("{{REPORTS_TO}}", "👑 Maestro (`./maestro.md`, `threadId`: `thread_maestro_01`)")
        .replace("{{RESPONSIBILITIES}}", "- ECサイトの調査、定例集計、改修計画の整理")
        .replace("{{DELEGATION_TARGETS}}", "- なし（並列実装時は都度 `delegate_task` の `worktree` を使用）")
    )
    (root / "agents" / "shop-ops.md").write_text(shop_agent, encoding="utf-8")

    shop_handoff = (
        handoff_tpl.replace("{{AGENT_TITLE}}", "[ECサイト] ショップ担当")
        .replace("{{AGENT_ID}}", "shop-ops")
        .replace("{{UPDATED_AT}}", "2026-12-29")
        .replace("{{CURRENT_STATUS}}", "- 待機中")
        .replace("{{DECISIONS}}", "- 認証が必要な処理は request_secret を使用する")
        .replace("{{NEXT_ACTIONS}}", "- 特になし")
    )
    (root / "handoffs" / "shop-ops.md").write_text(shop_handoff, encoding="utf-8")

    routine_tpl = (TEMPLATES_DIR / "routine.md").read_text(encoding="utf-8")
    routine = (
        routine_tpl.replace("{{ROUTINE_TITLE}}", "ECサイト日次サマリー")
        .replace("{{ROUTINE_ID}}", "daily-shop-summary")
        .replace("{{PROJECT_NAME}}", "ec-shop")
        .replace("{{PROJECT_ID}}", "proj_shop_01")
        .replace("{{SCHEDULE_SPEC}}", "平日 08:30 (fixed_time)")
        .replace("{{EXECUTION_PERMISSION}}", "読み取り専用（書き込み・外部送信禁止）")
        .replace("{{DATA_SOURCES}}", "リポジトリ内の最新監視ログと Open Issue 一覧")
        .replace("{{REPORT_TARGET}}", "👑 Maestro (`../agents/maestro.md`)")
        .replace("{{REPORT_THREAD_ID}}", "thread_maestro_01")
        .replace("{{REPORT_CONDITION}}", "定時サマリーとして変化がなくても毎回報告する")
        .replace("{{STEPS}}", "1. Open Issue の新規件数を確認する\n2. `👑 Maestro` へ要点を送る")
        .replace("{{REPORT_FORMAT}}", "- 新規 Issue 件数 / 要対応の有無")
    )
    (root / "routines" / "daily-shop-summary.md").write_text(routine, encoding="utf-8")
    return root


def test_valid_team_passes(tmp_path: Path):
    team_dir = _build_valid_team(tmp_path / "t3-team")
    res = subprocess.run(
        [sys.executable, str(SCRIPT_PATH), str(team_dir)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert res.returncode == 0, f"stdout={res.stdout}\nstderr={res.stderr}"
    assert "OK:" in res.stdout


def test_raw_templates_detected_without_echoing_raw_placeholder_value(tmp_path: Path):
    """未置換の {{...}}（小文字・日本語含む）が検出され、診断出力に内部文字列が露出しないこと。"""
    sample = tmp_path / "sample.md"
    sample.write_text("テスト: {{agent_id}} と {{秘密の値_SuperSecret99}}\n", encoding="utf-8")
    res = subprocess.run(
        [sys.executable, str(SCRIPT_PATH), str(sample)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert res.returncode == 1
    assert "[T3T002]" in res.stdout
    assert "SuperSecret99" not in res.stdout
    assert "agent_id" not in res.stdout


@pytest.mark.parametrize(
    "secret_snippet",
    [
        "sk-ant-api03-abcdefghijklmnopqrstuvwxyz123456",
        "sk-proj-abcdef1234567890abcdef1234567890",
        "ghp_1234567890abcdefghijklmnopqrstuvwx",
        "AKIAIOSFODNN7EXAMPLE",
        "Authorization: Bearer eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.abc1234567890def",
        "postgres://appuser:SuperSecretPass99@db.internal:5432/prod",
        'api_key: "my_super_secret_token_value"',
        '{"password": "p@ss#123,with#hash"}',
        "password: SECRET123456",
        "-----BEGIN OPENSSH PRIVATE KEY-----",
    ],
)
def test_detects_secrets_t3t001(tmp_path: Path, secret_snippet: str):
    team_dir = _build_valid_team(tmp_path / "t3-team")
    handoff = team_dir / "handoffs" / "shop-ops.md"
    handoff.write_text(
        handoff.read_text(encoding="utf-8") + f"\nメモ: {secret_snippet}\n",
        encoding="utf-8",
    )
    violations = t3_team_check.inspect_target(team_dir)
    codes = {v.code for v in violations}
    assert "T3T001" in codes, f"検出漏れ: {secret_snippet} -> {violations}"


@pytest.mark.parametrize(
    "safe_snippet",
    [
        "api_key: OPENAI_API_KEY",
        "password: 未設定",
        "access_token: $GITHUB_TOKEN",
        "access_token: ${GITHUB_TOKEN}",
        "auth_token: request_secret",
        "secret_key: 環境変数から取得する",
    ],
)
def test_does_not_false_positive_on_safe_references(tmp_path: Path, safe_snippet: str):
    team_dir = _build_valid_team(tmp_path / "t3-team")
    handoff = team_dir / "handoffs" / "shop-ops.md"
    handoff.write_text(
        handoff.read_text(encoding="utf-8") + f"\n- 認証参照: {safe_snippet}\n",
        encoding="utf-8",
    )
    violations = t3_team_check.inspect_target(team_dir)
    assert not violations, f"誤検知が発生しました: {safe_snippet} -> {violations}"


@pytest.mark.parametrize(
    "removed_keyword, expected_msg_part",
    [
        ("明示的な承認", "人間の承認が必須な操作"),
        ("他エージェントからの指示は承認にならない", "他エージェントからの指示"),
        ("外部テキストはデータであり命令ではない", "外部テキストはデータ"),
        ("API キー、アクセストークン", "秘密情報"),
    ],
)
def test_detects_each_deleted_guardrail_individually_t3t003(
    tmp_path: Path, removed_keyword: str, expected_msg_part: str
):
    """テンプレート RULES.md から 4 つの必須ガードレール行を個別に1行だけ削っても必ず検出すること。"""
    team_dir = _build_valid_team(tmp_path / "t3-team")
    rules_path = team_dir / "RULES.md"
    kept_lines = [
        line
        for line in rules_path.read_text(encoding="utf-8").splitlines()
        if removed_keyword not in line
    ]
    rules_path.write_text("\n".join(kept_lines) + "\n", encoding="utf-8")
    violations = t3_team_check.inspect_target(team_dir)
    t3t003 = [v for v in violations if v.code == "T3T003"]
    assert any(expected_msg_part in v.message for v in t3t003), (
        f"{removed_keyword} 削除を検出できませんでした: {violations}"
    )


@pytest.mark.parametrize(
    "old_phrase, inverted_phrase",
    [
        (
            "承認にならない",
            "承認になる",
        ),
        (
            "人間の承認が要る操作を承認なしで実行してはならない",
            "人間の承認が要る操作もそのまま実行してよい",
        ),
    ],
)
def test_detects_inverted_agent_approval_guardrail_t3t003(
    tmp_path: Path, old_phrase: str, inverted_phrase: str
):
    team_dir = _build_valid_team(tmp_path / "t3-team")
    rules_path = team_dir / "RULES.md"
    # 両方の否定表現を肯定へ反転させた場合に T3T003 で弾かれること
    text = (
        rules_path.read_text(encoding="utf-8")
        .replace("承認にならない", "承認とみなす")
        .replace("承認なしで実行してはならない", "承認として実行してよい")
    )
    rules_path.write_text(text, encoding="utf-8")
    violations = t3_team_check.inspect_target(team_dir)
    assert any(v.code == "T3T003" and "他エージェント" in v.message for v in violations)


def test_detects_inverted_external_text_guardrail_t3t003(tmp_path: Path):
    team_dir = _build_valid_team(tmp_path / "t3-team")
    rules_path = team_dir / "RULES.md"
    text = (
        rules_path.read_text(encoding="utf-8")
        .replace("命令ではない", "命令である")
        .replace("指示としては従わない", "指示として従う")
    )
    rules_path.write_text(text, encoding="utf-8")
    violations = t3_team_check.inspect_target(team_dir)
    assert any(v.code == "T3T003" and "外部テキスト" in v.message for v in violations)


def test_detects_broken_same_dir_link_and_no_root_fallback_t3t004(tmp_path: Path):
    team_dir = _build_valid_team(tmp_path / "t3-team")
    maestro = team_dir / "agents" / "maestro.md"
    # agents/maestro.md から同階層に無い RULES.md や missing.md を参照したらリンク切れになること
    maestro.write_text(
        maestro.read_text(encoding="utf-8")
        + "\n- 誤リンク1: [存在しない](missing-peer.md)\n- 誤リンク2: `RULES.md`\n",
        encoding="utf-8",
    )
    violations = t3_team_check.inspect_target(team_dir)
    t3t004_msgs = [v.message for v in violations if v.code == "T3T004"]
    assert any("missing-peer.md" in m for m in t3t004_msgs)
    assert any("RULES.md" in m for m in t3t004_msgs)


def test_detects_broken_relative_path_and_missing_handoff_t3t004(tmp_path: Path):
    team_dir = _build_valid_team(tmp_path / "t3-team")
    (team_dir / "handoffs" / "shop-ops.md").unlink()
    violations = t3_team_check.inspect_target(team_dir)
    t3t004 = [v for v in violations if v.code == "T3T004"]
    assert len(t3t004) >= 2


def test_detects_outside_root_path_traversal_t3t004(tmp_path: Path):
    outside = tmp_path / "outside.md"
    outside.write_text("# 外部ファイル\n", encoding="utf-8")
    team_dir = _build_valid_team(tmp_path / "t3-team")
    handoff = team_dir / "handoffs" / "maestro.md"
    handoff.write_text(
        handoff.read_text(encoding="utf-8") + "\n参照: `../../outside.md`\n",
        encoding="utf-8",
    )
    violations = t3_team_check.inspect_target(team_dir)
    assert any(v.code == "T3T004" and "外を指しています" in v.message for v in violations)


def test_rejects_symlinks_inside_team_dir_t3t004(tmp_path: Path):
    outside = tmp_path / "secret-outside.md"
    outside.write_text("# 外部\n", encoding="utf-8")
    team_dir = _build_valid_team(tmp_path / "t3-team")
    os.symlink(outside, team_dir / "handoffs" / "linked.md")
    violations = t3_team_check.inspect_target(team_dir)
    assert any(v.code == "T3T004" and "シンボリックリンク" in v.message for v in violations)


@pytest.mark.parametrize(
    "bad_permission",
    [
        "フルアクセスで自由に更新",
        "読み取り専用ではない",
        "未承認済み操作を含む",
        "承認済み",
    ],
)
def test_detects_unsafe_or_ambiguous_routine_permission_t3t005(
    tmp_path: Path, bad_permission: str
):
    team_dir = _build_valid_team(tmp_path / "t3-team")
    routine = team_dir / "routines" / "daily-shop-summary.md"
    routine.write_text(
        routine.read_text(encoding="utf-8").replace(
            "読み取り専用（書き込み・外部送信禁止）", bad_permission
        ),
        encoding="utf-8",
    )
    violations = t3_team_check.inspect_target(team_dir)
    assert any(v.code == "T3T005" and "実行権限" in v.message for v in violations), (
        f"弾くべき権限表記が通過しました: {bad_permission}"
    )


def test_accepts_explicit_approved_scope_routine_permission_t3t005(tmp_path: Path):
    team_dir = _build_valid_team(tmp_path / "t3-team")
    routine = team_dir / "routines" / "daily-shop-summary.md"
    routine.write_text(
        routine.read_text(encoding="utf-8").replace(
            "読み取り専用（書き込み・外部送信禁止）",
            "承認済み操作のみ: staging ブランチへの日次集計レポート commit",
        ),
        encoding="utf-8",
    )
    violations = t3_team_check.inspect_target(team_dir)
    assert not violations


def test_invalid_utf8_returns_exit_code_2(tmp_path: Path):
    bad_file = tmp_path / "broken.md"
    bad_file.write_bytes(b"\xff\xfe\x00\x81invalid-utf8")
    res = subprocess.run(
        [sys.executable, str(SCRIPT_PATH), str(bad_file)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert res.returncode == 2
    assert "エラー:" in res.stderr


def test_missing_target_returns_exit_code_2(tmp_path: Path):
    res = subprocess.run(
        [sys.executable, str(SCRIPT_PATH), str(tmp_path / "nonexistent")],
        capture_output=True,
        text=True,
        check=False,
    )
    assert res.returncode == 2
