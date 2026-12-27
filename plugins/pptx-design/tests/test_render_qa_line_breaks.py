"""実描画の改行・折り返し検査の回帰テスト。実行: python3 -m pytest plugins/pptx-design/tests

合成した .pptx と pdftotext -bbox-layout 形式の XML を使い、ネットワーク・PowerPoint・LibreOffice・外部シェルスクリプトに依存せず検証する。
"""

import importlib
import os
from pathlib import Path
import subprocess
import sys
from xml.sax.saxutils import escape
import zipfile

import pytest


PLUGIN = Path(__file__).resolve().parents[1]
RENDER_QA = PLUGIN / "scripts/render_qa.py"
PREFIX = "WARN [line-break]: "

XMLNS = (
    'xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" '
    'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
    'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
    'xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006"'
)


@pytest.fixture
def qa_mod(monkeypatch):
    monkeypatch.syspath_prepend(str(PLUGIN / "scripts"))
    return importlib.import_module("render_qa")


def make_para(segments, bullet_char=None, auto_num=None, font="BIZ UDPGothic", end_para_font=None, use_field=False):
    """segments: 文字列または文字列のリスト（要素間は <a:br/> で明示改行される）。"""
    if isinstance(segments, str):
        segments = [segments]
    ppr_inner = ""
    if bullet_char:
        ppr_inner = f'<a:buChar char="{escape(bullet_char)}"/>'
    elif auto_num:
        ppr_inner = f'<a:buAutoNum type="{escape(auto_num)}"/>'
    ppr = f"<a:pPr>{ppr_inner}</a:pPr>" if ppr_inner else ""
    parts = [ppr]
    tag = "a:fld" if use_field else "a:r"
    fld_attr = ' id="{11111111-2222-3333-4444-555555555555}" type="slidenum"' if use_field else ""
    for idx, seg in enumerate(segments):
        if idx > 0:
            parts.append("<a:br/>")
        parts.append(
            f'<{tag}{fld_attr}><a:rPr sz="2400"><a:latin typeface="{escape(font)}"/></a:rPr>'
            f"<a:t>{escape(seg)}</a:t></{tag}>"
        )
    if end_para_font:
        parts.append(f'<a:endParaRPr sz="2400"><a:latin typeface="{escape(end_para_font)}"/></a:endParaRPr>')
    return f"<a:p>{''.join(parts)}</a:p>"


def make_shape(*paras_xml, x=648_000, y=1_800_000, cx=6_000_000, cy=1_200_000, vert=None, ph=None):
    ph_xml = f'<p:ph type="{ph}"/>' if ph else ""
    xfrm = (
        f'<a:xfrm><a:off x="{x}" y="{y}"/><a:ext cx="{cx}" cy="{cy}"/></a:xfrm>'
        if x is not None
        else ""
    )
    body_attr = f' vert="{vert}"' if vert else ""
    return (
        f'<p:sp><p:nvSpPr><p:cNvPr id="2" name="box"/><p:cNvSpPr/><p:nvPr>{ph_xml}</p:nvPr></p:nvSpPr>'
        f"<p:spPr>{xfrm}</p:spPr>"
        f"<p:txBody><a:bodyPr{body_attr}/><a:lstStyle/>{''.join(paras_xml)}</p:txBody></p:sp>"
    )


def build_deck(tmp_path, slides, name="deck.pptx"):
    """slides: 各要素は shapes_xml のリスト、または (shapes_xml_list, slide_attr_str) のタプル。"""
    deck = tmp_path / name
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
        for n, entry in enumerate(slides, 1):
            if isinstance(entry, tuple):
                shapes, sld_attr = entry
            else:
                shapes, sld_attr = entry, ""
            attr_str = f" {sld_attr}" if sld_attr else ""
            zf.writestr(
                f"ppt/slides/slide{n}.xml",
                f'<p:sld {XMLNS}{attr_str}><p:cSld><p:spTree>{"".join(shapes)}</p:spTree></p:cSld></p:sld>',
            )
    return deck


def bbox_doc(*pages_blocks, xhtml_doctype=False, reverse_page_attrs=False):
    """pages_blocks: ページごとのブロック一覧。各ブロックは行文字列（または (x0, y0, x1, y1, text) 語のリスト）のリスト。"""
    page_xmls = []
    for blocks in pages_blocks:
        block_xmls = []
        for b_idx, lines in enumerate(blocks):
            line_xmls = []
            y_base = 140.0 + b_idx * 90.0
            for l_idx, ln in enumerate(lines):
                y0 = y_base + l_idx * 28.0
                y1 = y0 + 24.0
                if isinstance(ln, str):
                    words_xml = f'<word xMin="58.0" yMin="{y0}" xMax="360.0" yMax="{y1}">{escape(ln)}</word>'
                    lx0, lx1 = 58.0, 360.0
                else:
                    words_xml = "".join(
                        f'<word yMax="{wy1}" xMax="{wx1}" yMin="{wy0}" xMin="{wx0}">{escape(wt)}</word>'
                        if reverse_page_attrs
                        else f'<word xMin="{wx0}" yMin="{wy0}" xMax="{wx1}" yMax="{wy1}">{escape(wt)}</word>'
                        for wx0, wy0, wx1, wy1, wt in ln
                    )
                    lx0 = min(w[0] for w in ln)
                    lx1 = max(w[2] for w in ln)
                    y0 = min(w[1] for w in ln)
                    y1 = max(w[3] for w in ln)
                line_xmls.append(f'<line xMin="{lx0}" yMin="{y0}" xMax="{lx1}" yMax="{y1}">{words_xml}</line>')
            bx0 = min(w[0] for ln in lines if not isinstance(ln, str) for w in ln) if any(not isinstance(ln, str) for ln in lines) else 58.0
            bx1 = max(w[2] for ln in lines if not isinstance(ln, str) for w in ln) if any(not isinstance(ln, str) for ln in lines) else 400.0
            block_xmls.append(
                f'<block xMin="{bx0}" yMin="{y_base}" xMax="{bx1}" yMax="{y_base + 80.0}">{"".join(line_xmls)}</block>'
            )
        p_attr = 'height="540.0" width="960.0"' if reverse_page_attrs else 'width="960.0" height="540.0"'
        page_xmls.append(f"<page {p_attr}><flow>{''.join(block_xmls)}</flow></page>")
    if xhtml_doctype:
        return (
            '<!DOCTYPE html PUBLIC "-//W3C//DTD XHTML 1.0 Transitional//EN" '
            '"http://www.w3.org/TR/xhtml1/DTD/xhtml1-transitional.dtd">'
            f'<html xmlns="http://www.w3.org/1999/xhtml"><body><doc>{"".join(page_xmls)}</doc></body></html>'
        )
    return f"<doc>{''.join(page_xmls)}</doc>"


