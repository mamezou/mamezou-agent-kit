"""Synthetic OOXML regression fixtures; no Office, network, or binary assets required."""

import importlib
import lzma
from pathlib import Path
import struct
import subprocess
import sys
import zipfile

import pytest


PLUGIN = Path(__file__).resolve().parents[1]
P = "http://schemas.openxmlformats.org/presentationml/2006/main"
A = "http://schemas.openxmlformats.org/drawingml/2006/main"
R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
MC = "http://schemas.openxmlformats.org/markup-compatibility/2006"
EXT = "http://schemas.microsoft.com/office/powerpoint/2015/09/main"


@pytest.fixture
def checker(monkeypatch):
    monkeypatch.syspath_prepend(str(PLUGIN / "scripts"))
    return importlib.import_module("ooxml_check")


def properties(size="2800", font="BIZ UDPGothic"):
    return f'sz="{size}"><a:latin typeface="{font}"/><a:ea typeface="{font}"/><a:cs typeface="{font}"/>'


def slide(name="grid:title", x="648000", y="684000", cx="10897200", cy="504000",
          props=None, text="概要 &amp; 比較"):
    if props is None:
        props = properties()
    return (
        f'<p:sld xmlns:p="{P}" xmlns:a="{A}"><p:cSld><p:spTree>'
        f'<p:sp><p:nvSpPr><p:cNvPr id="2" name="{name}"/><p:cNvSpPr/><p:nvPr/>'
        f'</p:nvSpPr><p:spPr><a:xfrm><a:off x="{x}" y="{y}"/>'
        f'<a:ext cx="{cx}" cy="{cy}"/></a:xfrm></p:spPr>'
        '<p:txBody><a:bodyPr/><a:lstStyle/><a:p>'
        f'<a:r><a:rPr {props}</a:rPr><a:t>{text}</a:t></a:r>'
        '</a:p></p:txBody></p:sp></p:spTree></p:cSld></p:sld>'
    )


def deck(tmp_path, slides=None, extra=None):
    """Minimal package containing the parts read by the inspectors, not a rendering fixture."""
    if slides is None:
        slides = [slide(), slide()]
    ids = "".join(f'<p:sldId id="{256+i}" r:id="rId{i}"/>' for i in range(1, len(slides)+1))
    rels = "".join(
        f'<Relationship Id="rId{i}" Type="{R}/slide" Target="slides/slide{i}.xml"/>'
        for i in range(1, len(slides)+1)
    )
    parts = {
        "ppt/presentation.xml": (
            f'<p:presentation xmlns:p="{P}" xmlns:r="{R}"><p:sldIdLst>{ids}</p:sldIdLst>'
            '<p:sldSz cx="12192000" cy="6858000"/></p:presentation>'
        ),
        "ppt/_rels/presentation.xml.rels": (
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            f'{rels}</Relationships>'
        ),
        **{f"ppt/slides/slide{i}.xml": xml for i, xml in enumerate(slides, 1)},
        **(extra or {}),
    }
    path = tmp_path / "sample.pptx"
    with zipfile.ZipFile(path, "w") as archive:
        for name, data in parts.items():
            archive.writestr(name, data)
    return path


def test_valid_deck_and_unmarked_shapes(checker, tmp_path):
    assert checker.check_pptx(deck(tmp_path)) == []
    assert checker.check_pptx(deck(tmp_path, [slide(name="diagram", x="-100"),
                                               slide(name="diagram", x="900000")])) == []


