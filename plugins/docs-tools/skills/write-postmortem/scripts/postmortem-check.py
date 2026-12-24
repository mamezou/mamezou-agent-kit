#!/usr/bin/env python3
"""障害報告書 (ポストモーテム) の構成と記載ルールの機械検査。

Markdown の障害報告書を読み、次の違反を [NG] の行で出す。標準ライブラリだけで動き、
ネットワークには接続しない。

- 必須の6章 (概要、影響範囲、タイムライン、根本原因、対応、再発防止策) が `##` の見出しで
  1回ずつ、この順にない。見出しの先頭の番号 (「1. 」など) は無視する
- タイムラインの章に時間帯 (JST、UTC など) が書いていない。章の最初の表の「時刻」の列が
  YYYY-MM-DD HH:MM (24時間制) の実在する日時でない。古い順に並んでいない
- 再発防止策の章の最初の表に「担当」と「期限」の列がない。行の担当が空か「未定」などである。
  期限が YYYY-MM-DD の実在する日付でない
- 人を敬称 (さん、氏、君) で呼んでいる。人を指す語 (担当者、担当、当番など) か敬称の付いた名前と、
  責める語 (ミス、のせい など) が同じ文か表のセルにある。文は、段落の中で改行をまたいでもつなげて見る。
  怠った、確認不足、犯人、落ち度などの語は、人を指す語が無くても出す
- TODO、TBD、○○、<日本語> などの未記入の印が残っている
- テンプレートの書き方の説明 (行頭が「>」の引用) が残っている

コードブロックとインラインコードの中は見ない。検出できないことは SKILL.md の「検査スクリプト」の節に書く。

使い方: postmortem-check.py <報告書.md>
終了コード: 0 は違反なし、1 は違反あり、2 は引数の誤りか読めないファイル
"""
import bisect
import re
import sys
from datetime import datetime

REQUIRED = ("概要", "影響範囲", "タイムライン", "根本原因", "対応", "再発防止策")

FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")
HEADING = re.compile(r"^(#{1,6})[ \t]+(.*?)[ \t]*#*[ \t]*$")
NUMBERING = re.compile(r"^[0-9]+(?:\.[0-9]+)*[.．、]?[ \t]*")
SEPARATOR_CELL = re.compile(r"^:?-+:?$")
INLINE_CODE = re.compile(r"`[^`]*`")
SENTENCE_END = re.compile(r"[。！？!?]")
CELL_DELIMITER = re.compile(r"(?<!\\)\|")
LIST_ITEM = re.compile(r"^(?:[-*+]|[0-9]+[.)])[ \t]+")
QUOTE = re.compile(r"^ {0,3}>[ \t]?")

TIME = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2} [0-9]{2}:[0-9]{2}")
DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
TIMEZONE = re.compile(r"JST|UTC|GMT|日本時間|協定世界時")

# 担当の欄に書いてあっても、担当が決まっていないとみなす値
NO_OWNER = {"", "-", "ー", "—", "–", "未定", "未記入", "TBD", "調整中", "検討中", "なし", "不明"}

PLACEHOLDER = re.compile(
    r"(?<![A-Za-z])(?:TODO|TBD|FIXME|XXX)(?![A-Za-z])"
    r"|未記入|要記入|○○|〇〇|●●|××"
    r"|\{\{[^{}]*\}\}"
    # <サービス名> のような印。空白と読点を含まない短い中身に限り、「< 5% で、応答時間 >」のような
    # 不等号の組を印とみなさない
    r"|<(?=[^<>]*[ぁ-んァ-ヶ一-龥])[^\s<>、。,]{1,30}>"
    r"|＜[^\s＜＞、。,]{1,30}＞"
)

