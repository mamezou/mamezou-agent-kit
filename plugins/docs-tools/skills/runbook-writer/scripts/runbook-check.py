#!/usr/bin/env python3
"""Runbook (運用手順書) の構成と記載ルールの機械検査。

Markdown の Runbook を読み、次の違反を [NG] の行で出す。標準ライブラリだけで動き、
ネットワークには接続しない。

- 必須の9章 (目的、適用範囲、監視ポイント、初動対応、エスカレーション、復旧手順、
  ロールバック、関係者連絡、参照先) が `##` の見出しで 1回ずつ、この順にない。
  見出しの先頭の番号 (「1. 」など) は無視する。章の中身がない
- 先頭の運用の前提の表に、サービス名、対象環境、運用責任者、最終更新日がない。
  最終更新日が YYYY-MM-DD の実在する日付でない
- 監視ポイント、初動対応、エスカレーション、関係者連絡の表に必須の列がない。
  行がない。必須の列が空である
- TODO、TBD、○○、<サービス名>、<service-name> などの未記入の印が残っている。
  ヒアドキュメントとリダイレクト (<<EOF、<input.sql)、比較式 ($3<5、<=、<->、<100 件)、
  型の引数 (List<String>)、主な HTML 要素 (<kbd>、<BR>、</details>) は印とみなさない
- テンプレートの書き方の説明 (行頭が「>」の引用) が残っている

章や表の位置を読むときはコードブロックを見ない。未記入の印は、コマンドの写しに残ることがあるため、
コードブロックとインラインコードの中も見る。検出できないことは SKILL.md の「検査スクリプト」の節に書く。

使い方: runbook-check.py <runbook.md>
終了コード: 0 は違反なし、1 は違反あり、2 は引数の誤りか読めないファイル
"""
import re
import sys
from datetime import datetime

REQUIRED = (
    "目的", "適用範囲", "監視ポイント", "初動対応", "エスカレーション",
    "復旧手順", "ロールバック", "関係者連絡", "参照先",
)

REQUIRED_TABLES = {
    "監視ポイント": ("監視対象", "正常値", "異常の条件", "確認方法", "警報の宛先"),
    "初動対応": ("手順", "実施者", "操作", "期待結果"),
    "エスカレーション": ("順位", "連絡先", "役割", "連絡する条件", "応答の目安"),
    "関係者連絡": ("関係者", "役割", "連絡先", "連絡する場面"),
}

METADATA_FIELDS = ("サービス名", "対象環境", "運用責任者", "最終更新日")

FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")
HEADING = re.compile(r"^(#{1,6})[ \t]+(.*?)[ \t]*#*[ \t]*$")
NUMBERING = re.compile(r"^[0-9]+(?:\.[0-9]+)*[.．、]?[ \t]*")
SEPARATOR_CELL = re.compile(r"^:?-+:?$")
CELL_DELIMITER = re.compile(r"(?<!\\)\|")
QUOTE = re.compile(r"^ {0,3}>[ \t]?")
DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")

# 未記入の印とみなす <...> の判定に使う文字の範囲
JAPANESE = "\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff々〆"
# Markdown の中で使われる主な HTML 要素。<kbd>、<details> などは印にしない (大文字は印の形に当たらない)
HTML_TAGS = (
    "a|abbr|b|blockquote|br|caption|cite|code|dd|del|details|div|dl|dt|em|figcaption|figure"
    "|h[1-6]|hr|i|img|ins|kbd|li|mark|ol|p|picture|pre|q|s|samp|section|small|span|strong"
    "|sub|summary|sup|table|tbody|td|th|thead|tr|u|ul|var|wbr"
)
# 単位付きの数値。「<1% で」「<100 件 で」のような不等号は印にしない
NUMBER_WITH_UNIT = r"[0-9]+(?:\.[0-9]+)?[ \t]?(?:%|％|秒|分|時間|件|ms|ミリ秒|台|回|日)"
# <...> の中に入れない文字。コマンドのリダイレクトと比較式、属性付きの HTML 要素、URL、表の区切りを除く
NOT_IN_PLACEHOLDER = r"<>\n=/$&\"'`|\\"  # 文字クラスの中に入れる正規表現の断片

