#!/usr/bin/env python3
"""REST API 設計書の抜けと矛盾の機械検査。

Markdown の設計書を読み、次の違反を [NG] の行で出す。標準ライブラリだけで動き、
ネットワークには接続しない。

- 必須の9章 (リソース設計、エンドポイント一覧、リクエスト/レスポンス定義、エラー体系、認証認可、
  ページング、冪等性、バージョニングと互換性方針、未確認事項) の欠落、重複、順の違い、中身の欠落
- 先頭の設計の前提の表の項目の欠落、未定の値、最終更新日の形式の誤り
- 必須の表の列、行、値の欠落と、「未定」「調整中」「TBD」「-」などの決まっていない値。
  同じ章の分けた表は、書いた順につないで1つの表として見る
- エンドポイント一覧と詳細定義の対応漏れ (どちらか一方にしかない操作)、メソッドとパスの食い違い、
  操作ID と、メソッドとパスの組の重複、一覧に無い操作ID の参照
- 詳細定義のリクエスト、レスポンス、エラーの欠落
- エラー体系の表に無いエラーコードの参照
- 認可の欄の未記入と、認証認可の表に無いロール
- 更新系の操作 (GET、HEAD、OPTIONS 以外) の冪等性の方針の欠落と重複
- 認証認可、ページング、バージョニングと互換性方針の見出し語の行の欠落
- 未記入の印と、テンプレートの説明文 (行頭が「>」の引用) の消し忘れ

検出できないことは SKILL.md の「検査スクリプト」の節に書く。

使い方: api-design-check.py <設計書.md>
終了コード: 0 は違反なし、1 は違反あり、2 は引数の誤りか読めないファイル
"""
from collections import namedtuple
from datetime import datetime
import html
import re
import sys
import unicodedata

DETAIL_SECTION = "リクエスト/レスポンス定義"
REQUIRED = (
    "リソース設計", "エンドポイント一覧", DETAIL_SECTION, "エラー体系", "認証認可",
    "ページング", "冪等性", "バージョニングと互換性方針", "未確認事項",
)
REQUIRED_TABLES = {
    "リソース設計": ("リソース", "識別子", "説明", "主な属性"),
    "エンドポイント一覧": ("操作ID", "メソッド", "パス", "概要", "認可"),
    "エラー体系": ("エラーコード", "HTTPステータス", "意味", "クライアントの対応"),
    "認証認可": ("ロール", "対象者", "できること"),
    "冪等性": ("操作ID", "方式", "再送したときの結果"),
    "未確認事項": ("番号", "内容", "確認先", "期限", "状態"),
}
DETAIL_TABLES = {
    "リクエスト": ("項目", "位置", "型", "必須", "説明"),
    "レスポンス": ("項目", "型", "説明"),
    "エラー": ("エラーコード", "発生条件"),
}
REQUIRED_LABELS = {
    "認証認可": ("認証方式", "資格情報の渡し方", "認可の判定"),
    "ページング": ("方式", "既定の件数", "上限の件数", "並び順", "終端の判定"),
    "バージョニングと互換性方針": ("バージョンの示し方", "互換とみなす変更", "互換でない変更", "廃止の予告期間"),
}
ALL_LABELS = tuple(label for labels in REQUIRED_LABELS.values() for label in labels)
METADATA_FIELDS = ("API名", "対象システム", "設計責任者", "版", "最終更新日")
SAFE_METHODS = ("GET", "HEAD", "OPTIONS")
UPDATE_METHODS = ("POST", "PUT", "PATCH", "DELETE")
# 「なし」だけでは、決めた結果か書き忘れか分からない欄。「なし (理由)」は受け付ける
NEEDS_REASON = ("認可", "方式", "認証方式")

FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")
HEADING = re.compile(r"^(#{1,6})[ \t]+(.*?)[ \t]*#*[ \t]*$")
NUMBERING = re.compile(r"^[0-9]+(?:\.[0-9]+)*[.．、]?[ \t]*")
SEPARATOR_CELL = re.compile(r"^:?-+:?$")
CELL_DELIMITER = re.compile(r"(?<!\\)\|")
QUOTE = re.compile(r"^ {0,3}>[ \t]?")
LIST_ITEM = re.compile(r"^[ \t]*(?:[-*+]|[0-9]+[.)])[ \t]+")
DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")

