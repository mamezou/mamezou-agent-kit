#!/usr/bin/env python3
"""draw.io の図を、書き出しの前に検査する。標準ライブラリだけで動き、ネットワークへは接続しない。

使い方: check-drawio.py [--profile <構成>] <図.drawio> [<図.drawio> ...]
<構成> は aws、aws-3tier、azure、azure-hub-spoke、hybrid、hybrid-onprem-azure のどれか

検査すること:
- XML として読め、圧縮保存されていない
- id が重複せず、parent・source・target が実在する id を指す
- 線に relative="1" の mxGeometry がある
- style を持つ要素のすべてに、同じ fontFamily がある
- 線種が 2 つ以上あれば凡例があり、図で使った線種の見本がすべて載っている
- 枠を入れ子にした図では、枠(container=1)の中に描いた要素の parent が、その枠になっている。
  すべての要素が parent="1" の図では検査しない
- --profile を付けると、構成に必要な要素(ネットワーク、サブネット、可用性ゾーン、LB、WAF、DB、
  キュー、接続手段。hybrid はオンプレミスの枠も)がそろっている。
  aws-3tier では、VPC、パブリックとプライベートのサブネット、可用性ゾーン、ALB、アプリ層(ECS か EC2)、
  RDS、セキュリティグループと、ALB → アプリ層 → RDS の線を確かめる。
  azure-hub-spoke では、ハブとスポークの VNet、Azure Firewall、Azure Bastion、Application Gateway、WAF、
  Private Endpoint、DB、監視と、ハブ → スポーク、Application Gateway → Private Endpoint → DB の線を確かめる。
  hybrid-onprem-azure では、オンプレミスの枠、拠点のルーター、VNet、ゲートウェイ、ID 連携、DNS、
  バックアップと、拠点のルーターから回線かゲートウェイへの線を確かめる

検査できないこと: 文字や線の重なり、アイコンの描画、配置の正しさ。PNG を書き出して目で確認する。

終了コード: 0 = 問題なし、1 = 問題あり、2 = 使い方の誤り
"""

import argparse
import re
import sys
import xml.etree.ElementTree as ET