@pytest.mark.parametrize("ooxml_segs, rendered_lines", [
    pytest.param(["本番環境の設定を事前に確認する"], [["本番環境の設定を", "事前に確認する"]], id="clean-bunsetsu-particle"),
    pytest.param(["Cloud Adoption FrameworkとAzure Landing Zones"], [["CloudAdoptionFrameworkと", "AzureLandingZones"]], id="clean-mixed-en-jp"),
    pytest.param(["Microsoft 365"], [["Microsoft", "365"]], id="clean-space-wrap"),
    pytest.param(["DXJ(栃木/鹿沼/京橋/西日本)"], [["DXJ(栃木/鹿沼/", "京橋/西日本)"]], id="clean-slash-wrap"),
    pytest.param(["標準プラン／A"], [["標準プラン／", "A"]], id="clean-slash-before-1char"),
    pytest.param(["フロント・バックエンド分離"], [["フロント・", "バックエンド分離"]], id="clean-nakaguro-wrap"),
    pytest.param(["構成図を作成し、見せる範囲を確定する"], [["構成図を作成し、", "見せる範囲を確定する"]], id="clean-after-comma"),
    pytest.param(["設定を確認し、次に実行します"], [["設定を確認し、次に", "実行します"]], id="clean-comma-adverb-tsugini"),
    pytest.param(["処理する前に、必ず確認する"], [["処理する前に、必ず", "確認する"]], id="clean-comma-adverb-kanarazu"),
    pytest.param(["次に、必ず手順書を確認する"], [["次に、必ず", "手順書を確認する"]], id="clean-comma-adverb-short"),
    pytest.param(["移行STEP1分析フェーズ"], [["移行STEP1", "分析フェーズ"]], id="clean-digit-before-kanji-compound"),
    pytest.param(["基本設計 1"], [["基本設計", "1"]], id="clean-kanji-kei-before-digit"),
    pytest.param(["GSM PoC環境（マーケAI、営業AI）"], [["GSMPoC環境", "（マーケAI、営業AI）"]], id="clean-before-paren"),
    pytest.param(["外部公開用ELB等を設置。"], [["外部公開用ELB等を", "設置。"]], id="clean-two-kanji-end"),
    pytest.param(["（マーケAI、議事録AI）"], [["（マーケAI、議事録", "AI）"]], id="clean-two-letter-acronym"),
    pytest.param(["手順書に沿ってご確認いただく"], [["手順書に沿って", "ご確認いただく"]], id="clean-polite-go"),
    pytest.param(["構成図を使ってお客様へ説明する"], [["構成図を使って", "お客様へ説明する"]], id="clean-polite-o"),
    pytest.param(["設定をし直す手順"], [["設定を", "し直す手順"]], id="clean-compound-verb-shinaosu"),
    pytest.param(["本番環境やり直し手順"], [["本番環境", "やり直し手順"]], id="clean-yarinaoshi-not-particle-ya"),
    pytest.param(["非機能", "要件定義"], [["非機能", "要件定義"]], id="explicit-br-kanji-compound"),
    pytest.param(["事前準備と", "検証"], [["事前準備と", "検証"]], id="explicit-br-two-kanji"),
    pytest.param(["判定結果は", "可"], [["判定結果は", "可"]], id="explicit-br-particle-before-1char"),
    pytest.param(["conﬁguration settings"], [["configuration", "settings"]], id="pdf-ligature-match"),
    pytest.param(["か\u3099いようの確認"], [["がいようの", "確認"]], id="nfd-dakuten-normalization"),
])
def test_clean_wraps_not_flagged(qa_mod, tmp_path, ooxml_segs, rendered_lines):
    deck = build_deck(tmp_path, [[make_shape(make_para(ooxml_segs))]])
    xml = bbox_doc(rendered_lines)
    assert qa_mod.check_slide_line_breaks_bbox(deck, xml) == []


