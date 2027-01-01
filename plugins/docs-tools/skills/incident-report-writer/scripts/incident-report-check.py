#!/usr/bin/env python3
"""社内向けポストモーテムと顧客向け障害報告書の機械検査。

Markdown の文書を読み、次の違反を [NG] の行で出す。標準ライブラリだけで動き、
ネットワークには接続しない。

- 必須項目の欠落: 冒頭の表の項目、必須の7章、章ごとの表と列、空欄、未記入の印、テンプレートの説明文の残り
- 時系列の逆転: 時系列の表が古い順でない。時刻の形式の誤り、「発生」「復旧」の行の過不足も出す
- 復旧時間の不一致: 冒頭の表の発生日時・復旧日時・復旧時間と、本文の「復旧時間」「発生から復旧まで」の
  時間が、時系列の「発生」から「復旧」までと合わない
- 未確定原因の断定: 原因の状況が「調査中」なのに原因を言い切る文がある。原因の表の「推測」の行に推測と
  分かる表現がない。「未確認」の行で原因を言い切る。「確定」なのに「事実」の行がない
- 文書間の食い違い: 障害番号が同じ文書を2つ以上渡したとき、日時、復旧時間、原因の状況が違う

コードブロック、インラインコードの中は見ない。検出できないことは references/checker-and-details.md に書く。

使い方: incident-report-check.py <文書.md> [<文書.md> ...]
終了コード: 0 は違反なし、1 は違反あり、2 は引数の誤りか読めないファイル
"""
import bisect
import re
import sys
import unicodedata
from datetime import datetime

INTERNAL = "社内向けポストモーテム"
CUSTOMER = "顧客向け障害報告書"
KINDS = (INTERNAL, CUSTOMER)
CONFIRMED = "確定"
INVESTIGATING = "調査中"
CAUSE_STATUSES = (CONFIRMED, INVESTIGATING)

HEADER_ITEMS = (
    "文書の種類", "障害番号", "対象のサービス", "発生日時", "復旧日時", "復旧時間", "原因の状況", "報告日",
)
# 障害番号が同じ文書の間で、値がそろっていなければならない項目
SHARED_ITEMS = ("発生日時", "復旧日時", "復旧時間", "原因の状況")

REQUIRED = ("概要", "影響範囲", "時系列", "原因", "暫定対応", "恒久対応", "再発防止策")
REQUIRED_TABLES = {
    "影響範囲": ("項目", "影響"),
    "時系列": ("時刻", "区分", "出来事"),
    "原因": ("区分", "内容", "根拠または確認予定"),
    "再発防止策": ("対策", "期限", "状態"),
}
# 社内向けだけに要る列
INTERNAL_COLUMNS = {"再発防止策": ("担当",)}
# 値の形を個別に検査する列。空欄の検査と二重に出さない
FORMAT_COLUMNS = {"時刻", "区分", "期限", "状態"}

EVENT_KINDS = ("経過", "発生", "検知", "対応", "復旧", "終了")
FACT, GUESS, UNKNOWN = "事実", "推測", "未確認"
CAUSE_KINDS = (FACT, GUESS, UNKNOWN)
ACTION_STATES = ("未着手", "対応中", "完了")

# 欄に書いてあっても、記入したとみなさない値。「なし」は影響の欄で正しい答えになるため、担当の欄だけで使う
UNSET = {"", "-", "ー", "—", "–", "未定", "調整中", "検討中", "不明"}
NO_OWNER = UNSET | {"なし"}

FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")
HEADING = re.compile(r"^(#{1,6})[ \t]+(.*?)[ \t]*#*[ \t]*$")
NUMBERING = re.compile(r"^[0-9]+(?:\.[0-9]+)*[.．、]?[ \t]*")
SEPARATOR_CELL = re.compile(r"^:?-+:?$")
INLINE_CODE = re.compile(r"`[^`]*`")
CELL_DELIMITER = re.compile(r"(?<!\\)\|")
LIST_ITEM = re.compile(r"^(?:[-*+]|[0-9]+[.)])[ \t]+")
QUOTE = re.compile(r"^ {0,3}>")
TIMEZONE = re.compile(r"JST|UTC|GMT|日本時間|協定世界時")
TIME = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2} [0-9]{2}:[0-9]{2}")
DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")

