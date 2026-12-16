#!/usr/bin/env python3
"""OOXML helper for PowerPoint Morph transitions, micro-motion timing, and Copilot Skill ZIP packaging.

Uses only the Python 3 standard library.
"""

import argparse
import io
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
    "c": "http://schemas.openxmlformats.org/drawingml/2006/chart",
}

for _pfx, _uri in NS.items():
    if _pfx != "rel":
        ET.register_namespace(_pfx, _uri)


def parse_xml_preserving_ns(xml_bytes: bytes) -> tuple[ET.Element, list[tuple[str, str]]]:
    """Parse XML while registering every prefix declared in the document and returning root xmlns pairs."""
    ns_pairs: list[tuple[str, str]] = []
    seen: set[str] = set()
    for _, pair in ET.iterparse(io.BytesIO(xml_bytes), events=("start-ns",)):
        pfx, uri = pair
        if pfx and uri:
            ET.register_namespace(pfx, uri)
        if pfx not in seen:
            ns_pairs.append((pfx, uri))
            seen.add(pfx)
    root = ET.fromstring(xml_bytes)
    return root, ns_pairs


def serialize_xml_preserving_ns(root: ET.Element, ns_pairs: list[tuple[str, str]], default_ns: str | None = None) -> bytes:
    """Serialize ElementTree root while preserving root xmlns declarations required by mc:Ignorable / Requires."""
    if default_ns:
        ET.register_namespace("", default_ns)
    raw = ET.tostring(root, encoding="utf-8", xml_declaration=True).decode("utf-8")
    if default_ns:
        # Restore p prefix if needed by subsequent calls
        for pfx, uri in NS.items():
            if pfx != "rel":
                ET.register_namespace(pfx, uri)

    # Re-attach any original xmlns:pfx="uri" missing from the serialized root opening tag
    m = re.search(r"<([A-Za-z_][\w.:-]*)([^>]*?)(/?)>", raw)
    if not m:
        return raw.encode("utf-8")
    tag_name, attrs, self_close = m.group(1), m.group(2), m.group(3)
    extra = []
    for pfx, uri in ns_pairs:
        if not pfx:
            continue
        decl = f'xmlns:{pfx}="'
        if decl not in attrs:
            extra.append(f' xmlns:{pfx}="{uri}"')
    if extra:
        new_open = f"<{tag_name}{attrs}{''.join(extra)}{self_close}>"
        raw = raw[: m.start()] + new_open + raw[m.end() :]
    return raw.encode("utf-8")


def parse_slide_range(spec: str, total: int) -> set[int]:
    if not spec or spec.lower() == "all":
        return set(range(1, total + 1))
    out: set[int] = set()
    for part in spec.split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            s, e = part.split("-", 1)
            for idx in range(int(s), int(e) + 1):
                if 1 <= idx <= total:
                    out.add(idx)
        else:
            idx = int(part)
            if 1 <= idx <= total:
                out.add(idx)
    return out


def ordered_slide_paths(zf: zipfile.ZipFile) -> tuple[list[str], int, int]:
    """Return ordered slide paths inside the .pptx archive plus (slide_w, slide_h) in EMU."""
    pres_xml = ET.fromstring(zf.read("ppt/presentation.xml"))
    rels_xml = ET.fromstring(zf.read("ppt/_rels/presentation.xml.rels"))
    rid_to_target = {}
    for rel in rels_xml.findall("rel:Relationship", NS):
        rid_to_target[rel.attrib["Id"]] = rel.attrib["Target"]

    sld_sz = pres_xml.find("p:sldSz", NS)
    slide_w = int(sld_sz.attrib.get("cx", "12192000")) if sld_sz is not None else 12192000
    slide_h = int(sld_sz.attrib.get("cy", "6858000")) if sld_sz is not None else 6858000

    slides: list[str] = []
    sld_id_lst = pres_xml.find("p:sldIdLst", NS)
    if sld_id_lst is not None:
        for sld_id in sld_id_lst.findall("p:sldId", NS):
            rid = sld_id.attrib.get(f"{{{NS['r']}}}id")
            target = rid_to_target.get(rid, "")
            if target.startswith("/"):
                path = target.lstrip("/")
            elif target.startswith("ppt/"):
                path = target
            else:
                path = f"ppt/{target}"
            slides.append(path)
    return slides, slide_w, slide_h


def find_shape_xfrm(elem: ET.Element) -> ET.Element | None:
    """Locate transform element for standard shapes (a:xfrm) or graphicFrame tables/charts (p:xfrm)."""
    xfrm = elem.find("./p:spPr/a:xfrm", NS)
    if xfrm is None:
        xfrm = elem.find("./p:grpSpPr/a:xfrm", NS)
    if xfrm is None:
        xfrm = elem.find("./p:xfrm", NS)
    if xfrm is None:
        xfrm = elem.find(".//a:xfrm", NS)
    return xfrm


