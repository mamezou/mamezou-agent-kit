#!/usr/bin/env python3
"""Convert an animated / Morph presentation (.pptx) into a static printable handout (.pptx).

Pipeline:
1. Detect and collapse intermediate Morph frames (auto-advance slides or `[role: morph-intermediate]` in notes),
   merging their speaker notes into the landing slide.
2. Remove off-canvas Ghost shapes (`x >= slide_w`, `x + cx <= 0`, `y >= slide_h`, `y + cy <= 0`)
   and spotlight scrim shapes (`!!scrim-*` / `#scrim-*`), and restore dimmed `<a:alpha>` on shapes.
3. Strip all `<p:timing>`, `<p:transition>`, and Morph `<mc:AlternateContent>` nodes.

Uses only the Python 3 standard library.
"""

import argparse
import shutil
import sys
import tempfile
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

NS = {
    "p": "http://schemas.openxmlformats.org/presentationml/2006/main",
    "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
    "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
    "rel": "http://schemas.openxmlformats.org/package/2006/relationships",
    "mc": "http://schemas.openxmlformats.org/markup-compatibility/2006",
    "p14": "http://schemas.microsoft.com/office/powerpoint/2010/main",
    "p15": "http://schemas.microsoft.com/office/powerpoint/2012/main",
    "p159": "http://schemas.microsoft.com/office/powerpoint/2015/09/main",
    "ct": "http://schemas.openxmlformats.org/package/2006/content-types",
}

for _pfx, _uri in NS.items():
    if _pfx not in ("rel", "ct"):
        ET.register_namespace(_pfx, _uri)


def get_notes_path(zf: zipfile.ZipFile, slide_path: str) -> str | None:
    slide_dir = str(Path(slide_path).parent).replace("\\", "/")
    slide_name = Path(slide_path).name
    rels_path = f"{slide_dir}/_rels/{slide_name}.rels"
    if rels_path not in zf.namelist():
        return None
    rels_root = ET.fromstring(zf.read(rels_path))
    for rel in rels_root.findall("rel:Relationship", NS):
        if rel.attrib.get("Type", "").endswith("/notesSlide"):
            target = rel.attrib["Target"]
            if target.startswith("../"):
                return "ppt/" + target[3:]
            if target.startswith("/"):
                return target.lstrip("/")
            return f"{slide_dir}/{target}"
    return None


def extract_notes_text(zf: zipfile.ZipFile, notes_path: str | None) -> str:
    if not notes_path or notes_path not in zf.namelist():
        return ""
    root = ET.fromstring(zf.read(notes_path))
    paras: list[str] = []
    for sp in root.findall(".//p:sp", NS):
        ph = sp.find(".//p:nvPr/p:ph", NS)
        if ph is not None and ph.attrib.get("type") in ("sldImg", "sldNum", "hdr", "ftr", "dt"):
            continue
        for p in sp.findall(".//a:txBody/a:p", NS):
            t = "".join(node.text or "" for node in p.findall(".//a:t", NS)).strip()
            if t:
                paras.append(t)
    return "\n".join(paras)


def append_notes_text(notes_xml_bytes: bytes, prefix_notes: list[str]) -> bytes:
    if not prefix_notes:
        return notes_xml_bytes
    root = ET.fromstring(notes_xml_bytes)
    for sp in root.findall(".//p:sp", NS):
        ph = sp.find(".//p:nvPr/p:ph", NS)
        if ph is not None and ph.attrib.get("type") == "body":
            tx_body = sp.find("p:txBody", NS)
            if tx_body is None:
                tx_body = sp.find("a:txBody", NS)
            if tx_body is not None:
                existing_ps = tx_body.findall("a:p", NS)
                insert_pos = len(list(tx_body)) - len(existing_ps)
                for text_block in prefix_notes:
                    for line in text_block.splitlines():
                        clean = line.replace("[role: morph-intermediate]", "").strip()
                        if not clean:
                            continue
                        p_el = ET.Element(f"{{{NS['a']}}}p")
                        r_el = ET.SubElement(p_el, f"{{{NS['a']}}}r")
                        t_el = ET.SubElement(r_el, f"{{{NS['a']}}}t")
                        t_el.text = clean
                        tx_body.insert(insert_pos, p_el)
                        insert_pos += 1
                break
    return ET.tostring(root, encoding="UTF-8", xml_declaration=True)