# 要素ごとの (見る属性, 正規表現, 必要な個数)
AWS = {
    "VPC": ("style", r"grIcon=mxgraph\.aws4\.group_vpc", 1),
    "サブネット": ("style", r"grIcon=mxgraph\.aws4\.group_security_group", 2),
    "可用性ゾーン": ("value", r"^(AZ|アベイラビリティーゾーン|可用性ゾーン)", 2),
    "ロードバランサー": (
        "style",
        r"mxgraph\.aws4\.(application_load_balancer|network_load_balancer|elastic_load_balancing);", 1),
    "WAF": ("style", r"mxgraph\.aws4\.waf;", 1),
    "データベース": (
        "style", r"mxgraph\.aws4\.(rds|rds_instance|aurora|aurora_instance|dynamodb|documentdb\w*);", 1),
    "キュー": ("style", r"mxgraph\.aws4\.(sqs|mq);", 1),
    "接続手段": (
        "style",
        r"mxgraph\.aws4\.(vpn_gateway|vpn_connection|site_to_site_vpn|direct_connect|transit_gateway);", 1),
}
# サブネットの種類は、AWS 公式のグループ色(パブリック #7AA116、プライベート #00A4A6)で見分ける
AWS_3TIER = {
    "VPC": AWS["VPC"],
    "パブリックサブネット": (
        "style", r"(?=.*grIcon=mxgraph\.aws4\.group_security_group;)(?=.*strokeColor=#7AA116;)", 2),
    "プライベートサブネット": (
        "style", r"(?=.*grIcon=mxgraph\.aws4\.group_security_group;)(?=.*strokeColor=#00A4A6;)", 2),
    "可用性ゾーン": AWS["可用性ゾーン"],
    "ALB": ("style", r"mxgraph\.aws4\.(application_load_balancer|elastic_load_balancing);", 1),
    "アプリ層": (
        "style", r"mxgraph\.aws4\.(ecs|ecs_service|ecs_task|fargate|ec2|instance2|auto_scaling2);", 1),
    "RDS": ("style", r"mxgraph\.aws4\.(rds|rds_instance|aurora|aurora_instance);", 1),
    "セキュリティグループ": ("value", r"(?i)^(sg-|セキュリティグループ|security group)", 3),
}
# aws-3tier で必要な線の (始点, 終点)
AWS_3TIER_LINKS = (("ALB", "アプリ層"), ("アプリ層", "RDS"))
AZURE = {
    "VNet": ("style", r"azure2/networking/Virtual_Networks\.svg", 1),
    "サブネット": ("value", r"サブネット|Subnet", 2),
    "可用性ゾーン": ("value", r"^可用性ゾーン", 2),
    "ロードバランサー": (
        "style", r"azure2/networking/(Application_Gateways|Load_Balancers|Front_Doors)\.svg", 1),
    "WAF": ("style", r"azure2/networking/Web_Application_Firewall_Policies_WAF\.svg", 1),
    "データベース": ("style", r"azure2/databases/(SQL_|Azure_Database_|Azure_Cosmos_DB)", 1),
    "キュー": ("style", r"azure2/(integration/Service_Bus|general/Storage_Queue)\.svg", 1),
    "接続手段": (
        "style", r"azure2/networking/(Virtual_Network_Gateways|ExpressRoute_Circuits)\.svg", 1),
}
ONPREM = {"オンプレミスの枠": ("value", r"^(オンプレミス|拠点|データセンター|事務所)", 1)}
# VNet の枠は名称で見分ける。テンプレートの「ハブ VNet …」と、実名の「vnet-hub…」のどちらでもよい
AZURE_HUB_SPOKE = {
    "ハブ VNet": ("value", r"(?i)^(ハブ VNet|vnet-hub)", 1),
    "スポーク VNet": ("value", r"(?i)^(スポーク ?\S* ?VNet|vnet-spoke)", 1),
    "サブネット": AZURE["サブネット"],
    "Azure Firewall": ("style", r"azure2/networking/Firewalls\.svg", 1),
    "Azure Bastion": ("style", r"azure2/networking/Bastions\.svg", 1),
    "Application Gateway": ("style", r"azure2/networking/Application_Gateways\.svg", 1),
    "WAF": AZURE["WAF"],
    "Private Endpoint": ("style", r"azure2/networking/Private_Endpoint\.svg", 1),
    "データベース": AZURE["データベース"],
    "監視": (
        "style",
        r"azure2/(management_governance/(Monitor|Application_Insights)|analytics/Log_Analytics_Workspaces)\.svg",
        1),
}
AZURE_HUB_SPOKE_LINKS = (
    ("ハブ VNet", "スポーク VNet"),
    ("Application Gateway", "Private Endpoint"),
    ("Private Endpoint", "データベース"),
)
HYBRID_ONPREM_AZURE = {
    **ONPREM,
    "拠点のルーター": ("style", r"mxgraph\.cisco19\.rect;prIcon=(router|firewall);", 1),
    "VNet": AZURE["VNet"],
    "サブネット": AZURE["サブネット"],
    "ゲートウェイ": ("style", r"azure2/networking/Virtual_Network_Gateways\.svg", 1),
    "VPN か ExpressRoute の接続先": AZURE["接続手段"],
    "ID 連携": ("style", r"azure2/identity/(Azure_Active_Directory|Entra_Domain_Services)\.svg", 1),
    "DNS": ("style", r"azure2/networking/DNS_(Private_Resolver|Zones)\.svg", 1),
    "バックアップ": ("style", r"azure2/(storage/Recovery_Services_Vaults|other/Backup_Vault)\.svg", 1),
}
HYBRID_ONPREM_AZURE_LINKS = (("拠点のルーター", "VPN か ExpressRoute の接続先"),)


def parse_style(style):
    """style を辞書にする。`text` や `line` のように値のない項目は空文字にする。"""
    fields = {}
    for part in style.split(";"):
        key, _, value = part.strip().partition("=")
        if key:
            fields[key] = value
    return fields


