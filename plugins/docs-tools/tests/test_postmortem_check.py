"""postmortem-check.py の回帰検査。実行: python3 -m pytest plugins/docs-tools/tests

完成サンプルを1か所ずつ書き換えた文書を一時ディレクトリに作り、終了コードと [NG] の文言を比べる。
ネットワークには接続しない。
"""

from pathlib import Path
import contextlib
import importlib.util
import io
import os
import re
import subprocess
import sys

import pytest


TESTS = Path(__file__).resolve().parent
SKILL = TESTS.parent / "skills" / "write-postmortem"
CHECK = SKILL / "scripts" / "postmortem-check.py"
SAMPLE = SKILL / "samples" / "postmortem-sample.md"
TEMPLATE = SKILL / "templates" / "postmortem.md"
BAD = TESTS / "fixtures" / "postmortem-bad.md"
NG_LINE = re.compile(r"\[NG\] (?:[0-9]+行目: )?(.*)")


def load_module():
    spec = importlib.util.spec_from_file_location("postmortem_check", CHECK)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


MODULE = load_module()


def run(path):
    """(終了コード, 行番号を除いた [NG] の文言の一覧, 出力の全文) を返す。"""
    stdout, stderr = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
        code = MODULE.main([str(CHECK), str(path)])
    out_text = stdout.getvalue()
    messages = [m.group(1) for m in map(NG_LINE.fullmatch, out_text.splitlines()) if m]
    return code, messages, out_text + stderr.getvalue()


def run_text(tmp_path, text):
    path = tmp_path / "report.md"
    path.write_text(text, encoding="utf-8")
    return run(path)


def sample_with(old, new):
    text = SAMPLE.read_text(encoding="utf-8")
    assert text.count(old) == 1, f"完成サンプルに「{old}」が1回だけあるはず"
    return text.replace(old, new)


def test_sample_passes():
    code, messages, output = run(SAMPLE)
    assert (code, messages) == (0, []), output
    assert output.splitlines()[-1] == "NG: 0件"


def test_template_has_sections_and_no_placeholders():
    """テンプレートは章がそろい、未記入の印がない。説明文の引用と、表の行が空であることだけを出す。"""
    code, messages, output = run(TEMPLATE)
    assert code == 1, output
    lines = TEMPLATE.read_text(encoding="utf-8").split("\n")
    quote_blocks = sum(
        1 for k, line in enumerate(lines)
        if line.startswith(">") and (k == 0 or not lines[k - 1].startswith(">"))
    )
    assert quote_blocks > 0
    quoted = [m for m in messages if m.startswith("テンプレートの書き方の説明 (行頭が「>」の引用) が残っています")]
    others = [m for m in messages if m not in quoted]
    assert len(quoted) == quote_blocks, output
    assert others == ["タイムラインの表に行がありません", "再発防止策の表に行がありません"], output


def test_bad_example_fails():
    code, messages, output = run(BAD)
    assert code == 1, output
    expected = [
        "必須の章「影響範囲」がありません",
        "タイムラインに時間帯 (JST、UTC など) が書いてありません。章の1文目に書く",
        "個人を責める表現があります (「田中さん」と「怠った」)。人でなく、仕組みと条件を主語にして書く",
        "再発防止策「設定の変更のレビューを徹底する」に担当がありません。チーム名か役割で書く",
        "再発防止策「設定の変更のレビューを徹底する」に期限がありません。2026-03-31 の形式の日付で書く",
        "未記入の印「TODO」が残っています",
    ]
    for message in expected:
        assert message in messages, output
    assert any(m.startswith("タイムラインの時刻「9:52」が") for m in messages), output
    assert any(m.startswith("再発防止策「接続数を監視する」の期限「TODO」が") for m in messages), output


