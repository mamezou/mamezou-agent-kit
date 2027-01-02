"""architecture-diagram の構成テンプレートと check-drawio.py の検査。

リポジトリ内のファイルだけを読み、外部コマンドもネットワークも使わない。
文字や線の重なりとアイコンの描画は検出できない。PNG を書き出して目で確認する。
"""

from itertools import combinations
from pathlib import Path
import importlib.util
import ipaddress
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
    "azure-hub-spoke.drawio": "azure-hub-spoke",
    "hybrid-onprem-azure.drawio": "hybrid-onprem-azure",
}

# aws-3tier.drawio から作った見本。テンプレートと同じ配置の規約で検査する(PATTERNS からの相対パス)
SAMPLE_3TIER = "../../samples/aws-3tier-reservation.drawio"
THREE_TIER = ["aws-3tier.drawio", SAMPLE_3TIER]

# Azure の 2 構成のテンプレートと、それぞれに架空の会社の要件を記入した見本
SAMPLE_HUB = "../../samples/azure-hub-spoke-ec.drawio"
SAMPLE_ONPREM = "../../samples/hybrid-onprem-azure-factory.drawio"
HUB_SPOKE = ["azure-hub-spoke.drawio", SAMPLE_HUB]
ONPREM_AZURE = ["hybrid-onprem-azure.drawio", SAMPLE_ONPREM]
LAYOUTS = [*PROFILES, SAMPLE_3TIER, SAMPLE_HUB, SAMPLE_ONPREM]

INSIDE_HUB = {
    "subscription": ["rg-hub", "rg-spoke-1", "rg-spoke-2", "log-analytics", "monitor"],
    "rg-hub": ["vnet-hub", "waf-policy"],
    "rg-spoke-1": ["vnet-spoke-1", "paas-spoke-1"],
    "rg-spoke-2": ["vnet-spoke-2"],
    "paas-spoke-1": ["app-service", "sql-database"],
    "vnet-hub": ["subnet-appgw", "subnet-firewall", "subnet-bastion"],
    "vnet-spoke-1": ["subnet-pe", "subnet-integration"],
    "vnet-spoke-2": ["subnet-batch"],
    "subnet-appgw": ["app-gateway"],
    "subnet-firewall": ["firewall"],
    "subnet-bastion": ["bastion"],
    "subnet-pe": ["pe-web", "pe-sql"],
    "subnet-batch": ["vm-batch"],
}
INSIDE_ONPREM = {
    "onprem": ["segment-server", "segment-client", "core-switch", "router-er", "router-vpn"],
    "segment-server": ["entra-connect", "dc-onprem", "file-server"],
    "segment-client": ["client-pc"],
    "subscription": ["vnet", "dns-zone", "backup-vault"],
    "vnet": ["subnet-gateway", "subnet-dns", "subnet-identity", "subnet-app", "subnet-pe"],
    "subnet-gateway": ["gw-er", "gw-vpn"],
    "subnet-dns": ["dns-resolver"],
    "subnet-identity": ["dc-azure"],
    "subnet-app": ["vm-app"],
    "subnet-pe": ["pe-backup"],
}
PAAS_HUB = ["waf-policy", "app-service", "sql-database", "log-analytics", "monitor"]
OUTSIDE_HUB = {
    "subscription": ["users", "external-api", "admin"],
    "rg-hub": ["rg-spoke-1", "rg-spoke-2", "log-analytics", "monitor"],
    "rg-spoke-1": ["rg-spoke-2", "waf-policy", "log-analytics", "monitor"],
    "rg-spoke-2": ["log-analytics", "monitor"],
    "vnet-hub": ["vnet-spoke-1", "vnet-spoke-2", *PAAS_HUB],
    "vnet-spoke-1": ["vnet-spoke-2", *PAAS_HUB],
    "vnet-spoke-2": PAAS_HUB,
}
OUTSIDE_ONPREM = {
    "subscription": ["onprem", "er-circuit", "entra-id"],
    "onprem": ["er-circuit", "entra-id"],
    "vnet": ["dns-zone", "backup-vault"],
}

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
    **{name: INSIDE_HUB for name in HUB_SPOKE},
    **{name: INSIDE_ONPREM for name in ONPREM_AZURE},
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
    **{name: OUTSIDE_HUB for name in HUB_SPOKE},
    **{name: OUTSIDE_ONPREM for name in ONPREM_AZURE},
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
        *((name, "waf-policy", ["app-gateway"]) for name in HUB_SPOKE),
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