@pytest.mark.parametrize("ooxml_segs, rendered_lines, expected_fragment", [
    pytest.param(["本番環境の設定を確認"], [["本番環境の設定を確", "認"]], "行末1文字落ち", id="widow-1char"),
    pytest.param(["TGatewayを経由する。"], [["TGatewayを経由す", "る。"]], "行末1文字落ち", id="widow-with-period"),
    pytest.param(["スケジュールはこれから）"], [["スケジュールはこれか", "ら）"]], "行末1文字落ち", id="widow-with-paren"),
    pytest.param(["本番環境の設定を確", "認"], [["本番環境の設定を確", "認"]], "行末1文字落ち", id="explicit-br-widow-1char"),
    pytest.param(["対象範囲（本番環境）"], [["対象範囲（", "本番環境）"]], "禁則位置で自動折り返し", id="kinsoku-open-paren"),
    pytest.param(["ACNへの依頼(インフラ）"], [["ACNへの依頼(インフラ", "）"]], "禁則位置で自動折り返し", id="kinsoku-close-paren"),
    pytest.param(["アーキテクチャ設計"], [["アーキテクチ", "ャ設計"]], "禁則位置で自動折り返し", id="kinsoku-small-kana"),
    pytest.param(["対象範囲（本番", "）"], [["対象範囲（本番", "）"]], "禁則文字が行頭", id="explicit-br-kinsoku"),
    pytest.param(["構成図を作成して、見せる範囲を確定する"], [["構成図を作成して、見せ", "る範囲を確定する"]], "読点の直後に切れ端", id="comma-stub-2char"),
    pytest.param(["環境を作る前に、公式アイコンを揃える"], [["環境を作る前に、公", "式アイコンを揃える"]], "読点の直後に切れ端", id="comma-stub-1char"),
    pytest.param(["対象範囲のSubscription境界"], [["対象範囲のSubscriptio", "n境界"]], "英数字・単位の途中", id="mid-ascii-word"),
    pytest.param(["応答時間100ms以内"], [["応答時間100", "ms以内"]], "英数字・単位の途中", id="mid-number-unit"),
    pytest.param(["稼働率99.95%以上"], [["稼働率99.", "95%以上"]], "英数字・単位の途中", id="mid-decimal"),
    pytest.param(["同時接続10,000件"], [["同時接続10,", "000件"]], "英数字・単位の途中", id="mid-thousands-comma"),
    pytest.param(["対象は2025年以降"], [["対象は2025", "年以降"]], "英数字・単位の途中", id="mid-number-year"),
    pytest.param(["月額1,000円未満"], [["月額1,000", "円未満"]], "英数字・単位の途中", id="mid-number-yen"),
    pytest.param(["上限は5万件"], [["上限は5", "万件"]], "英数字・単位の途中", id="mid-number-manken"),
    pytest.param(["全体で12ページ"], [["全体で12", "ページ"]], "英数字・単位の途中", id="mid-number-page"),
    pytest.param(["合計3つの案"], [["合計3", "つの案"]], "英数字・単位の途中", id="mid-number-tsu"),
    pytest.param(["二つの選択肢"], [["二", "つの選択肢"]], "英数字・単位の途中", id="mid-kanji-num-tsu"),
    pytest.param(["監視は10分間隔"], [["監視は10", "分間隔"]], "英数字・単位の途中", id="mid-number-min-interval"),
    pytest.param(["工数は100人月"], [["工数は100", "人月"]], "英数字・単位の途中", id="mid-number-man-month"),
    pytest.param(["移行の第3回リハーサル"], [["移行の第", "3回リハーサル"]], "英数字・単位の途中", id="mid-prefix-dai"),
    pytest.param(["参加者は約100名"], [["参加者は約", "100名"]], "英数字・単位の途中", id="mid-prefix-yaku"),
    pytest.param(["監視対象のサーバー群"], [["監視対象のサー", "バー群"]], "カタカナ語の途中", id="mid-katakana"),
    pytest.param(["検証・開発環境を設置する"], [["検証・開発環", "境を設置する"]], "漢字熟語（または漢字連続箇所）の途中", id="mid-kanji-compound"),
    pytest.param(["管理サーバ等を配置する"], [["管理サーバ等", "を配置する"]], "文節の途中（助詞・活用語尾）", id="bunsetsu-particle-wo"),
    pytest.param(["管理サーバ等をすべて確認"], [["管理サーバ等", "をすべて確認"]], "文節の途中（助詞・活用語尾）", id="bunsetsu-particle-wo-hira"),
    pytest.param(["本番環境のための設定"], [["本番環境", "のための設定"]], "文節の途中（助詞・活用語尾）", id="bunsetsu-particle-notameno"),
    pytest.param(["サーバがAPIを呼び出す"], [["サーバ", "がAPIを呼び出す"]], "文節の途中（助詞・活用語尾）", id="bunsetsu-particle-ga-ascii"),
    pytest.param(["上限は100件とする"], [["上限", "は100件とする"]], "文節の途中（助詞・活用語尾）", id="bunsetsu-particle-wa-digit"),
    pytest.param(["設定を「有効」にする"], [["設定", "を「有効」にする"]], "文節の途中（助詞・活用語尾）", id="bunsetsu-particle-wo-quote"),
    pytest.param(["移行計画について確認する"], [["移行計画", "について確認する"]], "文節の途中（助詞・活用語尾）", id="bunsetsu-nitsuite"),
    pytest.param(["移行計画について確認する"], [["移行計画に", "ついて確認する"]], "文節の途中（助詞・活用語尾）", id="bunsetsu-ni-tsuite"),
    pytest.param(["公式アイコン構成図による範囲"], [["公式アイコン構成図", "による範囲"]], "文節の途中（助詞・活用語尾）", id="bunsetsu-particle-niyoru"),
    pytest.param(["見せる範囲を決める手順"], [["見せる範囲を決め", "る手順"]], "文節の途中（助詞・活用語尾）", id="bunsetsu-okurigana-ru"),
    pytest.param(["本番環境の設定を確認しました。"], [["本番環境の設定を確認", "しました。"]], "文節の途中（助詞・活用語尾）", id="bunsetsu-sahen-shimashita"),
    pytest.param(["手順を確認してください"], [["手順を確認", "してください"]], "文節の途中（助詞・活用語尾）", id="bunsetsu-sahen-shitekudasai"),
    pytest.param(["設定を確認できる仕組み"], [["設定を確認", "できる仕組み"]], "文節の途中（助詞・活用語尾）", id="bunsetsu-sahen-dekiru"),
    pytest.param(["本番環境の設定を確認しました"], [["本番環境の設定を確認し", "ました"]], "文節の途中（助詞・活用語尾）", id="bunsetsu-inflect-mashita"),
])
def test_bad_wraps_flagged(qa_mod, tmp_path, ooxml_segs, rendered_lines, expected_fragment):
    deck = build_deck(tmp_path, [[make_shape(make_para(["表紙"]))], [make_shape(make_para(ooxml_segs))]])
    xml = bbox_doc([["表紙"]], rendered_lines, xhtml_doctype=True, reverse_page_attrs=True)
    warnings = qa_mod.check_slide_line_breaks_bbox(deck, xml)
    assert len(warnings) == 1, warnings
    assert warnings[0].startswith("Slide 02 "), warnings[0]
    assert expected_fragment in warnings[0], warnings[0]


