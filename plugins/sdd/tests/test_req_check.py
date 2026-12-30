"""req-check.py と、機能要件・受け入れ条件定義書のサンプル・テンプレート・質問集の回帰検査。

実行: python3 -m pytest plugins/sdd/tests/test_req_check.py

サンプルを1か所ずつ書き換えた文書を一時ディレクトリに作り、終了コードと [NG] の行を確かめる。
ネットワークには接続しない。
"""

from pathlib import Path
import ast
import contextlib
import importlib.util
import io
import os
import re
import socket
import subprocess
import sys
import time

import pytest


TESTS = Path(__file__).resolve().parent
SKILL = TESTS.parent / "skills" / "req-writer"
CHECK = SKILL / "scripts" / "req-check.py"
SAMPLE = SKILL / "samples" / "booking-req-sample.md"
TEMPLATE = SKILL / "templates" / "req.md"
QUESTIONS = SKILL / "references" / "hearing-questions.md"
SKILL_MD = SKILL / "SKILL.md"
BAD = TESTS / "fixtures" / "req-bad.md"

REQUIRED_SECTIONS = (
    "目的とスコープ",
    "アクターと用語定義",
    "機能要件一覧",
    "受け入れ条件",
    "画面・業務ルール補足",
    "非機能・外部制約への参照",
    "未確認事項",
)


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


MODULE = load_module()