@pytest.mark.parametrize("xml, expected", [
    (f'<root xmlns:mc="{MC}" xmlns:ext="{EXT}" mc:Ignorable="ext"/>', False),
    (f'<root xmlns:mc="{MC}" mc:Ignorable="ext"/>', True),
    (f'<root xmlns:mc="{MC}"><mc:Choice xmlns:ext="{EXT}" Requires="ext"/></root>', False),
    (f'<root xmlns:mc="{MC}"><mc:Choice Requires="ext"/></root>', True),
    (f'<root xmlns:mc="{MC}"><child xmlns:ext="{EXT}"/><child mc:Ignorable="ext"/></root>', True),
    (f'<root xmlns:mc="{MC}" xmlns:ext="{EXT}"><child mc:Ignorable="  ext  "/></root>', False),
    (f'<root xmlns:mc="{MC}" xmlns:ext="{EXT}" mc:Ignorable="ext missing"/>', True),
    (f'<root xmlns:mc="{MC}" xmlns:ext="{EXT}"><child xmlns:ext="urn:other" mc:Ignorable="ext"/></root>', False),
])
def test_compatibility_namespace_scope(checker, tmp_path, xml, expected):
    issues = checker.check_pptx(deck(tmp_path, extra={"ppt/theme/theme1.xml": xml}))
    assert bool(issues) == expected
    assert all("[namespace]" in issue and "theme1.xml" in issue for issue in issues)


@pytest.mark.parametrize("bad", [
    lambda xml: xml.replace(f'xmlns:p="{P}"', 'xmlns:p="urn:wrong"'),
    lambda xml: xml.replace(f'xmlns:a="{A}"', 'xmlns:a="urn:wrong"'),
    lambda xml: xml.replace(f'xmlns:a="{A}"', ''),
    lambda xml: xml[:-8],
])
def test_broken_slide_namespace_or_xml(checker, tmp_path, bad):
    issues = checker.check_pptx(deck(tmp_path, [bad(slide())]))
    assert issues and all("[namespace]" in issue for issue in issues)


def test_alternate_prefixes_are_valid(checker, tmp_path):
    xml = slide().replace("<p:", "<pres:").replace("</p:", "</pres:").replace("xmlns:p=", "xmlns:pres=")
    xml = xml.replace("<a:", "<draw:").replace("</a:", "</draw:").replace("xmlns:a=", "xmlns:draw=")
    assert checker.check_pptx(deck(tmp_path, [xml])) == []


@pytest.mark.parametrize("slot", ["latin", "ea", "cs"])
@pytest.mark.parametrize("bad", ["missing", "mixed", "theme", "empty"])
def test_font_slots(checker, tmp_path, slot, bad):
    original = f'<a:{slot} typeface="BIZ UDPGothic"/>'
    replacement = {"missing": "", "mixed": f'<a:{slot} typeface="Bahnschrift"/>',
                   "theme": f'<a:{slot} typeface="+mn-ea"/>',
                   "empty": f'<a:{slot} typeface=""/>'}[bad]
    issues = checker.check_pptx(deck(tmp_path, [slide(props=properties().replace(original, replacement))]))
    assert len(issues) == 1 and f"[font] {slot}" in issues[0]


@pytest.mark.parametrize("size, valid", [("1399", False), ("1400", True), ("1401", True),
                                         ("0", False), ("-1", False), ("14pt", False), ("", False),
                                         ("1_400", False), (" 1400", False), ("1400 ", False),
                                         ("１４００", False), ("+1400", True)])
def test_size_boundary(checker, tmp_path, size, valid):
    issues = checker.check_pptx(deck(tmp_path, [slide(props=properties(size=size))]))
    assert bool(issues) != valid
    assert all("[size]" in issue for issue in issues)


def test_paragraph_defaults_do_not_replace_explicit_run_properties(checker, tmp_path):
    xml = slide().replace('<a:p>', f'<a:p><a:pPr><a:defRPr {properties()}</a:defRPr></a:pPr>')
    assert checker.check_pptx(deck(tmp_path, [xml])) == []
    xml = xml.replace(f'<a:rPr {properties()}</a:rPr>', '<a:rPr/>')
    issues = checker.check_pptx(deck(tmp_path, [xml]))
    assert len(issues) == 4
    assert sum("[font]" in issue for issue in issues) == 3
    assert sum("[size]" in issue for issue in issues) == 1
    xml = xml.replace('<a:rPr/>', '<a:rPr sz="1399"><a:ea typeface="Bahnschrift"/></a:rPr>')
    issues = checker.check_pptx(deck(tmp_path, [xml]))
    assert len(issues) == 4
    assert any("[font] ea" in issue for issue in issues)
    assert any("[size]" in issue for issue in issues)
    xml = xml.replace('<a:rPr sz="1399"><a:ea typeface="Bahnschrift"/></a:rPr>', '')
    assert len(checker.check_pptx(deck(tmp_path, [xml]))) == 4