def test_mixed_font_size_single_line_across_blocks_not_flagged(qa_mod, tmp_path):
    """特大数値（60pt）＋小単位（20pt）が別ブロック・同一ブロック内別 line・座標なし枠のいずれでも1行として照合される。"""
    sp = (
        '<p:sp><p:nvSpPr><p:cNvPr id="2" name="kpi"/><p:cNvSpPr/><p:nvPr/></p:nvSpPr>'
        '<p:spPr><a:xfrm><a:off x="648000" y="800000"/><a:ext cx="3000000" cy="1200000"/></a:xfrm></p:spPr>'
        '<p:txBody><a:bodyPr/><a:lstStyle/><a:p>'
        '<a:r><a:rPr sz="6000"/><a:t>42</a:t></a:r>'
        '<a:r><a:rPr sz="2000"/><a:t>件</a:t></a:r>'
        '</a:p><a:p>'
        '<a:r><a:rPr sz="4800"/><a:t>99.9</a:t></a:r>'
        '<a:r><a:rPr sz="1800"/><a:t>%</a:t></a:r>'
        '</a:p></p:txBody></p:sp>'
    )
    deck = build_deck(tmp_path, [[sp]])
    # 1. 別ブロックに分かれたケース + 同一ブロック内で別 <line> に分かれたケース
    xml = bbox_doc(
        [
            [
                [(64.0, 67.0, 155.0, 127.0, "42")],
                [(155.0, 103.0, 175.0, 123.0, "件")],
            ],
            [[(64.0, 140.0, 180.0, 188.0, "99.9")]],
            [[(180.0, 168.0, 198.0, 186.0, "%")]],
        ]
    )
    res = qa_mod.inspect_slide_line_breaks_bbox(deck, xml)
    assert res.matched_paragraphs == 2
    assert res.warnings == []
    assert res.coverage_warnings == []

    # 2. 座標なし図形（Strategy B2）で1行に再構成されるケース
    sp_no_box = make_shape(make_para("42件"), x=None)
    deck_no_box = build_deck(tmp_path, [[sp_no_box]], name="nobox.pptx")
    xml_no_box = bbox_doc([
        [
            [(64.0, 67.0, 155.0, 127.0, "42")],
            [(155.0, 103.0, 175.0, 123.0, "件")],
        ]
    ])
    res_no_box = qa_mod.inspect_slide_line_breaks_bbox(deck_no_box, xml_no_box)
    assert res_no_box.matched_paragraphs == 1
    assert res_no_box.warnings == []


@pytest.mark.parametrize("reverse_order", [False, True])
def test_equal_length_stacked_shapes_prefer_closest_coordinates(qa_mod, tmp_path, reverse_order):
    """同長文言の上下図形（「本番環境の設定」2行折り返し vs 「本番環境 の設定」1行）が記述順に依存せず最寄り座標と照合される。"""
    top_box = make_shape(make_para("本番環境の設定"), x=648_000, y=1_200_000, cx=2_200_000, cy=700_000)
    bottom_box = make_shape(make_para("本番環境 の設定"), x=648_000, y=2_100_000, cx=3_500_000, cy=700_000)
    shapes = [bottom_box, top_box] if reverse_order else [top_box, bottom_box]
    deck = build_deck(tmp_path, [shapes])
    # 上段（y~100pt）は別ブロックに2行で折り返し、下段（y~168pt）は単一ブロック1行（上段の許容下端内）
    xml = (
        '<doc><page width="960.0" height="540.0"><flow>'
        '<block xMin="58.0" yMin="96.0" xMax="160.0" yMax="120.0">'
        '<line xMin="58.0" yMin="96.0" xMax="160.0" yMax="120.0">'
        '<word xMin="58.0" yMin="96.0" xMax="160.0" yMax="120.0">本番環境</word></line></block>'
        '<block xMin="58.0" yMin="124.0" xMax="130.0" yMax="148.0">'
        '<line xMin="58.0" yMin="124.0" xMax="130.0" yMax="148.0">'
        '<word xMin="58.0" yMin="124.0" xMax="130.0" yMax="148.0">の設定</word></line></block>'
        '<block xMin="58.0" yMin="168.0" xMax="230.0" yMax="192.0">'
        '<line xMin="58.0" yMin="168.0" xMax="230.0" yMax="192.0">'
        '<word xMin="58.0" yMin="168.0" xMax="230.0" yMax="192.0">本番環境の設定</word></line></block>'
        "</flow></page></doc>"
    )
    res = qa_mod.inspect_slide_line_breaks_bbox(deck, xml)
    assert res.matched_paragraphs == 2
    assert len(res.warnings) == 1, res.warnings
    assert "本番環境／の設定" in res.warnings[0]


