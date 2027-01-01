"""architecture-diagram の構成テンプレートと check-drawio.py の検査。

リポジトリ内のファイルだけを読み、外部コマンドもネットワークも使わない。
文字や線の重なりとアイコンの描画は検出できない。PNG を書き出して目で確認する。
"""

from itertools import combinations
from pathlib import Path
import importlib.util
import re
import xml.etree.ElementTree as ET

import pytest


ROOT = Path(__file__).resolve().parents[1]
PLUGIN = ROOT / "plugins" / "architecture-diagram"
PATTERNS = PLUGIN / "assets" / "patterns"

PROFILES = {
    "aws-3tier.drawio": "aws-3tier",
    "aws-multi-az.drawio": "aws",
    "azure-zone-redundant.drawio": "azure",
    "hybrid-expressroute-vpn.drawio": "hybrid",
}

# aws-3tier.drawio から作った見本。テンプレートと同じ配置の規約で検査する(PATTERNS からの相対パス)
SAMPLE_3TIER = "../../samples/aws-3tier-reservation.drawio"
THREE_TIER = ["aws-3tier.drawio", SAMPLE_3TIER]
LAYOUTS = [*PROFILES, SAMPLE_3TIER]

INSIDE_3TIER = {
    "aws-cloud": ["region"],
    "region": ["vpc", "waf"],
    "vpc": ["az-a", "az-c"],
    "az-a": ["subnet-public-a", "subnet-app-a", "subnet-db-a"],
    "az-c": ["subnet-public-c", "subnet-app-c", "subnet-db-c"],
    "subnet-public-a": ["nat-a", "sg-alb-a"],
    "subnet-public-c": ["nat-c", "sg-alb-c"],
    "subnet-app-a": ["sg-app-a"],
    "subnet-app-c": ["sg-app-c"],
    "subnet-db-a": ["sg-db-a"],
    "subnet-db-c": ["sg-db-c"],
    "sg-alb-a": ["alb-a"],
    "sg-alb-c": ["alb-c"],
    "sg-app-a": ["app-a"],
    "sg-app-c": ["app-c"],
    "sg-db-a": ["rds-primary"],
    "sg-db-c": ["rds-standby"],
}
OUTSIDE_3TIER = {
    "aws-cloud": ["users"],
    "vpc": ["waf"],
    "az-a": ["az-c"],
}

# 外側の枠 → 直接の子で、枠の中に収まる要素
INSIDE = {
    "aws-3tier.drawio": INSIDE_3TIER,
    SAMPLE_3TIER: {**INSIDE_3TIER, "region": ["vpc", "waf", "s3-logs"]},
    "aws-multi-az.drawio": {
        "aws-cloud": ["region"],
        "region": ["vpc", "waf", "sqs"],
        "vpc": ["az-a", "az-c", "alb"],
        "az-a": ["subnet-public-a", "subnet-app-a", "subnet-db-a"],
        "az-c": ["subnet-public-c", "subnet-app-c", "subnet-db-c"],
        "subnet-public-a": ["nat-a"],
        "subnet-public-c": ["nat-c"],
        "subnet-app-a": ["web-a", "endpoint-sqs-a", "worker-a"],
        "subnet-app-c": ["web-c", "endpoint-sqs-c", "worker-c"],
        "subnet-db-a": ["rds-primary"],
        "subnet-db-c": ["rds-standby"],
        "onprem": ["customer-gateway"],
    },
    "azure-zone-redundant.drawio": {
        "subscription": ["vnet", "waf-policy", "service-bus", "sql-database"],
        "vnet": ["subnet-appgw", "subnet-gateway", "subnet-app", "subnet-pe"],
        "subnet-app": ["zone-1", "zone-2"],
        "zone-1": ["vm-1"],
        "zone-2": ["vm-2"],
        "subnet-appgw": ["app-gateway"],
        "subnet-gateway": ["vpn-gateway"],
        "subnet-pe": ["pe-servicebus", "pe-sql"],
        "onprem": ["vpn-router"],
    },
    "hybrid-expressroute-vpn.drawio": {
        "subscription": ["vnet", "waf-policy", "service-bus", "sql-database"],
        "vnet": ["subnet-appgw", "subnet-gateway", "subnet-app", "subnet-pe"],
        "subnet-app": ["zone-1", "zone-2"],
        "zone-1": ["vm-1"],
        "zone-2": ["vm-2"],
        "subnet-appgw": ["app-gateway"],
        "subnet-gateway": ["gw-er", "gw-vpn"],
        "subnet-pe": ["pe-servicebus", "pe-sql"],
        "onprem": ["core-system", "router-er", "router-vpn"],
    },
}

