#!/usr/bin/env python3
"""Convert an animated / Morph presentation (.pptx) into a static printable handout (.pptx).

Pipeline:
1. Detect and collapse intermediate Morph frames (`[role: morph-intermediate]` in notes, or auto-advance slides
   that Morph directly into the next slide with shared `!!` object names), merging their speaker notes into
   the landing slide (transplanting a notesSlide part if the landing slide had none) and updating internal links.
2. Remove off-canvas Ghost shapes (supporting both `a:xfrm` and `p:xfrm` on tables/charts, rotation-safe)
   and spotlight scrim shapes (`!!scrim-*` / `#scrim-*`), and restore dimmed `<a:alpha>` on `!!` shapes.
3. Strip all `<p:timing>`, `<p:transition>`, and Morph `<mc:AlternateContent>` nodes while preserving
   root `xmlns:*` declarations required by `mc:Ignorable` / `Requires`.

Uses only the Python 3 standard library.
"""

import argparse
import io
import posixpath
import re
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

NOTES_REL_TYPE = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/notesSlide"
SLIDE_REL_TYPE = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/slide"

for _pfx, _uri in NS.items():
    if _pfx not in ("rel", "ct"):
        ET.register_namespace(_pfx, _uri)


def parse_xml_preserving_ns(xml_bytes: bytes) -> tuple[ET.Element, list[tuple[str, str]]]:
    ns_pairs: list[tuple[str, str]] = []
    seen: set[str] = set()
    for _, pair in ET.iterparse(io.BytesIO(xml_bytes), events=("start-ns",)):
        pfx, uri = pair
        if pfx and uri and pfx not in ("rel", "ct"):
            ET.register_namespace(pfx, uri)
        if pfx not in seen:
            ns_pairs.append((pfx, uri))
            seen.add(pfx)
    return ET.fromstring(xml_bytes), ns_pairs


def serialize_xml_preserving_ns(root: ET.Element, ns_pairs: list[tuple[str, str]], default_ns: str | None = None) -> bytes:
    if default_ns:
        ET.register_namespace("", default_ns)
    raw = ET.tostring(root, encoding="utf-8", xml_declaration=True).decode("utf-8")
    if default_ns:
        for pfx, uri in NS.items():
            if pfx not in ("rel", "ct"):
                ET.register_namespace(pfx, uri)

    m = re.search(r"<([A-Za-z_][\w.:-]*)([^>]*?)(/?)>", raw)
    if not m:
        return raw.encode("utf-8")
    tag_name, attrs, self_close = m.group(1), m.group(2), m.group(3)
    extra = []
    for pfx, uri in ns_pairs:
        if not pfx:
            continue
        if f'xmlns:{pfx}="' not in attrs:
            extra.append(f' xmlns:{pfx}="{uri}"')
    if extra:
        new_open = f"<{tag_name}{attrs}{''.join(extra)}{self_close}>"
        raw = raw[: m.start()] + new_open + raw[m.end() :]
    return raw.encode("utf-8")


def rels_path_for_part(part_path: str) -> str:
    pdir = posixpath.dirname(part_path)
    pname = posixpath.basename(part_path)
    return f"{pdir}/_rels/{pname}.rels" if pdir else f"_rels/{pname}.rels"


def resolve_rel_target(base_part: str, target: str) -> str:
    if target.startswith("/"):
        return target.lstrip("/")
    base_dir = posixpath.dirname(base_part)
    return posixpath.normpath(posixpath.join(base_dir, target))


def make_rel_target(from_part: str, to_part: str) -> str:
    from_dir = posixpath.dirname(from_part)
    return posixpath.relpath(to_part, from_dir)


def get_notes_path(zf: zipfile.ZipFile, slide_path: str) -> str | None:
    rpath = rels_path_for_part(slide_path)
    if rpath not in zf.namelist():
        return None
    rels_root = ET.fromstring(zf.read(rpath))
    for rel in rels_root.findall("rel:Relationship", NS):
        if rel.attrib.get("Type", "").endswith("/notesSlide"):
            return resolve_rel_target(slide_path, rel.attrib["Target"])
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
        for p in sp.findall(".//a:p", NS):
            t = "".join(node.text or "" for node in p.findall(".//a:t", NS)).strip()
            if t:
                paras.append(t)
    return "\n".join(paras)


