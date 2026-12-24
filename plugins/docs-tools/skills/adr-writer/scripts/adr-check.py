#!/usr/bin/env python3
"""ADR (設計判断の記録) の機械検査と一覧の生成。

使い方: adr-check.py <ADR の置き場> [--output <一覧のファイル>]

置き場の直下にある NNNN-<短い名前>.md を ADR として読む。下の階層は読まない。
Python 3.9 以上の標準ライブラリだけで動き、通信はしない。ADR のファイルは書き換えない。

検査すること:
- 題、ステータス、決定日、決定者、置き換え関係の欄と、必須の章の欠落。中身が空の章
- 使えないステータス、実在しない日付、2つ未満の選択肢、仮置きの文
- 番号の重複、ファイル名と題の番号の違い
- 置き換え関係の不整合 (リンク切れ、片側だけのリンク、ステータスとの食い違い、循環)

終了コード:
- 0: 合格。ADR の一覧を Markdown で標準出力か --output のファイルへ出す
- 1: ADR に誤りがある。誤りを標準エラーへ出し、一覧は出さない
- 2: 引数の誤り、または一覧を書き込めない

記述が事実かどうか、比較が公平かどうかは検査しない。
"""
import argparse
import datetime
import os
import re
import sys
from pathlib import Path

PROPOSED, ACCEPTED, REJECTED, DEPRECATED, SUPERSEDED = "提案", "承認", "却下", "廃止", "置き換え済み"
STATUSES = (PROPOSED, ACCEPTED, REJECTED, DEPRECATED, SUPERSEDED)
# 一度は承認された ADR のステータス。置き換えが成立しているのは、新しい側がこのどれかのとき
EFFECTIVE = (ACCEPTED, DEPRECATED, SUPERSEDED)

SUPERSEDES, SUPERSEDED_BY = "置き換える ADR", "置き換え先"
FIELDS = ("ステータス", "決定日", "決定者", SUPERSEDES, SUPERSEDED_BY)
SECTIONS = ("背景", "検討した選択肢", "決定", "影響", "見直し条件")

FILE_NAME = re.compile(r"([0-9]{4})-[^\s()\[\]|<>]+\.md")
FENCE = re.compile(r" {0,3}(`{3,}(?!.*`)|~{3,})(.*)")
HEADING = re.compile(r"(#{1,6})[ \t]+(.+?)(?:[ \t]+#+)?[ \t]*")
TITLE = re.compile(r"ADR-([0-9]{4})[:\uff1a]\s*(\S.*)")
FIELD = re.compile(r"[-*][ \t]+([^:\uff1a]+)[:\uff1a][ \t]*(.*)")
LINK = re.compile(r"\[ADR-([0-9]{4})\]\(([^()\s]+)\)")
TABLE_RULE = re.compile(r"\|?[ \t]*:?-+:?[ \t]*(?:\|[ \t]*:?-+:?[ \t]*)*\|?")
PLACEHOLDER = re.compile(
    r"(?<![A-Za-z0-9_])(?:TODO|TBD|FIXME)(?![A-Za-z0-9_])"
    r"|仮置き|要記入|後で記入"
    r"|<(?=\S)[^<>\n]*[ぁ-んァ-ヶ一-龠][^<>\n]*>"
)


class Adr:
    def __init__(self, path):
        self.name = path.name
        self.number = path.name[:4]
        self.title = ""
        self.status = None  # 欠落か不正のとき None
        self.date = ""
        # 相手のファイル名の一覧。欄が欠落か不正のとき None
        self.supersedes = None
        self.superseded_by = None


def mask(text):
    """コードとコメントを除いた行の一覧を返す。行の数は変えない。

    コードは ` の1文字に置き換え、コードだけの章を空と判定しないようにする。
    """
    lines, fence = [], None
    for line in text.splitlines():
        m = FENCE.fullmatch(line)
        if fence is None:
            if m:
                fence = m.group(1)
                lines.append("`")
            else:
                lines.append(re.sub(r"`[^`]+`", "`", line))
        else:
            lines.append("`")
            if m and m.group(1).startswith(fence) and not m.group(2).strip():
                fence = None
    joined = re.sub(r"<!--.*?-->", lambda m: "\n" * m.group().count("\n"), "\n".join(lines), flags=re.DOTALL)
    return joined.split("\n")


def heading(line):
    """見出しなら (階層, 文字列)、違えば None。"""
    m = HEADING.fullmatch(line)
    return (len(m.group(1)), m.group(2)) if m else None


def has_content(body):
    return any(
        line.strip() and not heading(line) and not TABLE_RULE.fullmatch(line.strip()) for line in body
    )


def count_options(body):
    """選択肢の数。最初の表の行、### の見出し、字下げの無い箇条書きのうち、最も多いものを数える。"""
    rows = 0
    for i, line in enumerate(body):
        if i and "|" in line and "|" in body[i - 1] and TABLE_RULE.fullmatch(line.strip()):
            for row in body[i + 1:]:
                if "|" not in row:
                    break
                rows += 1
            break
    subheads = sum(1 for line in body if (heading(line) or (0,))[0] == 3)
    bullets = sum(1 for line in body if re.match(r"(?:[-*]|[0-9]+[.)])[ \t]+\S", line))
    return max(rows, subheads, bullets)


