#!/usr/bin/env python3
"""システム移行・リリース切り替えのカットオーバー計画書の構成と記載ルールの機械検査。

Markdown の計画書を読み、次の違反を [NG] の行で出す。標準ライブラリだけで動き、
ネットワークには接続しない。

- 必須の8章 (移行範囲、前提条件、タイムライン、作業手順と担当、Go/No-Go 判定基準、
  切り戻し手順、切り替え後の確認項目、連絡体制) が `##` の見出しで 1回ずつ、この順にない。
  見出しの先頭の番号 (「1. 」など) は無視する。章の中身がない
- 先頭の計画の前提の表に、計画名、対象システム、移行責任者、T0 の日時、時間帯、最終更新日がない。
  T0 の日時が YYYY-MM-DD HH:MM の、最終更新日が YYYY-MM-DD の実在する日時でない
- タイムライン、作業手順と担当、Go/No-Go 判定基準、切り戻し手順、切り替え後の確認項目、
  連絡体制の表に必須の列がない。行がない。必須の列が空である。
  必須の列がそろう表が章に2つ以上あるときは、書いた順につないで1つの表として見る
- 移行責任者、判定者、切り戻しの判断者と、表の担当・確認者などの列が「未定」「-」などである
- タイムラインと作業手順の時点が T-1日、T0、T+30分 の形でない。タイムラインの時点か日時が
  古い順でない。切り替え前 (T-)、T0、切り替え後 (T+) の行のどれかがない。
  T0 の行の日時が計画の前提の表の T0 の日時と違う
- Go/No-Go 判定基準に、判定の時点、判定者、No-Go のときの対応の行がないか、中身がない。
  判定の時点が T0 より後である
- 切り戻し手順に、切り戻しを判断する条件、切り戻しの判断者、切り戻しの判断期限の行がないか、
  中身がない。判断期限が T0 より後の時点でない
- 判定の時点と切り戻しの判断期限が、タイムラインの時点にない
- TODO、TBD、○○、<計画名>、<service-name> などの未記入の印が残っている。
  ヒアドキュメントとリダイレクト (<<EOF、<input.sql)、比較式 ($3<5、<=、<->、<100 件)、
  型の引数 (List<String>)、主な HTML 要素 (<kbd>、<BR>、</details>) は印とみなさない
- テンプレートの書き方の説明 (行頭が「>」の引用) が残っている

章や表の位置を読むときはコードブロックを見ない。未記入の印は、コマンドの写しに残ることがあるため、
コードブロックとインラインコードの中も見る。検出できないことは SKILL.md の「検査スクリプト」の節に書く。

使い方: cutover-check.py <計画書.md>
終了コード: 0 は違反なし、1 は違反あり、2 は引数の誤りか読めないファイル
"""
import re
import sys
from datetime import datetime

REQUIRED = (
    "移行範囲", "前提条件", "タイムライン", "作業手順と担当", "Go/No-Go 判定基準",
    "切り戻し手順", "切り替え後の確認項目", "連絡体制",
)

REQUIRED_TABLES = {
    "タイムライン": ("時点", "日時", "作業", "担当"),
    "作業手順と担当": ("番号", "時点", "作業", "担当", "完了の確認"),
    "Go/No-Go 判定基準": ("判定項目", "Go の条件", "確認方法", "確認者"),
    "切り戻し手順": ("手順", "作業", "担当", "完了の確認"),
    "切り替え後の確認項目": ("確認項目", "確認方法", "合格の基準", "担当"),
    "連絡体制": ("役割", "連絡先", "連絡する場面"),
}

# 章の中に「見出し語: 中身」の行で書く項目。中身は同じ行か、次の箇条書きに書く
REQUIRED_LABELS = {
    "Go/No-Go 判定基準": ("判定の時点", "判定者", "No-Go のときの対応"),
    "切り戻し手順": ("切り戻しを判断する条件", "切り戻しの判断者", "切り戻しの判断期限"),
}

# 人や役割を書く見出し語、計画の前提の表の項目、表の列。「未定」「-」のままにしない
OWNER_LABELS = ("判定者", "切り戻しの判断者")
OWNER_FIELD = "移行責任者"
OWNER_COLUMNS = ("担当", "担当者", "確認者", "確認する人", "判定者", "判断者")