def is_auto_advance_intermediate(slide_root: ET.Element, notes_text: str) -> bool:
    if "[role: morph-intermediate]" in notes_text:
        return True
    for trans in slide_root.findall(".//p:transition", NS):
        if trans.attrib.get("advClick") == "0" and "advTm" in trans.attrib:
            return True
    return False


def clean_slide_for_handout(root: ET.Element, slide_w: int, slide_h: int, restore_alpha: bool) -> tuple[int, int]:
    """Remove off-canvas shapes, scrims, transitions, and timing. Return (removed_shapes, removed_anim_nodes)."""
    removed_shapes = 0
    sp_tree = root.find(".//p:cSld/p:spTree", NS)
    if sp_tree is not None:
        for child in list(sp_tree):
            local = child.tag.split("}")[-1]
            if local not in ("sp", "pic", "graphicFrame", "grpSp", "cxnSp"):
                continue
            cnv = child.find("./*/p:cNvPr", NS)
            name = cnv.attrib.get("name", "") if cnv is not None else ""

            if name.startswith("!!scrim-") or name.startswith("#scrim-") or name.startswith("!!mask-"):
                sp_tree.remove(child)
                removed_shapes += 1
                continue

            xfrm = child.find(".//a:xfrm", NS)
            if xfrm is not None:
                off = xfrm.find("a:off", NS)
                ext = xfrm.find("a:ext", NS)
                if off is not None and ext is not None:
                    try:
                        x = int(off.attrib.get("x", "0"))
                        y = int(off.attrib.get("y", "0"))
                        cx = int(ext.attrib.get("cx", "0"))
                        cy = int(ext.attrib.get("cy", "0"))
                        if x >= slide_w or y >= slide_h or (x + cx <= 0 and cx > 0) or (y + cy <= 0 and cy > 0):
                            sp_tree.remove(child)
                            removed_shapes += 1
                            continue
                    except ValueError:
                        pass

            if restore_alpha and name.startswith("!!"):
                for solid in child.findall(".//a:solidFill", NS):
                    for alpha in list(solid.findall(".//a:alpha", NS)):
                        try:
                            val = int(alpha.attrib.get("val", "100000"))
                            if 10000 <= val <= 45000:
                                alpha.attrib["val"] = "100000"
                        except ValueError:
                            pass

    removed_anim = 0
    for child in list(root):
        local = child.tag.split("}")[-1]
        if local in ("timing", "transition"):
            root.remove(child)
            removed_anim += 1
        elif local == "AlternateContent" and (
            child.find(".//p:transition", NS) is not None or child.find(".//p159:morph", NS) is not None
        ):
            root.remove(child)
            removed_anim += 1

    return removed_shapes, removed_anim