OPERATION_ID = re.compile(r"API-[0-9]{3}")
# 「REST-API-001」のような、ほかの体系の ID の一部には当てない。「API-003-API-005」の後ろの ID には当てる
ID_TOKEN = re.compile(r"(?:(?<![A-Za-z0-9_-])|(?<=[0-9]-))API-[0-9]+(?![A-Za-z0-9_])")
ID_RANGE = re.compile(r"API-([0-9]{3})[ \t]*(?:から|[-~〜‐–—])[ \t]*(?:API-)?([0-9]{3})(?![0-9])")
DETAIL_HEADING = re.compile(r"(API-[0-9]+)(?![A-Za-z0-9_])[ \t:]*(?:([A-Za-z]+)[ \t]+(\S+))?")

ERROR_CODE = re.compile(r"[A-Za-z][A-Za-z0-9_.-]*|[0-9]{4,}")
# 本文の「409 の `RESERVATION_CONFLICT`」と「エラーコード `A` か `B`」。英大文字の語だけを読む
CODE_IN_TEXT = re.compile(
    r"(?:エラーコード|(?<![0-9])[45][0-9]{2})[ \t]*[の:「(]?[ \t]*"
    r"((?:`[A-Z][A-Z0-9_]{2,}`[ \t]*(?:または|[、,/かとや])?[ \t]*)+)"
)
JSON_ERROR = re.compile(r'"errors?"[ \t]*:')
JSON_CODE = re.compile(r'"code"[ \t]*:[ \t]*"([^"]+)"')

# 決まっていないことを示す値。STRONG は後に説明が続いても未定とみなす。WEAK は「未確定、確定、取消のいずれか」
# のような状態の名前にも使うため、値の全体か1文目の全体のときだけ未定とみなす
SUBJECT = (
    r"(?:(?:担当者?|方式|方針|内容|詳細|条件|期限|期間|件数|権限|認可|認証|ロール|結果|値|確認先)"
    r"(?:は|が|も|:)?[ \t]*(?:まだ|現在)?[ \t]*)?"
)
STRONG = (
    r"(?:未定|未決定?|未記入|TBD|TBC|TBA|TODO|N/A"
    r"|(?:後日|別途|今後|追って)(?:検討|協議|調整|決定|連絡|決める|定める|記載)(?:する|予定)?)"
)
WEAK = (
    r"(?:未確定|未設定|未確認|未検討|不明|調整中|検討中|確認中|協議中|相談中|保留中?"
    r"|要確認|要検討|要調整|要相談|要協議)"
)
POLITE = r"(?:です|である)?"


def undecided_pattern(subject):
    return re.compile(
        rf"[(\[【「 \t]*{subject}{STRONG}{POLITE}(?=$|[\s。、,.:;()\[\]】」])"
        rf"|[(\[【「 \t]*{subject}{WEAK}{POLITE}[)\]】」 \t]*(?:\([^()]*\))?[ \t]*(?:$|[。:;])"
        rf"|[(\[【][ \t]*{WEAK}[ \t]*[)\]】]"
        rf"|.*\({subject}(?:{STRONG}|{WEAK}){POLITE}\)[。.]?$"
        r"|[-‐‑–—―−ー─?.・]+$",
        re.IGNORECASE,
    )


UNDECIDED = undecided_pattern(SUBJECT)
# 未確認事項の内容。「担当者が未定」は正しい内容なので、語だけの値を未定とみなす
UNDECIDED_WORD_ONLY = undecided_pattern("")
MARKUP = re.compile(r"[*`_~]")
NONE_ONLY = re.compile(r"(?:該当|特に)?(?:なし|無し)(?:です)?[。.]?")
NONE_WITH_REASON = re.compile(r"(?:なし|無し)[ \t]*[。(:、]")
NONE_IN_TEXT = re.compile(
    r"(?:^|[。、:\s])(?:本文|該当|パラメーター?|項目|未確認事項)?(?:は|が)?[ \t]*"
    r"(?:なし|無し|ない|無い|ありません)(?:$|[\s。、(])"
)
PUBLIC = re.compile(r"(?<!非)公開|不要|匿名|(?:誰|だれ)でも|なし|無し")
SUCCESS_STATUS = re.compile(r"(?<![0-9])[123][0-9]{2}(?![0-9])")
ERROR_STATUS = re.compile(r"[45][0-9]{2}(?![0-9])")
ITEM_COUNT = re.compile(r"([0-9][0-9,]*)[ \t]*件")
PERIOD = re.compile(r"[0-9]+[ \t]*(?:営業日|日|週|[かヶヵカケ]月|年)")

