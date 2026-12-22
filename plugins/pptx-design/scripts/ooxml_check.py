#!/usr/bin/env python3
"""Check explicit OOXML styling and opt-in grid anchors using only the standard library.

This is a design precheck, not an OOXML schema validator or a font renderer.
"""

import argparse
import io
import lzma
import re
import sys
import xml.etree.ElementTree as ET
import zipfile
import zlib
from pathlib import Path

from morph_helper import NS, ordered_slide_paths


def namespace_issues(data):
    """Check compatibility prefix lists in their actual namespace scope."""
    scope = {}
    stack = []
    pending = []
    issues = []
    for event, item in ET.iterparse(io.BytesIO(data), events=("start-ns", "start", "end")):
        if event == "start-ns":
            pending.append(item)
        elif event == "start":
            stack.append(scope)
            scope = {**scope, **dict(pending)}
            pending.clear()
            for attr in (f"{{{NS['mc']}}}Ignorable", "Requires"):
                if attr == "Requires" and item.tag != f"{{{NS['mc']}}}Choice":
                    continue
                for prefix in item.get(attr, "").split():
                    if prefix not in scope:
                        issues.append(f"[namespace] undeclared compatibility prefix: {prefix}")
        else:
            scope = stack.pop()
    return issues


def ooxml_integer(value):
    """Reject Python-only integer syntax such as underscores and whitespace."""
    if value is None or re.fullmatch(r"[+-]?[0-9]+", value) is None:
        raise ValueError(f"invalid OOXML integer: {value!r}")
    return int(value)


def effective_slide(data):
    """Select MC branches for the core DrawingML/PresentationML consumer we implement."""
    scope = {}
    stack = []
    pending = []
    supported_choices = set()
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
                if requires and all(scope.get(p) in {NS['a'], NS['p'], NS['r']} for p in requires):
                    supported_choices.add(item)
        else:
            scope = stack.pop()
    root = parser.root
    issues = []

    def select(parent):
        for child in list(parent):
            if child.tag == f"{{{NS['mc']}}}AlternateContent":
                chosen = next((c for c in child if c in supported_choices), None)
                if chosen is None:
                    chosen = child.find("mc:Fallback", NS)
                index = list(parent).index(child)
                parent.remove(child)
                if chosen is None:
                    # MCE permits an omitted Fallback: no content is selected.
                    continue
                select(chosen)
                for offset, element in enumerate(list(chosen)):
                    parent.insert(index + offset, element)
            else:
                select(child)

    select(root)
    return root, issues


def text_issues(root, font, min_size):
    issues = []
    parents = {child: parent for parent in root.iter() for child in parent}
    for paragraph in root.findall(".//a:p", NS):
        container = parents.get(paragraph)
        while container is not None and container.find("a:bodyPr", NS) is None:
            container = parents.get(container)
        autofit = container.find("a:bodyPr/a:normAutofit", NS) if container is not None else None
        scale = autofit.get("fontScale", "100000") if autofit is not None else "100000"
        for run in list(paragraph.findall("a:r", NS)) + list(paragraph.findall("a:fld", NS)):
            if not "".join(run.itertext()).strip():
                continue
            explicit = run.find("a:rPr", NS)
            for slot in ("latin", "ea", "cs"):
                face = explicit.find(f"a:{slot}", NS) if explicit is not None else None
                if face is None or face.get("typeface") != font:
                    issues.append(f"[font] {slot} must explicitly resolve to {font}")
            size = explicit.get("sz") if explicit is not None else None
            try:
                factor = ooxml_integer(scale)
                if not 0 < factor <= 100000 or ooxml_integer(size) * factor < min_size * 100000:
                    raise ValueError
            except ValueError:
                issues.append(f"[size] sz={size!r}, fontScale={scale!r}; minimum is {min_size} (1/100 pt)")
    return issues