PLACEHOLDER = re.compile(
    r"(?<![A-Za-z])(?:TODO|TBD|FIXME|XXX)(?![A-Za-z])"
    r"|未記入|要記入|○○|〇〇|●●|××"
    r"|\{\{[^{}]*\}\}"
    # <サービス名> のような印。不等号の組を印とみなさないよう、空白と読点を含まない短い中身に限る
    r"|<(?=[^<>]*[ぁ-んァ-ヶ一-龥])[^\s<>、。,]{1,30}>"
    r"|＜[^\s＜＞、。,]{1,30}＞"
)

# 文の区切り。「原因は〜であり、ほかは調査中」の前半を断定として拾うため、逆接と並列の読点でも切る
SENTENCE_END = re.compile(
    r"[。!?]|(?<=であり)、|(?<=だが)、|(?<=ですが)、|(?<=であるが)、|(?<=でしたが)、|(?<=だったが)、"
)

DURATION = (
    r"(?:(?P<days>[0-9]+) ?日(?:間)?(?:と)? ?)?"
    r"(?:(?P<hours>[0-9]+) ?時間(?P<half>半)? ?)?"
    r"(?:(?P<minutes>[0-9]+) ?分)?"
)
DURATION_ONLY = re.compile(DURATION + r"間?")
RECOVERY_MENTION = re.compile(
    r"(?:復旧時間|発生から復旧まで)(?P<gap>[^。0-9約]{0,12})(?P<about>約 ?)?(?=[0-9])" + DURATION
    + r"間?(?P<limit> ?(?:以内|以下|未満))?"
)

# 原因を言い切る形
CAUSE_ASSERTION = re.compile(
    r"原因は(?!、?(?:何|次の|以下|下の|別紙|別途))"
    r"|が、?(?:直接の?|根本の?|主な)?原因(?!か|では|究明|調査|分析)"
    r"|原因[をがも](?:特定|判明|確認|究明)"
    r"(?:し(?:た|ました)(?!後|あと|うえ|上で|ら|時点)|し、|でき(?:た|ました)(?!後|ら|時点)|済)"
    r"|原因だ?と(?:特定|断定|判明|確認)(?:し(?:た|ました)|され)"
    r"|に起因(?:する|し)|によるもの"
)
# 言い切っていないと分かる表現
HEDGE = re.compile(
    r"可能性|推測|推定|推察|考えられ|考えてい|とみて|と見て|思われ|疑い|疑わ|仮説|候補"
    r"|未確定|未確認|未特定|不明|調査中|確認中|調査を(?:続|継続|進)|調査して[いお]"
    r"|(?:特定|確定|判明|断定|確認)(?:は?でき|して|し|には?至って|には?至ら)(?:てい|てお|い|お)?"
    r"(?:ない|なかった|ません|りません|らず|ず)"
    r"|(?:分か|わか)って[いお](?:ない|なかった|ません|りません|らず)"
)
# 原因そのものでなく、後で伝える予定を書いた文
LATER_NOTICE = re.compile(r"(?:まで|次第|後日|改めて|あらためて).*(?:報告|お知らせ|連絡)")
# 「事実」の行にあると、区分と合わない表現
GUESS_IN_FACT = re.compile(r"可能性|と推測|と推定|考えられ|思われ")


def normalize(text):
    """全角の数字や記号をそろえ、太字の印を除く。"""
    return unicodedata.normalize("NFKC", text).replace("**", "")


def cells(row):
    """表の行をセルの一覧にする。`\\|` は列の区切りでなく、セルの中の | として扱う。"""
    s = row.strip()
    if s.startswith("|"):
        s = s[1:]
    if s.endswith("|") and not s.endswith("\\|"):
        s = s[:-1]
    return [c.strip().replace("\\|", "|") for c in CELL_DELIMITER.split(s)]


def parse_time(value):
    if not TIME.fullmatch(value):
        return None
    try:
        return datetime.strptime(value, "%Y-%m-%d %H:%M")
    except ValueError:
        return None


def valid_date(value):
    if not DATE.fullmatch(value):
        return False
    try:
        datetime.strptime(value, "%Y-%m-%d")
    except ValueError:
        return False
    return True


def duration_minutes(match):
    """DURATION に当たった部分を分の数にする。時間が書かれていなければ None。"""
    days, hours, minutes = match.group("days"), match.group("hours"), match.group("minutes")
    if days is None and hours is None and minutes is None:
        return None
    half = 30 if match.group("half") else 0
    return int(days or 0) * 1440 + int(hours or 0) * 60 + half + int(minutes or 0)


