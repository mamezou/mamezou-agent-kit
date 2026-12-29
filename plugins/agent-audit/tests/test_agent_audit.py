"""agent-audit プラグイン同梱スクリプトの回帰テスト。

実行: python3 -m pytest plugins/agent-audit/tests
"""

from __future__ import annotations

import importlib.util
import json
import os
import time
from pathlib import Path

import pytest


PLUGIN_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = PLUGIN_ROOT / "skills" / "agent-env-audit" / "scripts"


def _load_module(script_name: str, module_name: str):
    spec = importlib.util.spec_from_file_location(module_name, SCRIPTS_DIR / script_name)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


collector = _load_module("collect-agent-env.py", "collect_agent_env")
checker = _load_module("audit-report-check.py", "audit_report_check")


def test_collect_environment_masks_home_and_skips_sensitive_files(tmp_path: Path):
    # Claude Code 設定 (cleanupPeriodDays=30 -> 目標180日未満)
    claude_dir = tmp_path / ".claude"
    claude_dir.mkdir()
    (claude_dir / "settings.json").write_text(
        json.dumps({"cleanupPeriodDays": 30, "apiKey": "sk-secret-do-not-expose"}),
        encoding="utf-8",
    )
    (claude_dir / ".credentials.json").write_text('{"token":"top-secret"}', encoding="utf-8")
    hist = claude_dir / "history.jsonl"
    hist.write_text('{"msg":"hi"}\n', encoding="utf-8")

    # Codex 設定 (history.persistence 設定)
    codex_dir = tmp_path / ".codex"
    codex_dir.mkdir()
    (codex_dir / "config.toml").write_text(
        "[history]\nmax_days = 200\napi_key = \"secret-value\"\n",
        encoding="utf-8",
    )

    # Antigravity 履歴 (2ファイルで期間差を作る)
    agy_brain = tmp_path / ".gemini" / "antigravity-cli" / "brain" / "conv-1"
    agy_brain.mkdir(parents=True)
    f1 = agy_brain / "old.md"
    f2 = agy_brain / "new.md"
    f1.write_text("old", encoding="utf-8")
    f2.write_text("new", encoding="utf-8")
    now = time.time()
    os.utime(f1, (now - 10 * 86400, now - 10 * 86400))
    os.utime(f2, (now, now))

    report = collector.collect_environment(tmp_path, mask_home=True, target_days=180)
    agents = {a["id"]: a for a in report["agents"]}

    # Claude Code: cleanupPeriodDays=30 が検出され、apiKey は出力されない
    claude = agents["claude-code"]
    assert claude["detected"] is True
    assert claude["retention_assessment"].startswith("below_target")
    settings_entry = next(c for c in claude["configs"] if c["path"].endswith("settings.json"))
    assert settings_entry["path"] == "~/.claude/settings.json"
    assert settings_entry["retention_settings"] == {"cleanupPeriodDays": 30}
    serialized = json.dumps(report, ensure_ascii=False)
    assert "sk-secret-do-not-expose" not in serialized
    assert "top-secret" not in serialized
    assert str(tmp_path) not in serialized

    # Codex: max_days=200 >= 180 で ok_configured、api_key は除外
    codex = agents["codex"]
    assert codex["detected"] is True
    assert codex["retention_assessment"].startswith("ok_configured")
    assert "secret-value" not in serialized

    # Antigravity: 観測期間 約10日
    agy = agents["antigravity"]
    assert agy["detected"] is True
    assert any(h["span_days"] == pytest.approx(10.0, abs=0.2) for h in agy["histories"])

    # Markdown レンダリングがエラーなく生成される
    md = collector.render_markdown(report)
    assert "Claude Code" in md
    assert "Google Antigravity" in md
    assert str(tmp_path) not in md


def test_audit_report_check_accepts_valid_report():
    valid = """# 環境棚卸しレポート

## 環境情報
- OS: Linux

## 確認済み範囲と未確認事項
- 確認済み: `~/.claude/`, `~/.gemini/`
- 未確認: クラウド側課金詳細

## トラック別棚卸しサマリー
| 項目 | 優先度 |
|---|---|
| 履歴保持期間 | High |

## 承認後に実行すべきアクション TOP 5
1. `~/.claude/settings.json` の `cleanupPeriodDays` を 180 に変更（承認待ち）
"""
    assert checker.check_report(valid) == []


def test_audit_report_check_rejects_missing_sections_secrets_and_abs_paths():
    bad = """# 簡易メモ

## 環境情報
- パス: /home/alice/.claude/settings.json
- キー: sk-ant-1234567890abcdefghij
"""
    violations = checker.check_report(bad)
    assert any("秘密情報パターン" in v for v in violations)
    assert any("ローカル絶対パス" in v for v in violations)
    assert any("確認済み範囲と未確認事項" in v for v in violations)
    assert any("承認ゲート・次アクション" in v for v in violations)