# ---- Azure ハブ&スポーク構成とオンプレミス連携構成 ----


def links_of(cells):
    return {(e.get("source"), e.get("target")) for e in edges_of(cells).values()}


def reachable(links, start, down=frozenset()):
    reached, queue = {start}, [start]
    while queue:
        here = queue.pop()
        for source, target in links:
            if source == here and target not in reached | set(down):
                reached.add(target)
                queue.append(target)
    return reached


def networks_of(cells, prefixes):
    """枠のラベルにある CIDR を返す。範囲の書き方が正しくなければ ValueError になる。"""
    return {
        i: ipaddress.ip_network(re.search(r"\d+\.\d+\.\d+\.\d+/\d+", c.get("value")).group())
        for i, c in cells.items() if i.startswith(prefixes) and not i.endswith("-icon")
    }


@pytest.mark.parametrize(
    "name, profile", [(SAMPLE_HUB, "azure-hub-spoke"), (SAMPLE_ONPREM, "hybrid-onprem-azure")])
def test_azure_samples_pass_checker(name, profile):
    assert checker.check_file(PATTERNS / name, profile) == []


@pytest.mark.parametrize("name, template", [(s, t) for t, s in (HUB_SPOKE, ONPREM_AZURE)])
def test_azure_samples_are_filled_in(name, template):
    """未記入の印がなく、テンプレートの例の CIDR が残っていない。"""
    sample, base = cells_of(name), cells_of(template)
    text = "\n".join(c.get("value", "") for c in sample.values())
    assert not re.search(r"(?i)TODO|TBD|FIXME|XXX|<[^>]+>|\{\{|未定|未記入|要記入|〇〇|○○", text)
    cidr = re.compile(r"\d+\.\d+\.\d+\.\d+/\d+")
    used = set(cidr.findall(text)) - {"0.0.0.0/0"}
    assert used and not used & {c for cell in base.values() for c in cidr.findall(cell.get("value", ""))}
    assert set(base) == set(sample)


@pytest.mark.parametrize("name", [*HUB_SPOKE, *ONPREM_AZURE])
def test_azure_cidrs_are_nested_and_disjoint(name):
    cells = cells_of(name)
    networks = networks_of(cells, ("vnet", "onprem", "subnet-", "segment-"))
    for cell_id, network in networks.items():
        parent = cells[cell_id].get("parent")
        if parent in networks:
            assert network.subnet_of(networks[parent]), f"{cell_id} が {parent} の範囲にない"
    for a, b in combinations(networks, 2):
        if cells[a].get("parent") == cells[b].get("parent") or not {a, b} & {
                cells[a].get("parent"), cells[b].get("parent")}:
            assert not networks[a].overlaps(networks[b]), f"{a} と {b} の範囲が重なる"


@pytest.mark.parametrize("name", HUB_SPOKE)
def test_hub_spoke_connections(name):
    links = links_of(cells_of(name))
    assert {("vnet-hub", "vnet-spoke-1"), ("vnet-hub", "vnet-spoke-2")} <= links
    assert not {("vnet-spoke-1", "vnet-spoke-2"), ("vnet-spoke-2", "vnet-spoke-1")} & links

    def sources(target):
        return {s for s, t in links if t == target}

    assert sources("app-gateway") == {"users", "waf-policy"}
    assert sources("external-api") == {"firewall"}
    assert sources("firewall") == {"app-service", "vm-batch"}
    assert sources("pe-sql") == {"app-service", "firewall"}
    assert sources("sql-database") == {"pe-sql"}
    assert sources("vm-batch") == {"bastion"}
    assert "sql-database" in reachable(links, "users")
    assert "sql-database" in reachable(links, "vm-batch")
    assert sources("log-analytics") == {
        "app-gateway", "firewall", "bastion", "app-service", "sql-database", "vm-batch"}
    assert ("log-analytics", "monitor") in links


@pytest.mark.parametrize("name", HUB_SPOKE)
def test_hub_spoke_only_peering_ends_at_a_frame(name):
    """通信の線は両端がリソースで、枠につながるのは VNet ピアリングだけになっている。"""
    cells = cells_of(name)
    at_frame = {
        edge_id for edge_id, edge in edges_of(cells).items() for end in ("source", "target")
        if checker.parse_style(cells[edge.get(end)].get("style", "")).get("container") == "1"
    }
    assert at_frame == {"edge-hub-spoke-1", "edge-hub-spoke-2"}


