#!/usr/bin/env python3
"""Render .pptx slides to PNG images for visual QA and extract plain text for `draft-precheck --slides`.

- Text extraction and title checks use only the Python 3 standard library.
- Rendered line-break checks use `pdftotext -bbox-layout` (poppler-utils) on the exported PDF.
- PNG export uses Microsoft PowerPoint COM on Windows (via PowerShell, no pywin32 needed)
  or LibreOffice (`soffice --headless`) + `pdftoppm` on Linux / macOS.
"""

import argparse
from dataclasses import dataclass
import io
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import unicodedata
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

NS = {
    "p": "http://schemas.openxmlformats.org/presentationml/2006/main",
    "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
    "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
    "rel": "http://schemas.openxmlformats.org/package/2006/relationships",
    "mc": "http://schemas.openxmlformats.org/markup-compatibility/2006",
}

_LIGATURES = str.maketrans({
    "\ufb00": "ff",
    "\ufb01": "fi",
    "\ufb02": "fl",
    "\ufb03": "ffi",
    "\ufb04": "ffl",
})
_COMPAT_CJK_RE = re.compile(r"[\u2f00-\u2fd5\uf900-\ufaff]")
_KANA_KT = r"\u30a1-\u30fa\u30fc-\u30fe"
_KANJI = r"\u4e00-\u9fff\u3400-\u4dbf々〆ヵヶ"
_OPEN_BRACKETS = set("（(「『【［[｛{")
_EXPLICIT_KINSOKU_HEAD = set("、。，．:：;；!！?？）)」』】］]｝}")
_KINSOKU_HEAD = _EXPLICIT_KINSOKU_HEAD | set("ーぁぃぅぇぉっゃゅょゎァィゥェォッャュョヮ")
_TRAIL_PUNCT = "、。，．.!！?？:：;；）)」』】］]｝}”’'\""
_BREAK_OK_END = set("、。，．:：;；!！?？）)」』】］]｝}・/／-‐‑–—")
_EXPLICIT_OK_BEFORE_1CHAR = _BREAK_OK_END | set("はがをにでとへものや")
_BULLET_CHARS = "•・●○◦▪■□▶➤✓✔❖➢➣ "

_NOUN_END_RE = re.compile(rf"[{_KANJI}{_KANA_KT}A-Za-z0-9）)」』】］\]]$")
_KANJI_END_RE = re.compile(rf"[{_KANJI}]$")
_KANJI_HEAD_RE = re.compile(rf"^[{_KANJI}]")
_KT_END_RE = re.compile(rf"[{_KANA_KT}]$")
_KT_HEAD_RE = re.compile(rf"^[{_KANA_KT}]")
_DETACHED_PARTICLE_RE = re.compile(r"^(?:[をがへ]|[はにでのと](?!じめ)|や(?!(?:り|や|がて|むを)))")
_NOUN_VERBALIZER_RE = re.compile(
    r"^(?:する|して|した|します|しました|しません|せず|され|される|された|されます|"
    r"でき|できる|できます|できた|できず|です|でした|である|であり|"
    r"から(?!だ)|まで|より|だけ|ほど|など|ずつ|のみ|こそ|さえ|すら)"
)
_NI_COMPOUND_RE = re.compile(
    r"^(?:ついて|つき|よる|より|よって|対して|対し|おいて|おける|関して|関し|伴う|伴い|応じて|応じ)"
)
_TO_COMPOUND_RE = re.compile(r"^(?:して|した|する)")
_MULTI_INFLECT_RE = re.compile(
    r"^(?:ました|ます|ません|ている|ていた|ておく|ていく|てくる|てしま|れない|られる|れる|せない|させる)"
)
_SINGLE_HIRA_TAIL_RE = re.compile(
    rf"^([\u3041-\u3096])(?:[{_KANJI}{_KANA_KT}A-Za-z0-9（「『【(、。，．:：;；!！?？）)」』】］\]]|$)"
)
_ASCII_UNIT_HEAD_RE = re.compile(
    r"^(?:[%％]|(?:ms|sec|min|s|h|pt|px|cm|mm|km|kg|Hz|kHz|MHz|GHz|"
    r"KB|MB|GB|TB|PB|KiB|MiB|GiB|Gbps|Mbps|Kbps|bps|rps|qps|fps|vCPU)(?![A-Za-z]))"
)
_CJK_UNIT_HEAD_RE = re.compile(
    rf"^(?:ページ|時間|週間|か月|ヶ月|カ月|年間|人月|人日|人年|つ|"
    rf"(?:万|億|兆)(?:円|件|人|名|個|台|回|枚|ユーザ|ユーザー)?(?![{_KANJI}])|"
    rf"(?:件|回|秒|分|時|日|年|月|週|枚|個|人|名|台|行|列|字|割|倍|円|社|本|冊|章|節|項|番|号|度|点|種|層|段)"
    rf"(?:目|間|間隔|分|数|度|末|初|版|制|現在|時点|単位|以降|以前|以来|ぶり|あたり|当たり|以上|以下|未満|以内|超|前後|程度|弱|強|半|ずつ|とも|のみ|だけ)?(?![{_KANJI}]))"
)
_KANJI_TSU_SPLIT_RE = re.compile(r"[一二三四五六七八九]$")
_NUM_PREFIX_END_RE = re.compile(r"(?:^|[\u3041-\u3096、。，．:：・/／（(「『【［\[])[第約計全各総]$")
_CODE_FONT_RE = re.compile(
    r"\bmono\b|monospace|consolas|courier|menlo|monaco|cascadia|jetbrains|"
    r"source code|fira code|inconsolata|hackgen|udev gothic",
    re.IGNORECASE,
)
_BULLET_PREFIX_RE = re.compile(
    r"^(?:[\ue000-\uf8ff•・●○◦▪■□▶➤✓✔❖➢➣\-–—]|[①-⑳]|"
    r"[\[(（]?(?:\d+|[A-Za-z]|[ivxlcdmIVXLCDM]+)[.)．）\]】])"
)


def ordered_slides(zf: zipfile.ZipFile) -> list[tuple[str, str | None]]:
    pres_root = ET.fromstring(zf.read("ppt/presentation.xml"))
    rels_root = ET.fromstring(zf.read("ppt/_rels/presentation.xml.rels"))
    rid_to_target = {r.attrib["Id"]: r.attrib["Target"] for r in rels_root.findall("rel:Relationship", NS)}

    result: list[tuple[str, str | None]] = []
    sld_id_lst = pres_root.find("p:sldIdLst", NS)
    if sld_id_lst is None:
        return result

    for sld_el in sld_id_lst.findall("p:sldId", NS):
        rid = sld_el.attrib.get(f"{{{NS['r']}}}id", "")
        target = rid_to_target.get(rid, "")
        spath = target.lstrip("/") if target.startswith("/") else (target if target.startswith("ppt/") else f"ppt/{target}")

        sdir = Path(spath).parent.as_posix()
        sname = Path(spath).name
        srels = f"{sdir}/_rels/{sname}.rels"
        npath = None
        if srels in zf.namelist():
            sr_root = ET.fromstring(zf.read(srels))
            for rel in sr_root.findall("rel:Relationship", NS):
                if rel.attrib.get("Type", "").endswith("/notesSlide"):
                    nt = rel.attrib["Target"]
                    npath = "ppt/" + nt[3:] if nt.startswith("../") else (nt.lstrip("/") if nt.startswith("/") else f"{sdir}/{nt}")
                    break
        result.append((spath, npath))
    return result


def count_slides(pptx_path: Path) -> tuple[int, int]:
    """Return (total_slides, visible_slides)."""
    with zipfile.ZipFile(pptx_path, "r") as zf:
        slides = ordered_slides(zf)
        visible = 0
        for spath, _ in slides:
            sroot = ET.fromstring(zf.read(spath))
            if sroot.attrib.get("show") not in ("0", "false"):
                visible += 1
        return len(slides), visible


