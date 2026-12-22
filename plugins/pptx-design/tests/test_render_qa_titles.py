"""スライド題の機械検査の回帰テスト。実行: python3 -m pytest plugins/pptx-design/tests

.pptx はテスト内で合成する。--text-only だけを使い、PowerPoint も LibreOffice も呼ばない。
"""

from pathlib import Path
from xml.sax.saxutils import escape
import os
import re
import subprocess
import sys
import zipfile

import pytest


PLUGIN = Path(__file__).resolve().parents[1]
RENDER_QA = PLUGIN / "scripts/render_qa.py"
PREFIX = "WARN [title]: "

PUNCT = "題に句読点・コロンが含まれています"
COUNT = "題に項目の数の予告が含まれています"
CLAUSE = "題が「条件・理由 → 結論」の説明文になっています"

XMLNS = (
    'xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" '
    'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
    'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'
)


def shape(*runs, ph=None, x=None, y=None, sz=None):
    """1段落の図形。runs は段落の中で分かれた文字列。"""
    ph_xml = f'<p:ph type="{ph}"/>' if ph else ""
    pos = f'<a:xfrm><a:off x="{x}" y="{y}"/></a:xfrm>' if x is not None else ""
    rpr = f'<a:rPr sz="{sz}"/>' if sz is not None else ""
    text = "".join(f"<a:r>{rpr}<a:t>{escape(r)}</a:t></a:r>" for r in runs)
    return (
        f"<p:sp><p:nvSpPr><p:nvPr>{ph_xml}</p:nvPr></p:nvSpPr><p:spPr>{pos}</p:spPr>"
        f"<p:txBody><a:p>{text}</a:p></p:txBody></p:sp>"
    )


def title(*runs):
    return [shape(*runs, ph="title")]


def textbox(text, x=600_000, y=600_000, sz=2800):
    return shape(text, x=x, y=y, sz=sz)


COVER = title("表紙")


def run_deck(tmp_path, slides, strict=True):
    """slides (図形の一覧の一覧) を検査し、(終了コード, 題の警告の一覧) を返す。"""
    deck, out_dir = tmp_path / "deck.pptx", tmp_path / "out"
    ids = "".join(f'<p:sldId id="{255 + n}" r:id="rId{n}"/>' for n in range(1, len(slides) + 1))
    rels = "".join(
        f'<Relationship Id="rId{n}" Type="slide" Target="slides/slide{n}.xml"/>'
        for n in range(1, len(slides) + 1)
    )
    with zipfile.ZipFile(deck, "w") as zf:
        zf.writestr(
            "ppt/presentation.xml",
            f'<p:presentation {XMLNS}><p:sldIdLst>{ids}</p:sldIdLst>'
            '<p:sldSz cx="12192000" cy="6858000"/></p:presentation>',
        )
        zf.writestr(
            "ppt/_rels/presentation.xml.rels",
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            f"{rels}</Relationships>",
        )
        for n, shapes in enumerate(slides, 1):
            zf.writestr(
                f"ppt/slides/slide{n}.xml",
                f'<p:sld {XMLNS}><p:cSld><p:spTree>{"".join(shapes)}</p:spTree></p:cSld></p:sld>',
            )
    args = [sys.executable, str(RENDER_QA), str(deck), "--out-dir", str(out_dir), "--text-only"]
    result = subprocess.run(
        args + (["--strict-titles"] if strict else []),
        capture_output=True, text=True, encoding="utf-8", timeout=60,
        env={**os.environ, "PYTHONUTF8": "1"},
    )
    # 途中で落ちた終了コード1を、題の違反と取り違えない。
    lines = result.stderr.splitlines()
    assert all(line.startswith(PREFIX) for line in lines), result.stderr
    assert f"Extracted plain text for {len(slides)} slide(s)" in result.stdout
    assert (out_dir / "slides-precheck.txt").is_file()
    return result.returncode, [line[len(PREFIX):] for line in lines]


def assert_warnings(actual, expected, slide=2):
    """警告が過不足なく、期待した順に、期待したページで出ている。"""
    code, warnings = actual
    assert len(warnings) == len(expected), warnings
    for warning, fragment in zip(warnings, expected):
        assert warning.startswith(f"Slide {slide:02d} "), warning
        assert fragment in warning, warning
    assert code == (1 if expected else 0)


@pytest.mark.parametrize("text", [
    pytest.param("公式アイコン構成図による範囲の確定", id="noun-phrase"),
    pytest.param("Python 3.14 の新機能", id="ascii-period-is-not-punctuation"),
    pytest.param("3つの案の比較", id="count-without-preview"),
    pytest.param("動作確認からの改善", id="kara-without-clause"),
    pytest.param("設定漏れに気づける", id="single-verb-ending"),
])
def test_valid_titles(tmp_path, text):
    assert_warnings(run_deck(tmp_path, [COVER, title(text)]), [])


@pytest.mark.parametrize("text, expected", [
    pytest.param("図" * 25, [], id="25"),
    pytest.param("図" * 26, ["題が 26 字"], id="26"),
    pytest.param("Azure環境ＡＺ０１" + "図" * 14, [], id="mixed-width-25"),
    pytest.param("Azure環境ＡＺ０１" + "図" * 15, ["題が 26 字"], id="mixed-width-26"),
    pytest.param("図" * 12 + " " + "図" * 12 + "\u3000図", [], id="spaces-not-counted-25"),
    pytest.param("図" * 12 + " " + "図" * 12 + "\u3000図図", ["題が 26 字"], id="spaces-not-counted-26"),
])
def test_title_length_boundary(tmp_path, text, expected):
    assert_warnings(run_deck(tmp_path, [COVER, title(text)]), expected)