def build_notes_xml(notes_xml_bytes: bytes, text_blocks: list[str], replace_body: bool = False) -> bytes:
    if not text_blocks and not replace_body:
        return notes_xml_bytes
    root, ns_pairs = parse_xml_preserving_ns(notes_xml_bytes)
    for sp in root.findall(".//p:sp", NS):
        ph = sp.find(".//p:nvPr/p:ph", NS)
        if ph is not None and ph.attrib.get("type") == "body":
            tx_body = sp.find("p:txBody", NS)
            if tx_body is None:
                tx_body = sp.find("a:txBody", NS)
            if tx_body is not None:
                existing_ps = list(tx_body.findall("a:p", NS))
                if replace_body:
                    for ep in existing_ps:
                        tx_body.remove(ep)
                    existing_ps = []
                insert_pos = len(list(tx_body)) - len(existing_ps)
                added = 0
                for text_block in text_blocks:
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
                        added += 1
                if not list(tx_body.findall("a:p", NS)):
                    tx_body.append(ET.Element(f"{{{NS['a']}}}p"))
                break
    return serialize_xml_preserving_ns(root, ns_pairs)


def collect_bang_names(root: ET.Element) -> set[str]:
    names: set[str] = set()
    sp_tree = root.find(".//p:cSld/p:spTree", NS)
    if sp_tree is None:
        return names
    for cnv in sp_tree.findall(".//p:cNvPr", NS):
        nm = cnv.attrib.get("name", "")
        if nm.startswith("!!"):
            names.add(nm)
    return names


def is_morph_intermediate(curr_root: ET.Element, curr_notes: str, next_root: ET.Element | None) -> bool:
    if "[role: morph-intermediate]" in curr_notes:
        return True
    if next_root is None or next_root.find(".//p159:morph", NS) is None:
        return False
    auto_adv = any(
        trans.attrib.get("advClick") == "0" and "advTm" in trans.attrib
        for trans in curr_root.findall(".//p:transition", NS)
    )
    if not auto_adv:
        return False
    return bool(collect_bang_names(curr_root) & collect_bang_names(next_root))