@pytest.mark.parametrize("size, scale, valid", [
    ("1400", "50000", False), ("2800", "50000", True),
    ("2799", "50000", False), ("1400", "100000", True),
    ("1400", None, True), ("2800", "0", False), ("2800", "-1", False),
    ("1400", "100001", False), ("2800", "50%", False),
    ("2800", "50_000", False), ("2800", " 50000", False),
])
def test_autofit_effective_size(checker, tmp_path, size, scale, valid):
    attr = '' if scale is None else f' fontScale="{scale}"'
    xml = slide(props=properties(size=size)).replace(
        '<a:bodyPr/>', f'<a:bodyPr><a:normAutofit{attr}/></a:bodyPr>')
    issues = checker.check_pptx(deck(tmp_path, [xml]))
    assert bool(issues) != valid
    assert all("[size]" in issue for issue in issues)


def test_autofit_is_scoped_to_its_text_body(checker, tmp_path):
    xml = slide(props=properties(size="2800")).replace(
        '<a:bodyPr/>', '<a:bodyPr><a:normAutofit fontScale="50000"/></a:bodyPr>')
    other = slide(name="grid:other", props=properties(size="1400"))
    shape = other[other.index('<p:sp>'):other.index('</p:sp>') + len('</p:sp>')]
    xml = xml.replace('</p:spTree>', shape + '</p:spTree>')
    assert checker.check_pptx(deck(tmp_path, [xml])) == []


@pytest.mark.parametrize("container", ["table", "group"])
@pytest.mark.parametrize("broken", [False, True])
def test_table_and_group_text_bodies(checker, tmp_path, container, broken):
    # A neighbouring text body must not supply this body's autofit scale.
    xml = slide(props=properties(size="1400"))
    other = slide(name="body", props=properties(size="2799" if broken else "2800"))
    shape = other[other.index('<p:sp>'):other.index('</p:sp>') + len('</p:sp>')]
    shape = shape.replace('id="2"', 'id="3"').replace(
        '<a:bodyPr/>', '<a:bodyPr><a:normAutofit fontScale="50000"/></a:bodyPr>')
    if broken:
        shape = shape.replace('<a:ea typeface="BIZ UDPGothic"/>', '<a:ea typeface="Aptos"/>')
    if container == "table":
        body = shape[shape.index('<p:txBody>'):shape.index('</p:txBody>') + len('</p:txBody>')]
        body = body.replace('p:txBody', 'a:txBody')
        content = (
            '<p:graphicFrame><p:nvGraphicFramePr><p:cNvPr id="3" name="table"/>'
            '<p:cNvGraphicFramePr/><p:nvPr/></p:nvGraphicFramePr>'
            '<p:xfrm><a:off x="0" y="0"/><a:ext cx="2000000" cy="1000000"/></p:xfrm>'
            '<a:graphic><a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/table">'
            '<a:tbl><a:tblPr/><a:tblGrid><a:gridCol w="2000000"/></a:tblGrid>'
            f'<a:tr h="1000000"><a:tc>{body}<a:tcPr/></a:tc></a:tr>'
            '</a:tbl></a:graphicData></a:graphic></p:graphicFrame>'
        )
    else:
        content = (
            '<p:grpSp><p:nvGrpSpPr><p:cNvPr id="4" name="group"/>'
            '<p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr><a:xfrm>'
            '<a:off x="0" y="0"/><a:ext cx="12192000" cy="6858000"/>'
            '<a:chOff x="0" y="0"/><a:chExt cx="12192000" cy="6858000"/>'
            f'</a:xfrm></p:grpSpPr>{shape}</p:grpSp>'
        )
    xml = xml.replace('</p:spTree>', content + '</p:spTree>')
    issues = checker.check_pptx(deck(tmp_path, [xml]))
    if broken:
        assert len(issues) == 2
        assert any('[font] ea' in issue for issue in issues)
        assert any('[size]' in issue for issue in issues)
    else:
        assert issues == []