@pytest.mark.parametrize("reverse_order", [False, True])
def test_prefix_overlapping_shapes_are_order_independent(qa_mod, tmp_path, reverse_order):
    """接頭辞が重なる2つの図形（「本番環境」と「本番環境／の設定」）がどちらの記述順でも同じ結果になる。"""
    left_box = make_shape(make_para("本番環境"), x=648_000, y=1_800_000, cx=2_200_000, cy=800_000)
    right_box = make_shape(make_para("本番環境の設定"), x=4_500_000, y=1_800_000, cx=2_200_000, cy=800_000)
    shapes = [right_box, left_box] if reverse_order else [left_box, right_box]
    deck = build_deck(tmp_path, [shapes])
    # Left box at ~58pt (1 line), Right box at ~360pt (2 lines wrapped before particle の)
    xml = bbox_doc([
        [[(58.0, 150.0, 160.0, 174.0, "本番環境")]],
        [
            [(360.0, 150.0, 460.0, 174.0, "本番環境")],
            [(360.0, 178.0, 430.0, 202.0, "の設定")],
        ],
    ])
    res = qa_mod.inspect_slide_line_breaks_bbox(deck, xml)
    assert res.matched_paragraphs == 2
    assert res.coverage_warnings == []
    assert len(res.warnings) == 1, res.warnings
    assert "本番環境／の設定" in res.warnings[0]


def test_separate_paragraphs_in_same_block_not_mistaken_for_widow(qa_mod, tmp_path):
    """同一図形内の別段落 <a:p> が1文字（「可」）でも、前段落の1文字落ちと誤認しない。"""
    sp = make_shape(make_para("一段落目のテキスト"), make_para("可"))
    deck = build_deck(tmp_path, [[sp]])
    xml = bbox_doc([["一段落目のテキスト", "可"]])
    assert qa_mod.check_slide_line_breaks_bbox(deck, xml) == []


def test_bullets_pua_autonum_fields_and_code_fonts(qa_mod, tmp_path):
    """Wingdings PUA 記号、括弧付き自動番号、動的フィールド、endParaRPr のみの Consolas 等を正しく扱う。"""
    shapes = [
        # Wingdings U+F0A7 bullet rendered in PDF
        make_shape(make_para("本番環境の設定を事前に確認する", bullet_char="§"), y=800_000),
        # arabicParenBoth -> (1)
        make_shape(make_para("対象範囲を構成図で確定する", auto_num="arabicParenBoth"), y=1_600_000),
        # DejaVu Sans Mono -> code font (exempt)
        make_shape(make_para("const endpointUrl = fetchConfig();", font="DejaVu Sans Mono"), y=2_400_000),
        # endParaRPr is Consolas, and MS Gothic prose is NOT code -> MUST NOT be exempted as code!
        make_shape(make_para("本番環境の設定を確認", font="ＭＳ ゴシック", end_para_font="Consolas"), y=3_200_000),
        # Dynamic field whose rendered value ("99ページ") differs from cached ("1ページ") -> excluded from coverage penalty
        make_shape(make_para("1ページ", use_field=True), y=4_000_000),
        # Vertical text & off-canvas Morph shape
        make_shape(make_para("認証基盤"), vert="eaVert", y=4_600_000),
        make_shape(make_para("退避した図形のテキスト"), x=12_960_000, y=5_200_000),
    ]
    deck = build_deck(tmp_path, [shapes])
    xml = bbox_doc([
        [[(58.0, 68.0, 260.0, 90.0, "\uf0a7本番環境の設定を")], [(58.0, 94.0, 210.0, 116.0, "事前に確認する")]],
        [[(58.0, 130.0, 290.0, 152.0, "(1)対象範囲を構成図で")], [(58.0, 156.0, 180.0, 178.0, "確定する")]],
        [[(58.0, 195.0, 290.0, 217.0, "constendpointUrl=fetchCon")], [(58.0, 221.0, 140.0, 243.0, "fig();")]],
        [[(58.0, 260.0, 260.0, 282.0, "本番環境の設定を確")], [(58.0, 286.0, 90.0, 308.0, "認")]],
        [[(58.0, 325.0, 140.0, 347.0, "99ページ")]],
    ])
    res = qa_mod.inspect_slide_line_breaks_bbox(deck, xml)
    assert res.coverage_warnings == []
    assert res.matched_paragraphs == 4
    assert len(res.warnings) == 1
    assert "本番環境の設定を確／認" in res.warnings[0]