def collect_slide_shapes(root: ET.Element) -> dict[str, dict]:
    """Return spid -> {'name': str, 'x': int|None, 'y': int|None, 'cx': int|None, 'cy': int|None}."""
    shapes: dict[str, dict] = {}
    sp_tree = root.find(".//p:cSld/p:spTree", NS)
    if sp_tree is None:
        return shapes

    for elem in sp_tree.iter():
        tag = elem.tag.split("}")[-1]
        if tag not in ("sp", "pic", "graphicFrame", "grpSp", "cxnSp"):
            continue
        cnv = elem.find("./*/p:cNvPr", NS)
        if cnv is None:
            continue
        spid = cnv.attrib.get("id", "")
        name = cnv.attrib.get("name", "")
        xfrm = find_shape_xfrm(elem)
        x = y = cx = cy = None
        if xfrm is not None:
            off = xfrm.find("a:off", NS)
            ext = xfrm.find("a:ext", NS)
            if off is not None and "x" in off.attrib and "y" in off.attrib:
                try:
                    x = int(off.attrib["x"])
                    y = int(off.attrib["y"])
                except ValueError:
                    pass
            if ext is not None and "cx" in ext.attrib and "cy" in ext.attrib:
                try:
                    cx = int(ext.attrib["cx"])
                    cy = int(ext.attrib["cy"])
                except ValueError:
                    pass
        if spid:
            shapes[spid] = {"name": name, "x": x, "y": y, "cx": cx, "cy": cy}
    return shapes


def has_morph_transition(root: ET.Element) -> bool:
    return root.find(".//p159:morph", NS) is not None


def cmd_verify(args: argparse.Namespace) -> int:
    pptx_path = Path(args.input)
    if not pptx_path.is_file():
        print(f"ERROR: file not found: {pptx_path}", file=sys.stderr)
        return 2

    issues: list[str] = []
    warnings: list[str] = []

    with zipfile.ZipFile(pptx_path, "r") as zf:
        slides, slide_w, slide_h = ordered_slide_paths(zf)
        slide_bang_names: list[dict[str, dict]] = []

        for idx, spath in enumerate(slides, 1):
            root, _ = parse_xml_preserving_ns(zf.read(spath))
            shapes = collect_slide_shapes(root)

            # 1. Check orphaned animation targets (<p:spTgt spid="...">)
            timing = root.find("p:timing", NS)
            if timing is not None:
                for tgt in timing.findall(".//p:spTgt", NS):
                    spid = tgt.attrib.get("spid", "")
                    if spid and spid not in shapes:
                        issues.append(f"Slide {idx}: orphaned <p:spTgt spid='{spid}'/> in <p:timing> (shape missing)")

            # 2. Check duplicate !! names on the same slide
            bang_map: dict[str, dict] = {}
            for spid, info in shapes.items():
                nm = info["name"]
                if nm.startswith("!!"):
                    if nm in bang_map:
                        issues.append(f"Slide {idx}: duplicate Morph name '{nm}' (spid {bang_map[nm]['spid']} and {spid})")
                    bang_map[nm] = {"spid": spid, **info}
            slide_bang_names.append(bang_map)

            # 3. If slide has Morph transition, check pair continuity with previous slide
            if idx > 1 and has_morph_transition(root):
                prev_map = slide_bang_names[idx - 2]
                matched = set(prev_map.keys()) & set(bang_map.keys())
                if not matched:
                    warnings.append(
                        f"Slide {idx - 1} -> Slide {idx}: Morph transition enabled on Slide {idx}, "
                        f"but zero '!!' named shapes match between slides"
                    )
                for dropped in sorted(set(prev_map.keys()) - set(bang_map.keys())):
                    if dropped.startswith("!!actor-"):
                        prev_x = prev_map[dropped]["x"]
                        if prev_x is not None and 0 <= prev_x < slide_w:
                            warnings.append(
                                f"Slide {idx - 1} -> Slide {idx}: '{dropped}' disappears without off-canvas evacuation "
                                f"(recommend moving to x >= {slide_w} EMU / 36cm before removing)"
                            )

    print(f"Verified {len(slides)} slides in {pptx_path.name} ({slide_w} x {slide_h} EMU)")
    for w in warnings:
        print(f"  WARN: {w}")
    for err in issues:
        print(f"  ERROR: {err}")

    if not issues and not warnings:
        print("  OK: no orphaned animation targets or Morph pairing issues found.")
    return 1 if issues else 0


