"""記事構成の機械検査の回帰テスト。実行: python3 -m pytest plugins/docs-tools/tests

outline-check.py は当たりがあっても終了コード0なので、当たりの全文と件数を比べる。
"""

from pathlib import Path
import os
import re
import subprocess
import sys

import pytest


PLUGIN = Path(__file__).resolve().parents[1]
OUTLINE_CHECK = PLUGIN / "skills/doc-structure/scripts/outline-check.py"
HIT = "[当たり] "

LEAD1 = "エージェントが値を集める。"
LEAD2 = "担当者へメールを送る。"
VALID = f"""# 監視の説明

監視の仕組みを、収集と通知に分けて説明する。

- 収集の方法
- 通知の経路

## 収集の方法

{LEAD1}

## 通知の経路

{LEAD2}
"""


def run_check(tmp_path, text, doc_type="explanation"):
    """(当たりの一覧, 標準出力) を返す。"""
    article = tmp_path / "article.md"
    article.write_text(text, encoding="utf-8")
    result = subprocess.run(
        [sys.executable, str(OUTLINE_CHECK), str(article), "--type", doc_type],
        capture_output=True, text=True, encoding="utf-8", timeout=60,
        env={**os.environ, "PYTHONUTF8": "1"},
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stderr == ""
    lines = result.stdout.splitlines()
    return [line[len(HIT):] for line in lines if line.startswith(HIT)], result.stdout


def assert_hits(tmp_path, text, expected, doc_type="explanation"):
    hits, output = run_check(tmp_path, text, doc_type)
    assert hits == expected, output
    # 最後まで検査した印。途中の失敗を「当たりなし」と取り違えない。
    assert output.splitlines()[-1] == f"当たり: {len(expected)}件"
    return output


def edit(old, new, text=VALID):
    assert old in text
    return text.replace(old, new)


def with_block(block):
    """1つ目の章の本文の後に block を足す。"""
    return edit(LEAD1, f"{LEAD1}\n\n{block}")


@pytest.mark.parametrize("text", [
    pytest.param(VALID, id="basic"),
    pytest.param(edit("# 監視の説明", "# 監視と通知の説明"), id="to-without-comma"),
    pytest.param(edit("収集の方法", "概要の作り方"), id="container-word-as-part"),
    pytest.param(with_block("### 間隔\n\n間隔の説明。\n\n#### 細部\n\n細部の説明。"), id="stepwise-levels"),
    pytest.param(with_block("#見出しではない行"), id="hash-without-space"),
])
def test_valid_articles(tmp_path, text):
    assert_hits(tmp_path, text, [])


@pytest.mark.parametrize("text, message", [
    pytest.param(edit("# 監視の説明", "# 監視と、通知の説明"),
                 "題「監視と、通知の説明」に主題が2つ以上あります。資料の種類が1つかを読む", id="two-subjects"),
    pytest.param(edit(LEAD1, "- 値を集める"), "章の結論の1文が無い章: 収集の方法", id="no-lead"),
    pytest.param(edit("- 収集の方法\n- 通知の経路\n", ""),
                 "冒頭に一覧がありません。決めること、作業、対象、問いの一覧を冒頭に置きます", id="no-list"),
    pytest.param(edit("- 通知の経路\n", "- 通知の経路\n- 保管の期間\n"),
                 "一覧「保管の期間」と同じ呼び名の章がありません", id="missing-chapter"),
    pytest.param(edit("- 収集の方法\n- 通知の経路\n", "- 通知の経路\n- 収集の方法\n"),
                 "章の順が、冒頭の一覧の順と違います", id="wrong-order"),
    pytest.param(edit("収集の方法", "概要"), "見出し「概要」は中身を表していません", id="container-heading"),
    pytest.param(edit("## 収集の方法", "## 収集の方法(案)"),
                 "見出し「収集の方法(案)」に括弧の注記があります", id="half-width-parens"),
    pytest.param(edit("## 収集の方法", "## 収集の方法（案）"),
                 "見出し「収集の方法（案）」に括弧の注記があります", id="full-width-parens"),
    pytest.param(edit("## 収集の方法", "## 1. 収集の方法"),
                 "同じ階層で、番号のある見出しと無い見出しが混ざっています", id="mixed-numbering"),
    pytest.param(with_block("#### 細部\n\n細部の説明。"),
                 "見出しの階層が1つ飛んでいます: 「収集の方法」→「細部」", id="skipped-level"),
])
def test_violating_articles(tmp_path, text, message):
    assert_hits(tmp_path, text, [message])


def test_lead_is_not_required_for_record(tmp_path):
    assert_hits(tmp_path, edit(LEAD1, "- 値を集める"), [], doc_type="record")


@pytest.mark.parametrize("opening, closing", [
    ("```markdown", "```"),
    ("~~~", "~~~"),
    ("````markdown\n```", "```\n````"),
])
def test_headings_in_code_block_are_ignored(tmp_path, opening, closing):
    fake = f"{opening}\n# 偽の題\n\n#### 概要（偽）\n{closing}"
    output = assert_hits(tmp_path, with_block(fake), [])
    assert "偽" not in output

    # コードブロックを閉じた後の見出しは、再び検査する。
    assert_hits(
        tmp_path, with_block(f"{fake}\n\n#### 細部\n\n細部の説明。"),
        ["見出しの階層が1つ飛んでいます: 「収集の方法」→「細部」"],
    )


@pytest.mark.parametrize("text, message", [
    pytest.param("", "見出しがありません", id="empty-file"),
    pytest.param("```\n# 偽の題\n```\n", "見出しがありません", id="heading-only-in-code"),
    pytest.param("# 監視の説明\n\n本文だけ。\n", "題の下に章がありません", id="title-only"),
])
def test_article_without_structure(tmp_path, text, message):
    hits, output = run_check(tmp_path, text)
    assert hits == [message], output


@pytest.mark.parametrize("text", [
    pytest.param(edit("# 監視の説明", "#"), id="empty-h1"),
    pytest.param(edit("# 監視の説明", '---\ntitle: ""\n---'), id="empty-frontmatter-title"),
])
def test_empty_title_is_not_misread(tmp_path, text):
    output = assert_hits(tmp_path, text, [])
    assert not any(line.startswith("題: ") for line in output.splitlines())


def test_frontmatter_title_is_checked_and_comment_is_not_heading(tmp_path):
    front = '---\n# 下書きの印\ntitle: "{}"\n---'
    output = assert_hits(tmp_path, edit("# 監視の説明", front.format("監視の説明")), [])
    assert "題: 監視の説明" in output.splitlines()
    assert "下書きの印" not in output
    assert_hits(
        tmp_path, edit("# 監視の説明", front.format("監視と、通知")),
        ["題「監視と、通知」に主題が2つ以上あります。資料の種類が1つかを読む"],
    )


CHAPTERS = ["収集の方法", "通知の経路", "保管の期間", "復旧の担当"]


@pytest.mark.parametrize("sizes, over", [
    pytest.param((40, 20, 20, 20), False, id="exactly-40-percent"),
    pytest.param((41, 20, 20, 19), True, id="41-percent"),
    pytest.param((80, 10, 10), False, id="only-3-chapters"),
])
def test_chapter_share_boundary(tmp_path, sizes, over):
    names = CHAPTERS[:len(sizes)]
    listing = "\n".join(f"- {name}" for name in names)
    body = "\n\n".join(f"## {name}\n\n{'あ' * (size - 1)}。" for name, size in zip(names, sizes))
    expected = [
        "「収集の方法」が本文の4割を超えています。1つの章に複数の判断か種類が入っていないかを読む"
    ] if over else []
    assert_hits(tmp_path, f"# 監視の説明\n\n4つの問いに答える。\n\n{listing}\n\n{body}\n", expected)


@pytest.mark.parametrize("first, second, expected", [
    pytest.param("上限は1,000円。", "上限は約1000円。",
                 ["1000円 が2つの章にあります: 収集の方法、通知の経路"], id="normalized-duplicate"),
    pytest.param("上限は1,000円。", "上限は1001円。", [], id="different-values"),
    pytest.param("上限は1,000円。", "上限を示す。\n\n```\n1000円\n```", [], id="value-in-code"),
])
def test_duplicate_numbers(tmp_path, first, second, expected):
    assert_hits(tmp_path, edit(LEAD2, second, edit(LEAD1, first)), expected)


def test_readme_examples_match_behavior(tmp_path):
    """README の合格例・違反例・出力例が実際の動作と一致する。"""
    readme = (PLUGIN / "README.md").read_text(encoding="utf-8")
    examples = re.findall(r"^```markdown\n(.*?)^```$", readme, re.MULTILINE | re.DOTALL)
    outputs = re.findall(r"^```text\n(.*?)^```$", readme, re.MULTILINE | re.DOTALL)
    assert len(examples) == len(outputs) == 2
    for example, expected in zip(examples, outputs):
        _, output = run_check(tmp_path, example)
        shown = [line for line in output.splitlines() if re.match(r"\[当たり\]|当たり:", line)]
        assert shown == expected.splitlines()