def test_empty_runs_missing_size_and_fields(checker, tmp_path):
    props = properties().replace('sz="2800"', '')
    assert checker.check_pptx(deck(tmp_path, [slide(props=props, text=" ")])) == []
    xml = slide(props=props).replace('<a:r>', '<a:fld id="field" type="slidenum">').replace('</a:r>', '</a:fld>')
    issues = checker.check_pptx(deck(tmp_path, [xml]))
    assert len(issues) == 1 and "[size]" in issues[0]


def test_configured_font_and_size(checker, tmp_path):
    path = deck(tmp_path, [slide(props=properties(font="游ゴシック", size="1100"))])
    assert checker.check_pptx(path, font="游ゴシック", min_size=1100) == []
    issues = checker.check_pptx(path)
    assert len(issues) == 4


def test_all_style_and_grid_failures_are_reported(checker, tmp_path):
    path = deck(tmp_path, [slide(), slide(x="648001", props=properties(font="Aptos", size="1399"))])
    issues = checker.check_pptx(path)
    assert len(issues) == 5
    assert all(issue.startswith("Slide 2:") for issue in issues)


@pytest.mark.parametrize("change", [{"x": "648001"}, {"y": "684001"},
                                     {"cx": "10897201"}, {"cy": "504001"}])
def test_grid_one_emu_drift(checker, tmp_path, change):
    issues = checker.check_pptx(deck(tmp_path, [slide(), slide(**change)]))
    assert len(issues) == 1
    assert "Slide 2: [grid] inconsistent geometry: grid:title" in issues[0]


@pytest.mark.parametrize("change", [{"x": "NaN"}, {"cx": "0"}, {"cy": "-1"},
                                     {"x": "648_000"}, {"y": " 684000"},
                                     {"cx": "10897200 "}, {"cy": "５０４０００"}])
def test_invalid_grid_geometry(checker, tmp_path, change):
    issues = checker.check_pptx(deck(tmp_path, [slide(**change)]))
    assert len(issues) == 1 and "[grid] invalid" in issues[0]


def test_grid_missing_geometry_and_duplicate(checker, tmp_path):
    xml = slide().replace('<a:off x="648000" y="684000"/>', '')
    assert "[grid] invalid" in checker.check_pptx(deck(tmp_path, [xml]))[0]
    xml = slide()
    shape = xml[xml.index('<p:sp>'):xml.index('</p:sp>') + len('</p:sp>')]
    xml = xml.replace('</p:spTree>', shape.replace('id="2"', 'id="3"') + '</p:spTree>')
    issues = checker.check_pptx(deck(tmp_path, [xml]))
    assert len(issues) == 1 and "[grid] duplicate" in issues[0]


def alternate_slide(choice=None, fallback=None, requires="ext", include_fallback=True):
    xml = slide()
    shape = xml[xml.index('<p:sp>'):xml.index('</p:sp>') + len('</p:sp>')]
    branch = (f'<mc:AlternateContent xmlns:mc="{MC}" xmlns:ext="{EXT}">'
              f'<mc:Choice Requires="{requires}">{choice if choice is not None else shape}</mc:Choice>')
    if include_fallback:
        branch += f'<mc:Fallback>{fallback if fallback is not None else shape}</mc:Fallback>'
    return xml.replace(shape, branch + '</mc:AlternateContent>')


def test_alternate_content_fallback_has_no_duplicate_anchor(checker, tmp_path):
    assert checker.check_pptx(deck(tmp_path, [alternate_slide(), alternate_slide()])) == []


def test_alternate_content_only_selected_branch_is_inspected(checker, tmp_path):
    broken = slide(x="1", props=properties(size="700", font="Aptos"))
    shape = broken[broken.index('<p:sp>'):broken.index('</p:sp>') + len('</p:sp>')]
    assert checker.check_pptx(deck(tmp_path, [slide(), alternate_slide(choice=shape)])) == []
    issues = checker.check_pptx(deck(tmp_path, [slide(), alternate_slide(fallback=shape)]))
    assert len(issues) == 5
    assert any("[grid] inconsistent" in issue for issue in issues)