def run(path, cwd=None):
    """(終了コード, [NG] の行の一覧, 出力の全文) を返す。"""
    if cwd is not None:
        result = subprocess.run(
            [sys.executable, str(CHECK), str(path)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=60,
            cwd=cwd,
            env={**os.environ, "PYTHONIOENCODING": "utf-8"},
        )
        code, out_text, err_text = result.returncode, result.stdout, result.stderr
    else:
        stdout, stderr = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            code = MODULE.main([str(CHECK), str(path)])
        out_text, err_text = stdout.getvalue(), stderr.getvalue()
    problems = [line for line in out_text.splitlines() if line.startswith("[NG] ")]
    return code, problems, out_text + err_text


def run_text(tmp_path, text):
    path = tmp_path / "req.md"
    path.write_text(text, encoding="utf-8")
    return run(path)


def replaced(text, old, new):
    assert text.count(old) == 1, f"「{old}」が1回だけあるはず (実際: {text.count(old)}回)"
    return text.replace(old, new)


def sample_with(old, new):
    return replaced(SAMPLE.read_text(encoding="utf-8"), old, new)


def line_of(text, fragment):
    return next(i for i, line in enumerate(text.splitlines(), start=1) if fragment in line)


# ---- サンプル、不良例、テンプレート ----


def test_sample_passes_and_defines_required_ids():
    code, problems, output = run(SAMPLE)
    assert (code, problems) == (0, []), output
    assert output.splitlines()[-2:] == [
        "機能要件: 6件 (有効: 6件)、受け入れ条件: 14件、未確認の欄: 0件",
        "NG: 0件",
    ]
    module = load_module()
    doc = module.Document(str(SAMPLE))
    doc.run()
    assert set(doc.actors) == {"一般利用者", "備品管理者"}
    assert set(doc.requirements) == {f"REQ-00{n}" for n in range(1, 7)}
    expected_acs = {
        "AC-001-01", "AC-001-02",
        "AC-002-01", "AC-002-02", "AC-002-03",
        "AC-003-01", "AC-003-02", "AC-003-03",
        "AC-004-01", "AC-004-02",
        "AC-005-01", "AC-005-02",
        "AC-006-01", "AC-006-02",
    }
    assert set(doc.acceptances) == expected_acs
    assert "ADR-0002" in SAMPLE.read_text(encoding="utf-8")


def test_bad_example_reports_every_problem_with_line_and_reason():
    code, problems, output = run(BAD)
    assert code == 1, output
    assert problems == [
        "[NG] 必須の章「非機能・外部制約への参照」がありません",
        "[NG] 15行目: 目的とスコープの表の「区分」に「対象外」の行がありません",
        "[NG] 32行目: 要件ID「REQ-001」が重複しています (最初は31行目)",
        "[NG] 32行目: 要件「REQ-001」のアクター「システム管理者」が章「アクターと用語定義」の表に定義されていません",
        "[NG] 32行目: 要件「REQ-001」の「要件」に数値を伴わない曖昧な表現「使いやすく」があります",
        "[NG] 33行目: 要件「REQ-003」の「分類」に確認番号がありません。"
        "「未確認 (Q-001)」の形で書き、未確認事項の表に載せる",
        "[NG] 33行目: 要件「REQ-003」の優先度「最優先」が「必須」、「推奨」、「任意」のどれでもありません",
        "[NG] 33行目: 有効な機能要件「REQ-003」に対する受け入れ条件が1件もありません",
        "[NG] 40行目: 条件ID「AC-001-02」の番号 (001) と対象要件ID「REQ-002」が一致していません",
        "[NG] 40行目: 受け入れ条件「AC-001-02」の対象要件ID「REQ-002」が機能要件一覧にありません",
        "[NG] 40行目: 受け入れ条件「AC-001-02」の「期待結果」が未記入です",
        "[NG] 40行目: 未記入の印「TODO」が残っています",
        "[NG] 44行目: 章「画面・業務ルール補足」を該当なしにするときは「該当なし: 理由」の形で理由を書いてください",
    ]
    assert output.splitlines()[-1] == "NG: 13件"


def test_template_has_only_unfilled_and_quote_problems():
    code, problems, output = run(TEMPLATE)
    assert code == 1, output
    assert any("未記入の印「<システム名>」" in p for p in problems), output
    assert any("テンプレートの書き方の説明" in p for p in problems), output
    for problem in problems:
        assert "未記入の印" in problem or "テンプレートの書き方の説明" in problem, problem


def test_every_template_mark_is_detected():
    pattern = load_module().PLACEHOLDER
    text = TEMPLATE.read_text(encoding="utf-8")
    assert [m for m in re.findall(r"<[^<>\n]+>", text) if not pattern.fullmatch(m)] == []


# ---- 章構成・順序・前提表 ----


@pytest.mark.parametrize("title", REQUIRED_SECTIONS)
def test_missing_section_fails(tmp_path, title):
    code, problems, output = run_text(tmp_path, sample_with(f"\n## {title}\n", "\n## 別の章\n"))
    assert code == 1, output
    assert f"[NG] 必須の章「{title}」がありません" in problems, output


def test_wrong_section_order_fails(tmp_path):
    text = SAMPLE.read_text(encoding="utf-8")
    req_part = "## 機能要件一覧\n" + text.split("## 機能要件一覧\n", 1)[1].split("## 受け入れ条件\n", 1)[0]
    ac_part = "## 受け入れ条件\n" + text.split("## 受け入れ条件\n", 1)[1].split("## 画面・業務ルール補足\n", 1)[0]
    swapped = (
        text.split("## 機能要件一覧\n", 1)[0]
        + ac_part
        + req_part
        + "## 画面・業務ルール補足\n"
        + text.split("## 画面・業務ルール補足\n", 1)[1]
    )
    code, problems, output = run_text(tmp_path, swapped)
    assert code == 1, output
    assert any("必須の章の順が違います" in p for p in problems), output


def test_duplicate_section_fails(tmp_path):
    text = SAMPLE.read_text(encoding="utf-8") + "\n## 未確認事項\n\nなし\n"
    code, problems, output = run_text(tmp_path, text)
    assert code == 1, output
    assert any("必須の章「未確認事項」が2回あります" in p for p in problems), output


def test_metadata_validation(tmp_path):
    code, problems, output = run_text(tmp_path, sample_with("| 版 | 1.0 |\n", ""))
    assert code == 1, output
    assert any("先頭の表に「版」がありません" in p for p in problems), output

    code, problems, output = run_text(tmp_path, sample_with("| 最終更新日 | 2026-12-20 |", "| 最終更新日 | 2026-02-30 |"))
    assert code == 1, output
    assert any("最終更新日「2026-02-30」が YYYY-MM-DD の形式の実在する日付ではありません" in p for p in problems), output


# ---- REQ / AC ID、アクター、カバレッジ、廃止要件 ----


@pytest.mark.parametrize("old, new, expected", [
    pytest.param(
        "| REQ-002 | 備品管理 | 備品管理者 |",
        "| REQ-001 | 備品管理 | 備品管理者 |",
        "要件ID「REQ-001」が重複しています",
        id="duplicate-req-id",
    ),
    pytest.param(
        "| REQ-002 | 備品管理 |",
        "| REQ-02 | 備品管理 |",
        "要件ID「REQ-02」が REQ-001 の形式ではありません",
        id="bad-req-id-format",
    ),
    pytest.param(
        "| REQ-002 | 備品管理 | 備品管理者 |",
        "| REQ-002 | 備品管理 | 総務承認者 |",
        "アクター「総務承認者」が章「アクターと用語定義」の表に定義されていません",
        id="undefined-actor",
    ),
    pytest.param(
        "| AC-001-02 | REQ-001 | 異常系 |",
        "| AC-001-01 | REQ-001 | 異常系 |",
        "条件ID「AC-001-01」が重複しています",
        id="duplicate-ac-id",
    ),
    pytest.param(
        "| AC-001-02 | REQ-001 |",
        "| AC-001-2 | REQ-001 |",
        "条件ID「AC-001-2」が AC-001-01 の形式ではありません",
        id="bad-ac-id-format",
    ),
    pytest.param(
        "| AC-001-02 | REQ-001 |",
        "| AC-001-02 | REQ-002 |",
        "条件ID「AC-001-02」の番号 (001) と対象要件ID「REQ-002」が一致していません",
        id="ac-req-prefix-mismatch",
    ),
    pytest.param(
        "| AC-006-02 | REQ-006 |",
        "| AC-099-01 | REQ-099 |",
        "対象要件ID「REQ-099」が機能要件一覧にありません",
        id="ac-targets-nonexistent-req",
    ),
    pytest.param(
        "| AC-001-02 | REQ-001 | 異常系 |",
        "| AC-001-02 | REQ-001 | 準正常系 |",
        "区分「準正常系」が「正常系」、「異常系」、「境界値」のどれでもありません",
        id="bad-ac-type",
    ),
    pytest.param(
        "| HTTP 404（エラーコード `ITEM_NOT_FOUND`）を返す | 自動テスト（API 結合テスト） |",
        "| HTTP 404（エラーコード `ITEM_NOT_FOUND`）を返す | レビューで確認する |",
        "検証方法「レビューで確認する」に「自動テスト」、「統合テスト」、「負荷試験」、「手動確認」のどれも含まれていません",
        id="bad-verification-method",
    ),
    pytest.param(
        "| HTTP 404（エラーコード `ITEM_NOT_FOUND`）を返す |",
        "| 調整中 |",
        "受け入れ条件「AC-001-02」の「期待結果」が未記入です",
        id="undecided-cell-chouseichuu",
    ),
    pytest.param(
        "| HTTP 404（エラーコード `ITEM_NOT_FOUND`）を返す |",
        "| 未定 |",
        "受け入れ条件「AC-001-02」の「期待結果」が未記入です",
        id="undecided-cell-mitei",
    ),
    pytest.param(
        "| HTTP 404（エラーコード `ITEM_NOT_FOUND`）を返す |",
        "| - |",
        "受け入れ条件「AC-001-02」の「期待結果」が未記入です",
        id="undecided-cell-dash",
    ),
])
def test_broken_row_is_reported_with_line(tmp_path, old, new, expected):
    text = sample_with(old, new)
    code, problems, output = run_text(tmp_path, text)
    assert code == 1, output
    line = line_of(text, new)
    assert any(p.startswith(f"[NG] {line}行目: ") and expected in p for p in problems), output


def without_req006_acs(text):
    lines = [line for line in text.splitlines() if not line.startswith("| AC-006-")]
    return "\n".join(lines) + "\n"


def test_active_req_without_ac_fails(tmp_path):
    text = without_req006_acs(SAMPLE.read_text(encoding="utf-8"))
    code, problems, output = run_text(tmp_path, text)
    assert code == 1, output
    line = line_of(text, "| REQ-006 |")
    assert f"[NG] {line}行目: 有効な機能要件「REQ-006」に対する受け入れ条件が1件もありません" in problems, output


def test_deprecated_req_without_ac_passes(tmp_path):
    text = without_req006_acs(SAMPLE.read_text(encoding="utf-8"))
    text = replaced(
        text,
        "| REQ-006 | 予約管理 | 一般利用者、備品管理者 | 利用者が開始時刻前の確定予約に対して取消を要求したとき、"
        "システムは予約の記録を保持したまま取消状態へ変更し、取消済み予約を確定状態へ戻す要求を拒否する | 必須 | 有効 | 合意済み (2026-12-20) |",
        "| REQ-006 | 予約管理 | 一般利用者、備品管理者 | 予約の取消（廃止理由: 初回スコープ見直しにより電話連絡で運用するため） "
        "| 任意 | 廃止 | 合意済み (2026-12-20: 初回対象外へ変更) |",
    )
    code, problems, output = run_text(tmp_path, text)
    assert (code, problems) == (0, []), output
    assert "機能要件: 6件 (有効: 5件)、受け入れ条件: 12件、未確認の欄: 0件" in output


# ---- 目的・用語・補足章の分岐 ----


def test_scope_requires_purpose_text_and_both_in_and_out(tmp_path):
    text = sample_with(
        "社員が社内ポータルやスマートフォン用アプリから備品の空き状況を確認して予約できるようにし、"
        "総務課の台帳転記と重複予約の調整作業をなくす。題材のサービスと数値は、すべて架空のもの。\n",
        "",
    )
    code, problems, output = run_text(tmp_path, text)
    assert code == 1, output
    assert any("章「目的とスコープ」に目的の文がありません" in p for p in problems), output

    only_in = re.sub(r"^\| 対象外 \|.*\n", "", SAMPLE.read_text(encoding="utf-8"), flags=re.MULTILINE)
    code, problems, output = run_text(tmp_path, only_in)
    assert code == 1, output
    assert any("目的とスコープの表の「区分」に「対象外」の行がありません" in p for p in problems), output


def test_no_additional_terms_declaration_passes_and_missing_terms_fails(tmp_path):
    text = re.sub(
        r"\| 用語 \| 定義 \|\n(?:\|.*\n)+",
        "追加の用語定義: なし\n",
        SAMPLE.read_text(encoding="utf-8"),
    )
    code, problems, output = run_text(tmp_path, text)
    assert (code, problems) == (0, []), output

    missing = re.sub(r"\| 用語 \| 定義 \|\n(?:\|.*\n)+", "", SAMPLE.read_text(encoding="utf-8"))
    code, problems, output = run_text(tmp_path, missing)
    assert code == 1, output
    assert any("章「アクターと用語定義」に用語の表がありません" in p for p in problems), output


def test_supplemental_not_applicable_requires_reason(tmp_path):
    base = SAMPLE.read_text(encoding="utf-8")
    with_reason = re.sub(
        r"## 画面・業務ルール補足\n.*?(?=## 非機能・外部制約への参照)",
        "## 画面・業務ルール補足\n\n該当なし: API 専用サービスであり、業務ルールはすべて受け入れ条件に記載したため\n\n",
        base,
        flags=re.DOTALL,
    )
    code, problems, output = run_text(tmp_path, with_reason)
    assert (code, problems) == (0, []), output

    without_reason = replaced(
        with_reason,
        "該当なし: API 専用サービスであり、業務ルールはすべて受け入れ条件に記載したため",
        "該当なし:",
    )
    code, problems, output = run_text(tmp_path, without_reason)
    assert code == 1, output
    assert any("章「画面・業務ルール補足」の該当なしの理由が未記入です" in p for p in problems), output


# ---- 曖昧語と数値免除 ----


@pytest.mark.parametrize("word", [
    "高速に", "十分に", "適切に", "柔軟に", "使いやすく", "速やかに", "適宜", "必要に応じて",
])
def test_vague_words_without_measure_fail(tmp_path, word):
    text = sample_with(
        "| HTTP 404（エラーコード `ITEM_NOT_FOUND`）を返す |",
        f"| エラー内容を{word}表示する |",
    )
    code, problems, output = run_text(tmp_path, text)
    assert code == 1, output
    assert any(f"数値を伴わない曖昧な表現「{word}」があります" in p for p in problems), output


@pytest.mark.parametrize("phrase", [
    "2 秒以内に高速に返す",
    "100 件以下で使いやすく一覧表示する",
    "20 文字以内で適切に検証する",
    "14 日以内の範囲で柔軟に変更できる",
])
def test_vague_words_with_measure_are_exempt(tmp_path, phrase):
    text = sample_with(
        "| HTTP 404（エラーコード `ITEM_NOT_FOUND`）を返す |",
        f"| {phrase} |",
    )
    code, problems, output = run_text(tmp_path, text)
    assert (code, problems) == (0, []), output


def test_id_alone_does_not_exempt_vague_word(tmp_path):
    text = sample_with(
        "| HTTP 404（エラーコード `ITEM_NOT_FOUND`）を返す |",
        "| REQ-001 のエラーを適切に返す |",
    )
    code, problems, output = run_text(tmp_path, text)
    assert code == 1, output
    assert any("数値を伴わない曖昧な表現「適切に」があります" in p for p in problems), output


# ---- 未確認 (Q-001) と未確認事項表の整合 ----


def unresolved_req_sample(q_state="未解決", agreement="協議中", q_ref="Q-001"):
    text = sample_with(
        "| REQ-003 | 予約管理 | 一般利用者、備品管理者 | 利用者が実在する備品と現在より後の 14 日以内の空き期間を指定して予約作成を要求したとき、"
        "システムは要求者を予約者とする確定状態の予約を作成し、同一備品の確定予約と期間が重なる要求を拒否する | 必須 | 有効 | 合意済み (2026-12-18) |",
        f"| REQ-003 | 予約管理 | 一般利用者、備品管理者 | 未確認 ({q_ref}) | 必須 | 有効 | {agreement} |",
    )
    return replaced(
        text,
        "解決済み。14 日以内とし、超える場合は備品管理者が分割予約する運用で合意",
        q_state,
    )


def unresolved_ac_sample(q_state="未解決", req_agreement="協議中"):
    text = sample_with(
        "| 期間重複とみなさず HTTP 201 で確定状態の連続予約を許可して作成する |",
        "| 未確認 (Q-002) |",
    )
    if req_agreement != "合意済み (2026-12-18)":
        text = replaced(
            text,
            "同一備品の確定予約と期間が重なる要求を拒否する | 必須 | 有効 | 合意済み (2026-12-18) |",
            f"同一備品の確定予約と期間が重なる要求を拒否する | 必須 | 有効 | {req_agreement} |",
        )
    return replaced(
        text,
        "解決済み。空白時間は強制せず連続予約を許可することで合意",
        q_state,
    )


def test_unresolved_cells_in_req_and_ac_pass_when_linked(tmp_path):
    code, problems, output = run_text(tmp_path, unresolved_req_sample())
    assert (code, problems) == (0, []), output
    assert "[未確認]" in output and "要件「REQ-003」の「要件」(Q-001)" in output
    assert "未確認の欄: 1件" in output

    code, problems, output = run_text(tmp_path, unresolved_ac_sample())
    assert (code, problems) == (0, []), output
    assert "[未確認]" in output and "受け入れ条件「AC-003-03」の「期待結果」(Q-002)" in output
    assert "未確認の欄: 1件" in output


@pytest.mark.parametrize("builder, expected", [
    pytest.param(
        lambda: unresolved_req_sample(q_ref="Q-099"),
        "確認番号「Q-099」が未確認事項の表にありません",
        id="unlisted-question",
    ),
    pytest.param(
        lambda: unresolved_req_sample(q_state="解決済み。14 日以内で合意"),
        "確認番号「Q-001」は解決済みなのに、要件「REQ-003」の「要件」が未確認のままです",
        id="resolved-question-left-unresolved",
    ),
    pytest.param(
        lambda: unresolved_req_sample(agreement="合意済み (2026-12-18)"),
        "要件「REQ-003」は「要件」が未確認なのに、合意済みになっています",
        id="req-agreed-while-unresolved",
    ),
    pytest.param(
        lambda: unresolved_ac_sample(req_agreement="合意済み (2026-12-18)"),
        "要件「REQ-003」は受け入れ条件「AC-003-03」の「期待結果」が未確認なのに、合意済みになっています",
        id="parent-req-agreed-while-ac-unresolved",
    ),
    pytest.param(
        lambda: sample_with("| REQ-003 | 総務課長 |", "| REQ-099 | 総務課長 |"),
        "確認番号「Q-001」の関連ID「REQ-099」が機能要件一覧にありません",
        id="question-references-unknown-req",
    ),
])
def test_unresolved_inconsistencies_fail(tmp_path, builder, expected):
    code, problems, output = run_text(tmp_path, builder())
    assert code == 1, output
    assert any(expected in p for p in problems), output


# ---- 分割テーブル連結、コードブロック無視、HTMLタグ・不等号の誤検知なし ----


def test_split_tables_are_concatenated(tmp_path):
    header = "| 要件ID | 分類 | アクター | 要件 | 優先度 | 状態 | 合意状況 |\n|---|---|---|---|---|---|---|"
    text = sample_with(
        "| REQ-003 | 予約管理 |",
        f"\n### 予約管理の要件\n\n{header}\n| REQ-003 | 予約管理 |",
    )
    code, problems, output = run_text(tmp_path, text)
    assert (code, problems) == (0, []), output
    assert "機能要件: 6件 (有効: 6件)、受け入れ条件: 14件、未確認の欄: 0件" in output

    broken_split = replaced(
        text,
        f"### 予約管理の要件\n\n{header}",
        "### 予約管理の要件\n\n| 要件ID | 分類 | アクター | 要件 | 優先度 | 状態 |\n|---|---|---|---|---|---|",
    )
    code, problems, output = run_text(tmp_path, broken_split)
    assert code == 1, output
    assert any("機能要件一覧の表に必須の列「合意状況」がありません" in p for p in problems), output


def test_code_blocks_are_ignored_for_structure_quotes_and_vague_words(tmp_path):
    fenced = (
        "\n```markdown\n"
        "## 機能要件一覧\n"
        "| 要件ID | 分類 |\n"
        "|---|---|\n"
        "| REQ-001 | - |\n"
        "> コードブロック内の引用\n"
        "高速に使いやすく表示する。\n"
        "```\n\n"
        "~~~text\n"
        "## 目的とスコープ\n"
        "| 条件ID | 対象要件ID |\n"
        "| AC-999-99 | 未定 |\n"
        "~~~\n"
    )
    text = sample_with("## 未確認事項\n", fenced + "## 未確認事項\n")
    code, problems, output = run_text(tmp_path, text)
    assert (code, problems) == (0, []), output


@pytest.mark.parametrize("snippet", [
    "1行目<br>2行目 と <BR> と <kbd>Enter</kbd>",
    "対象件数が <100 件 で、待機が >2 秒 の場合",
    "cat <<EOF > /etc/booking/app.conf",
    "List<String> と Map<String, Integer> と API <-> DB",
    "<https://example.com/予約仕様>",
    "`高速に` や `使いやすく` という表現は避け、三十分に収める。",
])
def test_html_tags_inequalities_heredocs_and_generics_are_not_false_positives(tmp_path, snippet):
    text = sample_with(
        "題材のサービスと数値は、すべて架空のもの。",
        f"題材のサービスと数値は、すべて架空のもの。{snippet}",
    )
    code, problems, output = run_text(tmp_path, text)
    assert (code, problems) == (0, []), output


@pytest.mark.parametrize("mark_line, expected_marks", [
    ("TODO と TBD と FIXME", ["TODO", "TBD", "FIXME"]),
    ("○○課が <システム名> と <req-id> と {{actor}} を決める", ["○○", "<システム名>", "<req-id>", "{{actor}}"]),
])
def test_placeholders_are_detected(tmp_path, mark_line, expected_marks):
    text = sample_with("題材のサービスと数値は、すべて架空のもの。", mark_line)
    code, problems, output = run_text(tmp_path, text)
    assert code == 1, output
    assert [p.split("行目: ", 1)[1] for p in problems] == [
        f"未記入の印「{m}」が残っています" for m in expected_marks
    ], output


# ---- CLI 終了コード・ポータビリティ・フロントマター ----


def test_usage_and_missing_file_return_code_2(tmp_path):
    missing = subprocess.run(
        [sys.executable, str(CHECK), str(tmp_path / "missing.md")],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
    )
    assert missing.returncode == 2
    assert "定義書を読めません" in missing.stderr

    no_args = subprocess.run(
        [sys.executable, str(CHECK)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
    )
    assert no_args.returncode == 2
    assert "使い方: req-check.py <定義書.md>" in no_args.stderr


def test_script_uses_only_offline_standard_library():
    source = CHECK.read_text(encoding="utf-8")
    assert "Skill は単独でコピーして使うため、共通化しない" in source
    imported = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            imported.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            assert node.level == 0, "相対 import は使わない"
            imported.add(node.module)
    assert imported == {"datetime", "re", "sys"}


def test_skill_frontmatter_and_supporting_docs():
    skill_text = SKILL_MD.read_text(encoding="utf-8")
    m = re.match(r"\A---\n(.*?)\n---\n", skill_text, flags=re.DOTALL)
    assert m, "SKILL.md の先頭にフロントマターがない"
    fm_lines = m.group(1).splitlines()
    assert fm_lines[0] == "name: req-writer"
    assert fm_lines[1].startswith('description: "') and fm_lines[1].endswith('"')
    for heading in ("対象範囲", "使い分け", "収録物", "手順", "検査スクリプト", "対応エージェント別の使い方", "確認"):
        assert f"\n## {heading}\n" in skill_text
    assert "docs/requirements/req-" in skill_text
    assert "docs/specs/req-" not in skill_text
    q_text = QUESTIONS.read_text(encoding="utf-8")
    assert "推測で埋めない" in q_text and "未確認 (Q-001)" in q_text


# ---- クロスレビュー回帰検査 (ReDoS・区切り行・バックスラッシュ・日本語型引数・境界ID・BOM・廃止合意書式) ----


def test_heading_with_2000_spaces_finishes_under_50ms_and_preserves_hash_titles(tmp_path):
    module = load_module()
    assert module.heading_text("目的とスコープ" + " " * 2000) == "目的とスコープ"
    assert module.heading_text("目的とスコープ   ###   ") == "目的とスコープ"
    assert module.heading_text("C#   ") == "C#"
    assert module.heading_text("###   ") == "###"

    padded = sample_with("## 目的とスコープ\n", "## 目的とスコープ" + " " * 2000 + "\n")
    path = tmp_path / "long_heading.md"
    path.write_text(padded, encoding="utf-8")
    t0 = time.perf_counter()
    problems = module.Document(str(path)).run()
    elapsed = time.perf_counter() - t0
    assert problems == []
    assert elapsed < 0.05, f"見出し解析が遅すぎます: {elapsed:.4f}s"


@pytest.mark.parametrize("bad_sep, expected_cols", [
    ("|---|", 1),
    ("|---|---|---|", 3),
])
def test_separator_row_column_count_mismatch_fails(tmp_path, bad_sep, expected_cols):
    text = sample_with("| 項目 | 内容 |\n|---|---|", f"| 項目 | 内容 |\n{bad_sep}")
    code, problems, output = run_text(tmp_path, text)
    assert code == 1, output
    assert any(
        f"表の区切り行の列数 ({expected_cols}) が見出しの列数 (2) と一致していません" in p
        for p in problems
    ), output


def test_cells_consecutive_backslashes_and_table_overflow(tmp_path):
    module = load_module()
    assert module.cells(r"| A \| B | C |") == ["A | B", "C"]
    assert module.cells(r"| A \\| B | C |") == ["A \\", "B", "C"]
    assert module.cells(r"| A \\\| B | C |") == ["A \\| B", "C"]
    assert module.cells(r"| A | B \\|") == ["A", "B \\"]

    escaped_pipe = sample_with(
        "| 版 | 1.0 |",
        r"| 版 | 1.0 \| 初版 |",
    )
    code, problems, output = run_text(tmp_path, escaped_pipe)
    assert (code, problems) == (0, []), output

    escaped_backslash_splits_pipe = sample_with(
        "| 版 | 1.0 |",
        r"| 版 | 1.0 \\| 余分セル |",
    )
    code, problems, output = run_text(tmp_path, escaped_backslash_splits_pipe)
    assert code == 1, output
    assert any("表のセルが見出しより多くあります" in p for p in problems), output


def test_japanese_type_arguments_pass_while_real_placeholders_fail(tmp_path):
    safe = sample_with(
        "題材のサービスと数値は、すべて架空のもの。",
        "題材のサービスと数値は、すべて架空のもの。戻り値は List<顧客>、Map<種別, 件数>、cache_map<備品> とする。",
    )
    code, problems, output = run_text(tmp_path, safe)
    assert (code, problems) == (0, []), output

    for bad_mark in ("<サービス名>", "（<対象名>）"):
        bad = sample_with(
            "題材のサービスと数値は、すべて架空のもの。",
            f"題材のサービスと数値は {bad_mark} である。",
        )
        code, problems, output = run_text(tmp_path, bad)
        assert code == 1, output
        assert any("未記入の印" in p for p in problems), output


@pytest.mark.parametrize("bad_related, expected_msg", [
    ("REQ-0039", "確認番号「Q-001」の関連ID「REQ-0039」が REQ-001 の形式ではありません"),
    ("REQ-003、REQ-0039", "確認番号「Q-001」の関連ID「REQ-0039」が REQ-001 の形式ではありません"),
    ("AC-003-039", "確認番号「Q-001」の関連ID「AC-003-039」が AC-001-01 の形式ではありません"),
    ("REQ-03", "確認番号「Q-001」の関連ID「REQ-03」が REQ-001 の形式ではありません"),
])
def test_question_related_id_rejects_overlong_or_malformed_tokens(tmp_path, bad_related, expected_msg):
    text = sample_with("| REQ-003 | 総務課長 |", f"| {bad_related} | 総務課長 |")
    code, problems, output = run_text(tmp_path, text)
    assert code == 1, output
    assert any(expected_msg in p for p in problems), output


@pytest.mark.parametrize("agreement", [
    "合意済み (2026-12-20、重複のため廃止)",
    "合意済み (2026-12-20)。重複のため廃止",
    "協議中 (重複のため廃止)",
])
def test_deprecated_req_agreement_formats_pass(tmp_path, agreement):
    text = without_req006_acs(SAMPLE.read_text(encoding="utf-8"))
    text = replaced(
        text,
        "| REQ-006 | 予約管理 | 一般利用者、備品管理者 | 利用者が開始時刻前の確定予約に対して取消を要求したとき、"
        "システムは予約の記録を保持したまま取消状態へ変更し、取消済み予約を確定状態へ戻す要求を拒否する | 必須 | 有効 | 合意済み (2026-12-20) |",
        f"| REQ-006 | 予約管理 | 一般利用者、備品管理者 | 予約の取消 | 任意 | 廃止 | {agreement} |",
    )
    code, problems, output = run_text(tmp_path, text)
    assert (code, problems) == (0, []), output


def test_utf8_bom_file_passes(tmp_path):
    bom_path = tmp_path / "req-bom.md"
    bom_path.write_bytes(b"\xef\xbb\xbf" + SAMPLE.read_bytes())
    code, problems, output = run(bom_path)
    assert (code, problems) == (0, []), output