def grid_issues(root, anchors):
    """Compare repeated grid:* shape anchors exactly; other shapes are unrestricted."""
    issues = []
    seen = set()
    for shape in root.findall(".//p:sp", NS):
        props = shape.find("p:nvSpPr/p:cNvPr", NS)
        name = props.get("name", "") if props is not None else ""
        if not name.startswith("grid:"):
            continue
        if name in seen:
            issues.append(f"[grid] duplicate anchor: {name}")
        seen.add(name)
        try:
            transform = shape.find("p:spPr/a:xfrm", NS)
            off = transform.find("a:off", NS) if transform is not None else None
            ext = transform.find("a:ext", NS) if transform is not None else None
            if off is None or ext is None:
                raise ValueError
            geometry = tuple(ooxml_integer(element.attrib[key]) for element, key in (
                (off, "x"), (off, "y"), (ext, "cx"), (ext, "cy"),
            ))
            if geometry[2] <= 0 or geometry[3] <= 0:
                raise ValueError
        except (KeyError, ValueError):
            issues.append(f"[grid] invalid or missing geometry: {name}")
            continue
        if name in anchors and anchors[name] != geometry:
            issues.append(f"[grid] inconsistent geometry: {name}; {geometry} != {anchors[name]}")
        else:
            anchors[name] = geometry
    return issues


def check_pptx(path, font="BIZ UDPGothic", min_size=1400, *, warnings=None):
    """Return violations; optionally collect notices for uninspected text parts."""
    issues = []
    anchors = {}
    with zipfile.ZipFile(path) as archive:
        # Check all XML parts, including unused layouts/themes and relationship parts.
        for name in sorted(archive.namelist()):
            if name.endswith((".xml", ".rels")):
                if warnings is not None and name.endswith(".xml") and name.startswith((
                        "ppt/charts/", "ppt/diagrams/")):
                    warnings.append(f"{name}: [coverage] font and size checks do not inspect chart/SmartArt parts")
                data = archive.read(name)
                try:
                    issues.extend(f"{name}: {issue}" for issue in namespace_issues(data))
                except ET.ParseError as exc:
                    issues.append(f"{name}: [namespace] invalid XML: {exc}")
        if issues:
            return issues
        slides, _, _ = ordered_slide_paths(archive)
        if not slides:
            return ["[package] presentation has no slides"]
        for index, name in enumerate(slides, 1):
            root, branch_issues = effective_slide(archive.read(name))
            issues.extend(f"Slide {index}: {issue}" for issue in branch_issues)
            if root.tag != f"{{{NS['p']}}}sld":
                issues.append(f"Slide {index}: [namespace] unexpected slide namespace/root")
                continue
            # Text bodies have DrawingML children regardless of the chosen XML prefix.
            body_tags = {f"{{{NS['a']}}}{tag}" for tag in ("bodyPr", "lstStyle", "p")}
            if any(child.tag not in body_tags
                   for body in root.findall(".//p:txBody", NS) for child in body):
                issues.append(f"Slide {index}: [namespace] unexpected text body child namespace/tag")
                continue
            issues.extend(f"Slide {index}: {issue}" for issue in (
                text_issues(root, font, min_size) + grid_issues(root, anchors)
            ))
    return issues


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("--font", default="BIZ UDPGothic")
    parser.add_argument("--min-size", type=int, default=1400, help="minimum size in 1/100 pt")
    args = parser.parse_args()
    if args.min_size <= 0:
        parser.error("--min-size must be positive")
    try:
        warnings = []
        issues = check_pptx(args.input, args.font, args.min_size, warnings=warnings)
    except (OSError, zipfile.BadZipFile, KeyError, ValueError, ET.ParseError,
            zlib.error, RuntimeError, NotImplementedError, EOFError, lzma.LZMAError,
            LookupError) as exc:
        print(f"ERROR [package]: {exc}", file=sys.stderr)
        return 2
    for warning in warnings:
        print(f"WARN {warning}", file=sys.stderr)
    for issue in issues:
        print(f"ERROR {issue}", file=sys.stderr)
    if issues:
        return 1
    print("OK: OOXML design checks passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
