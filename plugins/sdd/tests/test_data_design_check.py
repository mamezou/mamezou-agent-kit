"""data-design-check.py の回帰検査。実行: python3 -m pytest plugins/sdd/tests/test_data_design_check.py

完成サンプルを1か所ずつ書き換えた文書を一時ディレクトリに作り、[NG] の行番号と文言、終了コード、集計行を確かめる。
ネットワークには接続しない (接続しようとしたら失敗させる)。
"""

from pathlib import Path
import importlib.util
import os
import re
import socket
import subprocess
import sys
import time

import pytest


TESTS = Path(__file__).resolve().parent
PLUGIN = TESTS.parent
SKILL = PLUGIN / "skills" / "data-design-writer"
SKILL_MD = SKILL / "SKILL.md"
CHECK = SKILL / "scripts" / "data-design-check.py"
SAMPLE = SKILL / "samples" / "booking-data-sample.md"
TEMPLATE = SKILL / "templates" / "data-design.md"
BAD = TESTS / "fixtures" / "data-design-bad.md"

CHAPTERS = [
    "データ設計方針",
    "エンティティ・テーブル一覧",
    "ER図",
    "テーブル詳細定義",
    "状態遷移設計",
    "保持期間・個人情報・移行方針",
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


def load_check():
    spec = importlib.util.spec_from_file_location("data_design_check", CHECK)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


MODULE = load_check()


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
    path = tmp_path / "data-design.md"
    path.write_text(text, encoding="utf-8")
    return [(None if i is None else i + 1, message) for i, message in MODULE.DataDesign(path).run()]


def messages_of(tmp_path, text):
    return [m for _, m in check(tmp_path, text)]


def without_marks(problems):
    return [p for p in problems if not p[1].startswith("未記入の印")]


def sample_text():
    return SAMPLE.read_text(encoding="utf-8")


def line_of(text, start):
    found = [i for i, line in enumerate(text.splitlines(), start=1) if line.startswith(start)]
    assert len(found) == 1, f"「{start}」で始まる行が1つだけあるはず: {found}"
    return found[0]


def replaced(old, new, text=None):
    text = text or sample_text()
    assert text.count(old) == 1, f"「{old}」が1回だけあるはず"
    return text.replace(old, new)


def with_cell(start, column, value, text=None):
    text = text or sample_text()
    lines = text.splitlines()
    index = line_of(text, start) - 1
    row = [cell.strip() for cell in lines[index].strip().strip("|").split("|")]
    row[column] = value
    lines[index] = "| " + " | ".join(row) + " |"
    return "\n".join(lines) + "\n"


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
    assert lines[-2] == "テーブル: 4件 (有効: 4件)、状態遷移: 2件"
    assert lines[-1] == "NG: 0件"


def test_sample_matches_shared_booking_ids():
    text = sample_text()
    assert re.findall(r"^## (.*)$", text, flags=re.MULTILINE) == CHAPTERS
    assert "| 対象システム | 備品予約サービス (架空) |" in text
    for tbl_id, phys, pii in (
        ("TBL-001", "users", "あり"),
        ("TBL-002", "items", "なし"),
        ("TBL-003", "reservations", "なし"),
        ("TBL-004", "idempotency_keys", "なし"),
    ):
        assert re.search(
            rf"^\| {tbl_id} \| `{phys}` \| .* \| {pii} \| 有効 \|$",
            text,
            flags=re.MULTILINE,
        ), (tbl_id, phys)
    assert "STM-001" in text and "`reservations.status`" in text
    assert "退職後 30 日以内に" in text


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
    assert out.splitlines()[-2] == "テーブル: 1件 (有効: 1件)、状態遷移: 1件"


def test_bad_fixture_fails_with_expected_violations():
    code, out, err = run(BAD)
    assert (code, err) == (1, "")
    lines = out.splitlines()
    assert lines[-2] == "テーブル: 3件 (有効: 3件)、状態遷移: 1件"
    for expected in (
        "テンプレートの書き方の説明",
        "先頭の前提の表の「設計責任者」が未設定です",
        "最終更新日「2026年12月25日」が",
        "章「データ設計方針」に「識別子方針:」の行がありません",
        "「削除方針」が未設定です",
        "対応要件ID「なし」に REQ-001 形式の要件IDがありません",
        "有効なテーブル「reservations」(TBL-003) が章「ER図」の erDiagram にありません",
        "erDiagram に有効なテーブル一覧にないエンティティ「audit_logs」があります",
        "詳細定義「TBL-001」の物理名「user_accounts」が、エンティティ・テーブル一覧の「users」",
        "詳細定義「TBL-001」の「カラム定義」に主キー",
        "対象カラム「department_id」が詳細定義「TBL-001」のカラム定義にありません",
        "外部キー参照先テーブル「categories」がエンティティ・テーブル一覧にありません",
        "外部キー参照先カラム「users.missing_col」がテーブル「users」(TBL-001) のカラム定義にありません",
        "詳細定義「TBL-099」がエンティティ・テーブル一覧にありません",
        "有効なテーブル「TBL-003」(reservations) の詳細定義が、章「テーブル詳細定義」にありません",
        "未記入の印「TODO」が残っています",
        "対象カラム「items.no_such_status」がテーブル「items」(TBL-002) のカラム定義にありません",
        "個人情報が「あり」のテーブル「TBL-001」(users) について、章「保持期間・個人情報・移行方針」に",
        "期限「2027-02-30」が",
    ):
        assert any(expected in line for line in lines), f"「{expected}」が出力にない:\n{out}"


def test_unreadable_file_and_wrong_arguments_return_2(tmp_path):
    code, _, err = run(tmp_path / "missing.md")
    assert code == 2 and "設計書を読めません" in err
    result = subprocess.run([sys.executable, str(CHECK)], capture_output=True, timeout=60)
    assert result.returncode == 2


# ---- 前提表・必須7章・第1章見出し語 ----


@pytest.mark.parametrize("field", ["対象システム", "データストア種別", "設計責任者", "最終更新日", "版"])
def test_missing_metadata_field_fails(tmp_path, field):
    text = without_line(f"| {field} |")
    assert any(f"先頭の前提の表に「{field}」がありません" in m for m in messages_of(tmp_path, text))


@pytest.mark.parametrize("name", CHAPTERS)
def test_missing_chapter_fails(tmp_path, name):
    assert (None, f"必須の章「{name}」がありません") in check(tmp_path, without_block(f"## {name}"))


def test_duplicate_and_reordered_chapters_fail(tmp_path):
    dup = sample_text() + "\n## 未確認事項\n\nなし\n"
    assert any("必須の章「未確認事項」が2回あります" in m for m in messages_of(tmp_path, dup))
    head, rest = sample_text().split("## エンティティ・テーブル一覧\n", 1)
    list_part, after_er = rest.split("## テーブル詳細定義\n", 1)
    list_body, er_body = list_part.split("## ER図\n", 1)
    swapped = (
        head
        + "## ER図\n"
        + er_body
        + "## エンティティ・テーブル一覧\n"
        + list_body
        + "## テーブル詳細定義\n"
        + after_er
    )
    assert (None, "必須の章の順が違います。" + "、".join(CHAPTERS) + "の順に並べる") in check(tmp_path, swapped)


def test_numbered_chapters_pass(tmp_path):
    text = sample_text()
    for idx, name in enumerate(CHAPTERS, start=1):
        text = replaced(f"## {name}\n", f"## {idx}. {name}\n", text)
    assert check(tmp_path, text) == []


@pytest.mark.parametrize("label", ["命名規則", "日時とタイムゾーン", "識別子方針", "削除方針"])
def test_missing_policy_label_fails(tmp_path, label):
    text = without_line(f"{label}:")
    assert messages_of(tmp_path, text) == [f"章「データ設計方針」に「{label}:」の行がありません"]


# ---- 一覧と詳細定義の対応・状態 (有効/廃止)・要件ID ----


def test_active_table_without_detail_fails(tmp_path):
    text = without_block("### TBL-004 idempotency_keys")
    assert check(tmp_path, text) == [
        (
            line_of(text, "| TBL-004 |"),
            "有効なテーブル「TBL-004」(idempotency_keys) の詳細定義が、章「テーブル詳細定義」にありません",
        )
    ]


def test_detail_without_table_list_entry_fails(tmp_path):
    extra = (
        "\n### TBL-005 audit_logs\n\n#### カラム定義\n\n"
        "| カラム名 | 型 | NULL | 既定値 | 制約 | 説明 |\n"
        "|---|---|---|---|---|---|\n"
        "| `log_id` | UUID | 不可 | なし | PK | ログ識別子 |\n\n"
        "#### インデックス\n\nなし (主キー検索のみのため)\n\n"
    )
    text = replaced("## 状態遷移設計\n", extra + "## 状態遷移設計\n")
    assert check(tmp_path, text) == [
        (line_of(text, "### TBL-005 "), "詳細定義「TBL-005」がエンティティ・テーブル一覧にありません")
    ]


def test_detail_physical_name_mismatch_fails(tmp_path):
    text = replaced("### TBL-002 items\n", "### TBL-002 equipment_items\n")
    problems = check(tmp_path, text)
    assert len(problems) == 1
    assert problems[0][0] == line_of(text, "### TBL-002 ")
    assert "物理名「equipment_items」が、エンティティ・テーブル一覧の「items」" in problems[0][1]


def test_deprecated_table_can_omit_detail_and_er_diagram(tmp_path):
    row = "| TBL-005 | `legacy_bookings` | 旧予約台帳 | 移行完了に伴い廃止 | なし | なし | 廃止 |"
    text = replaced("| TBL-004 |", row + "\n| TBL-004 |")
    path = tmp_path / "deprecated.md"
    path.write_text(text, encoding="utf-8")
    code, out, err = run(path)
    assert (code, err) == (0, ""), out
    assert out.splitlines()[-2] == "テーブル: 5件 (有効: 4件)、状態遷移: 2件"
    assert out.splitlines()[-1] == "NG: 0件"


def test_active_table_requires_req_id_and_valid_physical_name(tmp_path):
    text = with_cell("| TBL-002 |", 4, "なし")
    assert messages_of(tmp_path, text) == [
        "エンティティ・テーブル一覧「TBL-002」は状態が「有効」ですが、対応要件ID「なし」に REQ-001 形式の要件IDがありません"
    ]
    bad_req = with_cell("| TBL-002 |", 4, "REQ-12")
    assert messages_of(tmp_path, bad_req) == [
        "エンティティ・テーブル一覧「TBL-002」の対応要件ID「REQ-12」が REQ-001 の形式 (3桁) ではありません"
    ]
    bad_phys = with_cell("| TBL-004 |", 1, "`IdempotencyKeys`")
    messages = messages_of(tmp_path, bad_phys)
    assert any("英小文字のスネークケース ([a-z][a-z0-9_]*) ではありません" in m for m in messages)


# ---- ER図のテーブル漏れ・余剰 ----


def test_missing_er_diagram_block_fails(tmp_path):
    text = replaced("```mermaid\nerDiagram", "```text\nerDiagram")
    assert messages_of(tmp_path, text) == ["章「ER図」に Mermaid の erDiagram コードブロックがありません"]


def test_er_diagram_missing_active_table_fails(tmp_path):
    text = without_line('    users ||--o{ idempotency_keys : "要求を送信する"')
    head, tail = text.split("    idempotency_keys {\n", 1)
    _, after_block = tail.split("    }\n", 1)
    text = head + after_block
    assert check(tmp_path, text) == [
        (
            line_of(text, "| TBL-004 |"),
            "有効なテーブル「idempotency_keys」(TBL-004) が章「ER図」の erDiagram にありません",
        )
    ]


def test_er_diagram_surplus_and_deprecated_entity_fail(tmp_path):
    surplus_rel = replaced(
        '    users ||--o{ idempotency_keys : "要求を送信する"\n',
        '    users ||--o{ idempotency_keys : "要求を送信する"\n    users ||--o{ departments : "所属する"\n',
    )
    assert check(tmp_path, surplus_rel) == [
        (
            line_of(surplus_rel, "    users ||--o{ departments"),
            "erDiagram に有効なテーブル一覧にないエンティティ「departments」があります",
        )
    ]
    deprecated_row = "| TBL-005 | `old_items` | 旧備品 | 廃止済み | REQ-001 | なし | 廃止 |\n"
    with_dep = replaced("| TBL-004 |", deprecated_row + "| TBL-004 |")
    with_dep_in_er = replaced(
        "    erDiagram\n",
        '    erDiagram\n    old_items ||--o{ reservations : "旧参照"\n',
        with_dep if "    erDiagram\n" in with_dep else None,
    ) if "    erDiagram\n" in with_dep else replaced(
        "erDiagram\n",
        'erDiagram\n    old_items ||--o{ reservations : "旧参照"\n',
        with_dep,
    )
    assert messages_of(tmp_path, with_dep_in_er) == [
        "erDiagram のエンティティ「old_items」は状態が「廃止」のテーブルです。有効なテーブルだけを記載する"
    ]


# ---- カラム定義: 主キー欠落・外部キー参照先テーブル/カラム不在 ----


def test_missing_primary_key_fails_and_japanese_pk_passes(tmp_path):
    text = with_cell("| `item_id` | UUID | 不可 | なし | PK |", 4, "UNIQUE")
    assert messages_of(tmp_path, text) == [
        "詳細定義「TBL-002」の「カラム定義」に主キー (制約列の「PK」または「主キー」) がありません"
    ]
    jp_pk = with_cell("| `item_id` | UUID | 不可 | なし | PK |", 4, "主キー")
    assert check(tmp_path, jp_pk) == []


@pytest.mark.parametrize(
    "fk_value, expected",
    [
        (
            "FK -> unknown_items.item_id",
            "TBL-003 のカラム定義「item_id」の外部キー参照先テーブル「unknown_items」がエンティティ・テーブル一覧にありません",
        ),
        (
            "FK -> TBL-999.item_id",
            "TBL-003 のカラム定義「item_id」の外部キー参照先テーブル「TBL-999」がエンティティ・テーブル一覧にありません",
        ),
        (
            "FK -> items.no_such_col",
            "TBL-003 のカラム定義「item_id」の外部キー参照先カラム「items.no_such_col」がテーブル「items」(TBL-002) のカラム定義にありません",
        ),
        (
            "FK -> TBL-002.no_such_col",
            "TBL-003 のカラム定義「item_id」の外部キー参照先カラム「TBL-002.no_such_col」がテーブル「items」(TBL-002) のカラム定義にありません",
        ),
        (
            "FK",
            "TBL-003 のカラム定義「item_id」の制約「FK」に外部キーの参照先がありません。「FK -> <物理名>.<カラム名>」の形で書く",
        ),
    ],
)
def test_invalid_foreign_key_fails(tmp_path, fk_value, expected):
    text = with_cell("| `item_id` | UUID | 不可 | なし | FK -> items.item_id |", 4, fk_value)
    assert messages_of(tmp_path, text) == [expected]


@pytest.mark.parametrize("fk_value", ["FK -> TBL-002.item_id", "FK -> TBL-002", "TBL-002.item_id"])
def test_tbl_id_foreign_key_notations_pass(tmp_path, fk_value):
    text = with_cell("| `item_id` | UUID | 不可 | なし | FK -> items.item_id |", 4, fk_value)
    assert check(tmp_path, text) == []


# ---- インデックス対象カラム不在・追加インデックス不要表記 ----


def test_index_referencing_nonexistent_column_fails(tmp_path):
    text = with_cell("| `uq_items_asset_code` |", 1, "`asset_number`")
    assert messages_of(tmp_path, text) == [
        "TBL-002 のインデックス「uq_items_asset_code」の対象カラム「asset_number」が詳細定義「TBL-002」のカラム定義にありません"
    ]
    composite = with_cell("| `idx_items_category_asset_code` |", 1, "`category, ghost_col`")
    assert messages_of(tmp_path, composite) == [
        "TBL-002 のインデックス「idx_items_category_asset_code」の対象カラム「ghost_col」が詳細定義「TBL-002」のカラム定義にありません"
    ]


def test_index_none_with_reason_passes_and_bare_none_fails(tmp_path):
    old_idx_table = (
        "| インデックス名 | 対象カラム | 一意性 | 目的 |\n"
        "|---|---|---|---|\n"
        "| `idx_idempotency_keys_expires_at` | `expires_at` | 非一意 | 有効期限（24 時間）を経過した冪等キー記録の定期削除バッチ走査 |"
    )
    assert check(tmp_path, replaced(old_idx_table, "なし (複合主キー検索のみで十分なため)")) == []
    assert messages_of(tmp_path, replaced(old_idx_table, "なし")) == [
        "詳細定義「TBL-004」の「インデックス」が「なし」だけです。「なし (理由)」の形で理由を書く"
    ]


# ---- 状態遷移設計: 対象カラム不在・必須要素・該当なし ----


@pytest.mark.parametrize(
    "target, expected",
    [
        (
            "`bookings.status`",
            "状態遷移設計「STM-001」の対象テーブル「bookings」がエンティティ・テーブル一覧にありません",
        ),
        (
            "`reservations.phase`",
            "状態遷移設計「STM-001」の対象カラム「reservations.phase」がテーブル「reservations」(TBL-003) のカラム定義にありません",
        ),
        (
            "`status`",
            "状態遷移設計「STM-001」の対象「status」が <物理名>.<カラム名> の形式ではありません (例: reservations.status)",
        ),
    ],
)
def test_invalid_state_transition_target_fails(tmp_path, target, expected):
    text = with_cell("| STM-001 |", 1, target)
    assert messages_of(tmp_path, text) == [expected]


@pytest.mark.parametrize(
    "prefix, concept",
    [("初期状態:", "初期状態"), ("終端状態:", "終端状態"), ("禁止遷移:", "禁止遷移")],
)
def test_missing_state_transition_concept_fails(tmp_path, prefix, concept):
    text = without_line(prefix)
    assert messages_of(tmp_path, text) == [
        f"章「状態遷移設計」の本文または補助表に「{concept}」の明記がありません"
    ]


def test_state_transition_not_applicable_with_reason_passes(tmp_path):
    base = without_block("## 状態遷移設計")
    na_section = "## 状態遷移設計\n\n該当なし: 全テーブルがマスタまたは追記専用ログであり状態遷移を持たないため。\n\n## 保持期間・個人情報・移行方針\n"
    text = replaced("## 保持期間・個人情報・移行方針\n", na_section, base)
    path = tmp_path / "stateless.md"
    path.write_text(text, encoding="utf-8")
    code, out, err = run(path)
    assert (code, err) == (0, ""), out
    assert out.splitlines()[-2] == "テーブル: 4件 (有効: 4件)、状態遷移: 0件"

    bare_section = "## 状態遷移設計\n\n該当なし\n\n## 保持期間・個人情報・移行方針\n"
    bare_text = replaced("## 保持期間・個人情報・移行方針\n", bare_section, base)
    assert messages_of(tmp_path, bare_text) == [
        "章「状態遷移設計」が「該当なし」だけです。「該当なし: <理由>」の形で理由を書く"
    ]


# ---- 第6章: 個人情報ありテーブルの言及漏れ ----


def test_pii_table_omitted_from_chapter6_fails(tmp_path):
    text = without_line("| TBL-001 (`users`) |")
    assert check(tmp_path, text) == [
        (
            line_of(text, "| TBL-001 | `users` |"),
            "個人情報が「あり」のテーブル「TBL-001」(users) について、"
            "章「保持期間・個人情報・移行方針」に保護・保持期間・削除/匿名化の言及がありません",
        )
    ]


def test_marking_another_table_pii_without_updating_chapter6_fails(tmp_path):
    text = with_cell("| TBL-002 | `items` |", 5, "あり")
    messages = messages_of(tmp_path, text)
    assert len(messages) == 1
    assert "テーブル「TBL-002」(items) は一覧で個人情報が「あり」ですが" in messages[0]


def test_pii_table_missing_deletion_policy_in_chapter6_fails(tmp_path):
    text = with_cell("| TBL-001 (`users`) |", 3, "退職後の扱いは運用手順に従う")
    messages = messages_of(tmp_path, text)
    assert messages == [
        "個人情報が「あり」のテーブル「TBL-001」(users) について、"
        "章「保持期間・個人情報・移行方針」に「削除/匿名化」の言及がありません"
    ]


def test_pii_table_mentioned_in_chapter6_prose_passes(tmp_path):
    base = without_block("## 保持期間・個人情報・移行方針")
    prose = (
        "## 保持期間・個人情報・移行方針\n\n"
        "`users` は氏名・メールアドレスの個人情報を保持するため保存時暗号化とアクセス制限を適用し、"
        "在籍中および退職後 30 日以内に物理削除する。"
        "`items`、`reservations`、`idempotency_keys` は保持期間経過後にバッチで物理削除する。\n\n"
        "移行方針: SQL マイグレーションで版管理する。\n\n"
        "## 未確認事項\n"
    )
    text = replaced("## 未確認事項\n", prose, base)
    assert check(tmp_path, text) == []


def test_sql_null_not_null_and_duplicates_checked(tmp_path):
    sql_null = with_cell(
        "| `retired_at` | TIMESTAMPTZ | 可 |",
        2,
        "NULL",
        with_cell("| `user_id` | VARCHAR(64) | 不可 | なし | PK |", 2, "NOT NULL"),
    )
    assert check(tmp_path, sql_null) == []
    bad_null = with_cell("| `user_id` | VARCHAR(64) | 不可 | なし | PK |", 2, "必須")
    assert any("の NULL「必須」は使えません" in m for m in messages_of(tmp_path, bad_null))

    dup_col = replaced(
        "| `name` | VARCHAR(100) |",
        "| `asset_code` | VARCHAR(20) | 不可 | なし | なし | 重複カラム |\n| `name` | VARCHAR(100) |",
    )
    assert any("詳細定義「TBL-002」のカラム名「asset_code」が重複しています" in m for m in messages_of(tmp_path, dup_col))

    dup_stm = with_cell("| STM-002 |", 0, "STM-001")
    assert any("遷移ID「STM-001」が重複しています" in m for m in messages_of(tmp_path, dup_stm))


@pytest.mark.parametrize(
    "value",
    ["未定 " * 1000, "(" * 3000, "TBL-999 " * 1000, "x" + " " * 3000],
    ids=["undecided_1000", "parens_3000", "unknown_tbl_1000", "spaces_3000"],
)
def test_long_values_finish_quickly(tmp_path, value):
    path = tmp_path / "long-data-design.md"
    path.write_text(with_cell("| TBL-002 | `items` |", 6, value), encoding="utf-8")
    assert subprocess.run([sys.executable, str(CHECK), str(path)], capture_output=True, timeout=30).returncode == 1


# ---- 未定値・プレースホルダー・テンプレート引用・除外ルール ----


@pytest.mark.parametrize("value", ["未定", "**未定**", "調整中", "要確認", "-", "—", "- (後で決める)", "後日決定"])
def test_undecided_values_fail(tmp_path, value):
    text = with_cell("| TBL-002 | `items` |", 3, value)
    problems = without_marks(check(tmp_path, text))
    assert len(problems) == 1, problems
    assert problems[0][0] == line_of(text, "| TBL-002 | `items` |")
    assert problems[0][1].startswith("エンティティ・テーブル一覧「TBL-002」の「概要」が未設定です")


@pytest.mark.parametrize("mark", ["TODO", "TBD", "○○", "<テーブル名>", "<table_name>", "<COLUMN_NAME>"])
def test_placeholders_fail_with_line_number(tmp_path, mark):
    text = replaced("新規構築サービスのため", f"新規構築サービスのため {mark}")
    assert check(tmp_path, text) == [
        (line_of(text, "移行方針:"), f"未記入の印「{mark}」が残っています")
    ]


@pytest.mark.parametrize(
    "safe_expr",
    [
        "一行目<br>二行目",
        "CHECK (0 < version AND version > 0)",
        "応答時間は <100ms、保持は <30日",
        "型は ARRAY<TEXT> または Map<String, Object> に相当する JSONB",
    ],
)
def test_html_tags_inequalities_and_type_args_are_not_flagged_as_placeholders(tmp_path, safe_expr):
    text = with_cell("| `name` | VARCHAR(100) |", 5, f"備品の名称。{safe_expr}")
    assert check(tmp_path, text) == []


def test_leftover_template_quote_fails(tmp_path):
    text = replaced("## ER図\n", "## ER図\n\n> 書き終えたら消す説明\n")
    assert check(tmp_path, text) == [
        (
            line_of(text, "> 書き終えたら消す説明"),
            "テンプレートの書き方の説明 (行頭が「>」の引用) が残っています。消す。"
            "資料などを引用するときは、コードブロックに入れる",
        )
    ]


def test_no_open_questions_passes_and_invalid_deadline_fails(tmp_path):
    no_q = without_block("## 未確認事項") + "\n## 未確認事項\n\nなし\n"
    assert check(tmp_path, no_q) == []
    bad_date = with_cell("| Q-001 |", 3, "2027-02-29")
    assert messages_of(tmp_path, bad_date) == [
        "未確認事項「Q-001」の期限「2027-02-29」が 2026-12-25 の形式 (YYYY-MM-DD) の実在する日付ではありません"
    ]


# ---- SKILL.md フロントマターと構成 ----


def test_skill_frontmatter_and_required_sections():
    text = SKILL_MD.read_text(encoding="utf-8")
    m = re.match(r"\A---\n(.*?)\n---\n", text, flags=re.DOTALL)
    assert m, "SKILL.md の先頭にフロントマターがない"
    fm_lines = m.group(1).splitlines()
    assert "name: data-design-writer" in fm_lines
    desc_lines = [line for line in fm_lines if line.startswith("description: ")]
    assert len(desc_lines) == 1
    raw_desc = desc_lines[0][len("description: "):].strip()
    assert raw_desc.startswith('"') and raw_desc.endswith('"') and len(raw_desc) > 20
    for heading in ("起動条件", "収録物", "入力の聞き取り項目", "作成手順", "検査手順", "完了条件", "検査スクリプト"):
        assert f"\n## {heading}\n" in text
    body_before_agent_table = text.split("\n## 置き場と呼び方\n", 1)[0]
    assert "/sdd:" not in body_before_agent_table
    assert "/docs-tools:" not in body_before_agent_table


# ---- クロスレビュー回帰検査 (ReDoS・区切り行・バックスラッシュ・日本語型引数・関数インデックス・BOM) ----


def test_heading_with_2000_spaces_finishes_under_50ms_and_preserves_hash_titles(tmp_path):
    assert MODULE.heading_text("データ設計方針" + " " * 2000) == "データ設計方針"
    assert MODULE.heading_text("データ設計方針   ### ") == "データ設計方針"
    assert MODULE.heading_text("C# ") == "C#"
    assert MODULE.heading_text("### ") == "###"

    padded = replaced("## データ設計方針\n", "## データ設計方針" + " " * 2000 + "\n")
    path = tmp_path / "long_heading.md"
    path.write_text(padded, encoding="utf-8")
    t0 = time.perf_counter()
    problems = MODULE.DataDesign(path).run()
    elapsed = time.perf_counter() - t0
    assert problems == []
    assert elapsed < 0.05, f"見出し解析が遅すぎます: {elapsed:.4f}s"


@pytest.mark.parametrize("bad_sep, expected_cols", [
    ("|---|", 1),
    ("|---|---|---|", 3),
])
def test_separator_row_column_count_mismatch_fails(tmp_path, bad_sep, expected_cols):
    text = replaced("| 項目 | 内容 |\n|---|---|", f"| 項目 | 内容 |\n{bad_sep}")
    msgs = messages_of(tmp_path, text)
    assert any(
        f"表の区切り行の列数 ({expected_cols}) が見出しの列数 (2) と一致していません" in m
        for m in msgs
    ), msgs


def test_cells_consecutive_backslashes_and_table_overflow(tmp_path):
    assert MODULE.cells(r"| A \| B | C |") == ["A | B", "C"]
    assert MODULE.cells(r"| A \\| B | C |") == ["A \\", "B", "C"]
    assert MODULE.cells(r"| A \\\| B | C |") == ["A \\| B", "C"]
    assert MODULE.cells(r"| A | B \\|") == ["A", "B \\"]

    escaped_pipe = replaced("| 版 | 1.0 |", r"| 版 | 1.0 \| 初版 |")
    assert check(tmp_path, escaped_pipe) == []

    escaped_backslash = replaced("| 版 | 1.0 |", r"| 版 | 1.0 \\| 余分 |")
    assert any("表の行のセルが見出しの列より多くあります" in m for m in messages_of(tmp_path, escaped_backslash))


def test_japanese_type_arguments_pass_while_real_placeholders_fail(tmp_path):
    safe = with_cell(
        "| `name` | VARCHAR(100) |",
        5,
        "備品の名称。アプリ層では List<顧客>、Map<種別, 件数>、entity_list<備品> として扱う",
    )
    assert check(tmp_path, safe) == []

    for bad_mark in ("<サービス名>", "（<対象名>）"):
        bad = with_cell("| `name` | VARCHAR(100) |", 5, f"備品の名称 {bad_mark}")
        assert any("未記入の印" in m for m in messages_of(tmp_path, bad))


@pytest.mark.parametrize(
    "expr",
    [
        "`lower(email)`",
        "`LOWER(email) ASC`",
        "`coalesce(retired_at, '9999-12-31'::timestamptz)`",
        "`coalesce(retired_at, created_at)`",
        "`created_at DESC NULLS LAST, email ASC`",
    ],
)
def test_functional_and_directional_index_columns_pass(tmp_path, expr):
    text = with_cell("| `uq_users_email` |", 1, expr)
    assert check(tmp_path, text) == []


@pytest.mark.parametrize(
    "bad_expr, missing_col",
    [
        ("`lower(ghost_email)`", "ghost_email"),
        ("`coalesce(retired_at, ghost_col)`", "ghost_col"),
    ],
)
def test_functional_index_with_nonexistent_column_fails(tmp_path, bad_expr, missing_col):
    text = with_cell("| `uq_users_email` |", 1, bad_expr)
    assert messages_of(tmp_path, text) == [
        f"TBL-001 のインデックス「uq_users_email」の対象カラム「{missing_col}」が詳細定義「TBL-001」のカラム定義にありません"
    ]


def test_utf8_bom_file_passes(tmp_path):
    bom_path = tmp_path / "data-bom.md"
    bom_path.write_bytes(b"\xef\xbb\xbf" + SAMPLE.read_bytes())
    code, out, err = run(bom_path)
    assert (code, err) == (0, ""), out
    assert out.splitlines()[-1] == "NG: 0件"