PLACEHOLDER = re.compile(
    r"(?<![A-Za-z])(?:TODO|TBD|FIXME|XXX)(?![A-Za-z])"
    r"|未記入|要記入|○○|〇〇|●●|××"
    r"|\{\{[^{}]*\}\}"
    # <service-name>、<namespace>、<SERVICE_NAME> のような英字の印。
    # 直前が英数字 (List<string>、$3<5) と、直前が < (<<EOF のヒアドキュメント) のときは印にしない。
    # PascalCase や大文字だけの1語 (<String>、<BR>) と、主な HTML 要素 (<kbd>、<details>) も除く
    rf"|(?<![A-Za-z0-9<])<(?!(?i:{HTML_TAGS})>)"
    r"(?:[a-z][a-z0-9]*(?:[_-][a-z0-9]+)*|[A-Za-z][A-Za-z0-9]*(?:[_-][A-Za-z0-9]+)+)>"
    # <サービス名>、<変更後の値>、<2026-03-12 の形式の日付> のような日本語を含む印。
    # 中の空白は許すが、先頭と末尾の空白、先頭の「!」「-」、末尾の「-」は許さない。
    # このため「< 5% で、応答時間 >」「値 <= 5 と >= 3」「API <-> DB」「<100 件 で … >2 秒」は印にしない
    rf"|(?<!<)<(?!{NUMBER_WITH_UNIT})(?=[^{NOT_IN_PLACEHOLDER}]*[{JAPANESE}])"
    rf"[^\s!\-{NOT_IN_PLACEHOLDER}][^{NOT_IN_PLACEHOLDER}]{{0,58}}(?<![\s\-])>"
    r"|＜[^\s＜＞、。,]{1,30}＞"
)


def strip_number(title):
    return NUMBERING.sub("", title).strip()


def cells(row):
    """表の行 (| で始まる行) をセルの一覧にする。`\\|` は列の区切りでなく、セルの中の | として扱う。"""
    s = row.strip()
    if s.startswith("|"):
        s = s[1:]
    if s.endswith("|") and not s.endswith("\\|"):
        s = s[:-1]
    return [c.strip().replace("\\|", "|") for c in CELL_DELIMITER.split(s)]


def valid_date(value):
    if not DATE.fullmatch(value):
        return False
    try:
        datetime.strptime(value, "%Y-%m-%d")
    except ValueError:
        return False
    return True


def joined(values):
    return "、".join(f"「{value}」" for value in values)


