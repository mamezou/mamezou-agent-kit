"""design-check.py の回帰検査。実行: python3 -m pytest plugins/sdd/tests/test_design_check.py

軽量・詳細の2本の完成サンプル、不良例 fixture、2本のテンプレート、および各種違反パターンと
プレースホルダー誤検知防止 (HTML タグ・不等号・型引数) をオフラインで検証する。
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
SKILL = PLUGIN / "skills" / "design-writer"
SKILL_MD = SKILL / "SKILL.md"
CHECK = SKILL / "scripts" / "design-check.py"
LIGHT_TEMPLATE = SKILL / "templates" / "design-light.md"
FULL_TEMPLATE = SKILL / "templates" / "design-full.md"
LIGHT_SAMPLE = SKILL / "samples" / "booking-design-light-sample.md"
FULL_SAMPLE = SKILL / "samples" / "booking-design-full-sample.md"
BAD_FIXTURE = TESTS / "fixtures" / "design-bad.md"

LIGHT_CHAPTERS = [
    "設計方針と制約",
    "コンポーネント構成",
    "主要フロー",
    "データ構造と状態",
    "インターフェース要点",
    "設計判断と未確認事項",
]
FULL_CHAPTERS = [
    "アーキテクチャ概要と方針",
    "コンポーネントと責務境界",
    "業務・画面・非同期フロー",
    "横断設計方針",
    "関連設計書・ADRマップ",
    "トレードオフと制約",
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
    spec = importlib.util.spec_from_file_location("design_check", CHECK)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


MODULE = load_check()


def run_cli(*args):
    """サブプロセスで design-check.py を実行し、(終了コード, 標準出力, 標準エラー) を返す。"""
    result = subprocess.run(
        [sys.executable, str(CHECK), *(str(a) for a in args)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
        env={**os.environ, "PYTHONIOENCODING": "utf-8"},
    )
    return result.returncode, result.stdout, result.stderr


def check_doc(tmp_path, text, mode="auto"):
    """[(1始まりの行番号または None, 文言)] を返す。"""
    path = tmp_path / "design.md"
    path.write_text(text, encoding="utf-8")
    doc = MODULE.DesignDocument(path, requested_mode=mode)
    problems = doc.run()
    return [(None if i is None else i + 1, msg) for i, msg in problems], doc


def messages_of(tmp_path, text, mode="auto"):
    problems, _ = check_doc(tmp_path, text, mode=mode)
    return [msg for _, msg in problems]


def light_text():
    return LIGHT_SAMPLE.read_text(encoding="utf-8")


def full_text():
    return FULL_SAMPLE.read_text(encoding="utf-8")


def replaced(text, old, new):
    assert text.count(old) == 1, f"「{old}」が1回だけあるはず (実際: {text.count(old)}回)"
    return text.replace(old, new)


def without_block(text, heading):
    """指定した見出しから、同じか上の階層の次の見出しの手前までを削除する。"""
    lines = text.splitlines()
    matches = [i for i, line in enumerate(lines) if line.startswith(heading)]
    assert len(matches) == 1, f"「{heading}」で始まる行が1つだけあるはず: {matches}"
    start = matches[0]
    level = len(heading) - len(heading.lstrip("#"))
    end = next(
        (i for i in range(start + 1, len(lines)) if re.match(rf"#{{1,{level}}} ", lines[i])),
        len(lines),
    )
    return "\n".join(lines[:start] + lines[end:]) + "\n"


# ---- SKILL.md フロントマター・ポータビリティ ----


def test_skill_frontmatter_and_portability():
    md = SKILL_MD.read_text(encoding="utf-8")
    m = re.match(r"\A---\n(.*?)\n---\n", md, re.DOTALL)
    assert m, "SKILL.md の先頭にフロントマターがない"
    fm_lines = m.group(1).splitlines()
    assert "name: design-writer" in fm_lines
    desc_lines = [line for line in fm_lines if line.startswith("description: ")]
    assert len(desc_lines) == 1
    desc_raw = desc_lines[0].split("description: ", 1)[1]
    assert desc_raw.startswith('"') and desc_raw.endswith('"'), "description は二重引用符で囲むこと"

    script_src = CHECK.read_text(encoding="utf-8")
    assert "# Skill は単独でコピーして使うため、共通化しない" in script_src


# ---- 完成サンプル2本・テンプレート2本・不良例 fixture ----


@pytest.mark.parametrize(
    "sample_path, explicit_mode, chapters",
    [
        (LIGHT_SAMPLE, "light", LIGHT_CHAPTERS),
        (FULL_SAMPLE, "full", FULL_CHAPTERS),
    ],
)
def test_samples_pass_auto_and_explicit_mode(sample_path, explicit_mode, chapters):
    text = sample_path.read_text(encoding="utf-8")
    assert re.findall(r"^## (.*)$", text, flags=re.MULTILINE) == chapters
    for args in ([sample_path], ["--mode", explicit_mode, sample_path]):
        code, out, err = run_cli(*args)
        assert (code, err) == (0, ""), out
        tail = out.splitlines()[-2:]
        assert tail == ["コンポーネント: 4件、フロー: 3件", "NG: 0件"]


def test_samples_share_common_booking_ids_and_exclude_superseded_adr():
    expected_cmps = {"CMP-001", "CMP-002", "CMP-003", "CMP-004"}
    expected_flws = {"FLW-001", "FLW-002", "FLW-003"}
    for path in (LIGHT_SAMPLE, FULL_SAMPLE):
        doc = MODULE.DesignDocument(path)
        assert doc.run() == []
        assert set(doc.components) == expected_cmps
        assert set(doc.flows) == expected_flws
        assert "備品予約サービス (架空)" in path.read_text(encoding="utf-8")

    full = full_text()
    for tid in ("TBL-001", "TBL-002", "TBL-003", "TBL-004"):
        assert tid in full
    for aid in ("API-001", "API-002", "API-003", "API-004", "API-005", "API-006", "API-007", "API-008"):
        assert aid in full
    assert "ADR-0002" in full
    assert "ADR-0003" in full
    assert "ADR-0001" not in full
    assert "ADR-0001" not in light_text()


@pytest.mark.parametrize(
    "template_path, chapters",
    [
        (LIGHT_TEMPLATE, LIGHT_CHAPTERS),
        (FULL_TEMPLATE, FULL_CHAPTERS),
    ],
)
def test_templates_have_required_chapters_and_only_template_marks(tmp_path, template_path, chapters):
    text = template_path.read_text(encoding="utf-8")
    assert re.findall(r"^## (.*)$", text, flags=re.MULTILINE) == chapters
    msgs = messages_of(tmp_path, text)
    others = [m for m in msgs if not m.startswith(("未記入の印「", "テンプレートの書き方の説明"))]
    assert others == []
    assert any(m.startswith("未記入の印「<設計書名>」") for m in msgs)
    assert any(m.startswith("テンプレートの書き方の説明") for m in msgs)
    code, out, _ = run_cli(template_path)
    assert code == 1
    assert out.splitlines()[-1].startswith("NG: ")


def test_bad_fixture_fails_with_expected_violations():
    code, out, err = run_cli(BAD_FIXTURE)
    assert (code, err) == (1, ""), out
    expected_snippets = [
        "テンプレートの書き方の説明",
        "必須の章「トレードオフと制約」がありません",
        "設計の前提の表の「設計責任者」が未設定です",
        "最終更新日「2026年12月26日」",
        "mermaid コードブロックの先頭「pie」が有効な図種別",
        "コンポーネント表に存在しないコンポーネントID「CMP-999」",
        "フロー表に存在しないフローID「FLW-999」",
        "コンポーネントID「CMP-001」が重複しています",
        "「対応要件ID」に REQ-001 形式の要件IDがありません",
        "コンポーネントID「CMP-3」が CMP-001 の形式ではありません",
        "「種別」が「画面」、「API」、「非同期」、「バッチ」、「業務」のどれでもありません",
        "章「業務・画面・非同期フロー」に mermaid コードブロックがありません",
        "章「横断設計方針」に「エラー処理:」の行がありません",
        "「トランザクション・冪等性」が未設定です",
        "「ログ・監視」が未設定です",
        "「参照先または方針」に参照先のファイルパスまたは ID がありません",
        "「対象外 (理由)」のように理由を添えて書く",
        "関連設計書・ADRマップの表の「区分」に「設計判断 (ADR)」の行がありません",
        "確認番号「Q-1」が Q-001 の形式ではありません",
        "未記入の印「TODO」",
        "未記入の印「<未入力の質問>」",
    ]
    for snippet in expected_snippets:
        assert snippet in out, f"期待した違反が出力にない: {snippet}\n---\n{out}"
    assert out.splitlines()[-2].startswith("コンポーネント: ")
    assert out.splitlines()[-1].startswith("NG: ")


def test_cli_invalid_arguments_and_missing_file_return_2(tmp_path):
    assert run_cli()[0] == 2
    assert run_cli("--mode", "unknown", LIGHT_SAMPLE)[0] == 2
    assert run_cli("--unknown-flag", LIGHT_SAMPLE)[0] == 2
    code, _, err = run_cli(tmp_path / "does-not-exist.md")
    assert code == 2 and "設計書を読めません" in err


# ---- モード自動推定・モード不一致 ----


def test_missing_design_mode_infers_from_headings_and_reports_ng(tmp_path):
    light_no_mode = replaced(light_text(), "| 設計モード | 軽量 |\n", "| 設計モード |  |\n")
    msgs, doc = check_doc(tmp_path, light_no_mode)
    assert doc.mode == "light"
    assert [m for _, m in msgs] == ["設計の前提の表の「設計モード」が空です"]

    full_missing_mode = replaced(full_text(), "| 設計モード | 詳細 |\n", "")
    msgs_full, doc_full = check_doc(tmp_path, full_missing_mode)
    assert doc_full.mode == "full"
    assert [m for _, m in msgs_full] == ["設計の前提の表に「設計モード」がありません"]


def test_explicit_mode_mismatch_with_metadata_fails(tmp_path):
    msgs = messages_of(tmp_path, light_text(), mode="full")
    assert any("指定されたモード (--mode full / 詳細) と一致しません" in m for m in msgs)


# ---- 章欠落・重複・順序違い・章番号許容 ----


@pytest.mark.parametrize("chapter", LIGHT_CHAPTERS)
def test_light_missing_chapter_fails(tmp_path, chapter):
    text = without_block(light_text(), f"## {chapter}")
    assert f"必須の章「{chapter}」がありません" in messages_of(tmp_path, text)


@pytest.mark.parametrize("chapter", FULL_CHAPTERS)
def test_full_missing_chapter_fails(tmp_path, chapter):
    text = without_block(full_text(), f"## {chapter}")
    assert f"必須の章「{chapter}」がありません" in messages_of(tmp_path, text)


def test_chapter_wrong_order_and_duplicate_fail(tmp_path):
    base = light_text()
    part_before, rest = base.split("## データ構造と状態\n", 1)
    data_sec, after_iface = rest.split("## インターフェース要点\n", 1)
    iface_sec, tail = after_iface.split("## 設計判断と未確認事項\n", 1)
    swapped = (
        part_before
        + "## インターフェース要点\n"
        + iface_sec
        + "## データ構造と状態\n"
        + data_sec
        + "## 設計判断と未確認事項\n"
        + tail
    )
    assert any("必須の章の順が違います" in m for m in messages_of(tmp_path, swapped))

    duplicated = base + "\n## 設計方針と制約\n\n追記の方針。\n"
    assert any("必須の章「設計方針と制約」が2回あります" in m for m in messages_of(tmp_path, duplicated))


def test_numbered_chapters_pass(tmp_path):
    text = full_text()
    for idx, name in enumerate(FULL_CHAPTERS, start=1):
        text = replaced(text, f"## {name}\n", f"## {idx}. {name}\n")
    assert messages_of(tmp_path, text) == []


# ---- ID重複・参照切れ・対応要件ID欠落 ----


def test_duplicate_component_and_flow_ids_fail(tmp_path):
    dup_cmp = replaced(light_text(), "| CMP-004 |", "| CMP-003 |")
    msgs = messages_of(tmp_path, dup_cmp)
    assert any("コンポーネントID「CMP-003」が重複しています" in m for m in msgs)
    assert any("存在しないコンポーネントID「CMP-004」を参照しています" in m for m in msgs)

    dup_flw = replaced(full_text(), "| FLW-003 |", "| FLW-002 |")
    msgs_flw = messages_of(tmp_path, dup_flw)
    assert any("フローID「FLW-002」が重複しています" in m for m in msgs_flw)
    assert any("存在しないフローID「FLW-003」を参照しています" in m for m in msgs_flw)


def test_dangling_reference_in_prose_and_range_fails(tmp_path):
    bad_ref = replaced(
        light_text(),
        "### FLW-001〜FLW-003 の処理ステップ",
        "### FLW-001〜FLW-004 と CMP-010 の処理ステップ",
    )
    msgs = messages_of(tmp_path, bad_ref)
    assert any("存在しないフローID「FLW-004」を参照しています" in m for m in msgs)
    assert any("存在しないコンポーネントID「CMP-010」を参照しています" in m for m in msgs)


def test_missing_req_id_in_component_or_flow_fails(tmp_path):
    no_cmp_req = replaced(light_text(), "| REQ-001, REQ-002 |", "| 備品検索・登録要件 |")
    assert any(
        "コンポーネント構成「CMP-002」の「対応要件ID」に REQ-001 形式の要件IDがありません" in m
        for m in messages_of(tmp_path, no_cmp_req)
    )

    no_flw_req = replaced(full_text(), "| FLW-003 | API | 予約取消フロー | REQ-006 |", "| FLW-003 | API | 予約取消フロー | REQ-6 |")
    assert any(
        "業務・画面・非同期フロー「FLW-003」の「対応要件ID」に REQ-001 形式の要件IDがありません" in m
        for m in messages_of(tmp_path, no_flw_req)
    )


# ---- Mermaid 欠落・不正図種別・軽量モード固有表現 ----


def test_mermaid_missing_and_invalid_type_fail(tmp_path):
    no_arch_mermaid = re.sub(
        r"```mermaid\nflowchart LR.*?```\n",
        "",
        full_text(),
        count=1,
        flags=re.DOTALL,
    )
    assert "章「アーキテクチャ概要と方針」に mermaid コードブロックがありません" in messages_of(
        tmp_path, no_arch_mermaid
    )

    bad_diagram = replaced(full_text(), "flowchart LR", "gantt")
    msgs = messages_of(tmp_path, bad_diagram)
    assert any("mermaid コードブロックの先頭「gantt」が有効な図種別" in m for m in msgs)


@pytest.mark.parametrize(
    "diagram_header",
    [
        "flowchart TD\n    A --> B",
        "graph LR\n    A --> B",
        "sequenceDiagram\n    A->>B: msg",
        "stateDiagram\n    [*] --> Active",
        "stateDiagram-v2\n    [*] --> Active",
        "erDiagram\n    ITEM ||--o{ RESERVATION : has",
        "classDiagram\n    class Reservation",
    ],
)
def test_all_valid_mermaid_types_pass(tmp_path, diagram_header):
    text = re.sub(
        r"```mermaid\nflowchart LR.*?```",
        f"```mermaid\n{diagram_header}\n```",
        full_text(),
        count=1,
        flags=re.DOTALL,
    )
    assert messages_of(tmp_path, text) == []


def test_light_flow_requires_mermaid_or_numbered_steps_and_supports_no_persistence(tmp_path):
    only_steps = re.sub(r"```mermaid\n.*?```\n\n", "", light_text(), count=1, flags=re.DOTALL)
    assert messages_of(tmp_path, only_steps) == []

    neither = re.sub(r"^[0-9]+\. .*$", "- 箇条書きに変更", only_steps, flags=re.MULTILINE)
    assert any("章「主要フロー」に mermaid コードブロックまたは番号付きステップ" in m for m in messages_of(tmp_path, neither))

    no_persist = re.sub(
        r"## データ構造と状態\n\n.*?\n\n## インターフェース要点",
        "## データ構造と状態\n\n永続化なし: ステートレスなフォーマット変換のみを行いデータベースを持たないため\n\n## インターフェース要点",
        light_text(),
        count=1,
        flags=re.DOTALL,
    )
    assert messages_of(tmp_path, no_persist) == []

    no_questions = re.sub(
        r"\| 確認番号 \| 内容 \| 確認先 \| 期限 \| 状態 \|\n(?:\|.*\|\n)+",
        "未確認事項: なし\n",
        light_text(),
    )
    assert messages_of(tmp_path, no_questions) == []


# ---- 横断設計方針の見出し語・未定値・プレースホルダー誤検知防止 ----


@pytest.mark.parametrize("label", ["認証・認可", "エラー処理", "トランザクション・冪等性", "ログ・監視"])
def test_missing_or_undecided_cross_cutting_label_fails(tmp_path, label):
    removed = re.sub(rf"^{re.escape(label)}: .*\n", "", full_text(), flags=re.MULTILINE)
    assert f"章「横断設計方針」に「{label}:」の行がありません" in messages_of(tmp_path, removed)

    undecided_val = re.sub(rf"^{re.escape(label)}: .*\n", f"{label}: 未定 (後日検討)\n", full_text(), flags=re.MULTILINE)
    assert any(f"「{label}」が未設定です" in m for m in messages_of(tmp_path, undecided_val))


def test_placeholder_detection_and_false_positive_prevention(tmp_path):
    safe_line = (
        "\n補足: HTMLタグ <br>、<br/>、<code>id</code>、不等号 starts_at < ends_at、"
        "starts_at<ends_at、応答時間 < 200ms、<200ms、エラー率 <1%、0 < 件数 <= 100、0<件数、"
        "型引数 List<String>、Map<String, Object>、Promise<Reservation>、"
        "Array<item_id>、List<予約>、Result<Booking, BookingError> を含む。\n"
    )
    text_with_safe_constructs = replaced(
        light_text(),
        "## コンポーネント構成\n",
        safe_line + "\n## コンポーネント構成\n",
    )
    assert messages_of(tmp_path, text_with_safe_constructs) == []

    for bad_mark in ("<未記入の項目>", "<resource_name>", "TODO", "TBD", "○○", "{{placeholder}}"):
        polluted = replaced(
            light_text(),
            "## コンポーネント構成\n",
            f"\n残っている印: {bad_mark}\n\n## コンポーネント構成\n",
        )
        msgs = messages_of(tmp_path, polluted)
        assert any("未記入の印" in m for m in msgs), f"{bad_mark} が検出されなかった: {msgs}"


def test_empty_chapter_and_empty_mermaid_and_flow_mermaid_missing_fail(tmp_path):
    empty_tradeoff = re.sub(
        r"## トレードオフと制約\n\n.*?\n\n## 未確認事項",
        "## トレードオフと制約\n\n## 未確認事項",
        full_text(),
        count=1,
        flags=re.DOTALL,
    )
    assert "章「トレードオフと制約」の中身がありません" in messages_of(tmp_path, empty_tradeoff)

    no_flow_mermaid = re.sub(
        r"```mermaid\nsequenceDiagram.*?```\n",
        "",
        full_text(),
        count=1,
        flags=re.DOTALL,
    )
    assert "章「業務・画面・非同期フロー」に mermaid コードブロックがありません" in messages_of(
        tmp_path, no_flow_mermaid
    )

    empty_mermaid = re.sub(
        r"```mermaid\nsequenceDiagram.*?```",
        "```mermaid\n   \n```",
        full_text(),
        count=1,
        flags=re.DOTALL,
    )
    assert "mermaid コードブロックの中身がありません" in messages_of(tmp_path, empty_mermaid)


def test_related_map_and_open_questions_and_reversed_ranges(tmp_path):
    bad_state = replaced(full_text(), "| 監視・運用手順 | 本番切り替え前に `observability-design` および `runbook-writer` で SLO・復旧手順書 `docs/ops/booking-runbook.md` を整備する方針 | 作成予定 |", "| 監視・運用手順 | 本番切り替え前に整備する方針 | 進行中 |")
    assert any("「状態」が「作成済み」、「作成予定」、「対象外」のどれでもありません" in m for m in messages_of(tmp_path, bad_state))

    contradiction = replaced(
        full_text(),
        "| 非同期メッセージング設計 | 対象外 (現行スコープはすべて同期 REST API で完結し、イベントブローカーや非同期ワーカーを持たないため) | 対象外 |",
        "| 非同期メッセージング設計 | 対象外 (同期のみのため) | 作成済み |",
    )
    assert any("「参照先または方針」が対象外ですが、「状態」が「作成済み」になっています" in m for m in messages_of(tmp_path, contradiction))

    full_no_questions = re.sub(
        r"## 未確認事項\n\n.*",
        "## 未確認事項\n\nなし\n",
        full_text(),
        count=1,
        flags=re.DOTALL,
    )
    assert messages_of(tmp_path, full_no_questions) == []

    dup_q = replaced(full_text(), "| Q-002 |", "| Q-001 |")
    assert any("確認番号「Q-001」が重複しています" in m for m in messages_of(tmp_path, dup_q))

    rev_range = replaced(light_text(), "### FLW-001〜FLW-003 の処理ステップ", "### FLW-003〜FLW-001 の処理ステップ")
    assert any("フローID の範囲「FLW-003〜FLW-001」の始まりが、終わりより後の番号です" in m for m in messages_of(tmp_path, rev_range))

    code, out, err = run_cli("--mode=light", LIGHT_SAMPLE)
    assert (code, err) == (0, "")
    assert out.splitlines()[-1] == "NG: 0件"


# ---- クロスレビュー回帰検査 (ReDoS・区切り行・バックスラッシュ・日本語型引数・BOM・用語整合) ----


def test_heading_with_2000_spaces_finishes_under_50ms_and_preserves_hash_titles(tmp_path):
    assert MODULE.heading_text("設計方針と制約" + " " * 2000) == "設計方針と制約"
    assert MODULE.heading_text("設計方針と制約   ##  ") == "設計方針と制約"
    assert MODULE.heading_text("C#  ") == "C#"
    assert MODULE.heading_text("###  ") == "###"

    padded = replaced(light_text(), "## 設計方針と制約\n", "## 設計方針と制約" + " " * 2000 + "\n")
    path = tmp_path / "long_heading.md"
    path.write_text(padded, encoding="utf-8")
    t0 = time.perf_counter()
    problems = MODULE.DesignDocument(path).run()
    elapsed = time.perf_counter() - t0
    assert problems == []
    assert elapsed < 0.05, f"見出し解析が遅すぎます: {elapsed:.4f}s"


@pytest.mark.parametrize("bad_sep, expected_cols", [
    ("|---|", 1),
    ("|---|---|---|", 3),
])
def test_separator_row_column_count_mismatch_fails(tmp_path, bad_sep, expected_cols):
    text = replaced(light_text(), "| 項目 | 内容 |\n|---|---|", f"| 項目 | 内容 |\n{bad_sep}")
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

    escaped_pipe = replaced(light_text(), "| 版 | 1.0 |", r"| 版 | 1.0 \| 初版 |")
    assert messages_of(tmp_path, escaped_pipe) == []

    escaped_backslash = replaced(light_text(), "| 版 | 1.0 |", r"| 版 | 1.0 \\| 余分 |")
    assert any("表の行のセルが見出しの列より多くあります" in m for m in messages_of(tmp_path, escaped_backslash))


def test_japanese_type_arguments_and_real_placeholders(tmp_path):
    safe = replaced(
        light_text(),
        "## コンポーネント構成\n",
        "\n補足: List<顧客>、Map<種別, 件数>、custom_cache<備品> を扱う。\n\n## コンポーネント構成\n",
    )
    assert messages_of(tmp_path, safe) == []

    for bad_mark in ("<サービス名>", "（<対象名>）"):
        bad = replaced(
            light_text(),
            "## コンポーネント構成\n",
            f"\n補足: {bad_mark}\n\n## コンポーネント構成\n",
        )
        assert any("未記入の印" in m for m in messages_of(tmp_path, bad))


def test_utf8_bom_file_including_table_at_line_one_passes(tmp_path):
    bom_light = tmp_path / "light-bom.md"
    bom_light.write_bytes(b"\xef\xbb\xbf" + LIGHT_SAMPLE.read_bytes())
    code, out, err = run_cli(bom_light)
    assert (code, err) == (0, ""), out
    assert out.splitlines()[-1] == "NG: 0件"

    # H1 を省いて 1 行目が BOM + 前提表で始まるケースも BOM 除去により正常認識されること
    no_h1 = "\n".join(light_text().splitlines()[2:]) + "\n"
    bom_table_first = tmp_path / "table-first-bom.md"
    bom_table_first.write_bytes(b"\xef\xbb\xbf" + no_h1.encode("utf-8"))
    assert MODULE.DesignDocument(bom_table_first).run() == []


def test_skill_md_uses_ears_req_and_given_when_then_ac_terminology():
    md = SKILL_MD.read_text(encoding="utf-8")
    assert "EARS 指針の `REQ-*`" in md
    assert "Given/When/Then 形式の `AC-*`" in md
    assert "EARS 形式の受け入れ条件" not in md