METADATA_FIELDS = ("計画名", "対象システム", "移行責任者", "T0 の日時", "時間帯", "最終更新日")

FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")
HEADING = re.compile(r"^(#{1,6})[ \t]+(.*?)[ \t]*#*[ \t]*$")
NUMBERING = re.compile(r"^[0-9]+(?:\.[0-9]+)*[.．、]?[ \t]*")
SEPARATOR_CELL = re.compile(r"^:?-+:?$")
CELL_DELIMITER = re.compile(r"(?<!\\)\|")
QUOTE = re.compile(r"^ {0,3}>[ \t]?")
DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
DATETIME = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2} [0-9]{2}:[0-9]{2}")
LIST_ITEM = re.compile(r"^[ \t]*(?:[-*+]|[0-9]+[.)])[ \t]+")

# T0 からの相対の時点。T0、T-1日、T-2時間、T+30分 のように、符号と数と単位 (日・時間・分) を1つずつ書く。
# 符号は半角の「-」「+」と、全角の「−」(U+2212) を受け付ける
T_POINT = re.compile(r"(?<![A-Za-z0-9])T(?:0|([-+−])([0-9]+)(日|時間|分))(?![0-9])")
# 期限が「T0 まで」「T0 に」の形か、時点だけで終わる形。これ以外の T0 は、期限を数える基準とみなす
POINT_ENDS = re.compile(r"[ \t]*(?:[(（][^()（）]*[)）])?[ \t]*(?:まで|迄|に(?!対)|$)")
# 「T-2時間 の 5 時間後 (T+3時間)」の、時点と括弧の間
OFFSET_WORDS = re.compile(r"[ \t]*の[^()（）]*[0-9][ \t]*(?:日|時間|分)[ \t]*[前後][ \t]*[(（][^()（）]*")
# 括弧の中の時点の後にあれば、期限の言い換えでなく、別の出来事の説明とみなす
PARTICLE = re.compile(r"[ \t]*(?:の|に|から|より|を|は|が|で|以降)")
UNITS = {"日": 24 * 60, "時間": 60, "分": 1}
POINT_FORM = "T-1日、T0、T+30分 の形 (T、符号、数、単位の日・時間・分)"
DATETIME_FORM = "2026-11-14 22:00 の形式 (YYYY-MM-DD HH:MM、24時間制)"

# 担当や判断者が決まっていないことを示す値。「未定。後日決める」「担当者未定」も含む。
# 「未定義の値の担当」のような語の一部と、「- DB 担当」のような記号の後に中身がある値は含まない
NO_OWNER = re.compile(
    r"[\s(（*`]*"
    r"(?:(?:(?:担当|判断|判定|確認|責任)者?(?:は|が)?)?"
    r"(?:未定|未確定|未設定|未決(?:定)?|不明|なし|無し|調整中|検討中|要確認|要検討|[nN]/?[aA])(?=$|[\s。、,.:：()（）*`])"
    r"|[-‐–—―−－ー/／?？…]+[\s)）*`]*(?:$|[。(（]))"
)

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