class Runbook:
    def __init__(self, path):
        with open(path, encoding="utf-8") as f:
            self.lines = f.read().split("\n")
        self.in_code = []
        self.headings = []  # (行の添字, 階層, 番号を除いた題)
        self.problems = []  # (行の添字か None, 文言)
        self._scan()

    def _scan(self):
        fence = None
        for i, line in enumerate(self.lines):
            m = FENCE.match(line)
            if fence is None:
                if m:
                    fence = m.group(1)
                    self.in_code.append(True)
                    continue
                self.in_code.append(False)
                h = HEADING.match(line)
                if h:
                    self.headings.append((i, len(h.group(1)), strip_number(h.group(2))))
            else:
                self.in_code.append(True)
                if (m and m.group(1)[0] == fence[0] and len(m.group(1)) >= len(fence)
                        and not m.group(2).strip()):
                    fence = None

    def ng(self, index, message):
        self.problems.append((index, message))

    def sections(self):
        """`##` の章を (題, 見出しの行の添字, 章の終わりの添字) で返す。"""
        result = []
        for k, (i, level, title) in enumerate(self.headings):
            if level != 2:
                continue
            end = len(self.lines)
            for j, lv, _ in self.headings[k + 1:]:
                if lv <= 2:
                    end = j
                    break
            result.append((title, i, end))
        return result

    def tables(self, start, end):
        """章の中の表を [(最初の行の添字, 見出しのセル, [(行の添字, セル)])] で返す。"""
        groups = []
        rows = []
        for i in range(start + 1, end):
            s = self.lines[i].strip()
            if not self.in_code[i] and s.startswith("|"):
                rows.append((i, cells(s)))
                continue
            if rows:
                groups.append(rows)
                rows = []
        if rows:
            groups.append(rows)

        result = []
        for rows in groups:
            header_line, header = rows[0]
            body = rows[1:]
            if body and all(SEPARATOR_CELL.match(c) for c in body[0][1]):
                body = body[1:]
            result.append((header_line, header, body))
        return result

    def first_table(self, start, end):
        tables = self.tables(start, end)
        return tables[0] if tables else None

    def check_structure(self):
        found = {}
        for title, start, end in self.sections():
            if title not in REQUIRED:
                continue
            if title in found:
                self.ng(start, f"必須の章「{title}」が2回あります。1つにまとめる")
            else:
                found[title] = (start, end)
        for name in REQUIRED:
            if name not in found:
                self.ng(None, f"必須の章「{name}」がありません")
        present = [name for name in REQUIRED if name in found]
        if sorted(present, key=lambda name: found[name][0]) != present:
            self.ng(None, "必須の章の順が違います。" + "、".join(REQUIRED) + "の順に並べる")
        for title, (start, end) in found.items():
            if not self.has_content(start, end):
                self.ng(start, f"章「{title}」の中身がありません")
        return found

    def has_content(self, start, end):
        """章に、見出しと引用の説明文と空行以外の中身があるか。"""
        for i in range(start + 1, end):
            s = self.lines[i].strip()
            if not s or HEADING.match(s) or QUOTE.match(self.lines[i]):
                continue
            return True
        return False

    def check_metadata(self):
        first_section = len(self.lines)
        for i, level, _ in self.headings:
            if level == 2:
                first_section = i
                break
        table = self.first_table(-1, first_section)
        if table is None:
            self.ng(None, "先頭に運用の前提の表がありません。サービス名、対象環境、運用責任者、最終更新日を書く")
            return
        table_line, header, body = table
        if "項目" not in header or "内容" not in header:
            self.ng(table_line, "運用の前提の表は「項目」と「内容」の列で書く")
            return
        item_col, content_col = header.index("項目"), header.index("内容")
        fields = {}
        for i, row in body:
            if item_col >= len(row):
                continue
            key = row[item_col]
            value = row[content_col] if content_col < len(row) else ""
            if key in fields:
                self.ng(i, f"運用の前提の表に項目「{key}」が2回あります")
            fields[key] = (i, value)
        for name in METADATA_FIELDS:
            if name not in fields:
                self.ng(table_line, f"運用の前提の表に「{name}」がありません")
                continue
            i, value = fields[name]
            if not value.strip():
                self.ng(i, f"運用の前提の表の「{name}」が空です")
        if "最終更新日" in fields:
            i, value = fields["最終更新日"]
            if value.strip() and not PLACEHOLDER.search(value) and not valid_date(value.strip()):
                self.ng(i, f"最終更新日「{value}」が 2026-03-12 の形式 (YYYY-MM-DD) の実在する日付ではありません")

    def check_required_table(self, title, start, end):
        required = REQUIRED_TABLES[title]
        tables = self.tables(start, end)
        complete = None
        if tables:
            # 目的の表の前に補助の表があってもよい。必須の列がそろう表を使い、無ければ列の多い表で不足を出す
            scored = sorted(
                tables,
                key=lambda table: sum(column in table[1] for column in required),
                reverse=True,
            )
            candidate = scored[0]
            missing = [column for column in required if column not in candidate[1]]
            if not missing:
                complete = candidate
        else:
            candidate = None
            missing = list(required)
        if complete is None:
            if candidate is None:
                self.ng(start, f"章「{title}」に{joined(required)}の列を持つ表がありません")
            else:
                self.ng(candidate[0], f"章「{title}」の表に必須の列{joined(missing)}がありません")
            return
        _, header, body = complete
        if not body:
            self.ng(start, f"{title}の表に行がありません")
            return
        for number, (i, row) in enumerate(body, start=1):
            for column in required:
                col = header.index(column)
                value = row[col] if col < len(row) else ""
                if not value.strip():
                    self.ng(i, f"{title}の表の{number}行目で「{column}」が空です")

    def check_wording(self):
        quoted_before = False
        for i, line in enumerate(self.lines):
            # コマンドの写しに残った置き換え印も利用者が気づけるように、コードの中も見る
            for m in PLACEHOLDER.finditer(line):
                self.ng(i, f"未記入の印「{m.group(0)}」が残っています")
            if self.in_code[i]:
                quoted_before = False
                continue
            quoted = QUOTE.match(line) is not None
            if quoted and not quoted_before:
                self.ng(i, "テンプレートの書き方の説明 (行頭が「>」の引用) が残っています。消す。"
                           "人の発言などを引用するときは、コードブロックに入れる")
            quoted_before = quoted

    def run(self):
        found = self.check_structure()
        self.check_metadata()
        for title in REQUIRED_TABLES:
            if title in found:
                self.check_required_table(title, *found[title])
        self.check_wording()
        return sorted(self.problems, key=lambda p: -1 if p[0] is None else p[0])


def main(argv):
    if len(argv) != 2:
        print("使い方: runbook-check.py <runbook.md>", file=sys.stderr)
        return 2
    path = argv[1]
    try:
        runbook = Runbook(path)
    except (OSError, UnicodeDecodeError) as e:
        print(f"Runbook を読めません: {path} ({e})", file=sys.stderr)
        return 2
    problems = runbook.run()
    print(f"検査: {path}")
    for index, message in problems:
        where = "" if index is None else f"{index + 1}行目: "
        print(f"[NG] {where}{message}")
    print(f"NG: {len(problems)}件")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