def test_coordinateless_shape_strategy_b2(qa_mod, tmp_path):
    """座標を持たない図形（x=None）が複数ブロックにまたがっても Strategy B2 で照合・検査できる。"""
    sp = make_shape(make_para("本番環境の設定を確認"), x=None)
    deck = build_deck(tmp_path, [[sp]])
    xml = (
        '<doc><page width="960.0" height="540.0"><flow>'
        '<block xMin="58.0" yMin="100.0" xMax="260.0" yMax="124.0">'
        '<line xMin="58.0" yMin="100.0" xMax="260.0" yMax="124.0">'
        '<word xMin="58.0" yMin="100.0" xMax="260.0" yMax="124.0">本番環境の設定を確</word></line></block>'
        '<block xMin="58.0" yMin="130.0" xMax="90.0" yMax="154.0">'
        '<line xMin="58.0" yMin="130.0" xMax="90.0" yMax="154.0">'
        '<word xMin="58.0" yMin="130.0" xMax="90.0" yMax="154.0">認</word></line></block>'
        "</flow></page></doc>"
    )
    warnings = qa_mod.check_slide_line_breaks_bbox(deck, xml)
    assert len(warnings) == 1
    assert "行末1文字落ち" in warnings[0]


def test_table_rowspan_vertical_cell_and_column_isolation(qa_mod, tmp_path):
    """表の rowSpan・a:tcPr/@vert・複数行の座標分離が正しく機能する。"""
    table_xml = (
        '<p:graphicFrame>'
        '<p:nvGraphicFramePr><p:cNvPr id="4" name="tbl"/><p:cNvGraphicFramePr/><p:nvPr/></p:nvGraphicFramePr>'
        '<p:xfrm><a:off x="648000" y="1200000"/><a:ext cx="5000000" cy="1800000"/></p:xfrm>'
        '<a:graphic><a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/table">'
        '<a:tbl><a:tblPr/><a:tblGrid><a:gridCol w="1000000"/><a:gridCol w="2000000"/><a:gridCol w="2000000"/></a:tblGrid>'
        '<a:tr h="900000">'
        f'<a:tc rowSpan="2">{make_para("分類") and "<a:txBody><a:bodyPr/><a:lstStyle/>" + make_para("分類") + "</a:txBody>"}<a:tcPr vert="eaVert"/></a:tc>'
        f'<a:tc><a:txBody><a:bodyPr/><a:lstStyle/>{make_para("監視対象のサーバー群")}</a:txBody><a:tcPr/></a:tc>'
        f'<a:tc><a:txBody><a:bodyPr/><a:lstStyle/>{make_para("応答時間を記録")}</a:txBody><a:tcPr/></a:tc>'
        '</a:tr>'
        '<a:tr h="900000">'
        f'<a:tc vMerge="1"><a:txBody><a:bodyPr/><a:lstStyle/>{make_para("")}</a:txBody><a:tcPr/></a:tc>'
        f'<a:tc gridSpan="2"><a:txBody><a:bodyPr/><a:lstStyle/>{make_para("全リージョン共通の監視基準")}</a:txBody><a:tcPr/></a:tc>'
        f'<a:tc hMerge="1"><a:txBody><a:bodyPr/><a:lstStyle/>{make_para("")}</a:txBody><a:tcPr/></a:tc>'
        '</a:tr></a:tbl></a:graphicData></a:graphic></p:graphicFrame>'
    )
    deck = build_deck(tmp_path, [[table_xml]])
    # Table x: 51..445pt (Col0: 51..130, Col1: 130..287, Col2: 287..445), y: 94..236pt (Row0: 94..165, Row1: 165..236)
    xml = bbox_doc([[
        [(65.0, 110.0, 85.0, 130.0, "分"), (138.0, 105.0, 278.0, 127.0, "監視対象のサー"), (295.0, 105.0, 420.0, 127.0, "応答時間を記録")],
        [(65.0, 135.0, 85.0, 155.0, "類"), (138.0, 131.0, 198.0, 153.0, "バー群")],
        [(138.0, 180.0, 390.0, 202.0, "全リージョン共通の監視基準")],
    ]])
    res = qa_mod.inspect_slide_line_breaks_bbox(deck, xml)
    assert res.coverage_warnings == []
    assert len(res.warnings) == 1, res.warnings
    assert "監視対象のサー／バー群" in res.warnings[0]


def test_scaled_nested_group_and_alternate_content(qa_mod, tmp_path):
    """拡縮つきの入れ子グループ図形（2倍拡大）と mc:AlternateContent の分岐選択に対応する。"""
    # Inner group maps 0..2000000 -> 2000000..6000000 (2x scale, shifted to right half ~157..472pt)
    grp_and_mce = (
        '<p:grpSp><p:nvGrpSpPr><p:cNvPr id="10" name="outer"/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>'
        '<p:grpSpPr><a:xfrm><a:off x="4000000" y="1200000"/><a:ext cx="4000000" cy="1200000"/>'
        '<a:chOff x="0" y="0"/><a:chExt cx="2000000" cy="600000"/></a:xfrm></p:grpSpPr>'
        f'{make_shape(make_para("本番環境の設定を確認"), x=0, y=0, cx=2_000_000, cy=600_000)}'
        '</p:grpSp>'
        '<mc:AlternateContent xmlns:ext="http://example.com/ext">'
        f'<mc:Choice Requires="ext">{make_shape(make_para("選ばれない分岐の文字列"), y=3_200_000)}</mc:Choice>'
        f'<mc:Fallback>{make_shape(make_para("選ばれる分岐の文字列"), y=3_200_000)}</mc:Fallback>'
        '</mc:AlternateContent>'
    )
    deck = build_deck(tmp_path, [[grp_and_mce]])
    xml = bbox_doc([
        [[(320.0, 100.0, 520.0, 124.0, "本番環境の設定を確")], [(320.0, 128.0, 350.0, 152.0, "認")]],
        [[(58.0, 260.0, 280.0, 284.0, "選ばれる分岐の文字列")]],
    ])
    res = qa_mod.inspect_slide_line_breaks_bbox(deck, xml)
    assert res.coverage_warnings == []
    assert len(res.warnings) == 1
    assert "本番環境の設定を確／認" in res.warnings[0]