def parse_duration(value):
    """「53分」「1時間20分」を分の数にする。読めなければ None。"""
    m = DURATION_ONLY.fullmatch(normalize(value).strip())
    return duration_minutes(m) if m else None


def format_minutes(total):
    hours, minutes = divmod(total, 60)
    if not hours:
        return f"{minutes}分"
    return f"{hours}時間{minutes}分" if minutes else f"{hours}時間"


def split_sentences(text):
    """文を (先頭の位置, 文) で返す。"""
    result, begin = [], 0
    for m in SENTENCE_END.finditer(text):
        result.append((begin, text[begin:m.end()]))
        begin = m.end()
    if text[begin:].strip():
        result.append((begin, text[begin:]))
    return result


def asserts_cause(sentence):
    """1つの文が、推測や調査中と断らずに原因を言い切っていれば True。"""
    return bool(
        CAUSE_ASSERTION.search(sentence)
        and not HEDGE.search(sentence)
        and not LATER_NOTICE.search(sentence)
    )


def short(text, limit=30):
    text = text.strip()
    return text if len(text) <= limit else text[:limit] + "…"


class Document:
    def __init__(self, path):
        with open(path, encoding="utf-8-sig") as f:
            self.lines = f.read().split("\n")
        self.path = path
        self.in_code = []
        self.headings = []  # (行の添字, 階層, 番号を除いた題)
        self.problems = []  # (行の添字か None, 文言)
        self.header = {}  # 冒頭の表の項目 -> (行の添字, 値)。空欄の項目は入れない
        self.header_rows = set()
        self._scan()

    def _scan(self):
        fence = None
        for i, line in enumerate(self.lines):
            m = FENCE.match(line)
            if fence is None:
                self.in_code.append(bool(m))
                if m:
                    fence = m.group(1)
                    continue
                h = HEADING.match(line)
                if h:
                    title = NUMBERING.sub("", h.group(2)).strip()
                    self.headings.append((i, len(h.group(1)), title))
            else:
                self.in_code.append(True)
                if (m and m.group(1)[0] == fence[0] and len(m.group(1)) >= len(fence)
                        and not m.group(2).strip()):
                    fence = None

    def ng(self, index, message):
        self.problems.append((index, message))

    # ---- 文書の読み取り ----

    def sections(self):
        """`##` の章を (題, 見出しの行の添字, 章の終わりの添字) で返す。"""
        result = []
        for k, (i, level, title) in enumerate(self.headings):
            if level != 2:
                continue
            end = next((j for j, lv, _ in self.headings[k + 1:] if lv <= 2), len(self.lines))
            result.append((title, i, end))
        return result

    def tables(self, start, end):
        """start 行から end 行の手前までの表を (先頭の行の添字, 見出しのセル, [(行の添字, セル)]) で返す。"""
        result, rows = [], []
        for i in range(start, end + 1):
            if i < end and not self.in_code[i] and self.lines[i].strip().startswith("|"):
                rows.append((i, cells(self.lines[i])))
            elif rows:
                body = rows[1:]
                if body and all(SEPARATOR_CELL.match(c) for c in body[0][1]):
                    body = body[1:]
                result.append((rows[0][0], rows[0][1], body))
                rows = []
        return result

    def find_table(self, start, end, columns):
        for table in self.tables(start, end):
            if all(c in table[1] for c in columns):
                return table
        return None

    def sentences(self):
        """本文の文と表のセルの文を (行の添字, 文) で返す。引用とコードは除く。

        段落の中の改行はつなぎ、行をまたぐ文も1つの文として返す。
        """
        result, current = [], []

        def flush():
            if not current:
                return
            starts, pos = [], 0
            for _, s in current:
                starts.append(pos)
                pos += len(s)
            for begin, sentence in split_sentences("".join(s for _, s in current)):
                result.append((current[bisect.bisect_right(starts, begin) - 1][0], sentence))
            current.clear()

        for i, line in enumerate(self.lines):
            s = normalize(INLINE_CODE.sub("", line)).strip()
            if self.in_code[i] or QUOTE.match(line) or not s:
                flush()
            elif s.startswith("|"):
                flush()
                for cell in cells(s):
                    result.extend((i, sentence) for _, sentence in split_sentences(cell))
            elif HEADING.match(s):
                flush()
                result.append((i, s))
            else:
                item = LIST_ITEM.match(s)
                if item:
                    flush()
                    s = s[item.end():]
                current.append((i, s))
        flush()
        return result

    # ---- 必須項目 ----

    def check_header(self):
        end = next((i for i, level, _ in self.headings if level == 2), len(self.lines))
        table = self.find_table(0, end, ("項目", "内容"))
        if table is None:
            self.ng(None, "冒頭に「項目」「内容」の列を持つ表がありません。" + "、".join(HEADER_ITEMS) + "を書く")
            return
        top, columns, rows = table
        name_col, value_col = columns.index("項目"), columns.index("内容")
        values = {}
        for i, row in rows:
            self.header_rows.add(i)
            if name_col < len(row):
                values.setdefault(row[name_col], (i, row[value_col] if value_col < len(row) else ""))
        for name in HEADER_ITEMS:
            if name not in values:
                self.ng(top, f"冒頭の表に「{name}」の行がありません")
            elif values[name][1] in UNSET:
                self.ng(values[name][0], f"冒頭の表の「{name}」が記入されていません (「{values[name][1]}」)")
            else:
                self.header[name] = values[name]
        for name, allowed in (("文書の種類", KINDS), ("原因の状況", CAUSE_STATUSES)):
            if name in self.header and self.header[name][1] not in allowed:
                i, value = self.header[name]
                self.ng(i, f"冒頭の表の「{name}」の「{value}」は使えません。" + "、".join(allowed) + "のどれかにする")
        for name in ("発生日時", "復旧日時"):
            if name in self.header and parse_time(self.header[name][1]) is None:
                i, value = self.header[name]
                self.ng(i, f"冒頭の表の「{name}」の「{value}」が YYYY-MM-DD HH:MM (24時間制) の実在する日時ではありません")
        if "報告日" in self.header and not valid_date(self.header["報告日"][1]):
            i, value = self.header["報告日"]
            self.ng(i, f"冒頭の表の「報告日」の「{value}」が YYYY-MM-DD の実在する日付ではありません")
        if "復旧時間" in self.header and parse_duration(self.header["復旧時間"][1]) is None:
            i, value = self.header["復旧時間"]
            self.ng(i, f"冒頭の表の「復旧時間」の「{value}」を読めません。「53分」「1時間20分」の形で書く")

    def header_value(self, name):
        return self.header[name][1] if name in self.header else None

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
            elif name not in REQUIRED_TABLES and not self.has_text(*found[name]):
                self.ng(found[name][0], f"章「{name}」に記入がありません")
        present = [name for name in REQUIRED if name in found]
        if sorted(present, key=lambda name: found[name][0]) != present:
            self.ng(None, "必須の章の順が違います。" + "、".join(REQUIRED) + "の順に並べる")
        return found

    def has_text(self, start, end):
        """章に、見出し、引用、表の見出しと区切り以外の記入があれば True。"""
        if any(rows for _, _, rows in self.tables(start + 1, end)):
            return True
        return any(
            self.in_code[i] or not (QUOTE.match(line) or HEADING.match(line) or line.strip().startswith("|"))
            for i, line in enumerate(self.lines[start + 1:end], start + 1) if line.strip()
        )

    def read_table(self, name, span):
        """章の必須の表を [(行の添字, {列: 値})] で返す。表、行、値の欠落は違反にする。"""
        columns = REQUIRED_TABLES[name]
        if self.header_value("文書の種類") == INTERNAL:
            columns += INTERNAL_COLUMNS.get(name, ())
        table = self.find_table(span[0] + 1, span[1], columns)
        if table is None:
            self.ng(span[0], f"章「{name}」に" + "".join(f"「{c}」" for c in columns) + "の列を持つ表がありません")
            return []
        top, header, rows = table
        if not rows:
            self.ng(top, f"章「{name}」の表に行がありません")
        result = []
        for i, row in rows:
            values = {}
            for column in columns:
                k = header.index(column)
                values[column] = row[k] if k < len(row) else ""
                unset = NO_OWNER if column == "担当" else UNSET
                if column not in FORMAT_COLUMNS and values[column] in unset:
                    self.ng(i, f"章「{name}」の表の「{column}」が記入されていません (「{values[column]}」)")
            result.append((i, values))
        return result

    def check_choice(self, i, name, column, value, allowed):
        if value not in allowed:
            self.ng(i, f"章「{name}」の表の「{column}」の「{value}」は使えません。" + "、".join(allowed) + "のどれかにする")

    def check_actions(self, span):
        for i, row in self.read_table("再発防止策", span):
            if not valid_date(row["期限"]):
                self.ng(i, f"再発防止策「{short(row['対策'])}」の期限「{row['期限']}」が YYYY-MM-DD の実在する日付ではありません")
            self.check_choice(i, "再発防止策", "状態", row["状態"], ACTION_STATES)

    def check_leftovers(self):
        quoted_before = False
        for i, line in enumerate(self.lines):
            quoted = not self.in_code[i] and QUOTE.match(line) is not None
            if quoted and not quoted_before:
                self.ng(i, "テンプレートの書き方の説明 (行頭が「>」の引用) が残っています。消す")
            quoted_before = quoted
            if quoted or self.in_code[i]:
                continue
            for m in PLACEHOLDER.finditer(INLINE_CODE.sub("", line)):
                self.ng(i, f"未記入の印「{m.group(0)}」が残っています")

    # ---- 時系列と復旧時間 ----

    def check_timeline(self, span):
        """時系列を検査し、{"発生": (行の添字, 日時), "復旧": (行の添字, 日時)} を返す。読めない行は入れない。"""
        text = [self.lines[i] for i in range(span[0] + 1, span[1])
                if not self.in_code[i] and not QUOTE.match(self.lines[i])]
        if not any(TIMEZONE.search(line) for line in text):
            self.ng(span[0], "時系列に時間帯 (JST、UTC など) が書いてありません")
        rows = self.read_table("時系列", span)
        points, previous = {}, None
        for i, row in rows:
            kind, value = row["区分"], row["時刻"]
            self.check_choice(i, "時系列", "区分", kind, EVENT_KINDS)
            t = parse_time(value)
            if t is None:
                self.ng(i, f"時系列の時刻「{value}」が YYYY-MM-DD HH:MM (24時間制) の実在する日時ではありません")
            else:
                if previous is not None and t < previous[1]:
                    self.ng(i, f"時系列が逆転しています。「{value}」が {previous[0] + 1}行目の"
                               f"「{previous[1]:%Y-%m-%d %H:%M}」より前です。古い順に並べる")
                previous = (i, t)
            if kind in ("発生", "復旧"):
                if kind in points:
                    self.ng(i, f"時系列に区分「{kind}」の行が2つあります。1つにし、一部の復旧などは「経過」にする")
                else:
                    points[kind] = (i, t)
        if rows:
            for kind in ("発生", "復旧"):
                if kind not in points:
                    self.ng(span[0], f"時系列に区分「{kind}」の行がありません")
        return {kind: point for kind, point in points.items() if point[1] is not None}

    def check_recovery(self, points):
        for name, kind in (("発生日時", "発生"), ("復旧日時", "復旧")):
            written = parse_time(self.header_value(name) or "")
            if written and kind in points and written != points[kind][1]:
                i, t = points[kind]
                self.ng(self.header[name][0],
                        f"冒頭の表の「{name}」の「{written:%Y-%m-%d %H:%M}」が、"
                        f"時系列の「{kind}」({i + 1}行目) の「{t:%Y-%m-%d %H:%M}」と一致しません")
        if len(points) < 2:
            return
        actual = int((points["復旧"][1] - points["発生"][1]).total_seconds() // 60)
        if actual < 0:
            return  # 時系列の逆転として報告済み
        basis = (f"時系列の「発生」({points['発生'][0] + 1}行目) から「復旧」({points['復旧'][0] + 1}行目) までの"
                 f"「{format_minutes(actual)}」と一致しません")
        written = parse_duration(self.header_value("復旧時間") or "")
        if written is not None and written != actual:
            i, value = self.header["復旧時間"]
            self.ng(i, f"冒頭の表の「復旧時間」の「{value}」が、{basis}")
        for i, sentence in self.sentences():
            for m in RECOVERY_MENTION.finditer(sentence):
                minutes = duration_minutes(m)
                if minutes is None or m.group("limit") or "目標" in m.group("gap"):
                    continue
                # 「約」を付けた時間は、5分か1割の大きいほうまでの丸めを認める
                allowed = max(5, actual * 0.1) if m.group("about") else 0
                if abs(minutes - actual) > allowed:
                    self.ng(i, f"本文の「{m.group(0).strip()}」が、{basis}")
        for i, line in enumerate(self.lines):
            if self.in_code[i] or i in self.header_rows or not line.strip().startswith("|"):
                continue
            row = cells(line)
            if len(row) >= 2 and row[0] == "復旧時間":
                minutes = parse_duration(row[1])
                if minutes is not None and minutes != actual:
                    self.ng(i, f"表の「復旧時間」の「{row[1]}」が、{basis}")

    # ---- 原因の断定 ----

    def check_cause(self, span):
        """原因の表と、原因の状況が「調査中」の文書の全文を検査する。"""
        status = self.header_value("原因の状況")
        reported = set()
        if span:
            rows = self.read_table("原因", span)
            for i, row in rows:
                kind, content = row["区分"], normalize(row["内容"])
                self.check_choice(i, "原因", "区分", kind, CAUSE_KINDS)
                if row["内容"] in UNSET:
                    continue
                if kind == GUESS and not HEDGE.search(content):
                    self.ng(i, f"未確定の原因を断定しています。区分が「推測」の「{short(content)}」に、"
                               "「可能性がある」など推測と分かる表現がない")
                    reported.add(i)
                elif kind == UNKNOWN and any(asserts_cause(s) for _, s in split_sentences(content)):
                    self.ng(i, f"未確定の原因を断定しています。区分が「未確認」の「{short(content)}」が原因を言い切っている")
                    reported.add(i)
                elif kind == FACT and GUESS_IN_FACT.search(content):
                    self.ng(i, f"区分が「事実」の「{short(content)}」に推測の表現があります。区分を「推測」にするか、根拠を確かめる")
            if status == CONFIRMED and rows and not any(row["区分"] == FACT for _, row in rows):
                self.ng(span[0], "未確定の原因を断定しています。原因の状況が「確定」なのに、原因の表に区分が「事実」の行がない")
        if status == INVESTIGATING:
            for i, sentence in self.sentences():
                if i not in reported and asserts_cause(sentence):
                    self.ng(i, f"未確定の原因を断定しています。原因の状況が「調査中」なのに「{short(sentence)}」と言い切っている")

    # ---- 文書間の照合 ----

    def compare(self, base):
        """障害番号が同じ文書と、共通の項目の値を比べる。"""
        for name in SHARED_ITEMS:
            if name not in self.header or name not in base.header:
                continue
            (i, mine), (j, other) = self.header[name], base.header[name]
            same = mine == other
            if name == "復旧時間" and parse_duration(mine) is not None:
                same = parse_duration(mine) == parse_duration(other)
            if not same:
                self.ng(i, f"「{name}」の「{mine}」が、障害番号が同じ {base.path} の{j + 1}行目の「{other}」と違います")

    def run(self):
        self.check_header()
        found = self.check_structure()
        for name in ("影響範囲", "再発防止策"):
            if name in found:
                if name == "影響範囲":
                    self.read_table(name, found[name])
                else:
                    self.check_actions(found[name])
        points = self.check_timeline(found["時系列"]) if "時系列" in found else {}
        self.check_recovery(points)
        self.check_cause(found.get("原因"))
        self.check_leftovers()


def main(argv):
    paths = argv[1:]
    if not paths:
        print("使い方: incident-report-check.py <文書.md> [<文書.md> ...]", file=sys.stderr)
        return 2
    documents = []
    for path in paths:
        try:
            documents.append(Document(path))
        except (OSError, UnicodeDecodeError) as e:
            print(f"文書を読めません: {path} ({e})", file=sys.stderr)
            return 2
    first = {}
    for document in documents:
        document.run()
        number = document.header_value("障害番号")
        if number is not None:
            base = first.setdefault(number, document)
            if base is not document:
                document.compare(base)
    for document in documents:
        print(f"検査: {document.path}")
        for index, message in sorted(document.problems, key=lambda p: -1 if p[0] is None else p[0]):
            where = "文書全体" if index is None else f"{index + 1}行目"
            print(f"[NG] {where}: {message}")
    total = sum(len(document.problems) for document in documents)
    print(f"NG: {total}件")
    return 1 if total else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