def parse_links(key, value, names, error):
    """置き換えの欄を読み、相手のファイル名の一覧を返す。誤りがあれば None。"""
    if value == "なし":
        return []
    links = LINK.findall(value)
    if not links or re.sub(r"[、,\s]", "", LINK.sub("", value)):
        error(f"「{key}」は「なし」か [ADR-NNNN](NNNN-<短い名前>.md) の形で書いてください: {value}")
        return None
    targets, ok = [], True
    for number, href in links:
        target = href[2:] if href.startswith("./") else href
        if target not in names:
            error(f"「{key}」のリンク先が置き場にありません: {href}")
            ok = False
        elif target[:4] != number:
            error(f"「{key}」の番号 ADR-{number} とリンク先 {href} の番号が違います")
            ok = False
        else:
            targets.append(target)
    return targets if ok else None


def parse_adr(path, names, error):
    adr = Adr(path)
    try:
        text = path.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError) as e:
        error(f"UTF-8 のファイルとして読めません: {e}")
        return adr
    raw, lines = text.splitlines(), mask(text)
    heads = [(i, *h) for i, h in ((i, heading(line)) for i, line in enumerate(lines)) if h]

    for i, line in enumerate(lines, 1):
        for m in PLACEHOLDER.finditer(line):
            error(f"{i}行目に仮置きの文が残っています: {m.group()}")

    # 題。一覧に出すため、コードを置き換える前の行から読む
    top = next((i for i, level, _ in heads if level == 1), None)
    m = TITLE.fullmatch(heading(raw[top])[1]) if top is not None and heading(raw[top]) else None
    if not m:
        error("題がありません。「# ADR-NNNN: <題>」の形で書いてください")
    else:
        adr.title = m.group(2)
        if m.group(1) != adr.number:
            error(f"題の番号 ADR-{m.group(1)} とファイル名の番号 {adr.number} が違います")

    # 題と最初の章の間にある「- 項目: 値」
    first = next((i for i, level, _ in heads if level == 2), len(lines))
    fields = {}
    for line in lines[0 if top is None else top + 1:first]:
        m = FIELD.fullmatch(line.rstrip())
        if not m:
            continue
        key = next((k for k in FIELDS if k.replace(" ", "") == re.sub(r"\s", "", m.group(1))), None)
        if key in fields:
            error(f"項目「{key}」が2回以上あります")
        elif key:
            fields[key] = m.group(2).strip()
    for key in FIELDS:
        if not fields.get(key):
            error(f"必須の項目「{key}」が無いか、空です")

    status = fields.get("ステータス")
    if status in STATUSES:
        adr.status = status
    elif status:
        error(f"ステータス「{status}」は使えません。使えるのは {'、'.join(STATUSES)}")

    adr.date = fields.get("決定日", "")
    if adr.date == "未定":
        if adr.status not in (None, PROPOSED):
            error(f"決定日を「未定」にできるのは、ステータスが「{PROPOSED}」のときだけです")
    elif adr.date:
        try:
            if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", adr.date):
                raise ValueError
            datetime.date.fromisoformat(adr.date)
        except ValueError:
            error(f"決定日「{adr.date}」が YYYY-MM-DD 形式の実在する日付ではありません")

    if fields.get(SUPERSEDES):
        adr.supersedes = parse_links(SUPERSEDES, fields[SUPERSEDES], names, error)
    if fields.get(SUPERSEDED_BY):
        adr.superseded_by = parse_links(SUPERSEDED_BY, fields[SUPERSEDED_BY], names, error)

    # 章
    chapters = {}
    for i, level, name in heads:
        if level == 2 and name in SECTIONS:
            end = next((j for j, lv, _ in heads if j > i and lv <= 2), len(lines))
            chapters.setdefault(name, []).append(lines[i + 1:end])
    for name in SECTIONS:
        found = chapters.get(name, [])
        if not found:
            error(f"必須の章「## {name}」がありません")
        elif len(found) > 1:
            error(f"章「## {name}」が{len(found)}つあります")
        elif not has_content(found[0]):
            error(f"章「## {name}」の中身がありません")
        elif name == "検討した選択肢" and count_options(found[0]) < 2:
            error("選択肢が2つ以上ありません。現状のままの案を含めて比べてください")
    return adr