def build_morph_element(dur_ms: int, option: str) -> ET.Element:
    xml_str = (
        '<mc:AlternateContent xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006">'
        '<mc:Choice xmlns:p159="http://schemas.microsoft.com/office/powerpoint/2015/09/main" Requires="p159">'
        '<p:transition xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" '
        'xmlns:p14="http://schemas.microsoft.com/office/powerpoint/2010/main" '
        f'spd="med" p14:dur="{dur_ms}">'
        f'<p159:morph option="{option}"/>'
        "</p:transition>"
        "</mc:Choice>"
        "<mc:Fallback>"
        '<p:transition xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" spd="med">'
        "<p:fade/>"
        "</p:transition>"
        "</mc:Fallback>"
        "</mc:AlternateContent>"
    )
    return ET.fromstring(xml_str)


def insert_transition_xsd_order(root: ET.Element, trans_elem: ET.Element) -> None:
    """Remove existing transition / morph AlternateContent and insert in strict XSD child order."""
    to_remove = []
    for child in list(root):
        local = child.tag.split("}")[-1]
        if local == "transition":
            to_remove.append(child)
        elif local == "AlternateContent" and (
            child.find(".//p:transition", NS) is not None or child.find(".//p159:morph", NS) is not None
        ):
            to_remove.append(child)
    for child in to_remove:
        root.remove(child)

    # XSD order: cSld, clrMapOvr, transition/AlternateContent, timing, extLst
    insert_idx = len(root)
    for i, child in enumerate(list(root)):
        local = child.tag.split("}")[-1]
        if local in ("timing", "extLst"):
            insert_idx = i
            break
    root.insert(insert_idx, trans_elem)


def rewrite_pptx(input_path: Path, output_path: Path, slide_mutator) -> int:
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_zip = Path(tmpdir) / "out.pptx"
        with zipfile.ZipFile(input_path, "r") as zin:
            slides, _, _ = ordered_slide_paths(zin)
            slide_to_idx = {p: i for i, p in enumerate(slides, 1)}
            changed = 0
            with zipfile.ZipFile(tmp_zip, "w", zipfile.ZIP_DEFLATED) as zout:
                for item in zin.infolist():
                    data = zin.read(item.filename)
                    if item.filename in slide_to_idx:
                        idx = slide_to_idx[item.filename]
                        root, ns_pairs = parse_xml_preserving_ns(data)
                        if slide_mutator(idx, len(slides), root):
                            data = serialize_xml_preserving_ns(root, ns_pairs)
                            changed += 1
                    zout.writestr(item, data)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(tmp_zip, output_path)
    return changed


def cmd_inject_morph(args: argparse.Namespace) -> int:
    in_path = Path(args.input)
    out_path = Path(args.output) if args.output else in_path

    def mutator(idx: int, total: int, root: ET.Element) -> bool:
        targets = parse_slide_range(args.slides, total)
        if idx not in targets or idx == 1:
            return False
        insert_transition_xsd_order(root, build_morph_element(args.dur, args.option))
        return True

    changed = rewrite_pptx(in_path, out_path, mutator)
    print(f"Injected Morph transition ({args.dur}ms, option={args.option}) on {changed} slide(s) -> {out_path}")
    return 0


def cmd_tune_timing(args: argparse.Namespace) -> int:
    in_path = Path(args.input)
    out_path = Path(args.output) if args.output else in_path

    behavior_parents = ("p:animEffect", "p:animMotion", "p:anim", "p:animScale", "p:animRot", "p:animClr")

    def mutator(idx: int, total: int, root: ET.Element) -> bool:
        targets = parse_slide_range(args.slides, total)
        if idx not in targets:
            return False
        modified = False
        shapes = collect_slide_shapes(root)
        timing = root.find("p:timing", NS)
        if timing is None:
            return False

        # Only adjust leaf behavior <p:cBhvr>/<p:cTn> nodes (never container <p:par>/<p:seq> or instant <p:set>)
        for bp in behavior_parents:
            for ctn in timing.findall(f".//{bp}/p:cBhvr/p:cTn", NS):
                dur_str = ctn.attrib.get("dur", "")
                if dur_str.isdigit():
                    dur_val = int(dur_str)
                    if 1 < dur_val <= 2500 and dur_val > args.max_dur:
                        ctn.attrib["dur"] = str(args.max_dur)
                        modified = True
                    if dur_val >= 150 and "accel" not in ctn.attrib and "decel" not in ctn.attrib:
                        ctn.attrib["accel"] = str(args.accel)
                        ctn.attrib["decel"] = str(args.decel)
                        modified = True

        for tgt in timing.findall(".//p:spTgt", NS):
            spid = tgt.attrib.get("spid", "")
            if spid and spid not in shapes:
                print(f"  WARN: Slide {idx} has orphaned spid='{spid}' in <p:timing>", file=sys.stderr)
        return modified

    changed = rewrite_pptx(in_path, out_path, mutator)
    print(
        f"Tuned <p:timing> (max_dur={args.max_dur}ms, accel={args.accel}, decel={args.decel}) "
        f"on {changed} slide(s) -> {out_path}"
    )
    return 0


