#!/usr/bin/env python3
"""Render .pptx slides to PNG images for visual QA and extract plain text for `draft-precheck --slides`.

- Text extraction uses only the Python 3 standard library.
- PNG export uses Microsoft PowerPoint COM on Windows (via PowerShell, no pywin32 needed)
  or LibreOffice (`soffice --headless`) + `pdftoppm` on Linux / macOS.
"""

import argparse
import platform
import re
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

NS = {
    "p": "http://schemas.openxmlformats.org/presentationml/2006/main",
    "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
    "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
    "rel": "http://schemas.openxmlformats.org/package/2006/relationships",
}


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


def export_pngs_windows_com(pptx_path: Path, out_dir: Path, width: int, height: int) -> bool:
    ps_script = f"""
$ErrorActionPreference = 'Stop'
$app = New-Object -ComObject PowerPoint.Application
$pres = $app.Presentations.Open('{str(pptx_path.resolve()).replace("'", "''")}', -1, 0, 0)
try {{
    for ($i = 1; $i -le $pres.Slides.Count; $i++) {{
        $out = Join-Path '{str(out_dir.resolve()).replace("'", "''")}' ('slide_' + $i.ToString('00') + '.png')
        $pres.Slides.Item($i).Export($out, 'PNG', {width}, {height})
    }}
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
        return False
    return True


def export_pngs_libreoffice(pptx_path: Path, out_dir: Path) -> bool:
    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    pdftoppm = shutil.which("pdftoppm")
    if not soffice:
        print("WARN: soffice (LibreOffice) not found; skipping PNG rendering.", file=sys.stderr)
        return False

    res = subprocess.run(
        [soffice, "--headless", "--convert-to", "pdf", "--outdir", str(out_dir), str(pptx_path)],
        capture_output=True,
        text=True,
    )
    if res.returncode != 0:
        print(f"WARN: LibreOffice PDF export failed: {res.stderr.strip()}", file=sys.stderr)
        return False

    pdf_path = out_dir / f"{pptx_path.stem}.pdf"
    if not pdf_path.is_file():
        return False

    if not pdftoppm:
        print(f"ERROR: exported PDF to {pdf_path}, but pdftoppm is missing so PNG slides could not be rendered.", file=sys.stderr)
        return False

    res2 = subprocess.run(
        [pdftoppm, "-png", "-r", "150", str(pdf_path), str(out_dir / "slide")],
        capture_output=True,
        text=True,
    )
    return res2.returncode == 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Render .pptx slides to PNG and extract plain text for precheck")
    parser.add_argument("input", help="Input .pptx file")
    parser.add_argument("--out-dir", required=True, help="Output directory for PNGs and slides-precheck.txt")
    parser.add_argument("--text-only", action="store_true", help="Extract text only without rendering PNGs")
    parser.add_argument("--strict-titles", action="store_true", help="Exit with code 1 if slide title warnings are detected")
    parser.add_argument("--width", type=int, default=1920, help="PNG width on Windows PowerPoint export (default: 1920)")
    parser.add_argument("--height", type=int, default=1080, help="PNG height on Windows PowerPoint export (default: 1080)")
    args = parser.parse_args()

    pptx_path = Path(args.input)
    if not pptx_path.is_file():
        print(f"ERROR: file not found: {pptx_path}", file=sys.stderr)
        return 2

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    txt_out = out_dir / "slides-precheck.txt"
    slide_count = write_precheck_text(pptx_path, txt_out)
    print(f"Extracted plain text for {slide_count} slide(s) -> {txt_out}")

    title_warnings = check_slide_titles(pptx_path)
    for w in title_warnings:
        print(f"WARN [title]: {w}", file=sys.stderr)

    if args.text_only:
        return 1 if (args.strict_titles and title_warnings) else 0

    for old_png in list(out_dir.glob("slide_*.png")) + list(out_dir.glob("slide-*.png")):
        old_png.unlink(missing_ok=True)

    rendered = False
    if platform.system() == "Windows":
        rendered = export_pngs_windows_com(pptx_path, out_dir, args.width, args.height)
    if not rendered:
        rendered = export_pngs_libreoffice(pptx_path, out_dir)

    if rendered:
        pngs = sorted(set(out_dir.glob("slide_*.png")) | set(out_dir.glob("slide-*.png")))
        if len(pngs) == slide_count:
            print(f"Rendered {len(pngs)} slide image(s) in {out_dir}")
            return 1 if (args.strict_titles and title_warnings) else 0
        print(
            f"ERROR: expected {slide_count} rendered PNG(s) in {out_dir}, but found {len(pngs)}.",
            file=sys.stderr,
        )
        return 1

    print("ERROR: could not render slide images (neither PowerPoint COM nor LibreOffice+pdftoppm succeeded).", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