def line_type(cell):
    """凡例と照らす線種 (色、太さ、破線の形) を返す。"""
    style = parse_style(cell.get("style", ""))
    dashed = style.get("dashed") == "1"
    return (
        style.get("strokeColor", "").upper(),
        float(style.get("strokeWidth") or 1),
        style.get("dashPattern", "") if dashed else "実線",
    )


def ancestors(cell, by_id):
    """親から順に、祖先の id を返す。parent が循環していても止まる。"""
    found = []
    parent = cell.get("parent")
    while parent in by_id and parent not in found:
        found.append(parent)
        parent = by_id[parent].get("parent")
    return found


def absolute_box(cell, by_id):
    """ページ上の位置 (左, 上, 右, 下) を返す。座標は親の左上が基準なので、祖先の座標を足す。"""
    def number(element, key):
        geometry = element.find("mxGeometry")
        return float(geometry.get(key) or 0) if geometry is not None else 0.0

    chain = [cell] + [by_id[i] for i in ancestors(cell, by_id)]
    x = sum(number(c, "x") for c in chain)
    y = sum(number(c, "y") for c in chain)
    return x, y, x + number(cell, "width"), y + number(cell, "height")


def wrong_parents(cells):
    """枠の中に描いてあるのに、その枠の子になっていない要素を報告する。"""
    by_id = {cell.get("id"): cell for cell in cells if cell.get("id")}
    shapes = {}
    for cell_id, cell in by_id.items():
        geometry = cell.find("mxGeometry")
        if cell.get("vertex") == "1" and geometry is not None and geometry.get("relative") != "1":
            shapes[cell_id] = absolute_box(cell, by_id)
    if not any(by_id[i].get("parent") in shapes for i in shapes):
        return []
    frames = [i for i in shapes if parse_style(by_id[i].get("style", "")).get("container") == "1"]

    def area(cell_id):
        left, top, right, bottom = shapes[cell_id]
        return (right - left) * (bottom - top)

    problems = []
    for cell_id, (left, top, right, bottom) in shapes.items():
        around = [
            f for f in frames
            if f != cell_id and cell_id not in ancestors(by_id[f], by_id)
            and shapes[f][0] <= left and shapes[f][1] <= top
            and shapes[f][2] >= right and shapes[f][3] >= bottom
        ]
        if around:
            innermost = min(around, key=area)
            if innermost not in ancestors(by_id[cell_id], by_id):
                problems.append(f"{cell_id}: 枠 {innermost} の中にあるが、parent がその枠になっていない")
    return problems


def matching(cells, attribute, pattern):
    """属性が正規表現に当たる図形を返す。"""
    return [
        cell for cell in cells
        if cell.get("vertex") == "1" and re.search(pattern, cell.get(attribute, ""))
    ]


def missing_elements(cells, elements):
    """足りない要素の名前と個数を返す。"""
    missing = []
    for name, (attribute, pattern, minimum) in elements.items():
        count = len(matching(cells, attribute, pattern))
        if count < minimum:
            missing.append(f"{name}が足りない(必要 {minimum}、図にある数 {count})")
    return missing


def missing_links(cells, elements, links):
    """要素の間に必要な線のうち、1 本もないものを返す。"""
    ids = {
        name: {cell.get("id") for cell in matching(cells, attribute, pattern)}
        for name, (attribute, pattern, _) in elements.items()
    }
    edges = [(cell.get("source"), cell.get("target")) for cell in cells if cell.get("edge") == "1"]
    return [
        f"{start}から{goal}への線がない" for start, goal in links
        if not any(source in ids[start] and target in ids[goal] for source, target in edges)
    ]