@pytest.mark.parametrize("old, new, expected", [
    pytest.param("## 影響範囲\n", "## 範囲\n", "必須の章「影響範囲」がありません", id="missing-section"),
    pytest.param("## 概要\n", "### 概要\n", "必須の章「概要」がありません", id="section-not-level-2"),
    pytest.param("## 対応\n", "## 対応\n\n重複した章。\n\n## 対応\n", "必須の章「対応」が2回あります",
                 id="duplicate-section"),
    pytest.param("時刻は日本時間 (JST) で、24 時間制で書く。", "時刻は 24 時間制で書く。",
                 "タイムラインに時間帯 (JST、UTC など) が書いてありません。章の1文目に書く", id="no-timezone"),
    pytest.param("| 2026-03-10 09:52 |", "| 09:52 |",
                 "タイムラインの時刻「09:52」が", id="time-without-date"),
    pytest.param("| 2026-03-10 11:40 |", "| 2026-03-10 24:00 |",
                 "タイムラインの時刻「2026-03-10 24:00」が", id="hour-24"),
    pytest.param("| 2026-03-10 11:40 |", "| 2026/03/10 11:40 |",
                 "タイムラインの時刻「2026/03/10 11:40」が", id="slash-date"),
    pytest.param("| 2026-03-10 10:22 |", "| 2026-03-10 10:02 |",
                 "タイムラインの時刻「2026-03-10 10:02」が前の行より前です。古い順に並べる", id="time-order"),
    pytest.param("| 運用チーム | 2026-03-20 |", "|  | 2026-03-20 |",
                 "に担当がありません。チーム名か役割で書く", id="owner-blank"),
    pytest.param("| 基盤チーム | 2026-03-31 | 対応中 |\n| テンプレート", "| 未定 | 2026-03-31 | 対応中 |\n| テンプレート",
                 "に担当がありません。チーム名か役割で書く", id="owner-undecided"),
    pytest.param("| 2026-04-30 |", "| 未定 |", "の期限「未定」が", id="due-undecided"),
    pytest.param("| 2026-04-15 |", "| 2026-02-30 |", "の期限「2026-02-30」が", id="due-not-a-date"),
    pytest.param("| 2026-04-15 |", "| 4月中旬 |", "の期限「4月中旬」が", id="due-vague"),
    pytest.param("根本の原因である。", "根本の原因である。担当者のミスで設定が変わった。",
                 "個人を責める表現があります (「担当者」と「ミス」)", id="blame-role"),
    pytest.param("根本の原因である。", "根本の原因である。当番の作業者のミスで設定が変わった。",
                 "個人を責める表現があります (「作業者」と「ミス」)", id="blame-worker"),
    pytest.param("根本の原因である。", "根本の原因である。鈴木氏の確認不足が原因だった。",
                 "個人を責める表現があります (「鈴木氏」と「確認不足」)", id="blame-name"),
    pytest.param("根本の原因である。", "根本の原因である。犯人探しはしない。",
                 "個人を責める表現「犯人」があります", id="blame-word"),
    pytest.param("根本の原因である。", "根本の原因である。当番の運用担当が確認を怠った。",
                 "個人を責める表現があります (「当番」と「怠った」)", id="blame-duty-role"),
    pytest.param("根本の原因である。", "根本の原因である。レビューの担当のミスで設定が変わった。",
                 "個人を責める表現があります (「担当」と「ミス」)", id="blame-review-role"),
    pytest.param("根本の原因である。", "根本の原因である。設定の確認を怠った。",
                 "個人を責める表現「怠った」があります", id="blame-standalone-neglect"),
    pytest.param("根本の原因である。", "根本の原因である。確認不足が重なった。",
                 "個人を責める表現「確認不足」があります", id="blame-standalone-check"),
    pytest.param("根本の原因である。", "根本の原因である。担当者が\n設定の確認を怠った。",
                 "個人を責める表現があります (「担当者」と「怠った」)", id="blame-across-lines"),
    pytest.param("- 2026-03-11 に、予約サイトの設定で", "- 当番の運用担当の\n  ミスを防ぐため、2026-03-11 に、予約サイトの設定で",
                 "個人を責める表現があります (「当番」と「ミス」)", id="blame-across-list-lines"),
    pytest.param("## 概要\n", "## 概要\n\n> 3 から 5 文で書く。\n> 最後に書く。\n",
                 "テンプレートの書き方の説明 (行頭が「>」の引用) が残っています", id="leftover-quote"),
    pytest.param("| 品質保証チーム |", "| Aさん |", "個人を敬称で呼んでいます (「Aさん」)", id="owner-honorific"),
    pytest.param("## 概要\n", "## 概要\n\n<サービス名> の障害。\n", "未記入の印「<サービス名>」が残っています",
                 id="placeholder-angle"),
    pytest.param("## 概要\n", "## 概要\n\nTBD\n", "未記入の印「TBD」が残っています", id="placeholder-tbd"),
])
def test_single_violation(tmp_path, old, new, expected):
    code, messages, output = run_text(tmp_path, sample_with(old, new))
    assert code == 1, output
    assert len(messages) == 1 and expected in messages[0], output