def check_relations(adrs, report):
    by_name = {adr.name: adr for adr in adrs}
    for adr in adrs:
        old, new = adr.supersedes or [], adr.superseded_by or []
        if adr.name in old or adr.name in new:
            report(adr.name, "自分自身を置き換える関係になっています")
        for name in old:
            target = by_name[name]
            if target is adr or adr.status not in EFFECTIVE or target.superseded_by is None:
                continue
            if adr.name not in target.superseded_by:
                report(adr.name, f"{name} を置き換えますが、{name} の「{SUPERSEDED_BY}」に {adr.name} がありません")
        for name in new:
            target = by_name[name]
            if target is adr:
                continue
            if target.supersedes is not None and adr.name not in target.supersedes:
                report(adr.name, f"置き換え先は {name} ですが、{name} の「{SUPERSEDES}」に {adr.name} がありません")
            if target.status in (PROPOSED, REJECTED):
                report(adr.name, f"置き換え先 {name} のステータスが「{target.status}」です。承認されるまで元の決定を保ってください")
        if adr.status == SUPERSEDED and adr.superseded_by == []:
            report(adr.name, f"ステータスが「{SUPERSEDED}」ですが、「{SUPERSEDED_BY}」が「なし」です")
        if new and adr.status not in (None, SUPERSEDED):
            report(adr.name, f"「{SUPERSEDED_BY}」がありますが、ステータスが「{SUPERSEDED}」ではなく「{adr.status}」です")

    def reachable(start):
        seen, stack = set(), list(by_name[start].supersedes or [])
        while stack:
            name = stack.pop()
            if name not in seen:
                seen.add(name)
                stack += by_name[name].supersedes or []
        return seen

    reach = {name: reachable(name) for name in by_name}
    done = set()
    for name in by_name:
        loop = sorted(n for n in reach[name] if name in reach[n])
        if len(loop) > 1 and name not in done:
            done.update(loop)
            report(name, "置き換え関係が循環しています: " + "、".join(loop))


def load(folder, report):
    """置き場の ADR を読み、番号の順の一覧を返す。"""
    paths = []
    for path in sorted(folder.glob("*.md")):
        if not path.is_file():
            continue
        if FILE_NAME.fullmatch(path.name):
            paths.append(path)
            continue
        # 読み飛ばした ADR に気づけるように、ADR らしいファイルは誤りにする
        try:
            text = path.read_text(encoding="utf-8-sig", errors="replace")
        except OSError:
            text = ""
        if path.name[0] in "0123456789" or any(re.match(r"#[ \t]+ADR-[0-9]", line) for line in mask(text)):
            report(path.name, "ファイル名が NNNN-<短い名前>.md の形ではありません。空白と括弧も使えません")
    names = {path.name for path in paths}
    adrs = [parse_adr(path, names, lambda msg, name=path.name: report(name, msg)) for path in paths]

    numbers = {}
    for adr in adrs:
        numbers.setdefault(adr.number, []).append(adr.name)
    for number, same in numbers.items():
        if len(same) > 1:
            report(same[0], f"番号 {number} が重複しています: " + "、".join(same))
    return adrs


def render(adrs, prefix=""):
    """一覧の Markdown を返す。prefix は、一覧から見た置き場の相対パス。"""
    by_name = {adr.name: adr for adr in adrs}

    def link(name):
        return f"[ADR-{by_name[name].number}]({prefix}{name})"

    out = [
        "# ADR 一覧",
        "",
        f"| 番号 | 題 | ステータス | 決定日 | {SUPERSEDES} | {SUPERSEDED_BY} |",
        "|---|---|---|---|---|---|",
    ]
    for adr in adrs:
        old = "、".join(link(n) for n in adr.supersedes) or "なし"
        new = "、".join(link(n) for n in adr.superseded_by) or "なし"
        title = adr.title.replace("|", "\\|")
        out.append(f"| {link(adr.name)} | {title} | {adr.status} | {adr.date} | {old} | {new} |")
    return "\n".join(out) + "\n"


def relative_prefix(folder, output):
    rel = Path(os.path.relpath(folder.resolve(), output.resolve().parent)).as_posix()
    return "" if rel == "." else rel + "/"


def main():
    # Windows の既定の文字コードでも、日本語を UTF-8 で出す
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="ADR を検査し、合格すれば一覧を Markdown で出す")
    parser.add_argument("folder", type=Path, help="ADR の置き場")
    parser.add_argument("--output", type=Path, help="一覧を書き込むファイル。検査に合格したときだけ書き込む")
    args = parser.parse_args()
    if not args.folder.is_dir():
        parser.error(f"置き場がありません: {args.folder}")
    if args.output and FILE_NAME.fullmatch(args.output.name):
        parser.error(f"ADR と同じ形の名前には一覧を書き込めません: {args.output.name}")

    errors = []

    def report(name, message):
        errors.append(f"[エラー] {name}: {message}")

    adrs = load(args.folder, report)
    if not adrs:
        report(str(args.folder), "ADR (NNNN-<短い名前>.md) がありません")
    check_relations(adrs, report)
    if errors:
        print("\n".join(errors), file=sys.stderr)
        print(f"エラー: {len(errors)}件", file=sys.stderr)
        return 1

    if not args.output:
        sys.stdout.write(render(adrs))
        return 0
    try:
        args.output.write_text(render(adrs, relative_prefix(args.folder, args.output)), encoding="utf-8")
    except (OSError, ValueError) as e:
        print(f"[エラー] 一覧を書き込めません: {e}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