def flatten_pptx(input_path: Path, output_path: Path, collapse_intermediate: bool, restore_alpha: bool) -> None:
    with zipfile.ZipFile(input_path, "r") as zin:
        pres_root = ET.fromstring(zin.read("ppt/presentation.xml"))
        rels_root = ET.fromstring(zin.read("ppt/_rels/presentation.xml.rels"))

        sld_sz = pres_root.find("p:sldSz", NS)
        slide_w = int(sld_sz.attrib.get("cx", "12192000")) if sld_sz is not None else 12192000
        slide_h = int(sld_sz.attrib.get("cy", "6858000")) if sld_sz is not None else 6858000

        rid_to_rel = {rel.attrib["Id"]: rel for rel in rels_root.findall("rel:Relationship", NS)}
        sld_id_lst = pres_root.find("p:sldIdLst", NS)
        sld_entries = []
        if sld_id_lst is not None:
            for sld_el in list(sld_id_lst.findall("p:sldId", NS)):
                rid = sld_el.attrib.get(f"{{{NS['r']}}}id", "")
                rel = rid_to_rel.get(rid)
                if rel is None:
                    continue
                target = rel.attrib["Target"]
                spath = target.lstrip("/") if target.startswith("/") else (target if target.startswith("ppt/") else f"ppt/{target}")
                npath = get_notes_path(zin, spath)
                ntext = extract_notes_text(zin, npath)
                sroot = ET.fromstring(zin.read(spath))
                sld_entries.append(
                    {
                        "sld_el": sld_el,
                        "rid": rid,
                        "spath": spath,
                        "npath": npath,
                        "ntext": ntext,
                        "sroot": sroot,
                    }
                )

        dropped_slides: set[str] = set()
        merged_notes_for_path: dict[str, list[str]] = {}
        pending_notes: list[str] = []

        for i, entry in enumerate(sld_entries):
            is_last = i == len(sld_entries) - 1
            if collapse_intermediate and not is_last and is_auto_advance_intermediate(entry["sroot"], entry["ntext"]):
                dropped_slides.add(entry["spath"])
                if entry["ntext"]:
                    pending_notes.append(entry["ntext"])
                if sld_id_lst is not None:
                    sld_id_lst.remove(entry["sld_el"])
                rel_el = rid_to_rel.get(entry["rid"])
                if rel_el is not None:
                    rels_root.remove(rel_el)
            else:
                if pending_notes and entry["npath"]:
                    merged_notes_for_path[entry["npath"]] = list(pending_notes)
                pending_notes.clear()

        mutated_slides: dict[str, bytes] = {}
        total_shapes_removed = 0
        total_anim_removed = 0
        for entry in sld_entries:
            if entry["spath"] in dropped_slides:
                continue
            rs, ra = clean_slide_for_handout(entry["sroot"], slide_w, slide_h, restore_alpha)
            total_shapes_removed += rs
            total_anim_removed += ra
            mutated_slides[entry["spath"]] = ET.tostring(entry["sroot"], encoding="UTF-8", xml_declaration=True)

        # Clean [Content_Types].xml for dropped slides
        ct_bytes = zin.read("[Content_Types].xml")
        if dropped_slides:
            ET.register_namespace("", NS["ct"])
            ct_root = ET.fromstring(ct_bytes)
            for ov in list(ct_root.findall("ct:Override", NS)):
                part = ov.attrib.get("PartName", "").lstrip("/")
                if part in dropped_slides:
                    ct_root.remove(ov)
            ct_bytes = ET.tostring(ct_root, encoding="UTF-8", xml_declaration=True)

        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_out = Path(tmpdir) / "handout.pptx"
            with zipfile.ZipFile(tmp_out, "w", zipfile.ZIP_DEFLATED) as zout:
                for item in zin.infolist():
                    fn = item.filename
                    if fn in dropped_slides:
                        continue
                    slide_rels_match = any(
                        fn == f"{Path(ds).parent.as_posix()}/_rels/{Path(ds).name}.rels" for ds in dropped_slides
                    )
                    if slide_rels_match:
                        continue
                    if fn == "ppt/presentation.xml":
                        data = ET.tostring(pres_root, encoding="UTF-8", xml_declaration=True)
                    elif fn == "ppt/_rels/presentation.xml.rels":
                        ET.register_namespace("", NS["rel"])
                        data = ET.tostring(rels_root, encoding="UTF-8", xml_declaration=True)
                    elif fn == "[Content_Types].xml":
                        data = ct_bytes
                    elif fn in mutated_slides:
                        data = mutated_slides[fn]
                    elif fn in merged_notes_for_path:
                        data = append_notes_text(zin.read(fn), merged_notes_for_path[fn])
                    else:
                        data = zin.read(fn)
                    zout.writestr(item, data)

            output_path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(tmp_out, output_path)

    kept = len(sld_entries) - len(dropped_slides)
    print(
        f"Created static handout: {output_path} "
        f"(slides: {len(sld_entries)} -> {kept}, off-canvas/scrim shapes removed: {total_shapes_removed}, "
        f"animation/transition blocks stripped: {total_anim_removed})"
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="Convert animated/Morph .pptx into a static handout .pptx")
    parser.add_argument("input", help="Input animated .pptx")
    parser.add_argument("-o", "--output", required=True, help="Output static handout .pptx")
    parser.add_argument(
        "--no-collapse",
        action="store_true",
        help="Keep auto-advance / [role: morph-intermediate] frames instead of collapsing them",
    )
    parser.add_argument(
        "--keep-dimmed-alpha",
        action="store_true",
        help="Do not restore dimmed spotlight alpha values on !! shapes",
    )
    args = parser.parse_args()

    in_path = Path(args.input)
    if not in_path.is_file():
        print(f"ERROR: input file not found: {in_path}", file=sys.stderr)
        return 2

    flatten_pptx(
        in_path,
        Path(args.output),
        collapse_intermediate=not args.no_collapse,
        restore_alpha=not args.keep_dimmed_alpha,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