# runbook-writer の runbook-check.py と同じ判定にそろえる
PLACEHOLDER = re.compile(
    r"(?<![A-Za-z])(?:TODO|TBD|FIXME|XXX)(?![A-Za-z])"
    r"|未記入|要記入|○○|〇〇|●●|××"
    r"|\{\{[^{}]*\}\}"
    # <service-name>、<namespace>、<SERVICE_NAME> のような英字の印。
    # 直前が英数字 (List<string>、$3<5) と、直前が < (<<EOF のヒアドキュメント) のときは印にしない。
    # PascalCase や大文字だけの1語 (<String>、<BR>) と、主な HTML 要素 (<kbd>、<details>) も除く
    rf"|(?<![A-Za-z0-9<])<(?!(?i:{HTML_TAGS})>)"
    r"(?:[a-z][a-z0-9]*(?:[_-][a-z0-9]+)*|[A-Za-z][A-Za-z0-9]*(?:[_-][A-Za-z0-9]+)+)>"
    # <計画名>、<T+3時間 の形の時点>、<2026-11-14 22:00 の形式の日時> のような日本語を含む印。
    # 中の空白は許すが、先頭と末尾の空白、先頭の「!」「-」、末尾の「-」は許さない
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


def parse_time(value):
    """YYYY-MM-DD HH:MM の実在する日時なら datetime を、そうでなければ None を返す。"""
    if not DATETIME.fullmatch(value):
        return None
    try:
        return datetime.strptime(value, "%Y-%m-%d %H:%M")
    except ValueError:
        return None


def minutes_of(match):
    """T_POINT に当たった時点を、T0 からの分に直す。"""
    if match.group(1) is None:
        return 0
    sign = 1 if match.group(1) == "+" else -1
    return sign * int(match.group(2)) * UNITS[match.group(3)]


def point_of(text):
    """セルの値が時点だけなら T0 からの分を、そうでなければ None を返す。"""
    m = T_POINT.fullmatch(text.strip())
    return None if m is None else minutes_of(m)


def main_point(text):
    """文章から、判定や期限の時点を1つ選んで返す。時点がなければ None を返す。

    最初の文の最初の時点を使う。ただし「T0 の 3 時間後 (T+3時間)」のように、最初の時点が
    数え始めの基準のときは、括弧の中の言い換えか、後に続く時点を使う。
    """
    sentence = next((s for s in text.split("。") if T_POINT.search(s)), None)
    if sentence is None:
        return None
    first, *rest = T_POINT.finditer(sentence)
    if POINT_ENDS.match(sentence, first.end()):
        return first
    inside, outside = [], []
    for m in rest:
        before = sentence[:m.start()]
        if len(re.findall("[(（]", before)) > len(re.findall("[)）]", before)):
            if not PARTICLE.match(sentence, m.end()):
                inside.append(m)
        else:
            outside.append(m)
    if minutes_of(first) == 0:
        return next((m for m in inside + outside if minutes_of(m) != 0), first)
    return next((m for m in inside if OFFSET_WORDS.fullmatch(sentence, first.end(), m.start())), first)


def joined(values):
    return "、".join(f"「{value}」" for value in values)


class CutoverPlan:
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
        """先頭の計画の前提の表を見る。T0 の日時を読めたら datetime を返す。"""
        first_section = len(self.lines)
        for i, level, _ in self.headings:
            if level == 2:
                first_section = i
                break
        tables = self.tables(-1, first_section)
        if not tables:
            self.ng(None, "先頭に計画の前提の表がありません。" + "、".join(METADATA_FIELDS) + "を書く")
            return None
        table_line, header, body = tables[0]
        if "項目" not in header or "内容" not in header:
            self.ng(table_line, "計画の前提の表は「項目」と「内容」の列で書く")
            return None
        item_col, content_col = header.index("項目"), header.index("内容")
        fields = {}
        for i, row in body:
            if item_col >= len(row):
                continue
            key = row[item_col]
            value = row[content_col] if content_col < len(row) else ""
            if key in fields:
                self.ng(i, f"計画の前提の表に項目「{key}」が2回あります")
            fields[key] = (i, value.strip())
        for name in METADATA_FIELDS:
            if name not in fields:
                self.ng(table_line, f"計画の前提の表に「{name}」がありません")
            elif not fields[name][1]:
                self.ng(fields[name][0], f"計画の前提の表の「{name}」が空です")
        if OWNER_FIELD in fields:
            i, value = fields[OWNER_FIELD]
            self.check_owner(i, value, f"計画の前提の表の「{OWNER_FIELD}」")
        t0 = None
        if "T0 の日時" in fields:
            i, value = fields["T0 の日時"]
            if value and not PLACEHOLDER.search(value):
                t0 = parse_time(value)
                if t0 is None:
                    self.ng(i, f"T0 の日時「{value}」が {DATETIME_FORM} の実在する日時ではありません")
        if "最終更新日" in fields:
            i, value = fields["最終更新日"]
            if value and not PLACEHOLDER.search(value) and not valid_date(value):
                self.ng(i, f"最終更新日「{value}」が 2026-11-07 の形式 (YYYY-MM-DD) の実在する日付ではありません")
        return t0

    def check_owner(self, index, value, where):
        """担当や判断者の値が「未定」「-」などなら違反にする。空と未記入の印は、別の違反として出す。"""
        if value and not PLACEHOLDER.search(value) and NO_OWNER.match(value):
            self.ng(index, f"{where}が「{value}」です。役割かチーム名を書く")

    def check_owner_columns(self, title, start, end):
        """章の中のすべての表で、担当や確認者の列を見る。必須の列の空欄は check_required_table が出す。"""
        required = REQUIRED_TABLES.get(title, ())
        for _, header, body in self.tables(start, end):
            complete = bool(required) and set(required) <= set(header)
            for i, row in body:
                for column, value in zip(header, row + [""] * (len(header) - len(row))):
                    if column not in OWNER_COLUMNS:
                        continue
                    if not value and not (complete and column in required):
                        self.ng(i, f"{title}の表の「{column}」が空です")
                    self.check_owner(i, value, f"{title}の表の「{column}」")

    def check_required_table(self, title, start, end):
        """必須の列と空欄を見る。必須の列がそろう表の行を、書いた順につないで返す。

        「事前」と「当日」のように表を分けてあっても、1つの表として扱う。
        (最初の表の見出しの行の添字, [(行の添字, 表の中の行番号, {列: 値})]) を返し、行が無ければ None を返す。
        """
        required = REQUIRED_TABLES[title]
        tables = self.tables(start, end)
        complete = [table for table in tables if set(required) <= set(table[1])]
        if not complete:
            if not tables:
                self.ng(start, f"章「{title}」に{joined(required)}の列を持つ表がありません")
                return None
            # 補助の表があってもよい。必須の列が最も多い表で、不足する列を出す
            best = max(tables, key=lambda table: sum(column in table[1] for column in required))
            missing = [column for column in required if column not in best[1]]
            self.ng(best[0], f"章「{title}」の表に必須の列{joined(missing)}がありません")
            return None
        rows = []
        for table_line, header, body in complete:
            if not body:
                self.ng(table_line, f"{title}の表に行がありません")
            for number, (i, values) in enumerate(body, start=1):
                row = dict(zip(header, values + [""] * (len(header) - len(values))))
                rows.append((i, number, row))
                for column in required:
                    if not row[column]:
                        self.ng(i, f"{title}の表の{number}行目で「{column}」が空です")
        return (complete[0][0], rows) if rows else None

    def check_timeline(self, table, t0):
        """タイムラインの時点と日時を見る。読めた時点 (T0 からの分) の集合を返す。"""
        table_line, rows = table
        points = []
        prev_point = None
        prev_time = None
        for i, _, row in rows:
            point, when = row["時点"], row["日時"]
            minutes = None
            if point and not PLACEHOLDER.search(point):
                minutes = point_of(point)
                if minutes is None:
                    self.ng(i, f"タイムラインの時点「{point}」が {POINT_FORM} ではありません")
                else:
                    if prev_point is not None and minutes < prev_point:
                        self.ng(i, f"タイムラインの時点「{point}」が前の行より前です。古い順に並べる")
                    prev_point = minutes
                    points.append(minutes)
            if when and not PLACEHOLDER.search(when):
                parsed = parse_time(when)
                if parsed is None:
                    self.ng(i, f"タイムラインの日時「{when}」が {DATETIME_FORM} の実在する日時ではありません")
                else:
                    if prev_time is not None and parsed < prev_time:
                        self.ng(i, f"タイムラインの日時「{when}」が前の行より前です。古い順に並べる")
                    prev_time = parsed
                    if minutes == 0 and t0 is not None and parsed != t0:
                        self.ng(i, f"タイムラインの T0 の日時「{when}」が計画の前提の表の「T0 の日時」と違います")
        if points:
            if not any(m < 0 for m in points):
                self.ng(table_line, "タイムラインに切り替え前 (T-) の時点がありません。準備と Go/No-Go の判定の時点を書く")
            if 0 not in points:
                self.ng(table_line, "タイムラインに T0 (切り替えの開始) の行がありません")
            if not any(m > 0 for m in points):
                self.ng(table_line, "タイムラインに切り替え後 (T+) の時点がありません。"
                                    "切り戻しの判断期限と切り替え後の確認の時点を書く")
        return set(points)

    def check_step_points(self, table):
        for i, number, row in table[1]:
            point = row["時点"]
            if point and not PLACEHOLDER.search(point) and point_of(point) is None:
                self.ng(i, f"作業手順と担当の表の{number}行目の時点「{point}」が {POINT_FORM} ではありません")

    def labeled(self, start, end, label):
        """章の中の「見出し語: 中身」の行を探し、(行の添字, 同じ行の中身, 次の箇条書き) を返す。"""
        for i in range(start + 1, end):
            if self.in_code[i]:
                continue
            s = self.lines[i].strip()
            if not s.startswith(label):
                continue
            rest = s[len(label):]
            if not rest or rest[0] not in ":：":
                continue
            value = rest[1:].strip()
            items = []
            j = i + 1
            while j < end and not self.in_code[j] and not self.lines[j].strip():
                j += 1
            while j < end and not self.in_code[j] and LIST_ITEM.match(self.lines[j]):
                item = LIST_ITEM.sub("", self.lines[j], count=1).strip()
                if item:
                    items.append(item)
                j += 1
            return i, value, items
        return None

    def check_labels(self, title, start, end):
        """必須の見出し語の行を見る。中身のある行を {見出し語: (行の添字, 中身)} で返す。"""
        result = {}
        for label in REQUIRED_LABELS[title]:
            found = self.labeled(start, end, label)
            if found is None:
                self.ng(start, f"章「{title}」に「{label}:」の行がありません")
                continue
            i, value, items = found
            content = value or "、".join(items)
            if not content:
                self.ng(i, f"「{label}」の中身がありません。同じ行か、次の箇条書きに書く")
                continue
            result[label] = (i, content)
            if label in OWNER_LABELS:
                self.check_owner(i, content, f"「{label}」")
        return result

    def point_label(self, labels, label, timeline):
        """見出し語の中身から時点を読み、(行の添字, 時点の文字列, T0 からの分) を返す。"""
        if label not in labels:
            return None
        i, content = labels[label]
        if PLACEHOLDER.search(content):
            return None
        m = main_point(content)
        if m is None:
            self.ng(i, f"「{label}」に {POINT_FORM} の時点がありません")
            return None
        minutes = minutes_of(m)
        if timeline is not None and minutes not in timeline:
            self.ng(i, f"「{label}」の時点「{m.group(0)}」がタイムラインにありません。タイムラインに行を足す")
        return i, m.group(0), minutes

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
        t0 = self.check_metadata()
        tables = {}
        for title in REQUIRED_TABLES:
            if title in found:
                tables[title] = self.check_required_table(title, *found[title])
        for title in found:
            self.check_owner_columns(title, *found[title])
        timeline = None
        if tables.get("タイムライン") is not None:
            # 読めた時点が1つもないときは、タイムラインとの突き合わせをしない
            timeline = self.check_timeline(tables["タイムライン"], t0) or None
        if tables.get("作業手順と担当") is not None:
            self.check_step_points(tables["作業手順と担当"])
        labels = {}
        for title in REQUIRED_LABELS:
            if title in found:
                labels.update(self.check_labels(title, *found[title]))
        go = self.point_label(labels, "判定の時点", timeline)
        if go is not None and go[2] > 0:
            self.ng(go[0], f"Go/No-Go の判定の時点「{go[1]}」が T0 より後です。切り替えを始める前か T0 に判定する")
        deadline = self.point_label(labels, "切り戻しの判断期限", timeline)
        if deadline is not None and deadline[2] <= 0:
            self.ng(deadline[0], f"切り戻しの判断期限「{deadline[1]}」が T0 より後の時点ではありません。"
                                 "切り替えを始めた後の、切り戻すかを決める最後の時点を書く")
        self.check_wording()
        return sorted(self.problems, key=lambda p: -1 if p[0] is None else p[0])


def main(argv):
    if len(argv) != 2:
        print("使い方: cutover-check.py <計画書.md>", file=sys.stderr)
        return 2
    path = argv[1]
    try:
        plan = CutoverPlan(path)
    except (OSError, UnicodeDecodeError) as e:
        print(f"計画書を読めません: {path} ({e})", file=sys.stderr)
        return 2
    problems = plan.run()
    print(f"検査: {path}")
    for index, message in problems:
        where = "" if index is None else f"{index + 1}行目: "
        print(f"[NG] {where}{message}")
    print(f"NG: {len(problems)}件")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