# 敬称の付いた呼び名。ひらがなの前で切れるため「お客さん」の名前の部分は「客」になる
HONORIFIC = re.compile(r"([一-龥々ァ-ヶーA-Za-z]{1,10})(さん|氏(?!名)|君)")
# 敬称の形でも人の名前でない語。呼び名の末尾と比べる
NOT_PERSON = ("客さん", "皆さん", "摂氏", "華氏", "諸君")
# 人を指す語。PERSON_WORD を先に探し、無ければ敬称の付いた名前、ROLE_WORD の順に探す
PERSON_WORD = re.compile(
    r"担当者|作業者|操作者|オペレーター|新人|新任者|当事者|レビュアー|開発者|運用者|管理者"
)
ROLE_WORD = re.compile(r"担当|当番")
# 人を指す語と同じ文にあるときだけ、人を責める意味になる語
BLAME = re.compile(r"ミス(?!マッチ)|過失|のせい|責任(?!者)|誤操作|反省")
# 人を指す語が無くても、人を責める意味になる語
STANDALONE_BLAME = re.compile(
    r"怠(?:った|って|らない|らず|り|る|れ)|確認不足|注意不足|不注意|不手際|気の緩み|うっかり"
    r"|犯人|戦犯|落ち度|怠慢|始末書|懲戒|処罰|処分を(?:受け|科|下)"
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


def short(text, limit=20):
    return text if len(text) <= limit else text[:limit] + "…"


def person_with_honorific(text):
    """敬称の付いた人の呼び名を返す。無ければ None。"""
    for m in HONORIFIC.finditer(text):
        if not m.group(0).endswith(NOT_PERSON):
            return m.group(0)
    return None


class Report:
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

    def first_table(self, start, end):
        """章の中の最初の表を (見出しのセル, [(行の添字, セル)]) で返す。表が無ければ None。"""
        rows = []
        for i in range(start + 1, end):
            if self.in_code[i]:
                if rows:
                    break
                continue
            s = self.lines[i].strip()
            if s.startswith("|"):
                rows.append((i, cells(s)))
            elif rows:
                break
        if not rows:
            return None
        header, body = rows[0][1], rows[1:]
        if body and all(SEPARATOR_CELL.match(c) for c in body[0][1]):
            body = body[1:]
        return header, body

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
        return found

    def check_timeline(self, start, end):
        text = [self.lines[i] for i in range(start + 1, end) if not self.in_code[i]]
        if not any(TIMEZONE.search(line) for line in text):
            self.ng(start, "タイムラインに時間帯 (JST、UTC など) が書いてありません。章の1文目に書く")
        table = self.first_table(start, end)
        if table is None or "時刻" not in table[0]:
            self.ng(start, "タイムラインに「時刻」の列を持つ表がありません")
            return
        header, body = table
        if not body:
            self.ng(start, "タイムラインの表に行がありません")
            return
        col = header.index("時刻")
        previous = None
        for i, row in body:
            value = row[col] if col < len(row) else ""
            t = parse_time(value)
            if t is None:
                self.ng(i, f"タイムラインの時刻「{value}」が 2026-03-10 09:30 の形式"
                           " (YYYY-MM-DD HH:MM、24時間制) の実在する日時ではありません")
                continue
            if previous is not None and t < previous:
                self.ng(i, f"タイムラインの時刻「{value}」が前の行より前です。古い順に並べる")
            previous = t

    def check_actions(self, start, end):
        table = self.first_table(start, end)
        if table is None or "担当" not in table[0] or "期限" not in table[0]:
            self.ng(start, "再発防止策に「担当」と「期限」の列を持つ表がありません")
            return
        header, body = table
        if not body:
            self.ng(start, "再発防止策の表に行がありません")
            return
        owner_col, due_col = header.index("担当"), header.index("期限")
        for i, row in body:
            label = f"再発防止策「{short(row[0])}」"
            owner = row[owner_col] if owner_col < len(row) else ""
            due = row[due_col] if due_col < len(row) else ""
            if owner in NO_OWNER:
                self.ng(i, f"{label}に担当がありません。チーム名か役割で書く")
            if due == "":
                self.ng(i, f"{label}に期限がありません。2026-03-31 の形式の日付で書く")
            elif not valid_date(due):
                self.ng(i, f"{label}の期限「{due}」が 2026-03-31 の形式 (YYYY-MM-DD) の実在する日付ではありません")

    def paragraphs(self):
        """表の外の本文を段落に分け、段落ごとに [(行の添字, 行の文字列)] を返す。

        空行、見出し、表の行、コードブロック、引用の始まりと終わり、箇条書きの項目の始まりで区切る。
        見出しは1行で1つの段落にする。引用の印「>」と箇条書きの印は除き、インラインコードは消す。
        """
        result, current = [], []

        def flush():
            if current:
                result.append(list(current))
                current.clear()

        quoted = False
        for i, line in enumerate(self.lines):
            if self.in_code[i]:
                flush()
                continue
            text = INLINE_CODE.sub("", line)
            q = QUOTE.match(text)
            if (q is not None) != quoted:
                flush()
            quoted = q is not None
            if q:
                text = text[q.end():]
            s = text.strip()
            if not s or s.startswith("|"):
                flush()
                continue
            if HEADING.match(s):
                flush()
                result.append([(i, s)])
                continue
            item = LIST_ITEM.match(s)
            if item:
                flush()
                s = s[item.end():]
            current.append((i, s))
        flush()
        return result

    def check_wording(self):
        quoted_before = False
        for i, line in enumerate(self.lines):
            if self.in_code[i]:
                quoted_before = False
                continue
            text = INLINE_CODE.sub("", line)
            for m in PLACEHOLDER.finditer(text):
                self.ng(i, f"未記入の印「{m.group(0)}」が残っています")
            quoted = QUOTE.match(line) is not None
            if quoted and not quoted_before:
                self.ng(i, "テンプレートの書き方の説明 (行頭が「>」の引用) が残っています。消す。"
                           "人の発言などを引用するときは、コードブロックに入れる")
            quoted_before = quoted
            stripped = text.strip()
            if stripped.startswith("|"):
                for cell in cells(stripped):
                    self.check_chunk(i, cell)
        # 文は、段落の行をつないでから「。」などで分ける。改行をまたぐ文も1つの文として見る
        for paragraph in self.paragraphs():
            joined = "".join(s for _, s in paragraph)
            starts = []
            pos = 0
            for _, s in paragraph:
                starts.append(pos)
                pos += len(s)
            ends = [m.end() for m in SENTENCE_END.finditer(joined)]
            if not ends or ends[-1] != len(joined):
                ends.append(len(joined))
            begin = 0
            for end in ends:
                k = bisect.bisect_right(starts, begin) - 1
                self.check_chunk(paragraph[k][0], joined[begin:end])
                begin = end

    def check_chunk(self, i, chunk):
        """1つの文か表のセルで、人を責める表現と敬称の付いた呼び名を探す。"""
        named = person_with_honorific(chunk)
        word = PERSON_WORD.search(chunk)
        role = ROLE_WORD.search(chunk)
        standalone = STANDALONE_BLAME.search(chunk)
        blame = BLAME.search(chunk) or standalone
        if word:
            person = word.group(0)
        elif named:
            person = named
        else:
            person = role.group(0) if role else None
        if person and blame:
            self.ng(i, f"個人を責める表現があります (「{person}」と「{blame.group(0)}」)。"
                       "人でなく、仕組みと条件を主語にして書く")
            return
        if standalone:
            self.ng(i, f"個人を責める表現「{standalone.group(0)}」があります。人でなく、仕組みと条件を主語にして書く")
        if named:
            self.ng(i, f"個人を敬称で呼んでいます (「{named}」)。役割かチーム名で書く")

    def run(self):
        found = self.check_structure()
        if "タイムライン" in found:
            self.check_timeline(*found["タイムライン"])
        if "再発防止策" in found:
            self.check_actions(*found["再発防止策"])
        self.check_wording()
        return sorted(self.problems, key=lambda p: -1 if p[0] is None else p[0])


def main(argv):
    if len(argv) != 2:
        print("使い方: postmortem-check.py <報告書.md>", file=sys.stderr)
        return 2
    path = argv[1]
    try:
        report = Report(path)
    except (OSError, UnicodeDecodeError) as e:
        print(f"報告書を読めません: {path} ({e})", file=sys.stderr)
        return 2
    problems = report.run()
    print(f"検査: {path}")
    for index, message in problems:
        where = "" if index is None else f"{index + 1}行目: "
        print(f"[NG] {where}{message}")
    print(f"NG: {len(problems)}件")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