def test_supported_choice_precedes_fallback_and_uses_namespace_scope(checker, tmp_path):
    # The prefix name itself does not define whether its namespace is supported.
    broken = slide(props=properties(size="1399"))
    shape = broken[broken.index('<p:sp>'):broken.index('</p:sp>') + len('</p:sp>')]
    xml = alternate_slide(fallback=shape, requires="core").replace(
        f'xmlns:ext="{EXT}"', f'xmlns:core="{P}"')
    assert checker.check_pptx(deck(tmp_path, [slide(), xml])) == []
    # A local redeclaration makes that Choice unsupported, so its Fallback is inspected.
    xml = xml.replace('<mc:Choice Requires="core">', f'<mc:Choice xmlns:core="{EXT}" Requires="core">')
    issues = checker.check_pptx(deck(tmp_path, [xml]))
    assert len(issues) == 1 and "[size]" in issues[0]


def test_first_supported_choice_wins(checker, tmp_path):
    broken = slide(props=properties(size="1399"))
    shape = broken[broken.index('<p:sp>'):broken.index('</p:sp>') + len('</p:sp>')]
    xml = alternate_slide(requires="p").replace(
        '</mc:Choice>', f'</mc:Choice><mc:Choice Requires="p">{shape}</mc:Choice>', 1)
    assert checker.check_pptx(deck(tmp_path, [xml])) == []


def test_inactive_branch_compatibility_prefix_still_checked(checker, tmp_path):
    xml = alternate_slide(choice=f'<p:sp xmlns:mc="{MC}" mc:Ignorable="missing"/>')
    issues = checker.check_pptx(deck(tmp_path, [xml]))
    assert len(issues) == 1 and "[namespace] undeclared compatibility prefix: missing" in issues[0]


def test_nested_alternate_content_and_missing_fallback(checker, tmp_path):
    nested = alternate_slide()
    branch = nested[nested.index('<mc:AlternateContent'):nested.index('</mc:AlternateContent>')
                    + len('</mc:AlternateContent>')]
    assert checker.check_pptx(deck(tmp_path, [alternate_slide(fallback=branch)])) == []
    assert checker.check_pptx(deck(tmp_path, [alternate_slide(include_fallback=False)])) == []


def test_transition_without_fallback_preserves_body_checks(checker, tmp_path):
    transition = (
        f'<mc:AlternateContent xmlns:mc="{MC}" xmlns:ext="{EXT}">'
        '<mc:Choice Requires="ext"><p:transition><ext:morph/></p:transition>'
        '</mc:Choice></mc:AlternateContent>'
    )
    for size, expected in [("1400", 0), ("1399", 1)]:
        xml = slide(props=properties(size=size)).replace('</p:sld>', transition + '</p:sld>')
        issues = checker.check_pptx(deck(tmp_path, [xml]))
        assert len(issues) == expected
        assert all('[size]' in issue for issue in issues)


def test_inject_morph_output_passes_design_checks(checker, tmp_path):
    source = deck(tmp_path)
    output = tmp_path / 'morph.pptx'
    result = subprocess.run(
        [sys.executable, str(PLUGIN / 'scripts/morph_helper.py'), 'inject-morph',
         str(source), '--output', str(output)],
        capture_output=True, text=True, encoding='utf-8', timeout=30,
    )
    assert result.returncode == 0, result.stderr
    assert 'on 1 slide(s)' in result.stdout
    with zipfile.ZipFile(output) as archive:
        root, _ = checker.effective_slide(archive.read('ppt/slides/slide2.xml'))
        assert root.find('p:transition/p:fade', checker.NS) is not None
        assert b'morph' in archive.read('ppt/slides/slide2.xml')
    assert checker.check_pptx(output) == []


