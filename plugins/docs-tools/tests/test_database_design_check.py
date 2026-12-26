"""database-design-check.py の回帰検査。実行: python3 -m pytest plugins/docs-tools/tests

記入済みサンプルを1か所ずつ書き換えた文書を一時ディレクトリに作り、[NG] の文言と終了コードを確かめる。
あわせて、テンプレート・サンプル・SKILL.md・README・マニフェストが検査スクリプトの必須の章や列とずれないことを確かめる。
ネットワークには接続しない。
"""

from pathlib import Path
import importlib.util
import json
import os
import re
import socket
import subprocess
import sys

import pytest


TESTS = Path(__file__).resolve().parent
PLUGIN = TESTS.parent
ROOT = PLUGIN.parent.parent
SKILL = PLUGIN / "skills" / "database-design-writer"
CHECK = SKILL / "scripts" / "database-design-check.py"
SAMPLE = SKILL / "samples" / "training-booking-sample.md"
TEMPLATE = SKILL / "templates" / "database-design.md"
BAD = TESTS / "fixtures" / "database-design-bad.md"

CHAPTERS = [
    "設計方針",
    "テーブル一覧",
    "ER図",
    "テーブル定義",
    "制約・整合性設計",
    "インデックス設計",
    "保持期間・個人情報",
    "マイグレーション設計",
    "未確認事項",
]


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    """検査中のネットワーク接続を禁止する。"""

    def refuse(*args, **kwargs):
        raise AssertionError("このテストはネットワークに接続してはならない")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket.socket, "connect_ex", refuse)
    monkeypatch.setattr(socket, "create_connection", refuse)
    monkeypatch.setattr(socket, "getaddrinfo", refuse)


def load_module():
    spec = importlib.util.spec_from_file_location("database_design_check", CHECK)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


MODULE = load_module()