def extract_shape_lines(root: ET.Element, skip_notes_chrome: bool = False) -> list[str]:
    items: list[tuple[int, int, str]] = []
    for sp in root.findall(".//p:sp", NS):
        ph = sp.find(".//p:nvPr/p:ph", NS)
        ph_type = ph.attrib.get("type", "") if ph is not None else ""
        if ph_type in ("sldNum", "ftr", "dt", "hdr", "sldImg"):
            continue

        priority = 0 if ph_type in ("title", "ctrTitle") else (1 if ph_type == "subTitle" else 2)
        y_pos = 0
        x_pos = 0
        xfrm = sp.find(".//a:xfrm/a:off", NS)
        if xfrm is not None:
            try:
                y_pos = int(xfrm.attrib.get("y", "0"))
                x_pos = int(xfrm.attrib.get("x", "0"))
            except ValueError:
                pass

        lines: list[str] = []
        for p in sp.findall(".//a:p", NS):
            txt = "".join(t.text or "" for t in p.findall(".//a:t", NS)).strip()
            if txt:
                lines.append(" ".join(txt.split()))
        if lines:
            sort_key = priority * 100_000_000 + y_pos * 10 + (x_pos // 100_000)
            items.append((sort_key, len(items), "\n".join(lines)))

    for gf in root.findall(".//p:graphicFrame", NS):
        cell_texts: list[str] = []
        for tc in gf.findall(".//a:tc", NS):
            txt = " ".join("".join(t.text or "" for t in tc.findall(".//a:t", NS)).split())
            if txt:
                cell_texts.append(txt)
        if cell_texts:
            items.append((300_000_000, len(items), " / ".join(cell_texts)))

    items.sort(key=lambda t: (t[0], t[1]))
    return [t[2] for t in items]


def write_precheck_text(pptx_path: Path, out_txt: Path) -> int:
    """Write slide text + speaker notes as plain prose paragraphs (format required by draft-precheck --slides)."""
    blocks: list[str] = []
    with zipfile.ZipFile(pptx_path, "r") as zf:
        slides = ordered_slides(zf)
        for _, (spath, npath) in enumerate(slides, 1):
            sroot = ET.fromstring(zf.read(spath))
            lines = extract_shape_lines(sroot)
            if npath and npath in zf.namelist():
                nroot = ET.fromstring(zf.read(npath))
                nlines = extract_shape_lines(nroot, skip_notes_chrome=True)
                lines.extend(nlines)
            if lines:
                blocks.append("\n".join(lines))

    out_txt.parent.mkdir(parents=True, exist_ok=True)
    out_txt.write_text("\n\n".join(blocks) + "\n", encoding="utf-8")
    return len(slides)


def get_slide_size(zf: zipfile.ZipFile) -> tuple[int, int]:
    try:
        pres_root = ET.fromstring(zf.read("ppt/presentation.xml"))
        sld_sz = pres_root.find("p:sldSz", NS)
        if sld_sz is not None:
            return int(sld_sz.attrib.get("cx", "12192000")), int(sld_sz.attrib.get("cy", "6858000"))
    except (KeyError, ValueError, ET.ParseError):
        pass
    return 12_192_000, 6_858_000


def detect_slide_title(root: ET.Element, slide_w: int = 12_192_000, slide_h: int = 6_858_000) -> str | None:
    """Detect the main heading text of a content slide (placeholder or top header textbox)."""
    candidates: list[tuple[int, int, int, int, str]] = []
    max_y = int(slide_h * 0.22)
    max_x = int(slide_w * 0.55)

    for sp in root.findall(".//p:sp", NS):
        ph = sp.find(".//p:nvPr/p:ph", NS)
        ph_type = ph.attrib.get("type", "") if ph is not None else ""
        if ph_type in ("sldNum", "ftr", "dt", "hdr", "sldImg", "subTitle", "body"):
            continue

        paragraphs: list[tuple[int, str]] = []
        for p in sp.findall(".//a:p", NS):
            txt = " ".join("".join(t.text or "" for t in p.findall(".//a:t", NS)).split())
            if not txt:
                continue
            max_sz = 0
            for rpr in list(p.findall(".//a:rPr", NS)) + list(p.findall(".//a:defRPr", NS)):
                try:
                    max_sz = max(max_sz, int(rpr.attrib.get("sz", "0")))
                except ValueError:
                    pass
            paragraphs.append((max_sz, txt))
        if not paragraphs:
            continue

        full_txt = " ".join(txt for _, txt in paragraphs)
        top_sz = max(sz for sz, _ in paragraphs)
        if ph_type in ("title", "ctrTitle"):
            return full_txt

        # Ignore step badges ("01", "STEP 1"), single characters, or giant KPI hero numbers (>= 56pt)
        if re.fullmatch(r"[0-9０-９]{1,3}|STEP\s*[0-9]*|[A-Za-z0-9]{1,2}", full_txt, re.IGNORECASE):
            continue
        if len(full_txt) <= 1 or top_sz >= 5600 or (0 < top_sz < 1600):
            continue

        xfrm = sp.find(".//a:xfrm/a:off", NS)
        if xfrm is None:
            continue
        try:
            y_pos = int(xfrm.attrib.get("y", "-1"))
            x_pos = int(xfrm.attrib.get("x", "-1"))
        except ValueError:
            continue
        if not (0 <= y_pos <= max_y and 0 <= x_pos <= max_x):
            continue

        # Prefer shapes in heading size band (20pt..48pt or inherited 0), then top-most Y, then larger font
        in_heading_band = 0 if (top_sz == 0 or 2000 <= top_sz <= 4800) else 1
        candidates.append((in_heading_band, y_pos // 100_000, -top_sz, x_pos, full_txt))

    if not candidates:
        return None
    candidates.sort()
    return candidates[0][4]


def check_slide_titles(pptx_path: Path) -> list[str]:
    """Check content slide titles for prose-sentence anti-patterns."""
    warnings: list[str] = []
    verb_end_slides: list[int] = []
    checked_titles = 0

    count_preview_re = re.compile(
        r"(?:次の|以下の)?[0-9０-９一二三四五六七八九十]+(?:つ|個|点|段階|ステップ)(?:です|である|がある|で進める|で進めます|の(?:手順|要点|ポイント|ステップ|流れ|ルール|項目))"
        r"|(?:要点|ポイント|注意点|手順|理由)は(?:次の|以下の)?[0-9０-９一二三四五六七八九十]+(?:つ|個|点)"
    )
    clause_prefix_re = re.compile(
        r"(?:から|ため|ので|前に|うえで|あとで).*?(?:できる|気づける|気付ける|決める|進める|防げる|わかる|分かる)$"
    )
    verb_end_re = re.compile(
        r"(?:する|できる|気づける|気付ける|決める|進める|任せる|選ぶ|作る|書く|始める|使う|防ぐ|防げる|保つ|絞る)$"
    )

    with zipfile.ZipFile(pptx_path, "r") as zf:
        slide_w, slide_h = get_slide_size(zf)
        slides = ordered_slides(zf)
        skip_cover = len(slides) >= 2
        for idx, (spath, _) in enumerate(slides, 1):
            if skip_cover and idx == 1:
                continue  # Exempt cover slide on multi-slide decks
            sroot = ET.fromstring(zf.read(spath))
            title = detect_slide_title(sroot, slide_w, slide_h)
            if not title:
                continue
            checked_titles += 1
            compact = re.sub(r"\s+", "", title)

            if re.search(r"[、。:：]", compact):
                warnings.append(
                    f"Slide {idx:02d} 題に句読点・コロンが含まれています（前置きはリード文へ分離してください）: 「{title}」"
                )
            if len(compact) > 25:
                warnings.append(
                    f"Slide {idx:02d} 題が {len(compact)} 字と長くなっています（目安20字前後の体言止めまたは単文に絞ってください）: 「{title}」"
                )
            if count_preview_re.search(compact):
                warnings.append(
                    f"Slide {idx:02d} 題に項目の数の予告が含まれています（数はリードまたは図で示し、全体図は「〜の流れ」等の名詞句にしてください）: 「{title}」"
                )
            if clause_prefix_re.search(compact):
                warnings.append(
                    f"Slide {idx:02d} 題が「条件・理由 → 結論」の説明文になっています（結論の語を先頭に置くか体言止めにしてください）: 「{title}」"
                )
            if verb_end_re.search(compact):
                verb_end_slides.append(idx)

    if checked_titles >= 4 and len(verb_end_slides) / checked_titles >= 0.6:
        slides_str = ", ".join(f"{n:02d}" for n in verb_end_slides)
        warnings.append(
            f"全体の {len(verb_end_slides)}/{checked_titles} 枚の題が動詞末（〜する／〜できる／〜決める等: Slide {slides_str}）になっています。説明文タイトルの連発を避け、体言止め（名詞句）を中心に組んでください"
        )
    return warnings


@dataclass
class PdfWord:
    x0: float
    y0: float
    x1: float
    y1: float
    text: str
    used: bool = False


@dataclass
class PdfLine:
    x0: float
    y0: float
    x1: float
    y1: float
    words: list[PdfWord]

    @property
    def norm(self) -> str:
        return _normalize_inline("".join(w.text for w in self.words))


@dataclass
class OoxmlParagraph:
    norm_text: str
    explicit_breaks: set[int]
    space_offsets: set[int]
    has_bullet: bool
    bullet_char: str
    box: tuple[int, int, int, int] | None
    is_code: bool
    has_field: bool = False


@dataclass
class LineBreakCheckResult:
    warnings: list[str]
    coverage_warnings: list[str]
    total_paragraphs: int
    matched_paragraphs: int


def _clean_text(text: str) -> str:
    s = unicodedata.normalize("NFC", text.translate(_LIGATURES))
    return _COMPAT_CJK_RE.sub(lambda m: unicodedata.normalize("NFKC", m.group(0)), s)


def _normalize_inline(text: str) -> str:
    return re.sub(r"[\s\u200b\ufeff]+", "", _clean_text(text))


def effective_slide_root(data: bytes) -> ET.Element:
    """Resolve mc:AlternateContent branches for core OOXML namespaces."""
    scope: dict[str, str] = {}
    stack: list[dict[str, str]] = []
    pending: list[tuple[str, str]] = []
    supported_choices: set[ET.Element] = set()
    core_uris = {NS["a"], NS["p"], NS["r"]}
    parser = ET.iterparse(io.BytesIO(data), events=("start-ns", "start", "end"))
    for event, item in parser:
        if event == "start-ns":
            pending.append(item)
        elif event == "start":
            stack.append(scope)
            scope = {**scope, **dict(pending)}
            pending.clear()
            if item.tag == f"{{{NS['mc']}}}Choice":
                requires = item.get("Requires", "").split()
                if requires and all(scope.get(p) in core_uris for p in requires):
                    supported_choices.add(item)
        else:
            scope = stack.pop()
    root = parser.root

    def select(parent: ET.Element) -> None:
        for child in list(parent):
            if child.tag == f"{{{NS['mc']}}}AlternateContent":
                chosen = next((c for c in child if c in supported_choices), None)
                if chosen is None:
                    chosen = child.find("mc:Fallback", NS)
                idx = list(parent).index(child)
                parent.remove(child)
                if chosen is None:
                    continue
                select(chosen)
                for offset, elem in enumerate(list(chosen)):
                    parent.insert(idx + offset, elem)
            else:
                select(child)

    select(root)
    return root


def _map_xfrm_box(
    xfrm: ET.Element | None,
    tf: tuple[int, int, int, int, int, int, int, int],
) -> tuple[int, int, int, int] | None:
    if xfrm is None:
        return None
    off = xfrm.find("a:off", NS)
    ext = xfrm.find("a:ext", NS)
    if off is None or ext is None:
        return None
    try:
        x = int(off.attrib["x"])
        y = int(off.attrib["y"])
        cx = int(ext.attrib["cx"])
        cy = int(ext.attrib["cy"])
    except (KeyError, ValueError):
        return None
    gx, gy, gcx, gcy, chx, chy, chcx, chcy = tf
    sx = int(gx + (x - chx) * (gcx / chcx)) if chcx else x
    sy = int(gy + (y - chy) * (gcy / chcy)) if chcy else y
    scx = int(cx * (gcx / chcx)) if chcx else cx
    scy = int(cy * (gcy / chcy)) if chcy else cy
    return (sx, sy, sx + scx, sy + scy)


def _is_code_paragraph(p: ET.Element) -> bool:
    """Return True only when non-empty text runs exist and all use a monospace font (ignoring a:endParaRPr)."""
    non_empty_runs = 0
    code_runs = 0
    for ch in p:
        if ch.tag not in (f"{{{NS['a']}}}r", f"{{{NS['a']}}}fld"):
            continue
        txt = "".join(tn.text or "" for tn in ch.findall("a:t", NS))
        if not _normalize_inline(txt):
            continue
        non_empty_runs += 1
        rpr = ch.find("a:rPr", NS)
        if rpr is not None:
            faces = [
                el.attrib.get("typeface", "")
                for slot in ("a:latin", "a:ea")
                for el in rpr.findall(slot, NS)
            ]
            if any(_CODE_FONT_RE.search(f) for f in faces):
                code_runs += 1
    return non_empty_runs > 0 and code_runs == non_empty_runs


def _extract_txbody_paragraphs(
    txbody: ET.Element,
    box: tuple[int, int, int, int] | None,
    slide_w: int,
    slide_h: int,
) -> list[OoxmlParagraph]:
    if box is not None:
        x0, y0, x1, y1 = box
        if x0 >= slide_w or x1 <= 0 or y0 >= slide_h or y1 <= 0:
            return []

    body_pr = txbody.find("a:bodyPr", NS)
    if body_pr is not None and body_pr.attrib.get("vert", "horz") != "horz":
        return []

    paras: list[OoxmlParagraph] = []
    for p in txbody.findall("a:p", NS):
        ppr = p.find("a:pPr", NS)
        has_bullet = False
        bullet_char = ""
        if ppr is not None and ppr.find("a:buNone", NS) is None:
            bc = ppr.find("a:buChar", NS)
            bn = ppr.find("a:buAutoNum", NS)
            if bc is not None:
                has_bullet = True
                bullet_char = bc.attrib.get("char", "")
            elif bn is not None:
                has_bullet = True

        is_code = _is_code_paragraph(p)
        has_field = False

        segments = [""]
        for ch in p:
            if ch.tag == f"{{{NS['a']}}}r":
                segments[-1] += "".join(tn.text or "" for tn in ch.findall("a:t", NS))
            elif ch.tag == f"{{{NS['a']}}}fld":
                has_field = True
                segments[-1] += "".join(tn.text or "" for tn in ch.findall("a:t", NS))
            elif ch.tag == f"{{{NS['a']}}}br":
                segments.append("")

        norm_chars: list[str] = []
        explicit_breaks: set[int] = set()
        space_offsets: set[int] = set()
        for seg_idx, seg in enumerate(segments):
            if seg_idx > 0 and norm_chars:
                explicit_breaks.add(len(norm_chars))
            for ch in _clean_text(seg):
                if ch.isspace() or ch in ("\u3000", "\u200b", "\ufeff"):
                    if norm_chars:
                        space_offsets.add(len(norm_chars))
                else:
                    norm_chars.append(ch)

        norm_text = "".join(norm_chars)
        if len(norm_text) >= 2:
            paras.append(
                OoxmlParagraph(
                    norm_text=norm_text,
                    explicit_breaks=explicit_breaks,
                    space_offsets=space_offsets,
                    has_bullet=has_bullet,
                    bullet_char=bullet_char,
                    box=box,
                    is_code=is_code,
                    has_field=has_field,
                )
            )
    return paras


def extract_slide_paragraphs(
    slide_root: ET.Element,
    slide_w: int = 12_192_000,
    slide_h: int = 6_858_000,
) -> list[OoxmlParagraph]:
    sp_tree = slide_root.find("p:cSld/p:spTree", NS)
    if sp_tree is None:
        return []

    out: list[OoxmlParagraph] = []

    def walk(container: ET.Element, tf: tuple[int, int, int, int, int, int, int, int]) -> None:
        for ch in container:
            if ch.tag == f"{{{NS['p']}}}sp":
                ph = ch.find(".//p:nvPr/p:ph", NS)
                if ph is not None and ph.attrib.get("type", "") in ("sldNum", "ftr", "dt", "hdr", "sldImg"):
                    continue
                tx = ch.find("p:txBody", NS)
                if tx is not None:
                    box = _map_xfrm_box(ch.find("p:spPr/a:xfrm", NS), tf)
                    out.extend(_extract_txbody_paragraphs(tx, box, slide_w, slide_h))
            elif ch.tag == f"{{{NS['p']}}}grpSp":
                gxfrm = ch.find("p:grpSpPr/a:xfrm", NS)
                ntf = tf
                if gxfrm is not None:
                    gb = _map_xfrm_box(gxfrm, tf)
                    choff = gxfrm.find("a:chOff", NS)
                    chext = gxfrm.find("a:chExt", NS)
                    if gb is not None and choff is not None and chext is not None:
                        try:
                            chx = int(choff.attrib["x"])
                            chy = int(choff.attrib["y"])
                            chcx = int(chext.attrib["cx"])
                            chcy = int(chext.attrib["cy"])
                            if chcx > 0 and chcy > 0:
                                ntf = (gb[0], gb[1], gb[2] - gb[0], gb[3] - gb[1], chx, chy, chcx, chcy)
                        except (KeyError, ValueError):
                            pass
                walk(ch, ntf)
            elif ch.tag == f"{{{NS['p']}}}graphicFrame":
                tbl = ch.find(".//a:tbl", NS)
                if tbl is None:
                    continue
                tbox = _map_xfrm_box(ch.find("p:xfrm", NS), tf)
                cols: list[int] = []
                for col in tbl.findall("a:tblGrid/a:gridCol", NS):
                    try:
                        cols.append(max(0, int(col.attrib.get("w", "0"))))
                    except ValueError:
                        cols.append(0)
                trs = tbl.findall("a:tr", NS)
                row_heights: list[int] = []
                for tr in trs:
                    try:
                        row_heights.append(max(0, int(tr.attrib.get("h", "0"))))
                    except ValueError:
                        row_heights.append(0)
                total_w = sum(cols) or 1
                total_h = sum(row_heights) or 1
                for r_idx, tr in enumerate(trs):
                    c_idx = 0
                    for tc in tr.findall("a:tc", NS):
                        try:
                            grid_span = max(1, int(tc.attrib.get("gridSpan", "1")))
                        except ValueError:
                            grid_span = 1
                        try:
                            row_span = max(1, int(tc.attrib.get("rowSpan", "1")))
                        except ValueError:
                            row_span = 1
                        if tc.attrib.get("hMerge") in ("1", "true") or tc.attrib.get("vMerge") in ("1", "true"):
                            c_idx += 1
                            continue
                        tc_pr = tc.find("a:tcPr", NS)
                        if tc_pr is not None and tc_pr.attrib.get("vert", "horz") != "horz":
                            c_idx += 1
                            continue
                        tx = tc.find("a:txBody", NS)
                        cbox = None
                        if tbox is not None and cols and c_idx < len(cols):
                            scale_x = (tbox[2] - tbox[0]) / total_w
                            scale_y = (tbox[3] - tbox[1]) / total_h if sum(row_heights) > 0 else 1.0
                            end_col = min(len(cols), c_idx + grid_span)
                            end_row = min(len(row_heights), r_idx + row_span)
                            cx0 = int(tbox[0] + sum(cols[:c_idx]) * scale_x)
                            cx1 = int(tbox[0] + sum(cols[:end_col]) * scale_x)
                            cy0 = int(tbox[1] + sum(row_heights[:r_idx]) * scale_y)
                            row_h_scaled = int(sum(row_heights[r_idx:end_row]) * scale_y)
                            cy1 = cy0 + max(row_h_scaled, 180_000)
                            cbox = (cx0, cy0, cx1, cy1)
                        if tx is not None:
                            out.extend(_extract_txbody_paragraphs(tx, cbox, slide_w, slide_h))
                        c_idx += 1

    walk(sp_tree, (0, 0, 1, 1, 0, 0, 1, 1))
    return out


def _local_tag(elem: ET.Element) -> str:
    return elem.tag.rsplit("}", 1)[-1]


def parse_pdftotext_bbox(xml_text: str) -> list[tuple[float, float, list[list[PdfLine]]]]:
    """Parse `pdftotext -bbox-layout` XML/XHTML output using ElementTree (attribute-order independent)."""
    cleaned = re.sub(r"<!DOCTYPE[^>]*>", "", xml_text, flags=re.IGNORECASE)
    try:
        root = ET.fromstring(cleaned)
    except ET.ParseError as exc:
        raise ValueError(f"invalid pdftotext bbox XML: {exc}") from exc

    pages: list[tuple[float, float, list[list[PdfLine]]]] = []
    page_elems = [root] if _local_tag(root) == "page" else [el for el in root.iter() if _local_tag(el) == "page"]
    for page_el in page_elems:
        try:
            pw = float(page_el.attrib["width"])
            ph = float(page_el.attrib["height"])
        except (KeyError, ValueError) as exc:
            raise ValueError(f"invalid <page> dimensions in bbox XML: {exc}") from exc

        blocks: list[list[PdfLine]] = []
        for block_el in page_el.iter():
            if _local_tag(block_el) != "block":
                continue
            lines: list[PdfLine] = []
            for line_el in block_el:
                if _local_tag(line_el) != "line":
                    continue
                try:
                    lx0 = float(line_el.attrib["xMin"])
                    ly0 = float(line_el.attrib["yMin"])
                    lx1 = float(line_el.attrib["xMax"])
                    ly1 = float(line_el.attrib["yMax"])
                except (KeyError, ValueError):
                    continue
                words: list[PdfWord] = []
                for word_el in line_el:
                    if _local_tag(word_el) != "word":
                        continue
                    wt = "".join(word_el.itertext())
                    if not _normalize_inline(wt):
                        continue
                    try:
                        words.append(
                            PdfWord(
                                float(word_el.attrib["xMin"]),
                                float(word_el.attrib["yMin"]),
                                float(word_el.attrib["xMax"]),
                                float(word_el.attrib["yMax"]),
                                wt,
                            )
                        )
                    except (KeyError, ValueError):
                        continue
                if words:
                    lines.append(PdfLine(lx0, ly0, lx1, ly1, words))
            if lines:
                blocks.append(lines)
        pages.append((pw, ph, blocks))

    if not pages:
        raise ValueError("no <page> elements found in pdftotext -bbox-layout output")
    return pages


def _strip_bullet_candidates(line_norm: str, para: OoxmlParagraph) -> list[str]:
    cands = [line_norm]
    bchar = _normalize_inline(para.bullet_char)
    if bchar and line_norm.startswith(bchar):
        cands.append(line_norm[len(bchar):])
    # Wingdings / Symbol private-use glyphs (U+E000..F8FF) often substitute custom buChar in PDF
    if line_norm and "\ue000" <= line_norm[0] <= "\uf8ff" and not para.norm_text.startswith(line_norm[0]):
        cands.append(line_norm[1:])
    m = _BULLET_PREFIX_RE.match(line_norm)
    if m and (para.has_bullet or not para.norm_text.startswith(m.group(0))):
        cands.append(line_norm[m.end():])
    return list(dict.fromkeys(c for c in cands if c))


def _line_in_box(
    lx0: float,
    ly0: float,
    lx1: float,
    ly1: float,
    bx0: float,
    by0: float,
    bx1: float,
    by1: float,
) -> bool:
    max_by1 = by1 + max(48.0, (by1 - by0) * 0.85)
    lyc = (ly0 + ly1) / 2
    return lx1 >= bx0 - 16.0 and lx0 <= bx1 + 16.0 and (by0 - 24.0) <= lyc <= max_by1


def _is_vertical_wrap(prev_y0: float, prev_y1: float, nxt_y0: float, nxt_y1: float) -> bool:
    """True when nxt line is genuinely below prev line (not vertically overlapping on the same baseline)."""
    overlap = min(prev_y1, nxt_y1) - max(prev_y0, nxt_y0)
    min_h = max(1.0, min(prev_y1 - prev_y0, nxt_y1 - nxt_y0))
    if overlap / min_h >= 0.45:
        return False
    prev_h = max(4.0, prev_y1 - prev_y0)
    prev_yc = (prev_y0 + prev_y1) / 2
    if nxt_y0 < prev_yc - 1.0:
        return False
    if nxt_y0 - prev_y1 > max(16.0, prev_h * 1.8):
        return False
    return True


def _find_paragraph_match(
    para: OoxmlParagraph,
    page_w: float,
    page_h: float,
    blocks: list[list[PdfLine]],
    slide_w: int,
    slide_h: int,
) -> tuple[float, list[str], list[PdfWord]] | None:
    """Return (coord_distance, matched_lines, matched_words) without mutating word.used."""
    sx = page_w / slide_w if slide_w else 1.0
    sy = page_h / slide_h if slide_h else 1.0
    target = para.norm_text
    pbox_pt = (
        (para.box[0] * sx, para.box[1] * sy, para.box[2] * sx, para.box[3] * sy)
        if para.box is not None
        else None
    )

    best_cand: tuple[float, list[str], list[PdfWord]] | None = None

    # Strategy A: consecutive lines inside a single pdftotext <block> within shape bounds
    for bl in blocks:
        for i in range(len(bl)):
            if any(w.used for w in bl[i].words):
                continue
            if pbox_pt is not None and not _line_in_box(bl[i].x0, bl[i].y0, bl[i].x1, bl[i].y1, *pbox_pt):
                continue
            for first_norm in _strip_bullet_candidates(bl[i].norm, para):
                if not target.startswith(first_norm):
                    continue
                acc = [first_norm]
                cur_len = len(first_norm)
                j = i
                valid_chain = True
                while cur_len < len(target) and j + 1 < len(bl):
                    j += 1
                    if any(w.used for w in bl[j].words):
                        valid_chain = False
                        break
                    if pbox_pt is not None and not _line_in_box(bl[j].x0, bl[j].y0, bl[j].x1, bl[j].y1, *pbox_pt):
                        valid_chain = False
                        break
                    if not _is_vertical_wrap(bl[j - 1].y0, bl[j - 1].y1, bl[j].y0, bl[j].y1):
                        valid_chain = False
                        break
                    ln_norm = bl[j].norm
                    if not ln_norm or not target.startswith(ln_norm, cur_len):
                        valid_chain = False
                        break
                    acc.append(ln_norm)
                    cur_len += len(ln_norm)
                if valid_chain and cur_len == len(target):
                    dist = (
                        abs(bl[i].x0 - pbox_pt[0]) + abs(bl[i].y0 - pbox_pt[1])
                        if pbox_pt is not None
                        else 0.0
                    )
                    if best_cand is None or dist < best_cand[0]:
                        best_cand = (dist, acc, [w for k in range(i, j + 1) for w in bl[k].words])

    # Strategy B1: reconstruct lines within shape/cell bounds using vertical interval overlap
    # Evaluated alongside Strategy A so closer B1 matches win over distant Strategy A matches
    if pbox_pt is not None:
        bx0, by0, bx1, by1 = pbox_pt
        x0 = bx0 - 12.0
        x1 = bx1 + 12.0
        y0 = by0 - 24.0
        y1 = by1 + max(48.0, (by1 - by0) * 0.85)
        words = [
            w
            for bl in blocks
            for ln in bl
            for w in ln.words
            if not w.used and x0 <= (w.x0 + w.x1) / 2 <= x1 and y0 <= (w.y0 + w.y1) / 2 <= y1
        ]
        words.sort(key=lambda w: (w.y0, w.x0))
        vlines: list[list[object]] = []
        for w in words:
            placed = False
            for vl in reversed(vlines):
                ly0, ly1, lwords = float(vl[0]), float(vl[1]), vl[2]  # type: ignore[arg-type]
                overlap = min(ly1, w.y1) - max(ly0, w.y0)
                min_h = max(1.0, min(ly1 - ly0, w.y1 - w.y0))
                if overlap / min_h >= 0.45:
                    lwords.append(w)  # type: ignore[attr-defined]
                    vl[0] = min(ly0, w.y0)
                    vl[1] = max(ly1, w.y1)
                    placed = True
                    break
            if not placed:
                vlines.append([w.y0, w.y1, [w]])

        vlines.sort(key=lambda vl: float(vl[0]))  # type: ignore[arg-type]
        for vl in vlines:
            vl[2].sort(key=lambda w: w.x0)  # type: ignore[attr-defined]

        for i in range(len(vlines)):
            wlist0: list[PdfWord] = vlines[i][2]  # type: ignore[assignment]
            raw0 = _normalize_inline("".join(w.text for w in wlist0))
            for first_norm in _strip_bullet_candidates(raw0, para):
                if not target.startswith(first_norm):
                    continue
                acc = [first_norm]
                cur_len = len(first_norm)
                j = i
                valid_chain = True
                while cur_len < len(target) and j + 1 < len(vlines):
                    j += 1
                    if not _is_vertical_wrap(
                        float(vlines[j - 1][0]),  # type: ignore[arg-type]
                        float(vlines[j - 1][1]),  # type: ignore[arg-type]
                        float(vlines[j][0]),  # type: ignore[arg-type]
                        float(vlines[j][1]),  # type: ignore[arg-type]
                    ):
                        valid_chain = False
                        break
                    wlist_j: list[PdfWord] = vlines[j][2]  # type: ignore[assignment]
                    ln_norm = _normalize_inline("".join(w.text for w in wlist_j))
                    if not ln_norm or not target.startswith(ln_norm, cur_len):
                        valid_chain = False
                        break
                    acc.append(ln_norm)
                    cur_len += len(ln_norm)
                if valid_chain and cur_len == len(target):
                    dist = abs(wlist0[0].x0 - bx0) + abs(float(vlines[i][0]) - by0)  # type: ignore[arg-type]
                    if best_cand is None or dist < best_cand[0]:
                        matched_words = [w for k in range(i, j + 1) for w in vlines[k][2]]  # type: ignore[union-attr]
                        best_cand = (dist, acc, matched_words)

        return best_cand

    if best_cand is not None:
        return best_cand

    # Strategy B2: coordinate-less shape split across multiple blocks / mixed-size lines
    flat_words = [w for bl in blocks for ln in bl for w in ln.words if not w.used]
    flat_words.sort(key=lambda w: (w.y0, w.x0))
    vlines_b2: list[list[object]] = []
    for w in flat_words:
        placed = False
        for vl in reversed(vlines_b2):
            ly0, ly1, lwords = float(vl[0]), float(vl[1]), vl[2]  # type: ignore[arg-type]
            overlap = min(ly1, w.y1) - max(ly0, w.y0)
            min_h = max(1.0, min(ly1 - ly0, w.y1 - w.y0))
            if overlap / min_h >= 0.45:
                lwords.append(w)  # type: ignore[attr-defined]
                vl[0] = min(ly0, w.y0)
                vl[1] = max(ly1, w.y1)
                placed = True
                break
        if not placed:
            vlines_b2.append([w.y0, w.y1, [w]])
    vlines_b2.sort(key=lambda vl: float(vl[0]))  # type: ignore[arg-type]
    for vl in vlines_b2:
        vl[2].sort(key=lambda w: w.x0)  # type: ignore[attr-defined]

    for i, first_vl in enumerate(vlines_b2):
        fw0: list[PdfWord] = first_vl[2]  # type: ignore[assignment]
        raw0 = _normalize_inline("".join(w.text for w in fw0))
        for first_norm in _strip_bullet_candidates(raw0, para):
            if not target.startswith(first_norm):
                continue
            acc = [first_norm]
            used_vls = [first_vl]
            cur_len = len(first_norm)
            if cur_len == len(target):
                return (0.0, acc, list(fw0))
            for nxt_vl in vlines_b2[i + 1:]:
                nw: list[PdfWord] = nxt_vl[2]  # type: ignore[assignment]
                if abs(nw[0].x0 - fw0[0].x0) > 24.0:
                    continue
                prev_vl = used_vls[-1]
                if not _is_vertical_wrap(
                    float(prev_vl[0]),  # type: ignore[arg-type]
                    float(prev_vl[1]),  # type: ignore[arg-type]
                    float(nxt_vl[0]),  # type: ignore[arg-type]
                    float(nxt_vl[1]),  # type: ignore[arg-type]
                ):
                    break
                ln_norm = _normalize_inline("".join(w.text for w in nw))
                if not ln_norm or not target.startswith(ln_norm, cur_len):
                    break
                acc.append(ln_norm)
                used_vls.append(nxt_vl)
                cur_len += len(ln_norm)
                if cur_len == len(target):
                    matched_words = [w for uvl in used_vls for w in uvl[2]]  # type: ignore[union-attr]
                    return (0.0, acc, matched_words)
    return None


def _classify_mid_break(prev: str, nxt: str) -> str | None:
    """Classify an automatic (unspaced, non-explicit) mid-word or mid-bunsetsu break."""
    if (
        (re.search(r"(?:[A-Za-z0-9_]|[0-9][.,])$", prev) and re.match(r"^[A-Za-z0-9_.]", nxt))
        or (prev[-1].isdigit() and (_ASCII_UNIT_HEAD_RE.match(nxt) or _CJK_UNIT_HEAD_RE.match(nxt)))
        or (_NUM_PREFIX_END_RE.search(prev) and nxt[0].isdigit())
        or (_KANJI_TSU_SPLIT_RE.search(prev) and nxt.startswith("つ"))
    ):
        return "ascii-unit"

    if _KT_END_RE.search(prev) and _KT_HEAD_RE.match(nxt):
        return "katakana"

    if _KANJI_END_RE.search(prev) and _KANJI_HEAD_RE.match(nxt):
        return "kanji"

    if _NOUN_END_RE.search(prev) and (_DETACHED_PARTICLE_RE.match(nxt) or _NOUN_VERBALIZER_RE.match(nxt)):
        return "bunsetsu"

    if (prev[-1] == "に" and _NI_COMPOUND_RE.match(nxt)) or (prev[-1] == "と" and _TO_COMPOUND_RE.match(nxt)):
        return "bunsetsu"

    m_hira = _SINGLE_HIRA_TAIL_RE.match(nxt)
    if m_hira:
        ch = m_hira.group(1)
        if ch not in ("お", "ご") and not (ch == "し" and prev[-1] in "をがはもにでと"):
            return "bunsetsu"

    if (
        re.search(rf"[{_KANJI}\u3041-\u3096]$", prev)
        and prev[-1] not in "はがをにでとへものや"
        and _MULTI_INFLECT_RE.match(nxt)
    ):
        return "bunsetsu"

    return None


def _evaluate_paragraph_breaks(slide_no: int, para: OoxmlParagraph, lines: list[str]) -> list[str]:
    if para.is_code or len(lines) < 2 or all(len(ln) <= 1 for ln in lines):
        return []

    warnings: list[str] = []
    cum = 0
    for idx in range(len(lines) - 1):
        prev, nxt = lines[idx], lines[idx + 1]
        cum += len(prev)
        is_explicit = cum in para.explicit_breaks
        had_space = cum in para.space_offsets
        is_last = idx == len(lines) - 2

        left_ctx = f"…{prev[-10:]}" if len(prev) > 10 else prev
        right_ctx = f"{nxt[:10]}…" if len(nxt) > 10 else nxt
        snippet = f"「{left_ctx}／{right_ctx}」"

        core_prev = prev.lstrip(_BULLET_CHARS)
        core_nxt = nxt.rstrip(_TRAIL_PUNCT)

        # 1. Explicit <a:br/> checks (kinsoku head, or non-delimiter 1-char widow)
        if is_explicit:
            if nxt[0] in _EXPLICIT_KINSOKU_HEAD:
                warnings.append(
                    f"Slide {slide_no:02d} 禁則文字が行頭に置かれています（句読点・閉じ括弧の前で改行しないでください）: {snippet}"
                )
            elif (
                is_last
                and len(core_prev) >= 4
                and len(core_nxt) == 1
                and not core_nxt.isdigit()
                and not had_space
                and prev[-1] not in _EXPLICIT_OK_BEFORE_1CHAR
            ):
                warnings.append(
                    f"Slide {slide_no:02d} 行末1文字落ちになっています（文節単位で改行するか枠幅・文字数を見直してください）: {snippet}"
                )
            continue

        # 2. Automatic wrap: Kinsoku violations
        if prev[-1] in _OPEN_BRACKETS or nxt[0] in _KINSOKU_HEAD:
            warnings.append(
                f"Slide {slide_no:02d} 禁則位置で自動折り返しされています（括弧・句読点・小書き仮名の前後で文節改行を入れてください）: {snippet}"
            )
            continue

        # 3. Natural break boundaries (whitespace or explicit delimiter at end of previous line)
        if had_space or prev[-1] in _BREAK_OK_END:
            continue

        # 4. Final-line 1-character widow (行末1文字落ち)
        if is_last and len(core_prev) >= 4 and len(core_nxt) == 1:
            warnings.append(
                f"Slide {slide_no:02d} 行末1文字落ちになっています（文節単位で改行するか枠幅・文字数を見直してください）: {snippet}"
            )
            continue

        # 5. Dangling 1..2 char stub right after Japanese comma/period (only when 1 char or mid-word/bunsetsu)
        cut = max(prev.rfind("、"), prev.rfind("。"))
        tail_len = (len(prev) - cut - 1) if cut >= 0 else -1
        mid_kind = _classify_mid_break(prev, nxt)
        if tail_len == 1 or (tail_len == 2 and mid_kind is not None):
            warnings.append(
                f"Slide {slide_no:02d} 読点の直後に切れ端が残って折り返されています（読点の直後で改行してください）: {snippet}"
            )
            continue

        # 6. Mid-word / mid-bunsetsu automatic wrap
        if mid_kind == "ascii-unit":
            warnings.append(
                f"Slide {slide_no:02d} 英数字・単位の途中で折り返されています（単語や数値・単位が分断されないよう改行位置または枠幅を調整してください）: {snippet}"
            )
        elif mid_kind == "katakana":
            warnings.append(
                f"Slide {slide_no:02d} カタカナ語の途中（または連続箇所）で自動折り返しされています（単語の途中で切れないよう文節単位で改行してください）: {snippet}"
            )
        elif mid_kind == "kanji":
            warnings.append(
                f"Slide {slide_no:02d} 漢字熟語（または漢字連続箇所）の途中で自動折り返しされています（文節単位で改行を入れるか枠幅を調整してください）: {snippet}"
            )
        elif mid_kind == "bunsetsu":
            warnings.append(
                f"Slide {slide_no:02d} 文節の途中（助詞・活用語尾）で自動折り返しされています（文節の切れ目で改行してください）: {snippet}"
            )

    return warnings


def inspect_slide_line_breaks_bbox(pptx_path: Path, bbox_xml: str) -> LineBreakCheckResult:
    """Compare OOXML paragraphs against `pdftotext -bbox-layout` XML and track coverage."""
    pages = parse_pdftotext_bbox(bbox_xml)
    warnings: list[str] = []
    coverage_warnings: list[str] = []
    total_paragraphs = 0
    matched_paragraphs = 0

    with zipfile.ZipFile(pptx_path, "r") as zf:
        slide_w, slide_h = get_slide_size(zf)
        slides = ordered_slides(zf)
        slide_roots: list[tuple[int, ET.Element, bool]] = []
        for idx, (spath, _) in enumerate(slides, 1):
            sroot = effective_slide_root(zf.read(spath))
            hidden = sroot.attrib.get("show") in ("0", "false")
            slide_roots.append((idx, sroot, hidden))

        if len(pages) == len(slide_roots):
            paired = [
                (idx, sroot, pages[pos])
                for pos, (idx, sroot, hidden) in enumerate(slide_roots)
                if not hidden
            ]
        else:
            visible = [(idx, sroot) for idx, sroot, hidden in slide_roots if not hidden]
            if len(pages) == len(visible):
                paired = [(idx, sroot, pages[pos]) for pos, (idx, sroot) in enumerate(visible)]
            else:
                raise ValueError(
                    f"PDF page count ({len(pages)}) does not match slide count ({len(slide_roots)})"
                )

        for idx, sroot, (page_w, page_h, blocks) in paired:
            paras = extract_slide_paragraphs(sroot, slide_w, slide_h)
            # Match longer paragraphs first; within equal text length, greedily assign closest coordinate match first
            matched_by_idx: dict[int, list[str]] = {}
            remaining = set(range(len(paras)))
            lengths = sorted({len(paras[k].norm_text) for k in remaining}, reverse=True)
            for target_len in lengths:
                bucket = {k for k in remaining if len(paras[k].norm_text) == target_len}
                while bucket:
                    best_pick: tuple[float, tuple[int, int], int, list[str], list[PdfWord]] | None = None
                    for k in bucket:
                        cand = _find_paragraph_match(paras[k], page_w, page_h, blocks, slide_w, slide_h)
                        if cand is None:
                            continue
                        dist, m_lines, m_words = cand
                        box_key = (paras[k].box[1], paras[k].box[0]) if paras[k].box is not None else (0, 0)
                        rank = (dist, box_key, k, m_lines, m_words)
                        if best_pick is None or rank[:2] < best_pick[:2]:
                            best_pick = rank
                    if best_pick is None:
                        break
                    _, _, chosen_k, chosen_lines, chosen_words = best_pick
                    for w in chosen_words:
                        w.used = True
                    matched_by_idx[chosen_k] = chosen_lines
                    bucket.remove(chosen_k)
                    remaining.remove(chosen_k)

            slide_total = 0
            slide_unmatched = 0
            for k, para in enumerate(paras):
                m_lines = matched_by_idx.get(k)
                if m_lines is not None:
                    total_paragraphs += 1
                    matched_paragraphs += 1
                    slide_total += 1
                    warnings.extend(_evaluate_paragraph_breaks(idx, para, m_lines))
                elif not para.has_field:
                    total_paragraphs += 1
                    slide_total += 1
                    slide_unmatched += 1

            if slide_unmatched > 0:
                coverage_warnings.append(
                    f"Slide {idx:02d} 段落 {slide_unmatched}/{slide_total} 件を PDF 実描画行と照合できませんでした（特殊記号・重なり・変換差異の可能性があるため画像で目視確認してください）"
                )

    return LineBreakCheckResult(
        warnings=warnings,
        coverage_warnings=coverage_warnings,
        total_paragraphs=total_paragraphs,
        matched_paragraphs=matched_paragraphs,
    )


def check_slide_line_breaks_bbox(pptx_path: Path, bbox_xml: str) -> list[str]:
    """Compare OOXML paragraphs against `pdftotext -bbox-layout` XML to detect bad line wraps."""
    return inspect_slide_line_breaks_bbox(pptx_path, bbox_xml).warnings


def inspect_slide_line_breaks(pptx_path: Path, pdf_path: Path) -> LineBreakCheckResult:
    """Run `pdftotext -bbox-layout` on `pdf_path` and inspect rendered line breaks + coverage."""
    pdftotext = shutil.which("pdftotext")
    if not pdftotext:
        raise FileNotFoundError("pdftotext not found in PATH")
    res = subprocess.run(
        [pdftotext, "-bbox-layout", str(pdf_path), "-"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if res.returncode != 0:
        raise RuntimeError(f"pdftotext failed: {res.stderr.strip() or res.returncode}")
    return inspect_slide_line_breaks_bbox(pptx_path, res.stdout)


def check_slide_line_breaks(pptx_path: Path, pdf_path: Path) -> list[str]:
    """Run `pdftotext -bbox-layout` on `pdf_path` and return rendered line-break warnings."""
    return inspect_slide_line_breaks(pptx_path, pdf_path).warnings


def export_pngs_windows_com(
    pptx_path: Path,
    out_dir: Path,
    width: int,
    height: int,
    pdf_out_dir: Path | None = None,
) -> tuple[bool, Path | None]:
    pdf_target = (pdf_out_dir / f"{pptx_path.stem}.pdf").resolve() if pdf_out_dir is not None else None
    save_pdf_block = ""
    if pdf_target is not None:
        save_pdf_block = f"""
    try {{
        $pres.SaveAs('{str(pdf_target).replace("'", "''")}', 32)
    }} catch {{
        [Console]::Error.WriteLine('WARN: PowerPoint PDF SaveAs failed: ' + $_.Exception.Message)
    }}"""
    ps_script = f"""
$ErrorActionPreference = 'Stop'
$app = New-Object -ComObject PowerPoint.Application
$pres = $app.Presentations.Open('{str(pptx_path.resolve()).replace("'", "''")}', -1, 0, 0)
try {{
    for ($i = 1; $i -le $pres.Slides.Count; $i++) {{
        $out = Join-Path '{str(out_dir.resolve()).replace("'", "''")}' ('slide_' + $i.ToString('00') + '.png')
        $pres.Slides.Item($i).Export($out, 'PNG', {width}, {height})
    }}{save_pdf_block}
}} finally {{
    $pres.Close()
}}
"""
    res = subprocess.run(
        ["powershell", "-NoProfile", "-NonInteractive", "-Command", ps_script],
        capture_output=True,
        text=True,
    )
    if res.returncode != 0:
        print(f"WARN: PowerPoint COM export failed: {res.stderr.strip()}", file=sys.stderr)
        return False, None
    if res.stderr.strip():
        print(res.stderr.strip(), file=sys.stderr)
    exported_pdf = pdf_target if (pdf_target is not None and pdf_target.is_file()) else None
    return True, exported_pdf


def export_pngs_libreoffice(
    pptx_path: Path,
    out_dir: Path,
    pdf_out_dir: Path | None = None,
) -> tuple[bool, Path | None]:
    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    pdftoppm = shutil.which("pdftoppm")
    if not soffice:
        print("WARN: soffice (LibreOffice) not found; skipping PNG rendering.", file=sys.stderr)
        return False, None

    target_pdf_dir = pdf_out_dir if pdf_out_dir is not None else out_dir
    res = subprocess.run(
        [soffice, "--headless", "--convert-to", "pdf", "--outdir", str(target_pdf_dir), str(pptx_path)],
        capture_output=True,
        text=True,
    )
    if res.returncode != 0:
        print(f"WARN: LibreOffice PDF export failed: {res.stderr.strip()}", file=sys.stderr)
        return False, None

    pdf_path = target_pdf_dir / f"{pptx_path.stem}.pdf"
    if not pdf_path.is_file():
        return False, None

    if not pdftoppm:
        print(f"ERROR: exported PDF to {pdf_path}, but pdftoppm is missing so PNG slides could not be rendered.", file=sys.stderr)
        return False, pdf_path

    res2 = subprocess.run(
        [pdftoppm, "-png", "-r", "150", str(pdf_path), str(out_dir / "slide")],
        capture_output=True,
        text=True,
    )
    return res2.returncode == 0, pdf_path


def _run_pdf_line_break_checks(
    pptx_path: Path,
    pdf_path: Path,
    strict_line_breaks: bool,
    explicit_pdf: bool = False,
) -> tuple[list[str], int]:
    """Return (warnings, error_exit_code). error_exit_code is 0 on success, 2 on fatal inspection failure."""
    fail_on_unusable_pdf = strict_line_breaks or explicit_pdf
    if not shutil.which("pdftotext"):
        if fail_on_unusable_pdf:
            print("ERROR: pdftotext (poppler-utils) is required for line-break inspection.", file=sys.stderr)
            return [], 2
        print("WARN [coverage]: pdftotext not found; skipping rendered line-break checks.", file=sys.stderr)
        return [], 0

    try:
        result = inspect_slide_line_breaks(pptx_path, pdf_path)
    except Exception as exc:
        if fail_on_unusable_pdf:
            print(f"ERROR: rendered line-break inspection failed: {exc}", file=sys.stderr)
            return [], 2
        print(f"WARN [coverage]: rendered line-break inspection skipped ({exc}).", file=sys.stderr)
        return [], 0

    for cw in result.coverage_warnings:
        print(f"WARN [coverage]: {cw}", file=sys.stderr)

    if result.total_paragraphs > 0 and (
        result.matched_paragraphs == 0 or result.matched_paragraphs * 2 < result.total_paragraphs
    ):
        msg = (
            f"PDF text matching coverage too low ({result.matched_paragraphs}/{result.total_paragraphs} "
            "paragraphs matched); verify that the PDF matches the .pptx and contains extractable text."
        )
        if strict_line_breaks:
            print(f"ERROR: {msg}", file=sys.stderr)
            return result.warnings, 2
        print(f"WARN [coverage]: {msg}", file=sys.stderr)

    return result.warnings, 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Render .pptx slides to PNG and extract plain text for precheck")
    parser.add_argument("input", help="Input .pptx file")
    parser.add_argument("--out-dir", required=True, help="Output directory for PNGs and slides-precheck.txt")
    parser.add_argument("--text-only", action="store_true", help="Extract text only without rendering PNGs")
    parser.add_argument("--pdf", help="Inspect rendered line breaks using an existing exported PDF (with --text-only)")
    parser.add_argument("--strict-titles", action="store_true", help="Exit with code 1 if slide title warnings are detected")
    parser.add_argument(
        "--strict-line-breaks",
        action="store_true",
        help="Exit with code 1 if rendered line-break warnings are detected",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Exit with code 1 if any slide title or rendered line-break warnings are detected",
    )
    parser.add_argument("--width", type=int, default=1920, help="PNG width on Windows PowerPoint export (default: 1920)")
    parser.add_argument("--height", type=int, default=1080, help="PNG height on Windows PowerPoint export (default: 1080)")
    args = parser.parse_args()

    strict_titles = args.strict_titles or args.strict
    strict_line_breaks = args.strict_line_breaks or args.strict

    pptx_path = Path(args.input)
    if not pptx_path.is_file():
        print(f"ERROR: file not found: {pptx_path}", file=sys.stderr)
        return 2

    explicit_pdf: Path | None = None
    if args.pdf is not None:
        if not args.text_only:
            print(
                "ERROR: --pdf can only be used with --text-only (without --text-only, render_qa.py inspects the freshly exported PDF automatically).",
                file=sys.stderr,
            )
            return 2
        explicit_pdf = Path(args.pdf)
        if not explicit_pdf.is_file():
            print(f"ERROR: PDF file not found: {explicit_pdf}", file=sys.stderr)
            return 2
    elif args.text_only and strict_line_breaks:
        print("ERROR: --strict-line-breaks with --text-only requires --pdf <rendered.pdf>.", file=sys.stderr)
        return 2

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    txt_out = out_dir / "slides-precheck.txt"
    try:
        slide_count, visible_slide_count = count_slides(pptx_path)
        write_precheck_text(pptx_path, txt_out)
        title_warnings = check_slide_titles(pptx_path)
    except (OSError, zipfile.BadZipFile, KeyError, ET.ParseError, UnicodeDecodeError) as exc:
        print(f"ERROR: failed to read .pptx package: {exc}", file=sys.stderr)
        return 2

    print(f"Extracted plain text for {slide_count} slide(s) -> {txt_out}")

    for w in title_warnings:
        print(f"WARN [title]: {w}", file=sys.stderr)

    line_break_warnings: list[str] = []

    if args.text_only:
        if explicit_pdf is not None:
            line_break_warnings, err_code = _run_pdf_line_break_checks(
                pptx_path,
                explicit_pdf,
                strict_line_breaks=strict_line_breaks,
                explicit_pdf=True,
            )
            if err_code:
                return err_code
            for w in line_break_warnings:
                print(f"WARN [line-break]: {w}", file=sys.stderr)
        failed_strict = (strict_titles and bool(title_warnings)) or (strict_line_breaks and bool(line_break_warnings))
        return 1 if failed_strict else 0

    for old_png in list(out_dir.glob("slide_*.png")) + list(out_dir.glob("slide-*.png")):
        try:
            old_png.unlink(missing_ok=True)
        except OSError as exc:
            print(f"ERROR: could not remove existing PNG {old_png}: {exc}", file=sys.stderr)
            return 2

    with tempfile.TemporaryDirectory(dir=out_dir, prefix=".render_qa_tmp_") as tmp_pdf_str:
        tmp_pdf_dir = Path(tmp_pdf_str)
        rendered = False
        auto_pdf: Path | None = None

        if platform.system() == "Windows":
            want_pdf = strict_line_breaks or (shutil.which("pdftotext") is not None)
            rendered, auto_pdf = export_pngs_windows_com(
                pptx_path,
                out_dir,
                args.width,
                args.height,
                pdf_out_dir=tmp_pdf_dir if want_pdf else None,
            )
        if not rendered:
            for partial_png in list(out_dir.glob("slide_*.png")) + list(out_dir.glob("slide-*.png")):
                partial_png.unlink(missing_ok=True)
            rendered, auto_pdf = export_pngs_libreoffice(pptx_path, out_dir, pdf_out_dir=tmp_pdf_dir)

        if rendered:
            pngs = sorted(set(out_dir.glob("slide_*.png")) | set(out_dir.glob("slide-*.png")))
            expected_counts = {slide_count, visible_slide_count} if visible_slide_count > 0 else {slide_count}
            if len(pngs) not in expected_counts:
                print(
                    f"ERROR: expected {slide_count} rendered PNG(s) in {out_dir}, but found {len(pngs)}.",
                    file=sys.stderr,
                )
                return 1
            print(f"Rendered {len(pngs)} slide image(s) in {out_dir}")
            if len(pngs) == visible_slide_count < slide_count:
                print(
                    f"WARN [coverage]: {slide_count - visible_slide_count} hidden slide(s) omitted from PNG export; "
                    "PNG filenames follow visible slide order while warnings report .pptx slide numbers.",
                    file=sys.stderr,
                )

            if not shutil.which("pdftotext"):
                if strict_line_breaks:
                    print("ERROR: pdftotext (poppler-utils) is required for line-break inspection.", file=sys.stderr)
                    return 2
                print("WARN [coverage]: pdftotext not found; skipping rendered line-break checks.", file=sys.stderr)
            elif auto_pdf is not None and auto_pdf.is_file():
                line_break_warnings, err_code = _run_pdf_line_break_checks(
                    pptx_path,
                    auto_pdf,
                    strict_line_breaks=strict_line_breaks,
                )
                if err_code:
                    return err_code
                for w in line_break_warnings:
                    print(f"WARN [line-break]: {w}", file=sys.stderr)
            elif strict_line_breaks:
                print("ERROR: --strict-line-breaks requires an exported PDF for line-break inspection.", file=sys.stderr)
                return 2
            else:
                print("WARN [coverage]: PDF export unavailable; skipping rendered line-break checks.", file=sys.stderr)

            failed_strict = (strict_titles and bool(title_warnings)) or (strict_line_breaks and bool(line_break_warnings))
            return 1 if failed_strict else 0

    print("ERROR: could not render slide images (neither PowerPoint COM nor LibreOffice+pdftoppm succeeded).", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