def check_profile(cells, profile):
    if profile == "aws":
        return missing_elements(cells, AWS)
    if profile == "aws-3tier":
        return missing_elements(cells, AWS_3TIER) + missing_links(cells, AWS_3TIER, AWS_3TIER_LINKS)
    if profile == "azure":
        return missing_elements(cells, AZURE)
    if profile == "azure-hub-spoke":
        return (missing_elements(cells, AZURE_HUB_SPOKE)
                + missing_links(cells, AZURE_HUB_SPOKE, AZURE_HUB_SPOKE_LINKS))
    if profile == "hybrid-onprem-azure":
        return (missing_elements(cells, HYBRID_ONPREM_AZURE)
                + missing_links(cells, HYBRID_ONPREM_AZURE, HYBRID_ONPREM_AZURE_LINKS))
    # hybrid のクラウド側は AWS と Azure のどちらでもよい。不足の少ないほうとして報告する
    cloud = min(missing_elements(cells, AWS), missing_elements(cells, AZURE), key=len)
    return missing_elements(cells, ONPREM) + cloud


def check_page(diagram, profile=None):
    model = diagram.find("mxGraphModel")
    if model is None:
        return ["mxGraphModel がない(圧縮保存された図なら、先に展開する)"]
    cells = list(model.iter("mxCell"))
    problems = []

    ids = [cell.get("id") for cell in cells]
    problems += [f"id が重複している: {i}" for i in sorted({i for i in ids if i and ids.count(i) > 1})]
    known = set(ids)
    fonts = set()
    edges = []
    for cell in cells:
        name = cell.get("id")
        if not name:
            problems.append("id のない要素がある")
        if cell.get("parent") is not None and cell.get("parent") not in known:
            problems.append(f"{name}: parent {cell.get('parent')} がない")
        if cell.get("style"):
            font = parse_style(cell.get("style")).get("fontFamily")
            if font:
                fonts.add(font)
            else:
                problems.append(f"{name}: fontFamily がない")
        if cell.get("edge") == "1":
            edges.append(cell)
            for end in ("source", "target"):
                if cell.get(end) not in known:
                    problems.append(f"{name}: {end} {cell.get(end)} がない")
            geometry = cell.find("mxGeometry")
            if geometry is None or geometry.get("relative") != "1":
                problems.append(f"{name}: relative=\"1\" の mxGeometry がない")
    if len(fonts) > 1:
        problems.append(f"フォントが混在している: {', '.join(sorted(fonts))}")

    used = {line_type(cell) for cell in edges}
    if len(used) > 1:
        if not any(cell.get("value", "").startswith("凡例") for cell in cells):
            problems.append("線種が 2 つ以上あるのに凡例がない")
        samples = {
            line_type(cell) for cell in cells
            if cell.get("vertex") == "1" and "line" in parse_style(cell.get("style", ""))
        }
        for color, width, dash in sorted(used - samples):
            problems.append(f"凡例に見本のない線種がある: {color} 太さ {width:g} {dash}")

    problems += wrong_parents(cells)
    if profile:
        problems += check_profile(cells, profile)
    return problems


def check_file(path, profile=None):
    """問題の一覧を返す。空なら問題なし。"""
    try:
        root = ET.parse(path).getroot()
    except OSError as e:
        return [f"読めない: {e}"]
    except ET.ParseError as e:
        return [f"XML として読めない: {e}"]
    diagrams = root.findall("diagram") if root.tag == "mxfile" else []
    if not diagrams:
        return ["mxfile の中に diagram がない"]
    problems = []
    for diagram in diagrams:
        problems += [f"[{diagram.get('name', '')}] {p}" for p in check_page(diagram, profile)]
    return problems


def main(argv=None):
    parser = argparse.ArgumentParser(description="draw.io の図を書き出しの前に検査する")
    parser.add_argument(
        "--profile",
        choices=("aws", "aws-3tier", "azure", "azure-hub-spoke", "hybrid", "hybrid-onprem-azure"),
        help="必要な要素も検査する")
    parser.add_argument("files", nargs="+", metavar="図.drawio")
    args = parser.parse_args(argv)
    failed = False
    for path in args.files:
        problems = check_file(path, args.profile)
        failed = failed or bool(problems)
        print(f"{'NG' if problems else 'OK'} {path}")
        for problem in problems:
            print(f"  - {problem}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