@pytest.mark.parametrize("text, expected", [
    ("検証、手順", [PUNCT]),
    ("検証の手順。", [PUNCT]),
    ("検証:手順", [PUNCT]),
    ("検証：手順", [PUNCT]),
    ("6つの手順", [COUNT]),
    ("６つの手順", [COUNT]),
    ("三段階の流れ", [COUNT]),
    ("要点は3つ", [COUNT]),
    ("動作確認から設定漏れに気づける", [CLAUSE]),
    ("環境を作る前に、範囲を決める", [PUNCT, CLAUSE]),
])
def test_violating_titles(tmp_path, text, expected):
    assert_warnings(run_deck(tmp_path, [COVER, title(text)]), expected)


def test_title_split_into_runs_is_joined(tmp_path):
    assert_warnings(run_deck(tmp_path, [COVER, title("図" * 20, "図" * 6)]), ["題が 26 字"])


@pytest.mark.parametrize("shapes", [
    pytest.param([], id="no-shapes"),
    pytest.param(title(""), id="empty-title"),
    pytest.param(title(" \u3000 "), id="blank-title"),
    pytest.param([shape("本文は、ここに書く。", ph="body", x=600_000, y=600_000)], id="body-only"),
])
def test_slide_without_title_is_not_flagged(tmp_path, shapes):
    assert_warnings(run_deck(tmp_path, [COVER, shapes]), [])


@pytest.mark.parametrize("box, detected", [
    pytest.param({}, True, id="heading"),
    pytest.param({"y": 1_500_000}, True, id="inside-top-22-percent"),
    pytest.param({"y": 1_520_000}, False, id="below-top-22-percent"),
    pytest.param({"x": 6_700_000}, True, id="inside-left-55-percent"),
    pytest.param({"x": 6_710_000}, False, id="right-of-55-percent"),
    pytest.param({"sz": 1500}, False, id="15pt"),
    pytest.param({"sz": 1600}, True, id="16pt"),
    pytest.param({"sz": 5500}, True, id="55pt"),
    pytest.param({"sz": 5600}, False, id="56pt"),
])
def test_textbox_title_detection_boundary(tmp_path, box, detected):
    result = run_deck(tmp_path, [COVER, [textbox("検証、手順", **box)]])
    assert_warnings(result, [PUNCT] if detected else [])


@pytest.mark.parametrize("badge", ["01", "０１", "STEP 1"])
def test_step_badge_does_not_hide_title(tmp_path, badge):
    shapes = [textbox(badge, y=100_000), textbox("検証、手順")]
    assert_warnings(run_deck(tmp_path, [COVER, shapes]), [PUNCT])


def test_cover_is_exempt_only_in_multi_slide_deck(tmp_path):
    bad = title("検証、手順")
    assert_warnings(run_deck(tmp_path, [bad, title("検証の流れ")]), [])
    assert_warnings(run_deck(tmp_path, [bad]), [PUNCT], slide=1)


VERBS = ["設定を選ぶ", "資料を作る", "範囲を決める"]


@pytest.mark.parametrize("titles, summary", [
    pytest.param(VERBS + ["構成の全体図", "範囲の確定"], "全体の 3/5 枚の題が動詞末", id="60-percent"),
    pytest.param(VERBS[:2] + ["構成の全体図", "範囲の確定"], None, id="50-percent"),
    pytest.param(VERBS + ["構成の全体図"], "全体の 3/4 枚の題が動詞末", id="4-titles"),
    pytest.param(VERBS, None, id="3-titles"),
    pytest.param(VERBS + [""], None, id="empty-title-not-counted"),
])
def test_verb_ending_ratio(tmp_path, titles, summary):
    code, warnings = run_deck(tmp_path, [COVER, *(title(t) for t in titles)])
    assert len(warnings) == (1 if summary else 0), warnings
    if summary:
        assert warnings[0].startswith(summary)
        assert "Slide 02, 03, 04" in warnings[0]
    assert code == (1 if summary else 0)


def test_warning_without_strict_keeps_exit_zero(tmp_path):
    code, warnings = run_deck(tmp_path, [COVER, title("検証、手順")], strict=False)
    assert code == 0
    assert len(warnings) == 1 and PUNCT in warnings[0]


def test_readme_examples_match_behavior(tmp_path):
    """README の違反例・指摘・修正例・出力例が実際の動作と一致する。"""
    readme = (PLUGIN / "README.md").read_text(encoding="utf-8")
    rows = re.findall(r"^\| 「(.+?)」 \| (.+?) \| 「(.+?)」 \|$", readme, re.MULTILINE)
    assert len(rows) == 4
    for bad, fragments, fixed in rows:
        assert_warnings(run_deck(tmp_path, [COVER, title(bad)]), fragments.split(" / "))
        assert_warnings(run_deck(tmp_path, [COVER, title(fixed)]), [])

    samples = re.findall(r"^```text\n(.*?)^```$", readme, re.MULTILINE | re.DOTALL)
    assert len(samples) == 1
    _, warnings = run_deck(tmp_path, [COVER, title(rows[0][0])])
    assert samples[0].splitlines() == [PREFIX + w for w in warnings]