def test_duplicate_in_selected_fallback_still_fails(checker, tmp_path):
    xml = slide()
    shape = xml[xml.index('<p:sp>'):xml.index('</p:sp>') + len('</p:sp>')]
    issues = checker.check_pptx(deck(tmp_path, [alternate_slide(fallback=shape + shape)]))
    assert len(issues) == 1 and "[grid] duplicate" in issues[0]


@pytest.mark.parametrize("module", ["morph_helper", "flatten_handout"])
def test_existing_serializers_preserve_compatibility_prefixes(checker, module):
    helper = importlib.import_module(module)
    xml = (f'<p:sld xmlns:p="{P}" xmlns:mc="{MC}" xmlns:p159="{EXT}" '
           'mc:Ignorable="p159"><p:cSld/></p:sld>').encode()
    root, pairs = helper.parse_xml_preserving_ns(xml)
    encoded = helper.serialize_xml_preserving_ns(root, pairs)
    assert checker.namespace_issues(encoded) == []
    assert f'xmlns:p159="{EXT}"'.encode() in encoded


@pytest.mark.parametrize("case, code, message", [
    ("valid", 0, "OK:"),
    ("orphan", 1, "orphaned <p:spTgt"),
    ("duplicate", 1, "duplicate Morph name"),
])
def test_existing_morph_verify_stop_conditions(tmp_path, case, code, message):
    xml = slide(name="!!actor-title")
    if case == "orphan":
        xml = xml.replace('</p:sld>', '<p:timing><p:spTgt spid="999"/></p:timing></p:sld>')
    elif case == "duplicate":
        shape = xml[xml.index('<p:sp>'):xml.index('</p:sp>') + len('</p:sp>')]
        xml = xml.replace('</p:spTree>', shape.replace('id="2"', 'id="3"') + '</p:spTree>')
    result = subprocess.run([sys.executable, str(PLUGIN / "scripts/morph_helper.py"),
                             "verify", str(deck(tmp_path, [xml]))],
                            capture_output=True, text=True, encoding="utf-8", timeout=30)
    assert result.returncode == code, result.stderr
    assert message in result.stdout


@pytest.mark.parametrize("case, expected", [("valid", 0), ("font", 1), ("size", 1),
                                             ("grid", 1), ("namespace", 1), ("zip", 2),
                                             ("missing", 2), ("no-slides", 1), ("missing-part", 2),
                                             ("missing-slide", 2), ("deflate", 2),
                                             ("encrypted", 2), ("compression", 2),
                                             ("encoding", 2), ("lzma", 2), ("eof", 2)])