# 枠と、その枠にかかってはならない要素
OUTSIDE = {
    "aws-3tier.drawio": OUTSIDE_3TIER,
    SAMPLE_3TIER: {**OUTSIDE_3TIER, "vpc": ["waf", "s3-logs"]},
    "aws-multi-az.drawio": {
        "aws-cloud": ["users", "onprem"],
        "vpc": ["waf", "sqs"],
        "az-a": ["alb"],
        "az-c": ["alb"],
    },
    "azure-zone-redundant.drawio": {
        "subscription": ["users", "onprem"],
        "vnet": ["waf-policy", "service-bus", "sql-database"],
    },
    "hybrid-expressroute-vpn.drawio": {
        "subscription": ["users", "onprem", "er-circuit"],
        "vnet": ["waf-policy", "service-bus", "sql-database"],
        "onprem": ["er-circuit"],
    },
}

# 1 つのゾーンか回線が止まっても、入口から行き先まで届く: (止める要素, 入口, 行き先)
SURVIVES = [
    *((name, down, "users", "rds-primary") for name in THREE_TIER
      for down in ({"alb-a", "app-a", "nat-a"}, {"alb-c", "app-c", "nat-c", "rds-standby"})),
    ("aws-multi-az.drawio", {"web-c", "endpoint-sqs-c", "worker-c", "nat-c", "rds-standby"},
     "users", "rds-primary"),
    ("aws-multi-az.drawio", {"web-a", "endpoint-sqs-a", "worker-a", "nat-a"}, "users", "rds-primary"),
    ("aws-multi-az.drawio", {"web-a", "endpoint-sqs-a", "worker-a", "nat-a"}, "users", "sqs"),
    ("aws-multi-az.drawio", {"web-a", "endpoint-sqs-a", "worker-a", "nat-a"},
     "users", "customer-gateway"),
    ("azure-zone-redundant.drawio", {"vm-1"}, "users", "sql-database"),
    ("azure-zone-redundant.drawio", {"vm-2"}, "users", "sql-database"),
    ("azure-zone-redundant.drawio", {"vm-1"}, "users", "service-bus"),
    ("azure-zone-redundant.drawio", {"vm-2"}, "users", "service-bus"),
    ("hybrid-expressroute-vpn.drawio", {"er-circuit"}, "vm-1", "core-system"),
    ("hybrid-expressroute-vpn.drawio", {"er-circuit"}, "vm-2", "core-system"),
    ("hybrid-expressroute-vpn.drawio", {"gw-vpn"}, "vm-1", "core-system"),
    ("hybrid-expressroute-vpn.drawio", {"gw-vpn"}, "vm-2", "core-system"),
]