# 未記入の印。ほかの検査スクリプトと同じ判定にそろえる。「必須の項目が未記入」はエラーの条件として
# 普通に書くため、「未記入」の語は印とみなさず、値の全体が「未記入」のときだけ UNDECIDED で出す
JAPANESE = "\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff々〆"
HTML_TAGS = (
    "a|abbr|b|blockquote|br|caption|cite|code|dd|del|details|div|dl|dt|em|figcaption|figure"
    "|h[1-6]|hr|i|img|ins|kbd|li|mark|ol|p|picture|pre|q|s|samp|section|small|span|strong"
    "|sub|summary|sup|table|tbody|td|th|thead|tr|u|ul|var|wbr"
)
NUMBER_WITH_UNIT = r"[0-9]+(?:\.[0-9]+)?[ \t]?(?:%|％|秒|分|時間|件|ms|ミリ秒|台|回|日)"
NOT_IN_PLACEHOLDER = r"<>\n=/$&\"'`|\\"
PLACEHOLDER = re.compile(
    r"(?<![A-Za-z])(?:TODO|TBD|FIXME|XXX)(?![A-Za-z])"
    r"|要記入|○○|〇〇|●●|××"
    r"|\{\{[^{}]*\}\}"
    rf"|(?<![A-Za-z0-9<])<(?!(?i:{HTML_TAGS})>)"
    r"(?:[a-z][a-z0-9]*(?:[_-][a-z0-9]+)*|[A-Za-z][A-Za-z0-9]*(?:[_-][A-Za-z0-9]+)+)>"
    rf"|(?<!<)<(?!{NUMBER_WITH_UNIT})(?=[^{NOT_IN_PLACEHOLDER}]*[{JAPANESE}])"
    rf"[^\s!\-{NOT_IN_PLACEHOLDER}][^{NOT_IN_PLACEHOLDER}]{{0,58}}(?<![\s\-])>"
    r"|＜[^\s＜＞、。,]{1,30}＞"
)

Table = namedtuple("Table", "line header rows headed")


def cells(row):
    """表の行をセルの一覧にする。`\\|` は列の区切りでなく、セルの中の | として扱う。"""
    s = row.strip()
    if s.startswith("|"):
        s = s[1:]
    if s.endswith("|") and not s.endswith("\\|"):
        s = s[:-1]
    return [c.strip().replace("\\|", "|") for c in CELL_DELIMITER.split(s)]


def normalized(value):
    """全角の英数字と記号、HTML の文字参照、強調とコードの記号の違いをなくす。"""
    text = re.sub(r"(?i)<br[ \t]*/?>", "、", html.unescape(value))
    text = unicodedata.normalize("NFKC", text).replace("**", "").replace("`", "")
    return re.sub(r"[ \t]+", " ", text).strip()


def undecided(value, pattern=UNDECIDED):
    """「未定」「-」などの、決まっていないことを示す値か。空の値は、空欄として別に出す。"""
    if not value.strip():
        return False
    text = MARKUP.sub("", normalized(value)).strip()
    return not text or pattern.match(text) is not None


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


def operation_ids(value):
    """操作ID の欄を集合にする。「API-003、API-005」と「API-003 から API-005」と「API-003〜005」を読む。"""
    ids = set(ID_TOKEN.findall(value))
    for first, last in ID_RANGE.findall(value):
        ids.update(f"API-{number:03d}" for number in range(int(first), int(last) + 1))
    return ids


def error_codes(value):
    """エラーコードの欄を一覧にする。コードとして読める語が無ければ、値の全体を返す。"""
    text = re.sub(r"\([^()]*\)", " ", value)
    codes = [part for part in re.split(r"[、,/・\s]+", text) if ERROR_CODE.fullmatch(part)]
    return codes or [value]