@pytest.mark.parametrize("show_val", ["0", "false"])
def test_hidden_slide_skipped_or_included_in_pdf(qa_mod, tmp_path, show_val):
    """非表示スライド（show="0" / "false"）が PDF から省かれても、含まれていても、表示スライド番号が維持される。"""
    deck = build_deck(tmp_path, [
        [make_shape(make_para("表紙"))],
        ([make_shape(make_para("非表示ページの壊れた改行"))], f'show="{show_val}"'),
        [make_shape(make_para("本番環境の設定を確認"))],
    ])
    # Case 1: LibreOffice omits hidden slide (2 PDF pages)
    xml_2p = bbox_doc([["表紙"]], [["本番環境の設定を確", "認"]])
    w2 = qa_mod.check_slide_line_breaks_bbox(deck, xml_2p)
    assert len(w2) == 1 and w2[0].startswith("Slide 03 ")

    # Case 2: PowerPoint exports all 3 pages (hidden slide is still skipped in inspection)
    xml_3p = bbox_doc([["表紙"]], [["非表示ページの壊れ", "た改行"]], [["本番環境の設定を確", "認"]])
    w3 = qa_mod.check_slide_line_breaks_bbox(deck, xml_3p)
    assert len(w3) == 1 and w3[0].startswith("Slide 03 ")


def test_unmatched_paragraphs_report_coverage_and_fail_strict(qa_mod, tmp_path, monkeypatch, capsys):
    """照合成功0件（別資料のPDFや文字抽出不能PDF）では WARN [coverage] を出し、厳格指定時は終了コード2を返す。"""
    deck = build_deck(tmp_path, [[make_shape(make_para("表紙"))], [make_shape(make_para("本番環境の設定を確認"))]])
    wrong_xml = bbox_doc([["まったく別の資料"]], [["関係のない文面"]])
    res = qa_mod.inspect_slide_line_breaks_bbox(deck, wrong_xml)
    assert res.total_paragraphs == 2
    assert res.matched_paragraphs == 0
    assert len(res.coverage_warnings) == 2

    fake_pdf = tmp_path / "wrong.pdf"
    fake_pdf.write_bytes(b"%PDF-1.4\n")
    monkeypatch.setattr(qa_mod.shutil, "which", lambda cmd: "/usr/bin/pdftotext" if cmd == "pdftotext" else None)
    monkeypatch.setattr(
        qa_mod.subprocess,
        "run",
        lambda *a, **kw: subprocess.CompletedProcess(a[0], 0, stdout=wrong_xml, stderr=""),
    )
    # 非厳格指定時は WARN [coverage] を出して終了コード 0 を維持
    monkeypatch.setattr(
        sys,
        "argv",
        ["render_qa.py", str(deck), "--out-dir", str(tmp_path / "out"), "--text-only", "--pdf", str(fake_pdf)],
    )
    assert qa_mod.main() == 0
    assert "WARN [coverage]:" in capsys.readouterr().err

    # 厳格指定時は終了コード 2
    monkeypatch.setattr(
        sys,
        "argv",
        ["render_qa.py", str(deck), "--out-dir", str(tmp_path / "out"), "--text-only", "--pdf", str(fake_pdf), "--strict-line-breaks"],
    )
    assert qa_mod.main() == 2
    err = capsys.readouterr().err
    assert "WARN [coverage]:" in err
    assert "ERROR: PDF text matching coverage too low (0/2" in err


def test_page_count_mismatch_raises(qa_mod, tmp_path):
    deck = build_deck(tmp_path, [[make_shape(make_para("表紙"))], [make_shape(make_para("本文"))]])
    xml = bbox_doc([["表紙"]])
    with pytest.raises(ValueError, match="PDF page count"):
        qa_mod.check_slide_line_breaks_bbox(deck, xml)