def load_checker():
    path = PLUGIN / "scripts" / "check-drawio.py"
    spec = importlib.util.spec_from_file_location("check_drawio", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


checker = load_checker()


def cells_of(name):
    root = ET.parse(PATTERNS / name).getroot()
    return {cell.get("id"): cell for cell in root.iter("mxCell")}


def boxes_of(cells):
    """図形の id → ページ上の位置 (左, 上, 右, 下)。"""
    return {i: checker.absolute_box(c, cells) for i, c in cells.items() if c.get("vertex") == "1"}


def edges_of(cells):
    return {i: c for i, c in cells.items() if c.get("edge") == "1"}


def contains(outer, inner):
    return (outer[0] <= inner[0] and outer[1] <= inner[1]
            and outer[2] >= inner[2] and outer[3] >= inner[3])


def overlaps(a, b):
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def is_icon(cell):
    style = cell.get("style", "")
    return cell.get("vertex") == "1" and "mxgraph.aws4.group;" not in style and (
        "shape=mxgraph." in style or "image=img/lib/azure2/" in style)


def test_every_pattern_is_covered():
    assert {p.name for p in PATTERNS.glob("*.drawio")} == set(PROFILES)


@pytest.mark.parametrize("name, profile", PROFILES.items())
def test_pattern_passes_checker(name, profile):
    assert checker.check_file(PATTERNS / name, profile) == []


@pytest.mark.parametrize("name", ["aws-web.drawio", "azure-internal.drawio"])
def test_existing_samples_pass_checker(name):
    assert checker.check_file(PLUGIN / "samples" / name) == []


def test_3tier_sample_passes_checker():
    assert checker.check_file(PATTERNS / SAMPLE_3TIER, "aws-3tier") == []


@pytest.mark.parametrize("name", LAYOUTS)
def test_elements_are_inside_their_boundary(name):
    cells = cells_of(name)
    boxes = boxes_of(cells)
    for outer, inners in INSIDE[name].items():
        assert checker.parse_style(cells[outer].get("style")).get("container") == "1", outer
        for inner in inners:
            assert cells[inner].get("parent") == outer, f"{inner} が {outer} の子でない"
            assert contains(boxes[outer], boxes[inner]), f"{inner} が {outer} の中にない"


@pytest.mark.parametrize("name", LAYOUTS)
def test_labels_and_legend_items_move_with_their_owner(name):
    cells = cells_of(name)
    for cell_id, cell in cells.items():
        owner = cells.get(cell_id.removesuffix("-label"))
        if cell_id.endswith("-label") and owner is not None:
            assert cell.get("parent") == owner.get("parent"), f"{cell_id} の枠がアイコンと違う"
        if cell_id.startswith("legend-"):
            assert cell.get("parent") == "legend", f"{cell_id} が凡例の子でない"


@pytest.mark.parametrize("name", LAYOUTS)
def test_edges_belong_to_nearest_common_boundary(name):
    """線の親が両端に共通する最も内側の枠なら、枠を動かしたとき経由点も動く。"""
    cells = cells_of(name)
    for edge_id, edge in edges_of(cells).items():
        source, target = (checker.ancestors(cells[edge.get(end)], cells) for end in ("source", "target"))
        assert edge.get("parent") == next(i for i in source if i in target), edge_id


@pytest.mark.parametrize("name", LAYOUTS)
def test_elements_are_outside_foreign_boundary(name):
    boxes = boxes_of(cells_of(name))
    for frame, others in OUTSIDE[name].items():
        for other in others:
            assert not overlaps(boxes[frame], boxes[other]), f"{other} が {frame} にかかる"


@pytest.mark.parametrize(
    "name, gateways",
    [("aws-multi-az.drawio", ("igw", "vpn-gateway")), *((name, ("igw",)) for name in THREE_TIER)],
)
def test_aws_gateways_sit_on_vpc_border(name, gateways):
    cells = cells_of(name)
    boxes = boxes_of(cells)
    for gateway in gateways:
        x1, _, x2, _ = boxes[gateway]
        assert (x1 + x2) / 2 == boxes["vpc"][0]
        assert cells[gateway].get("parent") == "vpc"


@pytest.mark.parametrize("name", THREE_TIER)
def test_3tier_connections(name):
    """入口から DB までの線がそろい、アプリ層と DB へ入る線が前の層からだけになっている。"""
    links = {(e.get("source"), e.get("target")) for e in edges_of(cells_of(name)).values()}
    assert {
        ("users", "igw"), ("igw", "alb-a"), ("igw", "alb-c"), ("rds-primary", "rds-standby"),
        ("app-a", "nat-a"), ("app-c", "nat-c"), ("nat-a", "igw"), ("nat-c", "igw"),
    } <= links

    def sources(target):
        return {s for s, t in links if t == target}

    assert sources("app-a") == {"alb-a"}
    assert sources("app-c") == {"alb-c"}
    assert sources("rds-primary") == {"app-a", "app-c"}
    assert sources("rds-standby") == {"rds-primary"}


@pytest.mark.parametrize("name", THREE_TIER)
def test_3tier_security_groups_allow_only_the_previous_tier(name):
    """許可の記載が線の始点のセキュリティグループとポートに一致し、同じ名前の枠は同じ内容になっている。"""
    cells = cells_of(name)
    groups = {i: c.get("value").split("\n", 1) for i, c in cells.items() if i.startswith("sg-")}
    rules = {}
    for group, rule in groups.values():
        assert rules.setdefault(group, rule) == rule, f"{group} の許可が枠によって違う"
    assert set(rules) == {"sg-alb", "sg-app", "sg-db"}
    assert "TCP 443" in rules["sg-alb"]

    for edge_id in ("edge-alb-app-a", "edge-alb-app-c", "edge-app-a-rds", "edge-app-c-rds"):
        edge = cells[edge_id]
        source, target = (groups[cells[edge.get(end)].get("parent")][0] for end in ("source", "target"))
        assert rules[target] == f"許可: {source} から {edge.get('value')}", edge_id
    for edge_id in ("edge-igw-alb-a", "edge-igw-alb-c"):
        assert rules["sg-alb"].endswith(f"から {cells[edge_id].get('value')}"), edge_id


@pytest.mark.parametrize("name", THREE_TIER)
def test_3tier_every_edge_is_labeled(name):
    """どちらの AZ の線にもラベルがあり、外向き通信はアプリ層から出口まで同じラベルになっている。"""
    edges = edges_of(cells_of(name))
    assert [i for i, e in edges.items() if not e.get("value")] == []
    for edge_id in ("edge-app-a-nat", "edge-app-c-nat", "edge-nat-a-igw", "edge-nat-c-igw"):
        assert edges[edge_id].get("value") == "外向き通信", edge_id


@pytest.mark.parametrize("name", THREE_TIER)
def test_3tier_subnets_and_security_groups_are_distinguishable(name):
    """鍵の印と「サブネット」の表記はサブネットの枠だけに付き、枠の色は凡例の見本と一致する。"""
    cells = cells_of(name)
    styles = {i: checker.parse_style(c.get("style", "")) for i, c in cells.items()}
    for cell_id, style in styles.items():
        if cell_id.startswith("subnet-"):
            kind = "public" if cell_id.startswith("subnet-public-") else "private"
            # 名前は security_group だが、draw.io でサブネットの枠に付く鍵の印
            assert style["grIcon"] == "mxgraph.aws4.group_security_group", cell_id
            assert cells[cell_id].get("value").split("\n")[0].endswith(" サブネット"), cell_id
        elif cell_id.startswith("sg-"):
            kind = "sg"
            assert "grIcon" not in style, cell_id
            assert "サブネット" not in cells[cell_id].get("value"), cell_id
        else:
            continue
        assert style["strokeColor"] == styles[f"legend-frame-{kind}"]["strokeColor"], cell_id
    colors = {styles[f"legend-frame-{kind}"]["strokeColor"] for kind in ("public", "private", "sg")}
    assert len(colors) == 3
    for kind, word in (("public", "パブリックサブネット"), ("private", "プライベートサブネット"),
                       ("sg", "セキュリティグループ")):
        assert word in cells[f"legend-text-{kind}"].get("value")


def test_aws_queue_is_reached_only_through_vpc_endpoints():
    links = [
        {edge.get("source"), edge.get("target")}
        for edge in edges_of(cells_of("aws-multi-az.drawio")).values()
    ]
    peers = set().union(*(link - {"sqs"} for link in links if "sqs" in link))
    assert peers == {"endpoint-sqs-a", "endpoint-sqs-c"}


@pytest.mark.parametrize(
    "name, waf, targets",
    [
        *((name, "waf", ["alb-a", "alb-c"]) for name in THREE_TIER),
        ("aws-multi-az.drawio", "waf", ["alb"]),
        ("azure-zone-redundant.drawio", "waf-policy", ["app-gateway"]),
        ("hybrid-expressroute-vpn.drawio", "waf-policy", ["app-gateway"]),
    ],
)
def test_waf_is_association_not_traffic(name, waf, targets):
    """関連付けの破線が、描いてあるロードバランサーのすべてへ 1 本ずつ出ている。"""
    cells = cells_of(name)
    touching = [e for e in edges_of(cells).values() if waf in (e.get("source"), e.get("target"))]
    assert sorted((e.get("source"), e.get("target")) for e in touching) == [(waf, t) for t in targets]
    for edge in touching:
        assert edge.get("value") == "関連付け"
        assert checker.line_type(edge) == checker.line_type(cells["legend-line-assoc"])
    assert "通信は通らない" in cells["legend-text-assoc"].get("value")


@pytest.mark.parametrize("name", ["aws-multi-az.drawio", *THREE_TIER])
def test_aws_replication_line_joins_icon_centers(name):
    cells = cells_of(name)
    boxes = boxes_of(cells)
    style = checker.parse_style(cells["edge-rds-replication"].get("style"))
    assert (style["exitX"], style["entryX"]) == ("0.5", "0.5")
    assert boxes["rds-primary"][0] == boxes["rds-standby"][0]


@pytest.mark.parametrize("name", THREE_TIER)
def test_3tier_replication_runs_down_from_primary_to_standby(name):
    style = checker.parse_style(cells_of(name)["edge-rds-replication"].get("style"))
    assert (style["exitY"], style["entryY"]) == ("1", "0")


@pytest.mark.parametrize("name", THREE_TIER)
def test_3tier_zones_have_the_same_layout(name):
    """枠とアイコンの位置と大きさが 2 つの AZ で同じになっている。"""
    cells = cells_of(name)

    def geometry(cell_id):
        return dict(cells[cell_id].find("mxGeometry").attrib)

    pairs = [(i, i[:-2] + "-c") for i in cells
             if i.endswith("-a") and i.startswith(("subnet-", "sg-", "alb-", "nat-", "app-"))]
    assert len(pairs) == 9
    for a, c in [*pairs, ("rds-primary", "rds-standby")]:
        assert geometry(a) == geometry(c), f"{a} と {c} の配置が違う"


@pytest.mark.parametrize("name", LAYOUTS)
def test_note_and_legend_are_on_separate_rows(name):
    boxes = boxes_of(cells_of(name))
    frames = [boxes[i] for i in INSIDE[name]]
    assert boxes["note"][3] <= boxes["legend"][1]
    for row in ("note", "legend"):
        assert not any(overlaps(boxes[row], frame) for frame in frames), f"{row} が枠にかかる"


@pytest.mark.parametrize("name", LAYOUTS)
def test_icons_and_labels_do_not_overlap(name):
    cells = cells_of(name)
    solid = {i: b for i, b in boxes_of(cells).items() if is_icon(cells[i]) or i.endswith("-label")}
    for (a, box_a), (b, box_b) in combinations(solid.items(), 2):
        assert not overlaps(box_a, box_b), f"{a} と {b} が重なる"


@pytest.mark.parametrize("name", LAYOUTS)
def test_everything_fits_the_page(name):
    page = (0, 0, 1400, 900)
    for cell_id, position in boxes_of(cells_of(name)).items():
        assert contains(page, position), f"{cell_id} がページからはみ出す"


@pytest.mark.parametrize("name, down, start, goal", SURVIVES)
def test_path_survives_failure(name, down, start, goal):
    cells = cells_of(name)
    assert down | {start, goal} <= set(cells)
    links = [(c.get("source"), c.get("target")) for c in cells.values() if c.get("edge") == "1"]
    reached, queue = {start}, [start]
    while queue:
        here = queue.pop()
        for source, target in links:
            if source == here and target not in reached | down:
                reached.add(target)
                queue.append(target)
    assert goal in reached


# ---- check-drawio.py が誤りを見つけること ----


def broken(tmp_path, name, old, new):
    text = (PATTERNS / name).read_text(encoding="utf-8")
    assert old in text
    path = tmp_path / "broken.drawio"
    path.write_text(text.replace(old, new), encoding="utf-8")
    return path


@pytest.mark.parametrize(
    "old, new, message",
    [
        ("</mxfile>", "", "XML として読めない"),
        ('target="alb"', 'target="no-such-id"', "target no-such-id がない"),
        ('<mxCell id="waf" ', '<mxCell id="alb" ', "id が重複している: alb"),
        ('style="fontFamily=IPAPGothic;text;', 'style="text;', "fontFamily がない"),
        ('style="fontFamily=IPAPGothic;text;', 'style="fontFamily=Arial;text;', "フォントが混在"),
        ('value="凡例"', 'value=""', "凡例がない"),
        ("line;html=1;strokeWidth=2;", "line;html=1;strokeWidth=3;", "凡例に見本のない線種"),
        ("resIcon=mxgraph.aws4.sqs;", "resIcon=mxgraph.aws4.sns;", "キューが足りない"),
        ("resIcon=mxgraph.aws4.waf;", "resIcon=mxgraph.aws4.shield;", "WAFが足りない"),
        ('value="AZ ap-northeast-1c"', 'value=""', "可用性ゾーンが足りない"),
    ],
)
def test_checker_reports_problem(tmp_path, old, new, message):
    problems = checker.check_file(broken(tmp_path, "aws-multi-az.drawio", old, new), "aws")
    assert any(message in p for p in problems), problems


@pytest.mark.parametrize(
    "old, new, message",
    [
        ("mxgraph.aws4.group_vpc2;", "mxgraph.aws4.group_region;", "VPCが足りない"),
        ("strokeColor=#7AA116;", "strokeColor=#00A4A6;", "パブリックサブネットが足りない"),
        ("group_security_group;strokeColor=#00A4A6;", "group_security_group;strokeColor=#7AA116;",
         "プライベートサブネットが足りない"),
        ("mxgraph.aws4.application_load_balancer;", "mxgraph.aws4.nat_gateway;", "ALBが足りない"),
        ("mxgraph.aws4.ecs_task;", "mxgraph.aws4.lambda_function;", "アプリ層が足りない"),
        ("mxgraph.aws4.rds_instance;", "mxgraph.aws4.table;", "RDSが足りない"),
        ('value="sg-', 'value="', "セキュリティグループが足りない"),
        ('source="alb-', 'source="nat-', "ALBからアプリ層への線がない"),
        ('target="rds-primary"', 'target="nat-a"', "アプリ層からRDSへの線がない"),
    ],
)
def test_checker_reports_3tier_problem(tmp_path, old, new, message):
    problems = checker.check_file(broken(tmp_path, "aws-3tier.drawio", old, new), "aws-3tier")
    assert any(message in p for p in problems), problems


def test_checker_reports_element_not_parented_to_its_frame(tmp_path):
    # ページ上は app-private-a の枠の中だが、parent は "1" のまま
    extra = (
        '<mxCell id="extra" parent="1" style="fontFamily=IPAPGothic;text;" value="" vertex="1">'
        '<mxGeometry x="720" y="455" width="10" height="10" as="geometry" /></mxCell></root>'
    )
    path = broken(tmp_path, "aws-multi-az.drawio", "</root>", extra)
    problems = checker.check_file(path)
    assert len(problems) == 1 and "extra: 枠 subnet-app-a の中にある" in problems[0]


def test_checker_survives_parent_cycle(tmp_path):
    path = broken(tmp_path, "aws-multi-az.drawio", 'id="region" parent="aws-cloud"', 'id="region" parent="vpc"')
    assert isinstance(checker.check_file(path), list)


def test_checker_requires_onprem_for_hybrid(tmp_path):
    path = broken(tmp_path, "hybrid-expressroute-vpn.drawio", 'value="オンプレミス ', 'value="本社 ')
    assert any("オンプレミスの枠が足りない" in p for p in checker.check_file(path, "hybrid"))


def test_checker_reports_compressed_diagram(tmp_path):
    path = tmp_path / "compressed.drawio"
    path.write_text('<mxfile><diagram name="p">7Vpbc6M2FP41</diagram></mxfile>', encoding="utf-8")
    assert any("圧縮保存" in p for p in checker.check_file(path))


def test_checker_exit_codes(tmp_path, capsys):
    good = str(PATTERNS / "aws-multi-az.drawio")
    assert checker.main(["--profile", "aws", good]) == 0
    assert checker.main([good, str(tmp_path / "missing.drawio")]) == 1
    out = capsys.readouterr().out
    assert f"OK {good}" in out and "NG " in out


# ---- 文書との整合 ----


@pytest.mark.parametrize("name", PROFILES)
def test_patterns_are_documented(name):
    for doc in ("SKILL.md", "README.md", "references/patterns.md"):
        assert name in (PLUGIN / doc).read_text(encoding="utf-8"), f"{doc} に {name} がない"


def test_3tier_sample_is_documented():
    assert Path(SAMPLE_3TIER).name in (PLUGIN / "README.md").read_text(encoding="utf-8")


def test_skill_file_references_exist():
    text = (PLUGIN / "SKILL.md").read_text(encoding="utf-8")
    paths = re.findall(r"\$\{CLAUDE_SKILL_DIR\}/([A-Za-z0-9_./-]+)", text)
    assert paths
    for rel in paths:
        assert (PLUGIN / rel).exists(), f"SKILL.md が参照する {rel} がない"


def test_skill_has_pattern_sections():
    text = (PLUGIN / "SKILL.md").read_text(encoding="utf-8")
    for heading in ("## テンプレートの選択", "## 配置・凡例・命名の規約", "## セキュリティと可用性の確認"):
        assert heading in text