class ApiDesign:
    def __init__(self, path):
        with open(path, encoding="utf-8") as f:
            self.lines = f.read().split("\n")
        self.in_code = []
        self.headings = []  # (行の添字, 階層, 番号を除いた題)
        self.code_blocks = []  # (始まりの添字, 終わりの添字)
        self.problems = []  # (行の添字か None, 文言)
        self.endpoints = {}  # {操作ID: 一覧の行}
        self.id_lines = set()  # 操作ID を定義した行と、詳細定義の見出しの行の添字
        self._scan()
        self.all_tables = self._read_tables()

    def _scan(self):
        fence = None
        start = 0
        for i, line in enumerate(self.lines):
            m = FENCE.match(line)
            if fence is None:
                if m:
                    fence, start = m.group(1), i
                    self.in_code.append(True)
                    continue
                self.in_code.append(False)
                h = HEADING.match(line)
                if h:
                    title = NUMBERING.sub("", normalized(h.group(2))).strip()
                    self.headings.append((i, len(h.group(1)), title))
            else:
                self.in_code.append(True)
                if (m and m.group(1)[0] == fence[0] and len(m.group(1)) >= len(fence)
                        and not m.group(2).strip()):
                    self.code_blocks.append((start, i))
                    fence = None
        if fence is not None:
            self.code_blocks.append((start, len(self.lines) - 1))

    def _read_tables(self):
        """文書の表を全部読む。セルは normalized を通した値で持つ。"""
        groups, rows = [], []
        for i, line in enumerate(self.lines):
            if not self.in_code[i] and line.strip().startswith("|"):
                rows.append((i, cells(line)))
            elif rows:
                groups.append(rows)
                rows = []
        if rows:
            groups.append(rows)
        tables = []
        for rows in groups:
            line, header = rows[0]
            headed = len(rows) > 1 and all(SEPARATOR_CELL.match(c) for c in rows[1][1])
            tables.append(Table(
                line, [re.sub(r"\s", "", normalized(c)) for c in header],
                [(i, [normalized(c) for c in values]) for i, values in rows[2 if headed else 1:]], headed))
        return tables

    def ng(self, index, message):
        self.problems.append((index, message))

    def tables(self, start, end):
        return [t for t in self.all_tables if start < t.line < end and t.headed]

    def region_end(self, index, level):
        """見出しの範囲の終わり。同じか上の階層の、次の見出しの添字を返す。"""
        for i, other, _ in self.headings:
            if i > index and other <= level:
                return i
        return len(self.lines)

    def text_lines(self, start, end):
        """表、コード、見出し、引用、空行を除いた本文を [(行の添字, 文)] で返す。"""
        result = []
        for i in range(start + 1, end):
            line = self.lines[i]
            s = line.strip()
            if self.in_code[i] or not s or s.startswith("|") or HEADING.match(line) or QUOTE.match(line):
                continue
            result.append((i, normalized(LIST_ITEM.sub("", line))))
        return result

    # ---- 章と表の形 ----

    def check_structure(self):
        found = {}
        for i, level, title in self.headings:
            if level != 2 or title not in REQUIRED:
                continue
            if title in found:
                self.ng(i, f"必須の章「{title}」が2回あります。1つにまとめる")
            else:
                found[title] = (i, self.region_end(i, 2))
        for name in REQUIRED:
            if name not in found:
                self.ng(None, f"必須の章「{name}」がありません")
        present = [name for name in REQUIRED if name in found]
        if sorted(present, key=lambda name: found[name][0]) != present:
            self.ng(None, "必須の章の順が違います。" + "、".join(REQUIRED) + "の順に並べる")
        for title, (start, end) in found.items():
            if not self.text_lines(start, end) and not any(start < t.line < end for t in self.all_tables):
                self.ng(start, f"章「{title}」の中身がありません")
        return found

    def check_table_shapes(self):
        for table in self.all_tables:
            if not table.headed:
                self.ng(table.line, "表に、見出しの行と区切りの行 (|---|) がありません。"
                                    "表の途中の空行を消すか、分けた表にも見出しを書く")
                continue
            for i, values in table.rows:
                if len(values) > len(table.header):
                    self.ng(i, "表の行のセルが見出しの列より多くあります。セルの中の | は \\| と書く")

    def read_rows(self, name, required, start, end):
        """必須の列の過半がある表を、書いた順につないで読む。(表の数, 行の一覧) を返す。

        過半に満たない表は補助の表とみなす。分けた表の片方で列を書き忘れたときは、過半があるので列の欠落を出す。
        """
        main = [t for t in self.tables(start, end)
                if 2 * sum(column in t.header for column in required) > len(required)]
        result = []
        for table in main:
            missing = [column for column in required if column not in table.header]
            if missing:
                self.ng(table.line, f"{name}の表に必須の列{joined(missing)}がありません")
            if not table.rows:
                self.ng(table.line, f"{name}の表に行がありません")
            for number, (i, values) in enumerate(table.rows, start=1):
                row = dict.fromkeys(required, "")
                row.update(zip(table.header, values))
                key = row[required[0]] or f"表の{number}行目"
                row["_line"] = i
                row["_name"] = f"{name}「{key}」"
                for column in required:
                    if column not in missing:
                        self.check_cell(row, column)
                result.append(row)
        return len(main), result

    def check_cell(self, row, column):
        """空欄と未定の値を出す。未定の値は空にして、形式の違反を重ねて出さない。"""
        value = row[column]
        if not value:
            self.ng(row["_line"], f"{row['_name']}の「{column}」が空です")
            return
        if column == "状態" or (column in ("確認先", "期限") and row.get("状態") == "解決済み"):
            return
        pattern = UNDECIDED_WORD_ONLY if column == "内容" else UNDECIDED
        if undecided(value, pattern) or (column in NEEDS_REASON and NONE_ONLY.fullmatch(value)):
            self.ng(row["_line"], f"{row['_name']}の「{column}」が未設定です (「{value}」)")
            row[column] = ""

    def check_metadata(self):
        first = next((i for i, level, _ in self.headings if level == 2), len(self.lines))
        fields = {}
        line = None
        for table in self.tables(-1, first):
            if {"項目", "内容"} <= set(table.header):
                line = table.line if line is None else line
                for i, values in table.rows:
                    row = dict(zip(table.header, values))
                    fields[row.get("項目", "")] = (i, row.get("内容", ""))
        if line is None:
            self.ng(None, "先頭に「項目」と「内容」の列を持つ設計の前提の表がありません。" + "、".join(METADATA_FIELDS) + "を書く")
            return
        for name in METADATA_FIELDS:
            if name not in fields:
                self.ng(line, f"設計の前提の表に「{name}」がありません")
                continue
            i, value = fields[name]
            if not value:
                self.ng(i, f"設計の前提の表の「{name}」が空です")
            elif undecided(value):
                self.ng(i, f"設計の前提の表の「{name}」が未設定です (「{value}」)")
            elif name == "最終更新日" and not valid_date(value) and not PLACEHOLDER.search(value):
                self.ng(i, f"最終更新日「{value}」が 2026-12-25 の形式 (YYYY-MM-DD) の実在する日付ではありません")

    def label_content(self, start, end, label):
        """見出し語の行の添字と中身を返す。中身は、同じ行と、続く行と箇条書きの一覧。"""
        def match(i, names):
            pattern = "|".join(map(re.escape, names))
            return re.match(rf"(?:[-*+] )?(?:{pattern}) ?: ?(.*)$", normalized(self.lines[i]))

        for i in range(start + 1, end):
            m = None if self.in_code[i] else match(i, (label,))
            if not m:
                continue
            parts = [m.group(1).strip()]
            blank = False
            for j in range(i + 1, end):
                line = self.lines[j]
                if not line.strip():
                    blank = True
                    continue
                item = LIST_ITEM.match(line)
                if (self.in_code[j] or line.strip().startswith("|") or HEADING.match(line) or QUOTE.match(line)
                        or match(j, ALL_LABELS) or (blank and not item)):
                    break
                parts.append(normalized(LIST_ITEM.sub("", line)))
                blank = False
            return i, [part for part in parts if part]
        return None, []

    def check_labels(self, title, start, end):
        counts = {}
        for label in REQUIRED_LABELS[title]:
            line, parts = self.label_content(start, end, label)
            if line is None:
                self.ng(start, f"章「{title}」に「{label}:」の行がありません")
                continue
            if not parts:
                self.ng(line, f"「{label}」の中身がありません。同じ行か、次の箇条書きに書く")
                continue
            bad = [part for part in parts if undecided(part)]
            if not bad and label in NEEDS_REASON and NONE_ONLY.fullmatch(parts[0]) and len(parts) == 1:
                bad = parts
            text = "、".join(parts)
            if bad:
                self.ng(line, f"「{label}」が未設定です (「{bad[0]}」)")
            elif PLACEHOLDER.search(text):
                continue
            elif label in ("既定の件数", "上限の件数"):
                m = ITEM_COUNT.search(text)
                if m:
                    counts[label] = (line, int(m.group(1).replace(",", "")))
                else:
                    self.ng(line, f"「{label}」に件数 (例: 20 件) がありません")
            elif label == "廃止の予告期間" and not PERIOD.search(text):
                self.ng(line, "「廃止の予告期間」に期間の数値と単位 (例: 6 か月) がありません")
            # ページングをしないと決めた API では、件数や並び順を求めない
            if title == "ページング" and label == "方式" and NONE_WITH_REASON.match(text):
                return
        if len(counts) == 2 and counts["既定の件数"][1] > counts["上限の件数"][1]:
            self.ng(counts["既定の件数"][0], f"既定の件数 {counts['既定の件数'][1]} 件が、"
                                             f"上限の件数 {counts['上限の件数'][1]} 件より多くなっています")

    # ---- 章ごとの検査 ----

    def check_endpoints(self, rows):
        routes = {}
        for row in rows:
            self.id_lines.add(row["_line"])
            op, method, path = row["操作ID"], row["メソッド"].upper(), row["パス"]
            row["メソッド"] = method
            if op:
                if not OPERATION_ID.fullmatch(op):
                    self.ng(row["_line"], f"操作ID「{op}」が API-001 の形式ではありません")
                if op in self.endpoints:
                    first = self.endpoints[op]["_line"] + 1
                    self.ng(row["_line"], f"操作ID「{op}」が重複しています (最初は{first}行目)")
                else:
                    self.endpoints[op] = row
            if PLACEHOLDER.search(method + " " + path):
                continue
            if method and method not in SAFE_METHODS + UPDATE_METHODS:
                self.ng(row["_line"], f"{row['_name']}のメソッド「{method}」が "
                                      + "、".join(SAFE_METHODS + UPDATE_METHODS) + " のどれでもありません")
            if path and not re.match(r"/|https?://", path):
                self.ng(row["_line"], f"{row['_name']}のパス「{path}」が / で始まっていません")
            if method and path:
                if (method, path) in routes:
                    self.ng(row["_line"], f"「{method} {path}」が重複しています (最初は{routes[method, path] + 1}行目)")
                else:
                    routes[method, path] = row["_line"]

    def check_details(self, start, end):
        seen = {}
        for i, level, title in self.headings:
            m = DETAIL_HEADING.match(title) if start < i < end else None
            if not m:
                continue
            self.id_lines.add(i)
            op, method, path = m.groups()
            if op in seen:
                self.ng(i, f"詳細定義「{op}」が重複しています (最初は{seen[op] + 1}行目)")
            else:
                seen[op] = i
            if op not in self.endpoints:
                self.ng(i, f"詳細定義「{op}」がエンドポイント一覧にありません")
            elif not method:
                self.ng(i, f"詳細定義「{op}」の見出しにメソッドとパスがありません。「{op} GET /v1/items」の形で書く")
            else:
                row = self.endpoints[op]
                listed, written = f"{row['メソッド']} {row['パス']}", f"{method.upper()} {path}"
                if row["メソッド"] and row["パス"] and listed != written:
                    self.ng(i, f"詳細定義「{op}」の「{written}」が、エンドポイント一覧の「{listed}」"
                               f" ({row['_line'] + 1}行目) と違います")
            self.check_detail_body(op, i, self.region_end(i, level))
        return seen

    def check_detail_body(self, op, start, end):
        for name, required in DETAIL_TABLES.items():
            regions = [(i, self.region_end(i, level)) for i, level, title in self.headings
                       if start < i < end and re.match(name + r"(?:$|[ (:])", title)]
            if not regions:
                self.ng(start, f"詳細定義「{op}」に「{name}」の見出しがありません")
                continue
            count, texts = 0, []
            for region in regions:
                count += self.read_rows(f"{op} の{name}", required, *region)[0]
                texts += self.text_lines(*region)
            bad = [(i, text) for i, text in texts if undecided(text)]
            for i, text in bad:
                self.ng(i, f"詳細定義「{op}」の「{name}」が未設定です (「{text}」)")
            if bad:
                continue
            line = regions[0][0]
            if not count and not any(NONE_IN_TEXT.search(text) for _, text in texts):
                self.ng(line, f"詳細定義「{op}」の「{name}」に{joined(required)}の列を持つ表がありません。"
                              "無いときは「なし」と書く")
            titles = [title for i, _, title in self.headings if i in [region[0] for region in regions]]
            if name == "レスポンス" and not any(
                    SUCCESS_STATUS.search(text) for text in titles + [text for _, text in texts]):
                self.ng(line, f"詳細定義「{op}」の「レスポンス」に成功時のステータスコード (例: 200) がありません")

    def check_missing_details(self, details):
        for op, row in self.endpoints.items():
            if op not in details:
                self.ng(row["_line"], f"エンドポイント「{op}」の詳細定義が、章「{DETAIL_SECTION}」にありません")

    def check_roles(self, rows):
        roles = [row["ロール"] for row in rows if row["ロール"] and not PLACEHOLDER.search(row["ロール"])]
        for row in self.endpoints.values():
            value = row["認可"]
            if not value or not roles or PLACEHOLDER.search(value) or PUBLIC.search(value):
                continue
            if not any(role in value for role in roles):
                self.ng(row["_line"], f"{row['_name']}の認可「{value}」に、認証認可の表のロールがありません")

    def check_error_table(self, rows):
        """エラー体系の表を見て、定義したエラーコードの集合を返す。"""
        defined = {}
        for row in rows:
            code, status = row["エラーコード"], row["HTTPステータス"]
            if code and not PLACEHOLDER.search(code):
                if not ERROR_CODE.fullmatch(code):
                    self.ng(row["_line"], f"エラーコード「{code}」が英数字の1語ではありません (例: RESERVATION_CONFLICT)")
                if code in defined:
                    self.ng(row["_line"], f"エラーコード「{code}」が重複しています (最初は{defined[code] + 1}行目)")
                defined.setdefault(code, row["_line"])
            if status and not PLACEHOLDER.search(status) and not ERROR_STATUS.match(status):
                self.ng(row["_line"], f"{row['_name']}の HTTPステータス「{status}」が 400 番台か 500 番台ではありません")
        return defined

    def check_error_references(self, defined, definition_lines):
        """「エラーコード」の列、本文の「409 の `CODE`」、エラーの JSON の例のコードが、表にあるか。"""
        used = []
        for table in self.all_tables:
            if not table.headed or "エラーコード" not in table.header:
                continue
            column = table.header.index("エラーコード")
            for i, values in table.rows:
                value = values[column] if column < len(values) else ""
                if (i in definition_lines or not value or undecided(value) or PLACEHOLDER.search(value)
                        or NONE_ONLY.fullmatch(value)):
                    continue
                used += [(i, code) for code in error_codes(value)]
        for i, line in enumerate(self.lines):
            if not self.in_code[i]:
                for m in CODE_IN_TEXT.finditer(unicodedata.normalize("NFKC", line)):
                    used += [(i, code) for code in re.findall(r"`([^`]+)`", m.group(1))
                             if code not in SAFE_METHODS + UPDATE_METHODS]
        for start, end in self.code_blocks:
            if JSON_ERROR.search("\n".join(self.lines[start:end + 1])):
                used += [(i, code) for i in range(start, end + 1) for code in JSON_CODE.findall(self.lines[i])
                         if not PLACEHOLDER.search(code)]
        for i, code in sorted(set(used)):
            if code not in defined:
                self.ng(i, f"エラーコード「{code}」がエラー体系の表に定義されていません")

    def check_idempotency(self, rows):
        covered = {}
        for row in rows:
            value = row["操作ID"]
            if not value or PLACEHOLDER.search(value):
                continue
            ids = operation_ids(value)
            if not ids:
                self.ng(row["_line"], f"{row['_name']}の操作IDを読めません。API-003 の形で書く")
            literal = ID_TOKEN.findall(value)
            for _, last in ID_RANGE.findall(value):
                # 「API-003〜009」の後ろの番号。API- の付いた ID は check_references で見る
                if f"API-{last}" not in literal and f"API-{last}" not in self.endpoints:
                    self.ng(row["_line"], f"エンドポイント一覧に存在しない操作ID「API-{last}」を参照しています")
            for op in sorted(ids):
                if op in covered:
                    self.ng(row["_line"], f"「{op}」の冪等性の方針が2回あります (最初は{covered[op] + 1}行目)")
                else:
                    covered[op] = row["_line"]
        for op, row in self.endpoints.items():
            method = row["メソッド"]
            if method and method not in SAFE_METHODS and not PLACEHOLDER.search(method) and op not in covered:
                self.ng(row["_line"], f"更新系の操作「{op}」({method}) の方針が、章「冪等性」の表にありません")

    def check_open_questions(self, count, rows, start, end):
        if not count and not any(NONE_IN_TEXT.search(text) for _, text in self.text_lines(start, end)):
            self.ng(start, f"章「未確認事項」に{joined(REQUIRED_TABLES['未確認事項'])}の列を持つ表がありません。"
                           "無いときは「なし」と書く")
        for row in rows:
            value = row["期限"]
            if (value and not undecided(value) and not NONE_ONLY.fullmatch(value)
                    and not PLACEHOLDER.search(value) and not valid_date(value)):
                self.ng(row["_line"], f"{row['_name']}の期限「{value}」が 2026-12-25 の形式 (YYYY-MM-DD) の実在する日付ではありません")

    def check_references(self):
        for i, line in enumerate(self.lines):
            if self.in_code[i] or i in self.id_lines:
                continue
            for op in sorted(set(ID_TOKEN.findall(unicodedata.normalize("NFKC", line)))):
                if op not in self.endpoints:
                    self.ng(i, f"エンドポイント一覧に存在しない操作ID「{op}」を参照しています")

    def check_wording(self):
        quoted_before = False
        for i, line in enumerate(self.lines):
            for m in PLACEHOLDER.finditer(line):
                self.ng(i, f"未記入の印「{m.group(0)}」が残っています")
            quoted = not self.in_code[i] and QUOTE.match(line) is not None
            if quoted and not quoted_before:
                self.ng(i, "テンプレートの書き方の説明 (行頭が「>」の引用) が残っています。消す。"
                           "人の発言などを引用するときは、コードブロックに入れる")
            quoted_before = quoted

    def run(self):
        found = self.check_structure()
        self.check_table_shapes()
        self.check_metadata()
        rows, counts = {}, {}
        for title, required in REQUIRED_TABLES.items():
            counts[title], rows[title] = 0, []
            if title not in found:
                continue
            counts[title], rows[title] = self.read_rows(title, required, *found[title])
            # 冪等性は更新系の操作があるときだけ、未確認事項は「なし」と書いてないときだけ、表が要る
            if not counts[title] and title not in ("冪等性", "未確認事項"):
                self.ng(found[title][0], f"章「{title}」に{joined(required)}の列を持つ表がありません")
        self.check_endpoints(rows["エンドポイント一覧"])
        details = self.check_details(*found[DETAIL_SECTION]) if DETAIL_SECTION in found else {}
        self.check_missing_details(details)
        self.check_roles(rows["認証認可"])
        defined = self.check_error_table(rows["エラー体系"])
        self.check_error_references(defined, {row["_line"] for row in rows["エラー体系"]})
        self.check_idempotency(rows["冪等性"])
        for title in REQUIRED_LABELS:
            if title in found:
                self.check_labels(title, *found[title])
        if "未確認事項" in found:
            self.check_open_questions(counts["未確認事項"], rows["未確認事項"], *found["未確認事項"])
        self.check_references()
        self.check_wording()
        return sorted(self.problems, key=lambda p: -1 if p[0] is None else p[0])


def main(argv):
    if len(argv) != 2:
        print("使い方: api-design-check.py <設計書.md>", file=sys.stderr)
        return 2
    path = argv[1]
    try:
        document = ApiDesign(path)
    except (OSError, UnicodeDecodeError) as e:
        print(f"設計書を読めません: {path} ({e})", file=sys.stderr)
        return 2
    problems = document.run()
    print(f"検査: {path}")
    for index, message in problems:
        where = "" if index is None else f"{index + 1}行目: "
        print(f"[NG] {where}{message}")
    print(f"NG: {len(problems)}件")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
