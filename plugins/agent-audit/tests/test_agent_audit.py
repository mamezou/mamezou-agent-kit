"""agent-audit プラグイン同梱スクリプトの回帰テスト。

実行: python3 -m pytest plugins/agent-audit/tests
"""

from __future__ import annotations

import importlib.util
import json
import os
import stat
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


# ---------------------------------------------------------------------------
# collect-agent-env.py の回帰テスト
# ---------------------------------------------------------------------------


def test_sensitive_files_and_symlinks_are_never_read(tmp_path: Path, monkeypatch):
    """B1: hosts.json / ~/.copilot/config.json / 認証ファイルへの symlink は read_text 自体を呼ばない。"""
    copilot_dir = tmp_path / ".copilot"
    copilot_dir.mkdir()
    copilot_cfg = copilot_dir / "config.json"
    copilot_cfg.write_text('{"oauth_token": "gho_supersecret1234567890"}', encoding="utf-8")

    gh_dir = tmp_path / ".config" / "github-copilot"
    gh_dir.mkdir(parents=True)
    hosts = gh_dir / "hosts.json"
    hosts.write_text('{"github.com": {"oauth_token": "ghu_secret9876543210"}}', encoding="utf-8")
    apps = gh_dir / "apps.json"
    apps.write_text('{"app": {"oauth_token": "ghu_appsecret9876543210"}}', encoding="utf-8")

    # 設定ファイルが機密ファイルへの symlink (名前が一致するもの・フルパスが機密指定のもの両方) でも読まない
    secret_target = tmp_path / "my_oauth_credentials.json"
    secret_target.write_text('{"secret": "symlink-secret-value"}', encoding="utf-8")
    claude_dir = tmp_path / ".claude"
    claude_dir.mkdir()
    (claude_dir / "settings.json").symlink_to(secret_target)

    codex_dir = tmp_path / ".codex"
    codex_dir.mkdir()
    (codex_dir / "config.json").symlink_to(copilot_cfg)

    read_paths: list[Path] = []
    orig_read_text = Path.read_text

    def spy_read_text(self: Path, *args, **kwargs):
        read_paths.append(self)
        return orig_read_text(self, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", spy_read_text)

    report = collector.collect_environment(tmp_path, mask_home=True, target_days=180)
    serialized = json.dumps(report, ensure_ascii=False)

    assert copilot_cfg not in read_paths
    assert hosts not in read_paths
    assert apps not in read_paths
    assert (claude_dir / "settings.json") not in read_paths
    assert (codex_dir / "config.json") not in read_paths
    assert "gho_supersecret" not in serialized
    assert "ghu_secret" not in serialized
    assert "symlink-secret-value" not in serialized

    agents = {a["id"]: a for a in report["agents"]}
    for c in agents["github-copilot"]["configs"]:
        assert c["status"] == "skipped_sensitive"
    assert agents["claude-code"]["configs"][0]["status"] == "skipped_sensitive"
    assert agents["codex"]["configs"][0]["status"] == "skipped_sensitive"


def test_retention_days_strict_evaluation_and_no_non_day_false_pass(tmp_path: Path):
    """B2 & M2 & M3: 日数以外の値(max_bytes等)で合格せず、複数日数時は最小値、env/mcpServers は無視。"""
    # Codex: max_bytes = 104_857_600 だけでは ok_configured にならない
    codex_dir = tmp_path / ".codex"
    codex_dir.mkdir()
    (codex_dir / "config.toml").write_text(
        '[history] # inline comment\npersistence = "save-all"\nmax_bytes = 104_857_600\n'
        '[env]\nHISTORY_DB_URL = "postgres://u:pw@host/db"\n',
        encoding="utf-8",
    )
    (codex_dir / "history.jsonl").write_text('{"a":1}\n', encoding="utf-8")

    # Claude: settings.json=30 と settings.local.json=365 が併存 -> 最小値30で below_target
    claude_dir = tmp_path / ".claude"
    claude_dir.mkdir()
    (claude_dir / "settings.json").write_text(
        json.dumps(
            {
                "cleanupPeriodDays": 30,
                "env": {"HISTORY_DB_URL": "postgres://user:superpw@db/prod"},
                "mcpServers": {"s": {"env": {"historyToken": "tok-leak"}}},
            }
        ),
        encoding="utf-8",
    )
    (claude_dir / "settings.local.json").write_text(
        json.dumps({"cleanupPeriodDays": 365}), encoding="utf-8"
    )

    # Gemini CLI: general.sessionRetention.maxAge = "30d" -> below_target
    gemini_dir = tmp_path / ".gemini"
    gemini_dir.mkdir()
    (gemini_dir / "settings.json").write_text(
        json.dumps({"general": {"sessionRetention": {"enabled": True, "maxAge": "30d", "maxCount": 1000}}}),
        encoding="utf-8",
    )

    report = collector.collect_environment(tmp_path, mask_home=True, target_days=180)
    serialized = json.dumps(report, ensure_ascii=False)
    agents = {a["id"]: a for a in report["agents"]}

    # B2: max_bytes や maxCount で ok_configured にならない
    assert not agents["codex"]["retention_assessment"].startswith("ok_configured")
    assert agents["claude-code"]["retention_assessment"].startswith("below_target")
    assert agents["gemini-cli"]["retention_assessment"].startswith("below_target")

    # M3: env / mcpServers の接続文字列や秘密値は一切抽出されない
    assert "superpw" not in serialized
    assert "postgres://" not in serialized
    assert "tok-leak" not in serialized


def test_gemini_cli_duration_ok_and_disabled_and_no_false_detection(tmp_path: Path):
    """M2 & m6: ~/.gemini のみ(Antigravity専用)で Gemini CLI を誤検出せず、maxAge=200d や enabled=false を正しく判定。"""
    # Antigravity のみの環境
    agy_cfg = tmp_path / ".gemini" / "config"
    agy_cfg.mkdir(parents=True)
    (agy_cfg / "config.json").write_text("{}", encoding="utf-8")

    report1 = collector.collect_environment(tmp_path, mask_home=True, target_days=180)
    agents1 = {a["id"]: a for a in report1["agents"]}
    assert agents1["antigravity"]["detected"] is True
    assert agents1["gemini-cli"]["detected"] is False

    # Gemini CLI 設定 (maxAge = "26w" -> 182d >= 180d)
    (tmp_path / ".gemini" / "settings.json").write_text(
        json.dumps({"general": {"sessionRetention": {"enabled": True, "maxAge": "26w"}}}),
        encoding="utf-8",
    )
    report2 = collector.collect_environment(tmp_path, mask_home=True, target_days=180)
    agents2 = {a["id"]: a for a in report2["agents"]}
    assert agents2["gemini-cli"]["detected"] is True
    assert agents2["gemini-cli"]["retention_assessment"].startswith("ok_configured")

    # enabled=false の場合
    (tmp_path / ".gemini" / "settings.json").write_text(
        json.dumps({"general": {"sessionRetention": {"enabled": False, "maxAge": "7d"}}}),
        encoding="utf-8",
    )
    report3 = collector.collect_environment(tmp_path, mask_home=True, target_days=180)
    agents3 = {a["id"]: a for a in report3["agents"]}
    assert agents3["gemini-cli"]["retention_assessment"].startswith("auto_cleanup_disabled_in_config")


def test_jsonc_bom_and_broken_json_handling(tmp_path: Path):
    """m4 & m5: BOM付き JSON、JSONC (opencode.jsonc)、壊れた JSON を正しく処理。"""
    oc_dir = tmp_path / ".config" / "opencode"
    oc_dir.mkdir(parents=True)
    (oc_dir / "opencode.jsonc").write_text(
        "\ufeff{\n  // comment with http://example.com\n  /* block */\n  \"retentionDays\": 200,\n}\n",
        encoding="utf-8",
    )

    claude_dir = tmp_path / ".claude"
    claude_dir.mkdir()
    (claude_dir / "settings.json").write_text("{broken json", encoding="utf-8")

    report = collector.collect_environment(tmp_path, mask_home=True, target_days=180)
    agents = {a["id"]: a for a in report["agents"]}
    assert agents["opencode"]["retention_assessment"].startswith("ok_configured")
    assert agents["claude-code"]["configs"][0]["status"].startswith("parse_error")


def test_truncation_is_explicitly_shown_in_summary_and_assessment(tmp_path: Path):
    """M5: max_files で打ち切られた場合、一覧表と判定に上限到達・下限値が明示される。"""
    brain = tmp_path / ".gemini" / "antigravity-cli" / "brain" / "c1"
    brain.mkdir(parents=True)
    now = time.time()
    for i in range(5):
        p = brain / f"f{i}.md"
        p.write_text("x", encoding="utf-8")
        os.utime(p, (now - i * 86400, now - i * 86400))

    report = collector.collect_environment(tmp_path, mask_home=True, target_days=180, max_files=2)
    agents = {a["id"]: a for a in report["agents"]}
    assert "truncated_lower_bound" in agents["antigravity"]["retention_assessment"]

    md = collector.render_markdown(report)
    assert "2+" in md
    assert "上限到達・下限値" in md


def test_permission_error_does_not_crash_collection(tmp_path: Path):
    """M4: 読取権限のないディレクトリがあっても全体が落ちず errors を数える。"""
    if os.name == "nt" or os.geteuid() == 0:
        pytest.skip("POSIX 非 root 環境のみで権限エラーを検証")

    locked_dir = tmp_path / ".claude" / "projects" / "locked"
    locked_dir.mkdir(parents=True)
    (locked_dir / "a.jsonl").write_text("{}\n", encoding="utf-8")
    locked_dir.chmod(0)
    try:
        report = collector.collect_environment(tmp_path, mask_home=True, target_days=180)
        agents = {a["id"]: a for a in report["agents"]}
        proj = next(h for h in agents["claude-code"]["histories"] if h["path"].endswith("/projects"))
        assert proj["errors"] >= 1
    finally:
        locked_dir.chmod(stat.S_IRWXU)


def test_os_specific_cursor_history_paths(tmp_path: Path):
    """m6: Windows AppData および macOS Application Support 配下の Cursor 履歴を集計する。"""
    # Windows AppData
    appdata = tmp_path / "AppData" / "Roaming"
    ws = appdata / "Cursor" / "User" / "workspaceStorage" / "w1"
    ws.mkdir(parents=True)
    (ws / "state.vscdb").write_text("db", encoding="utf-8")

    # macOS Library
    mac_ws = tmp_path / "Library" / "Application Support" / "Cursor" / "User" / "globalStorage"
    mac_ws.mkdir(parents=True)
    (mac_ws / "state.vscdb").write_text("db2", encoding="utf-8")

    report = collector.collect_environment(tmp_path, mask_home=True, appdata=appdata)
    agents = {a["id"]: a for a in report["agents"]}
    assert agents["cursor"]["detected"] is True
    assert sum(h["file_count"] for h in agents["cursor"]["histories"]) >= 2


def test_toml_inline_table_and_invalid_table_override(tmp_path: Path):
    """Minor 3: TOML インラインテーブル抽出と不正 TOML でのクラッシュ防止。"""
    codex_dir = tmp_path / ".codex"
    codex_dir.mkdir()
    (codex_dir / "config.toml").write_text("history = { max_days = 30 }\n", encoding="utf-8")
    report = collector.collect_environment(tmp_path, mask_home=True, target_days=180)
    agents = {a["id"]: a for a in report["agents"]}
    assert agents["codex"]["retention_assessment"].startswith("below_target")

    # 不正 TOML (スカラーをテーブル上書き) でも AttributeError で落ちずに parse_error
    (codex_dir / "config.toml").write_text("a = 1\n[a.b]\nc = 2\n", encoding="utf-8")
    report2 = collector.collect_environment(tmp_path, mask_home=True, target_days=180)
    agents2 = {a["id"]: a for a in report2["agents"]}
    assert agents2["codex"]["configs"][0]["status"].startswith("parse_error")
    assert "config_error" in agents2["codex"]["retention_assessment"]


def test_collector_main_exit_codes_and_json_output(tmp_path: Path, capsys):
    """M7 & Minor 5: main() の --json / --markdown / 不正 --root (exit 2) を検証。"""
    rc_ok = collector.main(["--root", str(tmp_path), "--json"])
    assert rc_ok == 0
    parsed = json.loads(capsys.readouterr().out)
    assert parsed["target_retention_days"] == 180

    rc_md = collector.main(["--root", str(tmp_path), "--markdown"])
    assert rc_md == 0
    assert "# AI エージェント環境 機械収集サマリー" in capsys.readouterr().out

    rc_missing = collector.main(["--root", str(tmp_path / "nonexistent")])
    assert rc_missing == 2


# ---------------------------------------------------------------------------
# audit-report-check.py の回帰テスト
# ---------------------------------------------------------------------------


def test_audit_report_check_accepts_valid_report_and_ignores_benign_patterns():
    """m3 & Minor 4: 正常レポート・URL内パス・数値ID API・sk-learn・CLIフラグ・行頭インラインコードは誤検知しない。"""
    valid = """# 環境棚卸しレポート

## 環境情報
- OS: Linux
- 参考URL: https://example.com/home/alice/docs
- API例: `GET /Users/123/profile`
- MLパイプライン名: `sk-learn-pipeline-for-classification`
- CLIオプション例: `--home-dir-path`
```inline``` 行頭インラインコード付きテキスト

## 確認済み範囲と未確認事項
- 確認済み: `~/.claude/`, `~/.gemini/`
- 未確認: クラウド側課金詳細

````markdown
```
## これはコードブロック内の擬似見出し
```
````

## トラック別棚卸しサマリー
| 項目 | 優先度 |
|---|---|
| 履歴保持期間 | High |

## 承認後に実行すべきアクション TOP 5
1. `~/.claude/settings.json` の `cleanupPeriodDays` を 180 に変更（承認待ち）
"""
    assert checker.check_report(valid) == []


def test_audit_report_check_detects_colon_file_wsl_slash_paths_and_japanese_adjacent_secrets(tmp_path: Path):
    """Major 1 & Major 2 & Minor 5: 後退修正(cwd:/file:///C://mnt/c/GET /home/)と日本語隣接シークレット、main() exit 1 を検証。"""
    bad = """# レポート

## 環境情報
- コロン直後: cwd:/home/alice/dev
- 日本語コロン: 場所:/home/alice/dev
- PATH内: PATH=/usr/bin:/home/alice/bin
- file URL: file:///home/alice/dev/a.md
- Windowsスラッシュ: C:/Users/alice/work/
- WSLパス: /mnt/c/Users/alice/work/
- HTTP＋homeパス: GET /home/alice/dev/
- 日本語隣接AWS: キーはAKIAIOSFODNN7EXAMPLEです
- 日本語隣接Anthropic: 鍵sk-ant-1234567890abcdefghijを検出
- 日本語隣接GitHub: トークンghp_12345678901234567890を検出

## 確認済み範囲と未確認事項
ok

## 棚卸しサマリー
ok

## 承認後に実行すべきアクション TOP 5
ok
"""
    violations = checker.check_report(bad)
    assert sum(1 for v in violations if "ローカル絶対パス" in v) == 7
    assert any("AWS Access Key ID" in v for v in violations)
    assert any("Anthropic API キー" in v for v in violations)
    assert any("GitHub トークン" in v for v in violations)

    bad_file = tmp_path / "bad.md"
    bad_file.write_text(bad, encoding="utf-8")
    assert checker.main([str(bad_file)]) == 1


def test_audit_report_check_detects_secrets_paths_and_single_heading_bypass():
    """M6 & m2 & m3: 新規秘密パターン・各種絶対パス・1行見出し詰め込み・sk-ant 重複なしを検証。"""
    bad = """# テスト

## 環境情報の未確認棚卸し優先
- AWS一時キー: ASIAIOSFODNN7EXAMPLE
- Slack: xoxb-1234567890-abcdefghij
- JWT: eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.dozjgNryP4J3jVmNHl0w5N_XgL0n3I9PlFUP0THsR8U
- 暗号化鍵: -----BEGIN ENCRYPTED PRIVATE KEY-----
- Anthropic: sk-ant-1234567890abcdefghij
- POSIX末尾なし: /home/alice
- 非ASCIIパス: /home/太郎/work
- Windows小文字: c:\\users\\taro\\work
- JSONエスケープ: C:\\\\Users\\\\alice\\\\file
- Claudeスラッグ: -home-alice-dev-app
"""
    violations = checker.check_report(bad)
    assert sum(1 for v in violations if "Anthropic API キー" in v) == 1
    assert not any("OpenAI/汎用 sk- キー" in v for v in violations)
    assert any("AWS Access Key ID" in v for v in violations)
    assert any("Slack トークン" in v for v in violations)
    assert any("JWT トークン" in v for v in violations)
    assert any("秘密鍵ブロック" in v for v in violations)
    # 5種の絶対パス表現がすべて検出される
    assert sum(1 for v in violations if "ローカル絶対パス" in v) == 5
    # 1行の見出しで4章すべてを満たしたことにならない (3章不足)
    assert sum(1 for v in violations if "必須の H2 見出し" in v) == 3


def test_audit_report_check_main_handles_bom_and_non_utf8(tmp_path: Path):
    """m4 & M7: BOM付き UTF-8 は通過し、非 UTF-8 バイナリは終了コード 2 を返す。"""
    bom_file = tmp_path / "bom.md"
    bom_file.write_bytes(
        (
            "\ufeff# レポート\n\n"
            "## 対象情報\nok\n\n"
            "## 確認済み範囲と未確認事項\nok\n\n"
            "## 全体サマリー\nok\n\n"
            "## 人間が真っ先に見るべき Open 項目 TOP 10\nok\n"
        ).encode("utf-8")
    )
    assert checker.main([str(bom_file)]) == 0

    bad_enc = tmp_path / "sjis.md"
    bad_enc.write_bytes(b"\x82\xa0\x82\xa2\xff\xfe")
    assert checker.main([str(bad_enc)]) == 2

    assert checker.main([str(tmp_path / "missing.md")]) == 2


def test_backlog_triage_documented_headings_pass_checker():
    """m1: backlog-triage/SKILL.md が指定する見出し構成がそのまま checker を通る。"""
    sample = """# Backlog 棚卸し

## 対象情報
- repo: example/app

## 確認済み範囲と未確認事項
- 未確認: なし

## 全体サマリー
- Open: 10

## クローズ候補の内訳
- 重複: 3

## 代表例 20 件（判断に迷った案件を優先）
- #1

## クローズ時の自動コメント案 3 パターン
- 重複案

## 人間が真っ先に見るべき Open 項目 TOP 10
- #2
"""
    assert checker.check_report(sample) == []