def test_cli_exit_codes(tmp_path, case, expected):
    path = deck(tmp_path, [] if case == "no-slides" else None)
    if case == "font":
        path = deck(tmp_path, [slide(props=properties(font="Aptos"))])
    elif case == "size":
        path = deck(tmp_path, [slide(props=properties(size="1399"))])
    elif case == "grid":
        path = deck(tmp_path, [slide(), slide(x="648001")])
    elif case == "namespace":
        path = deck(tmp_path, [slide().replace(f'xmlns:a="{A}"', '')])
    elif case == "zip":
        path.write_bytes(b"not a zip")
    elif case == "missing":
        path = tmp_path / "missing.pptx"
    elif case == "missing-part":
        with zipfile.ZipFile(path, "w") as archive:
            archive.writestr("placeholder.xml", "<root/>")
    elif case == "missing-slide":
        with zipfile.ZipFile(path) as archive:
            parts = {name: archive.read(name) for name in archive.namelist()
                     if name != "ppt/slides/slide2.xml"}
        with zipfile.ZipFile(path, "w") as archive:
            for name, data in parts.items():
                archive.writestr(name, data)
    elif case == "encoding":
        path = deck(tmp_path, extra={
            'ppt/theme/theme1.xml': '<?xml version="1.0" encoding="unknown-encoding"?><root/>',
        })
    elif case in {"deflate", "encrypted", "compression", "lzma", "eof"}:
        # Exercise actual ZIP reader failures, rather than mocking check_pptx.
        compression = {"lzma": zipfile.ZIP_LZMA, "eof": zipfile.ZIP_BZIP2}.get(case, zipfile.ZIP_DEFLATED)
        with zipfile.ZipFile(path, "w", compression=compression) as archive:
            archive.writestr("ppt/presentation.xml", "<root/>" * 100)
        data = bytearray(path.read_bytes())
        central = data.index(b"PK\x01\x02")
        name_len, extra_len = struct.unpack_from('<HH', data, 26)
        start = 30 + name_len + extra_len
        if case == "deflate":
            data[start] = 7  # Reserved DEFLATE block type.
        elif case == "lzma":
            props_size = struct.unpack_from('<H', data, start + 2)[0]
            data[start + 4 + props_size] = 255  # Invalid LZMA stream after valid properties.
        elif case == "eof":
            # Retain a valid central directory but truncate the compressed entry.
            struct.pack_into('<I', data, 18, 1)
            struct.pack_into('<I', data, central + 20, 1)
        elif case == "encrypted":
            struct.pack_into('<H', data, 6, 1)
            struct.pack_into('<H', data, central + 8, 1)
        else:
            struct.pack_into('<H', data, 8, 99)
            struct.pack_into('<H', data, central + 10, 99)
        path.write_bytes(data)
    result = subprocess.run([sys.executable, str(PLUGIN / "scripts/ooxml_check.py"), str(path)],
                            capture_output=True, text=True, encoding="utf-8", timeout=30)
    assert result.returncode == expected, result.stderr
    assert "Traceback" not in result.stderr
    if expected == 0:
        assert result.stdout == "OK: OOXML design checks passed\n"
        assert result.stderr == ""
    else:
        assert "ERROR" in result.stderr
    if expected == 2:
        assert result.stderr.startswith("ERROR [package]:")


@pytest.mark.parametrize("error", [EOFError('truncated entry'), lzma.LZMAError('corrupt stream'),
                                  LookupError('unknown encoding')])
def test_read_failures_are_package_errors(checker, monkeypatch, capsys, error):
    def fail(*args, **kwargs):
        raise error

    monkeypatch.setattr(checker, 'check_pptx', fail)
    monkeypatch.setattr(sys, 'argv', ['ooxml_check.py', 'sample.pptx'])
    assert checker.main() == 2
    captured = capsys.readouterr()
    assert captured.out == ''
    assert captured.err == f'ERROR [package]: {error}\n'


@pytest.mark.parametrize("part, root", [('ppt/charts/chart1.xml', 'chartSpace'),
                                      ('ppt/diagrams/data1.xml', 'dataModel')])
@pytest.mark.parametrize("broken_namespace", [False, True])
def test_external_text_parts_report_coverage_limits(checker, tmp_path, part, root, broken_namespace):
    xml = (f'<ext:{root} xmlns:ext="urn:external-text" xmlns:a="{A}" xmlns:mc="{MC}"'
           + (' mc:Ignorable="missing"' if broken_namespace else '')
           + f'><a:txBody><a:bodyPr/><a:p><a:r><a:rPr {properties(size="700", font="Aptos")}'
           f'</a:rPr><a:t>External label</a:t></a:r></a:p></a:txBody></ext:{root}>')
    path = deck(tmp_path, extra={part: xml})
    warnings = []
    issues = checker.check_pptx(path, warnings=warnings)
    assert len(warnings) == 1 and part in warnings[0] and '[coverage]' in warnings[0]
    assert len(issues) == int(broken_namespace)
    assert all('[namespace]' in issue for issue in issues)
    result = subprocess.run(
        [sys.executable, str(PLUGIN / 'scripts/ooxml_check.py'), str(path)],
        capture_output=True, text=True, encoding='utf-8', timeout=30,
    )
    assert result.returncode == int(broken_namespace), result.stderr
    assert f'WARN {part}: [coverage]' in result.stderr
    assert 'font and size checks do not inspect chart/SmartArt parts' in result.stderr
    if broken_namespace:
        assert '[namespace]' in result.stderr and result.stdout == ''
    else:
        assert result.stdout == 'OK: OOXML design checks passed\n'