def test_dropped_root_cause_section_reports_only_missing_section(tmp_path):
    """根本原因の章ごと削除したとき、副次エラーを出さず章の欠落1件だけを返す。"""
    text = re.sub(r"^## 根本原因\n.*?(?=^## 対応\n)", "", SAMPLE.read_text(encoding="utf-8"), flags=re.MULTILINE | re.DOTALL)
    code, messages, output = run_text(tmp_path, text)
    assert (code, messages) == (1, ["必須の章「根本原因」がありません"]), output


def test_section_order(tmp_path):
    """概要と影響範囲の見出しを入れ替えると、章の順の違反を1件だけ出す。"""
    text = SAMPLE.read_text(encoding="utf-8")
    text = text.replace("## 概要\n", "## 入れ替え\n").replace("## 影響範囲\n", "## 概要\n")
    text = text.replace("## 入れ替え\n", "## 影響範囲\n")
    code, messages, output = run_text(tmp_path, text)
    assert code == 1, output
    assert messages == [
        "必須の章の順が違います。概要、影響範囲、タイムライン、根本原因、対応、再発防止策の順に並べる"
    ], output


@pytest.mark.parametrize("old, new", [
    pytest.param("## 概要\n", "## 1. 概要\n", id="numbered-heading"),
    pytest.param("窓口への問い合わせ", "お客さんからの問い合わせ", id="customer-honorific"),
    pytest.param("## 概要\n", "## 概要\n\n`TODO` は報告書に残さない。\n", id="inline-code"),
    pytest.param("## 概要\n", "## 概要\n\n```text\n田中さんのミス。TODO\n```\n", id="code-block"),
    pytest.param("## 再発防止策\n", "## 学んだこと\n\n検知の警報が問い合わせより早かった。\n\n## 再発防止策\n",
                 id="extra-section"),
    pytest.param("## 概要\n", "## 概要\n\n復旧の判定は、エラー率 < 1% で、応答時間 > 3 秒の要求が 0 件の状態が 1 時間続くこととした。\n",
                 id="inequality-signs"),
    pytest.param("## 概要\n", "## 概要\n\nサーバー室の温度は摂氏 24 度で、異常はなかった。\n", id="celsius"),
    pytest.param("## 概要\n", "## 概要\n\n当番の運用担当が、障害の後に旧サーバーを処分した。\n", id="dispose-of-server"),
    pytest.param("## 概要\n", "## 概要\n\n対応の責任者は、当番の運用担当とした。\n", id="person-in-charge"),
    pytest.param("上限の 8 割を超えたら警報を出す |", "上限の 8 割を超えたら警報を出す (宛先は運用 \\| 基盤) |",
                 id="escaped-pipe"),
])
def test_allowed_variations(tmp_path, old, new):
    code, messages, output = run_text(tmp_path, sample_with(old, new))
    assert (code, messages) == (0, []), output


def test_usage_errors(tmp_path):
    assert run(tmp_path / "missing.md")[0] == 2
    result = subprocess.run([sys.executable, str(CHECK)], capture_output=True, text=True, timeout=60)
    assert result.returncode == 2


def test_required_sections_are_documented():
    """スクリプトの必須の章が、テンプレート・サンプル・SKILL.md と同じ。"""
    required = load_module().REQUIRED
    assert required == ("概要", "影響範囲", "タイムライン", "根本原因", "対応", "再発防止策")
    skill = (SKILL / "SKILL.md").read_text(encoding="utf-8")
    for name in required:
        for path in (TEMPLATE, SAMPLE):
            assert f"\n## {name}\n" in path.read_text(encoding="utf-8"), f"{path.name} に「## {name}」がない"
        assert f"\n### {name}\n" in skill, f"SKILL.md の各章の書き方に「### {name}」がない"