def run(path):
    """別プロセスで実行し、(終了コード, 標準出力, 標準エラー) を返す。"""
    result = subprocess.run(
        [sys.executable, str(CHECK), str(path)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
        env={**os.environ, "PYTHONIOENCODING": "utf-8"},
    )
    return result.returncode, result.stdout, result.stderr


def check(tmp_path, text):
    """[(1 から始まる行番号か None, 文言)] を返す。"""
    path = tmp_path / "database-design.md"
    path.write_text(text, encoding="utf-8")
    return [(None if i is None else i + 1, message) for i, message in MODULE.DatabaseDesign(path).run()]


def messages_of(tmp_path, text):
    return [m for _, m in check(tmp_path, text)]


def sample_text():
    return SAMPLE.read_text(encoding="utf-8")


def line_of(text, start):
    found = [i for i, line in enumerate(text.splitlines(), start=1) if line.startswith(start)]
    assert len(found) == 1, f"「{start}」で始まる行が1つだけあるはず: {found}"
    return found[0]


def replaced(old, new, text=None):
    text = text or sample_text()
    assert text.count(old) == 1, f"「{old}」が1回だけあるはず"
    return text.replace(old, new, 1)


def without_line(start, text=None):
    text = text or sample_text()
    lines = text.splitlines()
    del lines[line_of(text, start) - 1]
    return "\n".join(lines) + "\n"


def without_block(heading, text=None):
    text = text or sample_text()
    lines = text.splitlines()
    start = line_of(text, heading) - 1
    level = len(heading) - len(heading.lstrip("#"))
    end = next(
        (i for i in range(start + 1, len(lines)) if re.match(rf"#{{1,{level}}} ", lines[i])),
        len(lines),
    )
    return "\n".join(lines[:start] + lines[end:]) + "\n"


# ---- サンプル、テンプレート、不良例、終了コード ----


def test_sample_passes():
    code, out, err = run(SAMPLE)
    assert (code, err) == (0, ""), out
    lines = out.splitlines()
    assert lines[-2] == "テーブル: 5件 (有効: 4件)、制約: 5件、検索: 7件、マイグレーション: 6件"
    assert lines[-1] == "NG: 0件"


def test_sample_contains_practical_database_design_contents():
    """記入済みサンプルは、ER図・テーブル定義・インデックス・制約・マイグレーションを具体値で示す。"""
    text = sample_text()
    assert "```mermaid\nerDiagram" in text
    assert "users ||--o{ enrollments" in text
    for heading in (
        "### TBL-001 users",
        "### TBL-002 courses",
        "### TBL-003 course_sessions",
        "### TBL-004 enrollments",
    ):
        assert heading in text
    assert "CHECK (starts_at < ends_at)" in text
    assert "FK -> course_sessions.session_id" in text
    assert "`uq_enrollments_session_user`" in text
    assert "`idx_enrollments_user_requested`" in text
    assert "| CST-002 |" in text and "SELECT ... FOR UPDATE" in text
    assert "| QRY-004 |" in text and "ピーク時 20 回/秒" in text
    assert "間接的な個人情報" in text
    assert "TBL-005 (`legacy_enrollments`) | 旧システムの社員番号" in text
    assert "適用戦略: 通常リリースは Expand-Contract" in text
    assert "| MIG-006 |" in text and "DROP TABLE legacy_enrollments" in text
    assert "バックアップ" in text and "切り戻し" in text


def test_template_has_all_chapters_and_only_unfilled_marks(tmp_path):
    text = TEMPLATE.read_text(encoding="utf-8")
    assert re.findall(r"^## (.*)$", text, flags=re.MULTILINE) == CHAPTERS
    messages = messages_of(tmp_path, text)
    others = [m for m in messages if not m.startswith(("未記入の印「", "テンプレートの書き方の説明"))]
    assert others == [], others
    assert any(m.startswith("未記入の印「<システム名>」") for m in messages)
    assert any(m.startswith("テンプレートの書き方の説明") for m in messages)
    code, out, err = run(TEMPLATE)
    assert (code, err) == (1, "")
    assert out.splitlines()[-2] == "テーブル: 1件 (有効: 1件)、制約: 1件、検索: 1件、マイグレーション: 1件"


def test_bad_fixture_fails_with_expected_violations():
    code, out, err = run(BAD)
    assert (code, err) == (1, "")
    assert out.splitlines()[-1] == "NG: 20件"
    for expected in (
        "先頭の前提の表の「設計責任者」が未設定です",
        "最終更新日「2026年12月25日」が",
        "章「設計方針」に「トランザクション方針:」の行がありません",
        "erDiagram に有効なテーブル一覧にないエンティティ「audit_logs」があります",
        "詳細定義「TBL-001」の物理名「user_accounts」が、テーブル一覧の「users」",
        "対象カラム「retirement_date」が詳細定義「TBL-001」のカラム定義にありません",
        "外部キー参照先テーブル「categories」がテーブル一覧にありません",
        "テーブル一覧に存在しないテーブルID「TBL-099」",
        "使用インデックス「idx_courses_status_category」がテーブル「TBL-002」のテーブル定義にありません",
        "想定頻度「必要なとき」に回数や件数の数値がありません",
        "有効なテーブル「TBL-003」(course_sessions) の保持期間と削除方針が",
        "章「マイグレーション設計」に「切り戻し方針:」の行がありません",
        "「適用戦略」に後方互換または Expand-Contract",
        "適用順「1」が重複しています",
        "後方互換「たぶん大丈夫」は使えません",
        "破壊的な変更ですが、切り戻しまたは検証方法にバックアップ・退避・復元の扱いがありません",
        "期限「2027-02-30」が",
        "未記入の印「TODO」が残っています",
    ):
        assert expected in out, f"「{expected}」が出力にない:\n{out}"


def test_unreadable_file_and_wrong_arguments_return_2(tmp_path):
    code, _, err = run(tmp_path / "missing.md")
    assert code == 2 and "設計書を読めません" in err
    result = subprocess.run([sys.executable, str(CHECK)], capture_output=True, timeout=60)
    assert result.returncode == 2


# ---- 前提表・必須9章・設計方針 ----


@pytest.mark.parametrize("field", ["対象システム", "データベース", "設計責任者", "最終更新日", "版"])
def test_missing_metadata_field_fails(tmp_path, field):
    text = without_line(f"| {field} |")
    assert any(f"先頭の前提の表に「{field}」がありません" in m for m in messages_of(tmp_path, text))


@pytest.mark.parametrize("name", CHAPTERS)
def test_missing_chapter_fails(tmp_path, name):
    assert (None, f"必須の章「{name}」がありません") in check(tmp_path, without_block(f"## {name}"))


def test_numbered_chapters_pass(tmp_path):
    text = sample_text()
    for idx, name in enumerate(CHAPTERS, start=1):
        text = replaced(f"## {name}\n", f"## {idx}. {name}\n", text)
    assert check(tmp_path, text) == []


@pytest.mark.parametrize("label", ["命名規則", "日時とタイムゾーン", "識別子方針", "トランザクション方針", "削除方針"])
def test_missing_policy_label_fails(tmp_path, label):
    text = without_line(f"{label}:")
    assert messages_of(tmp_path, text) == [f"章「設計方針」に「{label}:」の行がありません"]


# ---- 一覧・ER図・テーブル定義 ----


def test_active_table_without_detail_fails(tmp_path):
    text = without_block("### TBL-004 enrollments")
    assert check(tmp_path, text) == [
        (
            line_of(text, "| TBL-004 |"),
            "有効なテーブル「TBL-004」(enrollments) の詳細定義が、章「テーブル定義」にありません",
        )
    ]


def test_er_diagram_must_include_every_active_table(tmp_path):
    text = sample_text()
    for line in (
        "    users ||--o{ enrollments : \"申し込む\"\n",
        "    course_sessions ||--o{ enrollments : \"申込を受ける\"\n",
    ):
        text = text.replace(line, "")
    text = re.sub(
        r"\n    enrollments \{\n(?:        .*\n)+?    \}\n",
        "\n",
        text,
        count=1,
    )
    assert messages_of(tmp_path, text) == [
        "有効なテーブル「enrollments」(TBL-004) が章「ER図」の erDiagram にありません"
    ]


def test_detail_physical_name_mismatch_fails(tmp_path):
    text = replaced("### TBL-001 users", "### TBL-001 user_accounts")
    first = line_of(sample_text(), "| TBL-001 |")
    assert messages_of(tmp_path, text) == [
        f"詳細定義「TBL-001」の物理名「user_accounts」が、テーブル一覧の「users」({first}行目) と違います"
    ]


def test_foreign_key_target_must_exist(tmp_path):
    text = replaced("FK -> courses.course_id", "FK -> categories.course_id")
    assert messages_of(tmp_path, text) == [
        "TBL-003 のカラム定義「course_id」の外部キー参照先テーブル「categories」がテーブル一覧にありません"
    ]


def test_foreign_key_without_target_column_fails(tmp_path):
    text = replaced("FK -> courses.course_id", "FK -> courses")
    assert messages_of(tmp_path, text) == [
        "TBL-003 のカラム定義「course_id」の外部キー参照「courses」に参照先カラムがありません。"
        "「FK -> courses.<カラム名>」の形で書く"
    ]


def test_index_column_must_exist_in_same_table(tmp_path):
    text = replaced(
        "| `idx_users_retired_at` | `retired_at` |",
        "| `idx_users_retired_at` | `retirement_date` |",
    )
    assert messages_of(tmp_path, text) == [
        "TBL-001 のインデックス「idx_users_retired_at」の対象カラム「retirement_date」が詳細定義「TBL-001」のカラム定義にありません"
    ]


# ---- 制約・インデックス設計・保持 ----


def test_constraint_target_and_verification_are_checked(tmp_path):
    text = replaced("| CST-001 | TBL-004 (`enrollments`) |", "| CST-001 | TBL-099 (`enrollments`) |")
    messages = messages_of(tmp_path, text)
    assert "制約・整合性設計「CST-001」の対象に、テーブル一覧に存在しないテーブルID「TBL-099」があります" in messages
    assert "テーブル一覧に存在しないテーブルID「TBL-099」を参照しています" in messages

    text = replaced("同一 `session_id` と `user_id` で 2 件挿入する結合テストで一意制約違反を確認する", "実装者が動作を見る")
    assert messages_of(tmp_path, text) == [
        "制約・整合性設計「CST-001」の検証方法に、テスト、SQL、件数確認などの確認手段がありません"
    ]


def test_query_index_and_frequency_are_checked(tmp_path):
    text = replaced("`idx_courses_category_status` | ピーク時 30 回/秒 |", "`idx_courses_status_category` | ピーク時 30 回/秒 |")
    assert messages_of(tmp_path, text) == [
        "インデックス設計「QRY-001」の使用インデックス「idx_courses_status_category」がテーブル「TBL-002」のテーブル定義にありません"
    ]

    text = replaced("| 1 日 1 回 |\n| QRY-007", "| 必要なとき |\n| QRY-007")
    assert messages_of(tmp_path, text) == [
        "インデックス設計「QRY-006」の想定頻度「必要なとき」に回数や件数の数値がありません"
    ]


def test_index_uniqueness_value_is_checked(tmp_path):
    text = replaced(
        "| `idx_users_retired_at` | `retired_at` | 非一意 |",
        "| `idx_users_retired_at` | `retired_at` | 高い |",
    )
    assert messages_of(tmp_path, text) == [
        "TBL-001 のインデックス「idx_users_retired_at」の一意性「高い」は使えません。「一意」、「非一意」のどれかを書く"
    ]


def test_query_index_is_missing_when_table_has_no_indexes(tmp_path):
    index_table = """#### インデックス

| インデックス名 | 対象カラム | 一意性 | 目的 |
|---|---|---|---|
| `idx_course_sessions_course_starts` | `course_id, starts_at` | 非一意 | 講座詳細画面における開催回一覧の取得 |
| `idx_course_sessions_status_starts` | `status, starts_at` | 非一意 | 受付中の開催回カレンダーと開始前リマインド対象の抽出 |"""
    text = replaced(index_table, """#### インデックス

なし (主キー検索のみのため)""")
    assert messages_of(tmp_path, text) == [
        "インデックス設計「QRY-002」の使用インデックス「idx_course_sessions_course_starts」がテーブル「TBL-003」のテーブル定義にありません",
        "インデックス設計「QRY-003」の使用インデックス「idx_course_sessions_status_starts」がテーブル「TBL-003」のテーブル定義にありません",
    ]


def test_every_active_table_needs_retention_policy(tmp_path):
    text = without_line("| TBL-003 (`course_sessions`) |")
    assert messages_of(tmp_path, text) == [
        "有効なテーブル「TBL-003」(course_sessions) の保持期間と削除方針が章「保持期間・個人情報」にありません"
    ]


# ---- マイグレーション ----


@pytest.mark.parametrize("label", ["管理方式", "適用戦略", "データ移行", "切り戻し方針", "停止可否"])
def test_missing_migration_label_fails(tmp_path, label):
    text = without_line(f"{label}:")
    assert messages_of(tmp_path, text) == [f"章「マイグレーション設計」に「{label}:」の行がありません"]


def test_migration_compatibility_strategy_is_required(tmp_path):
    text = replaced("適用戦略: 通常リリースは Expand-Contract で後方互換を保つ。", "適用戦略: 通常リリースは変更を順番に適用する。")
    assert messages_of(tmp_path, text) == [
        "「適用戦略」に後方互換または Expand-Contract などの互換性方針がありません"
    ]


def test_migration_order_and_compatibility_value_are_checked(tmp_path):
    text = replaced(
        "| MIG-002 | TBL-004 (`enrollments`) | `waitlist_position` カラムと `idx_enrollments_session_status` を追加する | 2 |",
        "| MIG-002 | TBL-004 (`enrollments`) | `waitlist_position` カラムと `idx_enrollments_session_status` を追加する | 1 |",
    )
    first = line_of(sample_text(), "| MIG-001 |")
    assert messages_of(tmp_path, text) == [f"適用順「1」が重複しています (最初は{first}行目)"]

    text = replaced("あり (NULL 許容カラムと索引の追加のみで旧版は参照しない)", "たぶん大丈夫")
    assert messages_of(tmp_path, text) == [
        "マイグレーション設計「MIG-002」の後方互換「たぶん大丈夫」は使えません。"
        "「あり (理由)」または「なし (停止または移行手順の理由)」の形で書く"
    ]


def test_destructive_migration_needs_backup_or_restore_handling(tmp_path):
    text = replaced("適用直前の論理バックアップからテーブルを復元する。復元手順は検証環境で事前に確かめる", "必要なら再作成する")
    text = replaced(
        "DROP 前にバックアップ取得とリストア演習を完了し、DROP 後に依存オブジェクトとアプリエラーが 0 件であることを確認する",
        "DROP 後にアプリエラーがないことを確認する",
        text,
    )
    assert messages_of(tmp_path, text) == [
        "マイグレーション設計「MIG-006」は破壊的な変更ですが、切り戻しまたは検証方法にバックアップ・退避・復元の扱いがありません"
    ]


# ---- ID 参照・未記入の印・文書登録 ----


def test_unknown_migration_reference_fails(tmp_path):
    text = sample_text() + "\nMIG-099 の適用後に確認する。\n"
    assert messages_of(tmp_path, text) == ["マイグレーション設計に存在しないステップID「MIG-099」を参照しています"]


def test_placeholder_and_template_quote_fail(tmp_path):
    text = sample_text() + "\n> 残った説明文\n\nTODO\n"
    messages = messages_of(tmp_path, text)
    assert "テンプレートの書き方の説明 (行頭が「>」の引用) が残っています。消す。資料などを引用するときは、コードブロックに入れる" in messages
    assert "未記入の印「TODO」が残っています" in messages


def test_checker_constants_match_skill_and_template():
    skill = (SKILL / "SKILL.md").read_text(encoding="utf-8")
    template = TEMPLATE.read_text(encoding="utf-8")
    assert tuple(MODULE.REQUIRED) == tuple(CHAPTERS)
    for name in CHAPTERS:
        assert f"## {name}" in template
        assert f"`{name}`" in skill or name in skill
    for label in MODULE.POLICY_LABELS:
        assert f"{label}:" in template
        assert f"{label}:" in skill
    for label in MODULE.MIGRATION_LABELS:
        assert f"{label}:" in template
        assert f"{label}:" in skill
    for columns in (
        MODULE.TABLE_LIST_COLUMNS,
        MODULE.CONSTRAINT_COLUMNS,
        MODULE.QUERY_COLUMNS,
        MODULE.RETENTION_COLUMNS,
        MODULE.MIGRATION_COLUMNS,
        MODULE.OPEN_Q_COLUMNS,
    ):
        for column in columns:
            assert column in template, f"テンプレートに列 {column} がない"
            assert column in skill, f"SKILL.md に列 {column} がない"


def test_documentation_makes_skill_discoverable():
    plugin_readme = (PLUGIN / "README.md").read_text(encoding="utf-8")
    root_readme = (ROOT / "README.md").read_text(encoding="utf-8")
    manifest = json.loads((PLUGIN / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))
    marketplace = json.loads((ROOT / ".claude-plugin" / "marketplace.json").read_text(encoding="utf-8"))
    marketplace_docs = next(plugin for plugin in marketplace["plugins"] if plugin["name"] == "docs-tools")
    for needle in (
        "`skills/database-design-writer/SKILL.md`",
        "`skills/database-design-writer/templates/database-design.md`",
        "`skills/database-design-writer/samples/training-booking-sample.md`",
        "`skills/database-design-writer/scripts/database-design-check.py`",
        "`tests/test_database_design_check.py`",
    ):
        assert needle in plugin_readme
    assert "## データベース設計書の作成と検査 (database-design-writer)" in plugin_readme
    assert "cp -r mamezou-agent-kit/plugins/docs-tools/skills/database-design-writer .github/skills/" in plugin_readme
    assert "/docs-tools:database-design-writer" in plugin_readme
    assert "database-design-writer" in root_readme
    assert "database-design-writer" in manifest["description"]
    assert "database-design-writer" in marketplace_docs["description"]
    assert {"database-design", "er-diagram", "migration"} <= set(manifest["keywords"])
    count = len([p for p in (PLUGIN / "skills").iterdir() if (p / "SKILL.md").is_file()])
    assert f"Skill {count} 本" in plugin_readme