def test_cli_flags_isolation_and_error_codes_cross_platform(qa_mod, tmp_path, monkeypatch, capsys):
    """OS非依存（Windows互換）で --pdf / --strict / 一時PDF隔離 / 非表示PNG枚数 / 破損ZIP を検証する。"""
    deck = build_deck(
        tmp_path,
        [
            [make_shape(make_para("表紙"))],
            ([make_shape(make_para("非表示"))], 'show="0"'),
            [make_shape(make_para("本番環境の設定を確認"))],
        ],
    )
    out_dir = tmp_path / "out"
    out_dir.mkdir()
    # 既存の同名 PDF が削除・上書きされないことを確認するための番兵ファイル
    existing_user_pdf = out_dir / "deck.pdf"
    existing_user_pdf.write_bytes(b"USER-EXISTING-PDF")

    fake_pdf = tmp_path / "input.pdf"
    fake_pdf.write_bytes(b"%PDF-1.4\n")
    good_bbox = bbox_doc([["表紙"]], [["本番環境の設定を確", "認"]])

    monkeypatch.setattr(qa_mod.shutil, "which", lambda cmd: f"/fake/{cmd}")

    def fake_run(cmd, *args, **kwargs):
        exe = Path(cmd[0]).name
        if exe == "pdftotext":
            return subprocess.CompletedProcess(cmd, 0, stdout=good_bbox, stderr="")
        if exe in ("soffice", "libreoffice"):
            outdir = Path(cmd[cmd.index("--outdir") + 1])
            (outdir / "deck.pdf").write_bytes(b"%PDF-AUTO\n")
            return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")
        if exe == "pdftoppm":
            prefix = Path(cmd[-1])
            # LibreOffice skips hidden slide 2 -> produces 2 PNGs for 3-slide deck
            (prefix.parent / f"{prefix.name}-1.png").write_bytes(b"PNG1")
            (prefix.parent / f"{prefix.name}-2.png").write_bytes(b"PNG2")
            return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")
        raise AssertionError(f"unexpected command: {cmd}")

    monkeypatch.setattr(qa_mod.subprocess, "run", fake_run)
    monkeypatch.setattr(qa_mod.platform, "system", lambda: "Linux")

    # 1. 通常描画: 非表示スライドを除いた2枚のPNGで成功し、既存の out/deck.pdf が保護される
    monkeypatch.setattr(sys, "argv", ["render_qa.py", str(deck), "--out-dir", str(out_dir)])
    assert qa_mod.main() == 0
    err = capsys.readouterr().err
    assert f"{PREFIX}Slide 03 行末1文字落ち" in err
    assert existing_user_pdf.read_bytes() == b"USER-EXISTING-PDF"

    # 2. --strict 指定時は終了コード 1
    monkeypatch.setattr(sys, "argv", ["render_qa.py", str(deck), "--out-dir", str(out_dir), "--strict"])
    assert qa_mod.main() == 1
    capsys.readouterr()
    assert existing_user_pdf.read_bytes() == b"USER-EXISTING-PDF"

    # 3. --pdf を --text-only 無しで渡すと終了コード 2
    monkeypatch.setattr(sys, "argv", ["render_qa.py", str(deck), "--out-dir", str(out_dir), "--pdf", str(fake_pdf)])
    assert qa_mod.main() == 2
    capsys.readouterr()

    # 4. --text-only + --strict-line-breaks で --pdf 未指定は終了コード 2
    monkeypatch.setattr(sys, "argv", ["render_qa.py", str(deck), "--out-dir", str(out_dir), "--text-only", "--strict-line-breaks"])
    assert qa_mod.main() == 2
    capsys.readouterr()

    # 5. 壊れた .pptx はトレースバックではなく終了コード 2
    bad_pptx = tmp_path / "corrupt.pptx"
    bad_pptx.write_bytes(b"NOT-A-ZIP")
    monkeypatch.setattr(sys, "argv", ["render_qa.py", str(bad_pptx), "--out-dir", str(out_dir), "--text-only"])
    assert qa_mod.main() == 2
    assert "ERROR: failed to read .pptx package" in capsys.readouterr().err


def test_windows_coverage_warnings_when_pdftotext_or_pdf_missing(qa_mod, tmp_path, monkeypatch, capsys):
    """Windows 環境で pdftotext 不在または PDF SaveAs 失敗時に黙って通過せず WARN [coverage]（厳格時は2）を出す。"""
    deck = build_deck(tmp_path, [[make_shape(make_para("表紙"))]])
    out_dir = tmp_path / "win_out"
    out_dir.mkdir()
    monkeypatch.setattr(qa_mod.platform, "system", lambda: "Windows")

    def fake_ps_run(cmd, *args, **kwargs):
        assert cmd[0] == "powershell"
        (out_dir / "slide_01.png").write_bytes(b"PNG1")
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="WARN: PowerPoint PDF SaveAs failed: locked\n")

    monkeypatch.setattr(qa_mod.subprocess, "run", fake_ps_run)

    # 1. pdftotext 不在時: 非厳格は WARN [coverage] + exit 0、厳格は exit 2
    monkeypatch.setattr(qa_mod.shutil, "which", lambda cmd: None)
    monkeypatch.setattr(sys, "argv", ["render_qa.py", str(deck), "--out-dir", str(out_dir)])
    assert qa_mod.main() == 0
    assert "WARN [coverage]: pdftotext not found" in capsys.readouterr().err

    monkeypatch.setattr(sys, "argv", ["render_qa.py", str(deck), "--out-dir", str(out_dir), "--strict-line-breaks"])
    assert qa_mod.main() == 2
    capsys.readouterr()

    # 2. pdftotext はあるが PowerPoint SaveAs が失敗して PDF が無い場合: PowerShell 警告を転送 + WARN [coverage]
    monkeypatch.setattr(qa_mod.shutil, "which", lambda cmd: "C:/poppler/pdftotext.exe" if cmd == "pdftotext" else None)
    monkeypatch.setattr(sys, "argv", ["render_qa.py", str(deck), "--out-dir", str(out_dir)])
    assert qa_mod.main() == 0
    err = capsys.readouterr().err
    assert "WARN: PowerPoint PDF SaveAs failed: locked" in err
    assert "WARN [coverage]: PDF export unavailable" in err

    monkeypatch.setattr(sys, "argv", ["render_qa.py", str(deck), "--out-dir", str(out_dir), "--strict"])
    assert qa_mod.main() == 2
    capsys.readouterr()