def find_shape_xfrm(elem: ET.Element) -> ET.Element | None:
    xfrm = elem.find("./p:spPr/a:xfrm", NS)
    if xfrm is None:
        xfrm = elem.find("./p:grpSpPr/a:xfrm", NS)
    if xfrm is None:
        xfrm = elem.find("./p:xfrm", NS)
    if xfrm is None:
        xfrm = elem.find(".//a:xfrm", NS)
    return xfrm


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

            xfrm = find_shape_xfrm(child)
            if xfrm is not None:
                off = xfrm.find("a:off", NS)
                ext = xfrm.find("a:ext", NS)
                if off is not None and ext is not None:
                    try:
                        x = int(off.attrib.get("x", "0"))
                        y = int(off.attrib.get("y", "0"))
                        cx = int(ext.attrib.get("cx", "0"))
                        cy = int(ext.attrib.get("cy", "0"))
                        rot = int(xfrm.attrib.get("rot", "0"))
                        # If rotated, add conservative max(cx, cy) margin so edge-rotated shapes are never clipped
                        margin = max(cx, cy) if rot != 0 else 0
                        if (
                            x >= slide_w + margin
                            or y >= slide_h + margin
                            or (x + cx <= -margin and cx > 0)
                            or (y + cy <= -margin and cy > 0)
                        ):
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
        namelist = set(zin.namelist())
        pres_root, pres_ns = parse_xml_preserving_ns(zin.read("ppt/presentation.xml"))
        rels_root, rels_ns = parse_xml_preserving_ns(zin.read("ppt/_rels/presentation.xml.rels"))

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
                spath = resolve_rel_target("ppt/presentation.xml", rel.attrib["Target"])
                npath = get_notes_path(zin, spath)
                ntext = extract_notes_text(zin, npath)
                sroot, sns = parse_xml_preserving_ns(zin.read(spath))
                sld_entries.append(
                    {
                        "sld_el": sld_el,
                        "rid": rid,
                        "spath": spath,
                        "npath": npath,
                        "ntext": ntext,
                        "sroot": sroot,
                        "sns": sns,
                    }
                )

        dropped_slides: set[str] = set()
        dropped_rids: set[str] = set()
        dropped_to_landing: dict[str, str] = {}
        merged_notes_for_path: dict[str, tuple[list[str], bool]] = {}
        extra_files: dict[str, bytes] = {}

        pending_dropped_paths: list[str] = []
        pending_notes: list[str] = []
        pending_donor_npaths: list[str] = []

        for i, entry in enumerate(sld_entries):
            next_root = sld_entries[i + 1]["sroot"] if i + 1 < len(sld_entries) else None
            if collapse_intermediate and next_root is not None and is_morph_intermediate(entry["sroot"], entry["ntext"], next_root):
                dropped_slides.add(entry["spath"])
                dropped_rids.add(entry["rid"])
                pending_dropped_paths.append(entry["spath"])
                if entry["ntext"]:
                    pending_notes.append(entry["ntext"])
                if entry["npath"]:
                    pending_donor_npaths.append(entry["npath"])
                if sld_id_lst is not None:
                    sld_id_lst.remove(entry["sld_el"])
                rel_el = rid_to_rel.get(entry["rid"])
                if rel_el is not None:
                    rels_root.remove(rel_el)
            else:
                for dp in pending_dropped_paths:
                    dropped_to_landing[dp] = entry["spath"]
                if pending_notes:
                    if entry["npath"]:
                        merged_notes_for_path[entry["npath"]] = (list(pending_notes), False)
                    elif pending_donor_npaths:
                        # Transplant donor notesSlide onto the landing slide so zero notes are lost
                        donor_npath = pending_donor_npaths[-1]
                        entry["npath"] = donor_npath
                        merged_notes_for_path[donor_npath] = (list(pending_notes), True)
                        # Attach relationship from landing slide -> donor_npath
                        l_rels_path = rels_path_for_part(entry["spath"])
                        if l_rels_path in namelist:
                            lr_root, lr_ns = parse_xml_preserving_ns(zin.read(l_rels_path))
                        else:
                            lr_root = ET.Element(f"{{{NS['rel']}}}Relationships")
                            lr_ns = [("", NS["rel"])]
                        used_ids = {r.attrib.get("Id", "") for r in lr_root.findall("rel:Relationship", NS)}
                        n_idx = 1
                        while f"rId{n_idx}" in used_ids:
                            n_idx += 1
                        new_rel = ET.SubElement(lr_root, f"{{{NS['rel']}}}Relationship")
                        new_rel.set("Id", f"rId{n_idx}")
                        new_rel.set("Type", NOTES_REL_TYPE)
                        new_rel.set("Target", make_rel_target(entry["spath"], donor_npath))
                        extra_files[l_rels_path] = serialize_xml_preserving_ns(lr_root, lr_ns, default_ns=NS["rel"])

                        # Update donor notesSlide._rels back-reference to point to landing slide
                        dn_rels_path = rels_path_for_part(donor_npath)
                        if dn_rels_path in namelist:
                            dnr_root, dnr_ns = parse_xml_preserving_ns(zin.read(dn_rels_path))
                            for r in dnr_root.findall("rel:Relationship", NS):
                                if r.attrib.get("Type") == SLIDE_REL_TYPE or r.attrib.get("Type", "").endswith("/slide"):
                                    r.set("Target", make_rel_target(donor_npath, entry["spath"]))
                            extra_files[dn_rels_path] = serialize_xml_preserving_ns(dnr_root, dnr_ns, default_ns=NS["rel"])

                pending_dropped_paths.clear()
                pending_notes.clear()
                pending_donor_npaths.clear()

        # Clean <p:custShowLst> references to dropped slide rIds
        if dropped_rids:
            for cust_sld_lst in pres_root.findall(".//p:custShowLst//p:sldLst", NS):
                for c_sld in list(cust_sld_lst.findall("p:sld", NS)):
                    if c_sld.attrib.get(f"{{{NS['r']}}}id", "") in dropped_rids:
                        cust_sld_lst.remove(c_sld)

        kept_npaths = {e["npath"] for e in sld_entries if e["spath"] not in dropped_slides and e["npath"]}
        orphaned_npaths = {
            e["npath"] for e in sld_entries if e["spath"] in dropped_slides and e["npath"] and e["npath"] not in kept_npaths
        }

        dropped_parts = set(dropped_slides) | set(orphaned_npaths)
        dropped_rels = {rels_path_for_part(p) for p in dropped_parts}

        # Re-target internal slide hyperlinks in kept slide .rels files if they pointed to a dropped slide
        if dropped_to_landing:
            for entry in sld_entries:
                if entry["spath"] in dropped_slides:
                    continue
                s_rels_path = rels_path_for_part(entry["spath"])
                raw_rels = extra_files.get(s_rels_path) or (zin.read(s_rels_path) if s_rels_path in namelist else None)
                if not raw_rels:
                    continue
                sr_root, sr_ns = parse_xml_preserving_ns(raw_rels)
                changed_rel = False
                for r in sr_root.findall("rel:Relationship", NS):
                    if r.attrib.get("TargetMode") == "External":
                        continue
                    tgt_part = resolve_rel_target(entry["spath"], r.attrib.get("Target", ""))
                    if tgt_part in dropped_to_landing:
                        r.set("Target", make_rel_target(entry["spath"], dropped_to_landing[tgt_part]))
                        changed_rel = True
                if changed_rel:
                    extra_files[s_rels_path] = serialize_xml_preserving_ns(sr_root, sr_ns, default_ns=NS["rel"])

        mutated_slides: dict[str, bytes] = {}
        total_shapes_removed = 0
        total_anim_removed = 0
        for entry in sld_entries:
            if entry["spath"] in dropped_slides:
                continue
            rs, ra = clean_slide_for_handout(entry["sroot"], slide_w, slide_h, restore_alpha)
            total_shapes_removed += rs
            total_anim_removed += ra
            mutated_slides[entry["spath"]] = serialize_xml_preserving_ns(entry["sroot"], entry["sns"])

        ct_bytes = zin.read("[Content_Types].xml")
        if dropped_parts:
            ct_root, ct_ns = parse_xml_preserving_ns(ct_bytes)
            for ov in list(ct_root.findall("ct:Override", NS)):
                part = ov.attrib.get("PartName", "").lstrip("/")
                if part in dropped_parts:
                    ct_root.remove(ov)
            ct_bytes = serialize_xml_preserving_ns(ct_root, ct_ns, default_ns=NS["ct"])

        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_out = Path(tmpdir) / "handout.pptx"
            written_names: set[str] = set()
            with zipfile.ZipFile(tmp_out, "w", zipfile.ZIP_DEFLATED) as zout:
                for item in zin.infolist():
                    fn = item.filename
                    if fn in dropped_parts or fn in dropped_rels:
                        continue
                    if fn == "ppt/presentation.xml":
                        data = serialize_xml_preserving_ns(pres_root, pres_ns)
                    elif fn == "ppt/_rels/presentation.xml.rels":
                        data = serialize_xml_preserving_ns(rels_root, rels_ns, default_ns=NS["rel"])
                    elif fn == "[Content_Types].xml":
                        data = ct_bytes
                    elif fn in extra_files:
                        data = extra_files[fn]
                    elif fn in mutated_slides:
                        data = mutated_slides[fn]
                    elif fn in merged_notes_for_path:
                        blocks, replace_body = merged_notes_for_path[fn]
                        data = build_notes_xml(zin.read(fn), blocks, replace_body=replace_body)
                    else:
                        data = zin.read(fn)
                    zout.writestr(item, data)
                    written_names.add(fn)

                for fn, data in extra_files.items():
                    if fn not in written_names and fn not in dropped_rels:
                        zout.writestr(fn, data)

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
        help="Keep Morph intermediate frames instead of collapsing them",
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