@pytest.mark.parametrize("name", HUB_SPOKE)
def test_hub_spoke_egress_passes_the_integration_subnet(name):
    """App Service の送信の線が、どちらも VNet 統合のサブネットの中を横切る。"""
    cells = cells_of(name)
    left, top, right, bottom = boxes_of(cells)["subnet-integration"]
    for edge_id in ("edge-app-pe-sql", "edge-app-firewall"):
        edge = cells[edge_id]
        origin_x, origin_y, *_ = checker.absolute_box(cells[edge.get("parent")], cells)
        points = [(origin_x + float(p.get("x")), origin_y + float(p.get("y"))) for p in edge.iter("mxPoint")]
        assert any(
            y1 == y2 and top < y1 < bottom and min(x1, x2) < right and max(x1, x2) > left
            for (x1, y1), (x2, y2) in zip(points, points[1:])
        ), edge_id


@pytest.mark.parametrize("name", HUB_SPOKE)
def test_hub_spoke_bastion_route_is_consistent_with_default_route(name):
    """既定ルートと、それより優先されるハブ宛てのルートが、VM の横と注記の両方にある。"""
    cells = cells_of(name)
    hub = str(networks_of(cells, ("vnet-hub",))["vnet-hub"])
    route = cells["route-batch"].get("value")
    assert "0.0.0.0/0 → " in route
    assert f"{hub} → ピアリング(優先)" in route
    assert hub in cells["note-route"].get("value")


@pytest.mark.parametrize("name", HUB_SPOKE)
def test_hub_spoke_notes_fit_their_boxes(name):
    """注記が折り返せる設定で、全角の幅で見積もっても枠の 1 行に収まる。"""
    cells = cells_of(name)
    boxes = boxes_of(cells)
    for note in ("note-path", "note-route", "note"):
        style = checker.parse_style(cells[note].get("style"))
        size = float(style["fontSize"])
        left, top, right, bottom = boxes[note]
        width = sum(size if ord(c) > 0xFF else size * 0.6 for c in cells[note].get("value"))
        assert style.get("whiteSpace") == "wrap", note
        assert width <= right - left, f"{note} が 1 行に収まらない"
        assert bottom - top >= size * 1.5, f"{note} の高さが足りない"


@pytest.mark.parametrize("name", HUB_SPOKE)
def test_hub_spoke_paths_are_explained(name):
    """すべての線にラベルがあり、受信と送信、Firewall を通らない管理通信を図の中で見分けられる。"""
    cells = cells_of(name)
    edges = edges_of(cells)
    assert [i for i, e in edges.items() if not e.get("value")] == []

    assert edges["edge-app-log"].get("value") == "アプリの診断ログ"
    assert edges["edge-sql-log"].get("value") == "DB の診断ログ"
    points = [{(p.get("x"), p.get("y")) for p in edges[i].iter("mxPoint")} for i in ("edge-app-log", "edge-sql-log")]
    assert all(points) and not points[0] & points[1], "診断ログの 2 本の線が重なる"

    links = links_of(cells)
    assert {s for s, t in links if t == "app-service"} == {"pe-web"}
    assert {t for s, t in links if s == "app-service"} == {"pe-sql", "firewall", "log-analytics"}
    assert "受信" in edges["edge-pe-web-app"].get("value")
    for edge_id in ("edge-app-pe-sql", "edge-app-firewall"):
        assert "VNet 統合" in edges[edge_id].get("value"), edge_id
    assert "Firewall 非経由" in edges["edge-bastion-vm"].get("value")
    assert "VNet 外" in cells["paas-spoke-1"].get("value")

    for word in ("主経路", "VNet 統合は送信専用"):
        assert word in cells["note-path"].get("value")
    assert "ピアリングで直接届く" in cells["note-route"].get("value")
    boxes = boxes_of(cells)
    rows = ["subscription", "note-path", "note-route", "note", "legend"]
    for upper, lower in zip(rows, rows[1:]):
        assert boxes[upper][3] <= boxes[lower][1], f"{upper} と {lower} が重なる"