def parse_frontmatter_name(skill_md: Path) -> str | None:
    text = skill_md.read_text(encoding="utf-8")
    m = re.match(r"^---\s*\r?\n(.*?)\r?\n---\s*\r?\n", text, re.DOTALL)
    if not m:
        return None
    for line in m.group(1).splitlines():
        km = re.match(r"^name\s*:\s*(.+?)\s*$", line)
        if km:
            return km.group(1).strip().strip("'\"")
    return None


def cmd_pack_copilot_skill(args: argparse.Namespace) -> int:
    skill_dir = Path(args.skill_dir).resolve()
    skill_md = skill_dir / "SKILL.md"
    if not skill_md.is_file():
        print(f"ERROR: SKILL.md not found in {skill_dir}", file=sys.stderr)
        return 2

    fm_name = parse_frontmatter_name(skill_md)
    if not fm_name:
        print(f"ERROR: YAML frontmatter 'name:' missing in {skill_md}", file=sys.stderr)
        return 2

    if skill_dir.name != fm_name:
        print(
            f"WARN: directory name '{skill_dir.name}' differs from frontmatter name '{fm_name}'. "
            f"Packaging inside '{fm_name}/' so Copilot in PowerPoint recognizes it."
        )

    # Microsoft official spec: images (PNG/JPG/etc.), PDFs, Office binaries, and nested ZIPs are unsupported in skill ZIP uploads
    unsupported_exts = {".pptx", ".potx", ".docx", ".pdf", ".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".zip"}
    out_zip = Path(args.output) if args.output else Path(f"{fm_name}.zip")
    out_zip.parent.mkdir(parents=True, exist_ok=True)

    count = 0
    with zipfile.ZipFile(out_zip, "w", zipfile.ZIP_DEFLATED) as zf:
        for file_path in sorted(skill_dir.rglob("*")):
            if not file_path.is_file():
                continue
            if file_path.suffix.lower() in unsupported_exts:
                print(
                    f"WARN: skipping '{file_path.name}' ({file_path.suffix} is unsupported in Copilot in PowerPoint skill ZIP uploads)",
                    file=sys.stderr,
                )
                continue
            rel_posix = file_path.relative_to(skill_dir).as_posix()
            arcname = f"{fm_name}/{rel_posix}"
            zf.write(file_path, arcname)
            count += 1

    print(f"Packaged {count} file(s) under '{fm_name}/' -> {out_zip}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="PowerPoint OOXML Morph & motion helper")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_ver = sub.add_parser("verify", help="Verify !! Morph pairs, off-canvas evacuation, and orphaned animation targets")
    p_ver.add_argument("input", help="Input .pptx file")
    p_ver.set_defaults(func=cmd_verify)

    p_inj = sub.add_parser("inject-morph", help="Inject Morph transition (with Fade fallback) on specified slides")
    p_inj.add_argument("input", help="Input .pptx file")
    p_inj.add_argument("-o", "--output", help="Output .pptx file (default: overwrite input)")
    p_inj.add_argument("--slides", default="all", help="1-based slide range, e.g. '3-11' or '4,5,11' (Slide 1 is skipped)")
    p_inj.add_argument("--dur", type=int, default=900, help="Transition duration in ms (default: 900)")
    p_inj.add_argument("--option", choices=["byObject", "byWord", "byChar"], default="byObject")
    p_inj.set_defaults(func=cmd_inject_morph)

    p_tune = sub.add_parser("tune-timing", help="Apply smooth deceleration easing and cap sluggish durations in <p:timing>")
    p_tune.add_argument("input", help="Input .pptx file")
    p_tune.add_argument("-o", "--output", help="Output .pptx file (default: overwrite input)")
    p_tune.add_argument("--slides", default="all", help="1-based slide range (default: all)")
    p_tune.add_argument("--max-dur", type=int, default=500, help="Cap durations <=2500ms to this ms value (default: 500)")
    p_tune.add_argument("--accel", type=int, default=0, help="Acceleration 0..100000 (default: 0)")
    p_tune.add_argument("--decel", type=int, default=100000, help="Deceleration 0..100000 (default: 100000 = 100%% smooth end)")
    p_tune.set_defaults(func=cmd_tune_timing)

    p_pack = sub.add_parser("pack-copilot-skill", help="Package a PowerPoint Copilot SKILL.md folder into a valid ZIP")
    p_pack.add_argument("skill_dir", help="Directory containing SKILL.md")
    p_pack.add_argument("-o", "--output", help="Output .zip path")
    p_pack.set_defaults(func=cmd_pack_copilot_skill)

    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
