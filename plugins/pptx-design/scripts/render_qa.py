#!/usr/bin/env python3
"""Render .pptx slides to PNG images for visual QA and extract plain text for `draft-precheck --slides`.

- Text extraction uses only the Python 3 standard library.
- PNG export uses Microsoft PowerPoint COM on Windows (via PowerShell, no pywin32 needed)
  or LibreOffice (`soffice --headless`) + `pdftoppm` on Linux / macOS.
"""

import argparse
import platform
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

    if args.text_only:
        return 0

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
            return 0
        print(
            f"ERROR: expected {slide_count} rendered PNG(s) in {out_dir}, but found {len(pngs)}.",
            file=sys.stderr,
        )
        return 1

    print("ERROR: could not render slide images (neither PowerPoint COM nor LibreOffice+pdftoppm succeeded).", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