@pytest.mark.parametrize("name", ONPREM_AZURE)
@pytest.mark.parametrize("down", [{"er-circuit"}, {"gw-er", "router-er"}, {"gw-vpn", "router-vpn"}])
def test_onprem_reaches_azure_when_one_line_fails(name, down):
    """片方の回線が止まっても、拠点から ID・DNS・業務・バックアップの行き先へ届く。"""
    cells = cells_of(name)
    # ゲートウェイから先の線は GatewaySubnet の枠から出ている
    links = links_of(cells) | {("gw-er", "subnet-gateway"), ("gw-vpn", "subnet-gateway")}
    assert {"dc-azure", "dns-zone"} <= reachable(links, "dc-onprem", down)
    assert "vm-app" in reachable(links, "client-pc", down)
    assert "backup-vault" in reachable(links, "file-server", down)
    both = reachable(links, "dc-onprem", {"gw-er", "gw-vpn"})
    assert "dc-azure" not in both


@pytest.mark.parametrize("name", ONPREM_AZURE)
def test_onprem_line_styles_match_legend(name):
    cells = cells_of(name)
    for kind, edge_ids in {
        "main": ("edge-switch-router-er", "edge-router-er-circuit", "edge-circuit-gw-er"),
        "backup": ("edge-switch-router-vpn", "edge-router-vpn-gw-vpn"),
    }.items():
        for edge_id in edge_ids:
            assert checker.line_type(cells[edge_id]) == checker.line_type(cells[f"legend-line-{kind}"])
    assert ("entra-connect", "entra-id") in links_of(cells)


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


@pytest.mark.parametrize(
    "name, old, new, message",
    [
        ("azure-hub-spoke.drawio", 'value="ハブ VNet', 'value="共通 VNet', "ハブ VNetが足りない"),
        ("azure-hub-spoke.drawio", 'value="スポーク ', 'value="業務 ', "スポーク VNetが足りない"),
        ("azure-hub-spoke.drawio", "networking/Firewalls.svg", "networking/NAT.svg", "Azure Firewallが足りない"),
        ("azure-hub-spoke.drawio", "networking/Bastions.svg", "networking/NAT.svg", "Azure Bastionが足りない"),
        ("azure-hub-spoke.drawio", 'source="vnet-hub" target="vnet-spoke-', 'source="bastion" target="vnet-spoke-',
         "ハブ VNetからスポーク VNetへの線がない"),
        ("azure-hub-spoke.drawio", 'source="app-gateway"', 'source="users"',
         "Application GatewayからPrivate Endpointへの線がない"),
        ("hybrid-onprem-azure.drawio", "identity/Azure_Active_Directory.svg", "identity/Users.svg",
         "ID 連携が足りない"),
        ("hybrid-onprem-azure.drawio", "networking/DNS_", "networking/X_", "DNSが足りない"),
        ("hybrid-onprem-azure.drawio", "storage/Recovery_Services_Vaults.svg", "storage/Storage_Accounts.svg",
         "バックアップが足りない"),
        ("hybrid-onprem-azure.drawio", 'source="router-', 'source="gw-',
         "拠点のルーターからVPN か ExpressRoute の接続先への線がない"),
    ],
)
def test_checker_reports_azure_topology_problem(tmp_path, name, old, new, message):
    problems = checker.check_file(broken(tmp_path, name, old, new), PROFILES[name])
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


@pytest.mark.parametrize("name", [*HUB_SPOKE, *ONPREM_AZURE])
def test_azure_topology_guide_is_reachable(name):
    """SKILL.md と README.md から、ガイド、テンプレート、見本へたどれる。"""
    for doc in ("SKILL.md", "README.md", "references/azure-topology-guide.md"):
        text = (PLUGIN / doc).read_text(encoding="utf-8")
        assert Path(name).name in text, f"{doc} に {name} がない"
        assert doc.startswith("references/") or "references/azure-topology-guide.md" in text


def test_azure_topology_guide_sections_and_ids():
    text = (PLUGIN / "references" / "azure-topology-guide.md").read_text(encoding="utf-8")
    for heading in ("## 構成の選び方", "## 要件別の差し替え", "## 通信経路の読み方", "## セキュリティと可用性の確認"):
        assert heading in text
    ids = set(cells_of("azure-hub-spoke.drawio")) | set(cells_of("hybrid-onprem-azure.drawio"))
    section = text.split("## 必ず差し替える箇所")[1].split("CIDR を決めるときの注意")[0]
    listed = [i for row in section.splitlines() if row.startswith("| ") for i in re.findall(r"`([a-z0-9-]+)`", row)]
    assert listed
    assert [i for i in listed if i not in ids] == []


def test_readme_links_exist():
    text = (PLUGIN / "README.md").read_text(encoding="utf-8")
    for rel in re.findall(r"\]\((?!https?:)([^)#]+)\)", text):
        assert (PLUGIN / rel).exists(), f"README.md のリンク先 {rel} がない"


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
