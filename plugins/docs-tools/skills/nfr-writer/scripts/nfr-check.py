#!/usr/bin/env python3
"""非機能要件定義書の記入漏れと曖昧表現の機械検査。

Markdown の定義書を読み、次の違反を [NG] の行で出す。標準ライブラリだけで動き、
ネットワークには接続しない。定義書は書き換えない。

- 必須の6分類 (可用性、性能・拡張性、運用・保守性、移行性、セキュリティ、システム環境) と
  「未確認事項」の章が `##` の見出しで 1回ずつない。見出しの先頭の番号は無視する
- 先頭の表に、システム名、対象範囲、合意者、最終更新日がない
- 分類の章に、必須の列を持つ要件の表がない。行がない。必須の列が空か「未定」「-」などである。
  当てはまらない分類は「適用外: 理由」の行を書けば、要件の表を省ける
- 要件ID の形式と分類が合わない。要件ID が重複している
- 優先度、合意状況が決まった書き方でない
- 「未確認 (Q-001)」の確認番号が、未確認事項の表に未解決で載っていない
- 「十分に」「高速に」などの曖昧な表現に、単位の付いた数値が伴っていない
- TODO、<目標値> などの未記入の印や、テンプレートの説明文 (行頭が「>」の引用) が残っている

「未確認 (Q-001)」と書いて未確認事項に載せた欄は違反にせず、[未確認] の行で知らせる。
検出できないことは SKILL.md の「検査スクリプト」の節に書く。

使い方: nfr-check.py <定義書.md>
終了コード: 0 は違反なし、1 は違反あり、2 は引数の誤りか読めないファイル
"""
import re
import sys
from datetime import datetime

# 分類の章の題と、要件ID に使う略号
CATEGORIES = {
    "可用性": "AVL",
    "性能・拡張性": "PRF",
    "運用・保守性": "OPS",
    "移行性": "MIG",
    "セキュリティ": "SEC",
    "システム環境": "ENV",
}
TITLE_ALIASES = {"システム環境・エコロジー": "システム環境"}
UNRESOLVED_SECTION = "未確認事項"

COLUMNS = ("要件ID", "要件", "目標値", "測定条件", "検証方法", "優先度", "根拠", "合意状況")
# 「未確認 (Q-001)」と書ける列
UNRESOLVABLE = ("目標値", "測定条件", "検証方法", "優先度", "根拠")
QUESTION_COLUMNS = ("確認番号", "確認すること", "関連する要件ID", "確認先", "期限", "状態")
METADATA_FIELDS = ("システム名", "対象範囲", "合意者", "最終更新日")
PRIORITIES = ("必須", "推奨", "任意")

FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")
HEADING = re.compile(r"^(#{1,6})[ \t]+(.*?)[ \t]*#*[ \t]*$")
NUMBERING = re.compile(r"^[0-9]+(?:\.[0-9]+)*[.．、]?[ \t]*")
SEPARATOR_CELL = re.compile(r"^:?-+:?$")
CELL_DELIMITER = re.compile(r"(?<!\\)\|")
QUOTE = re.compile(r"^ {0,3}>")
DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")

REQUIREMENT_ID = re.compile(r"NFR-([A-Z]{3})-[0-9]{3}")
QUESTION_ID = re.compile(r"Q-[0-9]{3}")
UNRESOLVED = re.compile(r"未確認[ \u3000]*[(（](Q-[0-9]{3})[)）]")
AGREED = re.compile(r"合意済み[ \u3000]*[(（]([^()（）]*)[)）]")
NOT_AGREED = re.compile(r"(?:協議中|未確認)(?:[ \u3000]*[(（][^()（）]*[)）])?")
NOT_APPLICABLE = re.compile(r"^適用外[ \u3000]*[:：][ \u3000]*(.*)$")

# 値を書いていないとみなすセルの全文
BLANK = re.compile(
    r"[-ー—–―/／?？…]*|なし|未定|未設定|未記入|要確認|要検討|検討中|[nN]/?[aA]"
    r"|別途(?:協議|検討|定める|調整)(?:する)?"
)

# 未記入の印。runbook-check.py と同じ判定にそろえる。Skill は単独でコピーして使うため、共通化しない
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
    r"|未記入|要記入|○○|〇〇|●●|××"
    r"|\{\{[^{}]*\}\}"
    # <service-name>、<SERVICE_NAME> のような英字の印。ヒアドキュメント、型の引数、HTML 要素は除く
    rf"|(?<![A-Za-z0-9<])<(?!(?i:{HTML_TAGS})>)"
    r"(?:[a-z][a-z0-9]*(?:[_-][a-z0-9]+)*|[A-Za-z][A-Za-z0-9]*(?:[_-][A-Za-z0-9]+)+)>"
    # <サービス名> のような日本語を含む印。不等号の組と矢印は除く
    rf"|(?<!<)<(?!{NUMBER_WITH_UNIT})(?=[^{NOT_IN_PLACEHOLDER}]*[{JAPANESE}])"
    rf"[^\s!\-{NOT_IN_PLACEHOLDER}][^{NOT_IN_PLACEHOLDER}]{{0,58}}(?<![\s\-])>"
    r"|＜[^\s＜＞、。,]{1,30}＞"
)

VAGUE = re.compile(
    # 「三十分に」「数十分に」は時間の長さなので除く
    r"(?<![不一二三四五六七八九十百数])十分(?:に|な|である|とする)"
    r"|高速(?:に|な|で|化)|素早く|すばやく|速く|早めに"
    r"|速やか|迅速|早急|早期に|即座|即時に|直ちに|遅滞なく"
    r"|(?<!不)適切(?:に|な)|適宜|適時|随時|定期的"
    r"|可能な(?:限り|範囲)|できる(?:だけ|限り)|なるべく|極力|必要に応じ"
    r"|円滑|柔軟|快適|スムーズ|ストレスなく|使いやす"
    r"|安定(?:して|した|的)|堅牢|問題(?:なく|ない|のない)"
    r"|大量(?:の|に)|多数(?:の|が)|短時間|長時間|概ね|おおむね"
    r"|高い(?:可用性|信頼性|性能|安全性|セキュリティ|拡張性|保守性)"
)
# 目標を示す数値。単位か、以上・以内などの境界を伴うものだけを数える
CALENDAR_DATE = re.compile(r"[0-9]{4}[-/][0-9]{1,2}[-/][0-9]{1,2}|[0-9]{4}年(?:[0-9]{1,2}月)?(?:[0-9]{1,2}日)?")
MEASURE = re.compile(
    r"[0-9０-９][0-9０-９,.]*[ \t]*(?:[千万億兆][ \t]*)?"
    r"(?:%|％|ミリ秒|ms|秒|分|時間|営業日|日|週|[かヶカケ]月|年|件|回|人|名|台|円|版|世代|倍|拠点"
    r"|リクエスト|req|トランザクション|クエリ|セッション|コア|v?CPU"
    r"|[KMGTP]i?B|[KMGT]bps|km|rps|tps|qps|RPS|TPS|QPS|IOPS|以上|以下|以内|未満)"
    r"|[0-9]{1,2}:[0-9]{2}"
)
INLINE_CODE = re.compile(r"`[^`]*`")


def cells(row):
    """表の行をセルの一覧にする。`\\|` は列の区切りでなく、セルの中の | として扱う。"""
    s = row.strip()
    if s.startswith("|"):
        s = s[1:]
    if s.endswith("|") and not s.endswith("\\|"):
        s = s[:-1]
    return [c.strip().replace("\\|", "|") for c in CELL_DELIMITER.split(s)]


def section_title(raw):
    title = NUMBERING.sub("", raw).strip()
    title = re.sub(r"[ \u3000]*[/／][ \u3000]*", "・", title)
    return TITLE_ALIASES.get(title, title)


def is_blank(value):
    return BLANK.fullmatch(value.strip()) is not None


def valid_date(value):
    if not DATE.fullmatch(value):
        return False
    try:
        datetime.strptime(value, "%Y-%m-%d")
    except ValueError:
        return False
    return True


def has_measure(text):
    return MEASURE.search(CALENDAR_DATE.sub("", REQUIREMENT_ID.sub("", text))) is not None


def vague_words(text):
    """曖昧な表現を、重複を除いて出た順に返す。インラインコードの中は見ない。"""
    return list(dict.fromkeys(m.group(0) for m in VAGUE.finditer(INLINE_CODE.sub("", text))))


def joined(values):
    return "、".join(f"「{value}」" for value in values)


class Document:
    def __init__(self, path):
        with open(path, encoding="utf-8-sig") as f:
            self.lines = f.read().split("\n")
        self.in_code = []
        self.headings = []      # (行の添字, 階層, 題)
        self.problems = []      # (行の添字か None, 文言)
        self.unresolved = []    # (行の添字, 要件ID, 列, 確認番号)
        self.requirements = {}  # 要件ID → 最初の行の添字
        self.requirement_rows = set()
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
                    self.headings.append((i, len(h.group(1)), section_title(h.group(2))))
            else:
                self.in_code.append(True)
                if (m and m.group(1)[0] == fence[0] and len(m.group(1)) >= len(fence)
                        and not m.group(2).strip()):
                    fence = None

    def ng(self, index, message):
        self.problems.append((index, message))

    def sections(self):
        """必須の章を {題: (見出しの行の添字, 章の終わりの添字)} で返す。欠落と重複は違反にする。"""
        required = (*CATEGORIES, UNRESOLVED_SECTION)
        found = {}
        for k, (start, level, title) in enumerate(self.headings):
            if level != 2 or title not in required:
                continue
            if title in found:
                self.ng(start, f"必須の章「{title}」が2回あります。1つにまとめる")
                continue
            end = next((j for j, lv, _ in self.headings[k + 1:] if lv <= 2), len(self.lines))
            found[title] = (start, end)
        for title in required:
            if title not in found:
                kind = "分類" if title in CATEGORIES else "章"
                self.ng(None, f"必須の{kind}「{title}」がありません")
        return found

    def tables(self, start, end):
        """範囲の中の表を [(見出しの行の添字, 見出しのセル, [(行の添字, セル)])] で返す。"""
        result = []
        rows = []
        for i in range(start, end + 1):
            if i < end and not self.in_code[i] and self.lines[i].strip().startswith("|"):
                rows.append((i, cells(self.lines[i])))
                continue
            if rows:
                body = rows[1:]
                if body and all(SEPARATOR_CELL.match(c) for c in body[0][1]):
                    body = body[1:]
                result.append((rows[0][0], rows[0][1], body))
                rows = []
        return result

    def check_metadata(self):
        end = next((i for i, level, _ in self.headings if level == 2), len(self.lines))
        table = next((t for t in self.tables(0, end) if "項目" in t[1] and "内容" in t[1]), None)
        if table is None:
            self.ng(None, f"先頭に「項目」と「内容」の列の表がありません。{joined(METADATA_FIELDS)}を書く")
            return
        line, header, body = table
        fields = {}
        for i, row in body:
            row = dict(zip(header, row))
            fields[row.get("項目", "")] = (i, row.get("内容", ""))
        for name in METADATA_FIELDS:
            if name not in fields:
                self.ng(line, f"先頭の表に「{name}」がありません")
                continue
            i, value = fields[name]
            if is_blank(value):
                self.ng(i, f"先頭の表の「{name}」が未記入です")
            elif name == "最終更新日" and not PLACEHOLDER.search(value) and not valid_date(value):
                self.ng(i, f"最終更新日「{value}」が YYYY-MM-DD の形式の実在する日付ではありません")

    def check_category(self, title, start, end):
        tables = [t for t in self.tables(start + 1, end) if "要件ID" in t[1]]
        if not tables:
            for i in range(start + 1, end):
                m = None if self.in_code[i] else NOT_APPLICABLE.match(self.lines[i].strip())
                if m:
                    if is_blank(m.group(1)):
                        self.ng(i, f"分類「{title}」の適用外の理由が未記入です")
                    return
            self.ng(start, f"分類「{title}」に要件の表がありません。"
                           "当てはまらない分類は「適用外: 理由」と書く")
            return
        for line, header, body in tables:
            missing = [c for c in COLUMNS if c not in header]
            if missing:
                self.ng(line, f"分類「{title}」の要件の表に必須の列{joined(missing)}がありません")
            if not body:
                self.ng(line, f"分類「{title}」の要件の表に行がありません")
            for i, values in body:
                self.requirement_rows.add(i)
                if len(values) > len(header):
                    self.ng(i, "表のセルが見出しより多くあります。セルの中の | は \\| と書く")
                row = {c: "" for c in COLUMNS if c in header}
                row.update(zip(header, values))
                self.check_requirement(title, i, row)

    def check_requirement(self, title, i, row):
        rid = row["要件ID"]
        label = f"要件「{rid}」"
        if is_blank(rid):
            label = "要件"
            self.ng(i, "要件ID が未記入です")
        elif not PLACEHOLDER.search(rid):
            m = REQUIREMENT_ID.fullmatch(rid)
            code = CATEGORIES[title]
            if not m or m.group(1) != code:
                self.ng(i, f"要件ID「{rid}」が分類「{title}」の形式 (NFR-{code}-001) ではありません")
            if rid in self.requirements:
                self.ng(i, f"要件ID「{rid}」が重複しています (最初は{self.requirements[rid] + 1}行目)")
            else:
                self.requirements[rid] = i

        open_columns = []
        for column in COLUMNS[1:]:
            if column not in row:
                continue
            value = row[column]
            m = UNRESOLVED.fullmatch(value)
            if column in UNRESOLVABLE and m:
                open_columns.append(column)
                self.unresolved.append((i, rid, column, m.group(1)))
            elif is_blank(value):
                self.ng(i, f"{label}の「{column}」が未記入です")
            elif column in UNRESOLVABLE and value.startswith("未確認"):
                self.ng(i, f"{label}の「{column}」に確認番号がありません。"
                           "「未確認 (Q-001)」の形で書き、未確認事項の表に載せる")
            elif PLACEHOLDER.search(value):
                continue  # 未記入の印として別に出す
            elif column == "優先度":
                if value not in PRIORITIES:
                    self.ng(i, f"{label}の優先度「{value}」が{joined(PRIORITIES)}のどれでもありません")
            elif column == "合意状況":
                self.check_agreement(i, label, value, open_columns)
            else:
                # 要件の文は、同じ行の目標値に数値があれば測れるとみなす
                context = value + " " + row.get("目標値", "") if column == "要件" else value
                if not has_measure(context):
                    for word in vague_words(value):
                        self.ng(i, f"{label}の「{column}」に数値を伴わない曖昧な表現「{word}」があります")

    def check_agreement(self, i, label, value, open_columns):
        m = AGREED.fullmatch(value)
        if m and valid_date(m.group(1).strip()):
            if open_columns:
                self.ng(i, f"{label}は{joined(open_columns)}が未確認なのに、合意済みになっています")
        elif not NOT_AGREED.fullmatch(value):
            self.ng(i, f"{label}の合意状況「{value}」が「合意済み (YYYY-MM-DD)」、「協議中」、「未確認」のどれでもありません")

    def check_questions(self, section):
        """未確認事項の表を読み、要件の「未確認 (Q-001)」との対応を確かめる。"""
        questions = {}  # 確認番号 → 状態
        if section is not None:
            start, end = section
            tables = [t for t in self.tables(start + 1, end) if "確認番号" in t[1]]
            none = any(re.match(r"(?:[-*][ \t]+)?なし", self.lines[i].strip()) for i in range(start + 1, end))
            if not none and not any(body for _, _, body in tables):
                self.ng(start, "未確認事項の表に行がありません。未確認事項が無いときは「なし」と書く")
            for line, header, body in tables:
                missing = [c for c in QUESTION_COLUMNS if c not in header]
                if missing:
                    self.ng(line, f"未確認事項の表に必須の列{joined(missing)}がありません")
                for i, values in body:
                    row = {c: "" for c in QUESTION_COLUMNS if c in header}
                    row.update(zip(header, values))
                    self.check_question(i, row, questions)
        for i, rid, column, number in self.unresolved:
            if number not in questions:
                self.ng(i, f"要件「{rid}」の「{column}」の確認番号「{number}」が未確認事項の表にありません")
            elif questions[number].startswith("解決済み"):
                self.ng(i, f"確認番号「{number}」は解決済みなのに、要件「{rid}」の「{column}」が未確認のままです")

    def check_question(self, i, row, questions):
        number = row["確認番号"]
        if not QUESTION_ID.fullmatch(number):
            self.ng(i, f"確認番号「{number}」が Q-001 の形式ではありません")
        if number in questions:
            self.ng(i, f"確認番号「{number}」が重複しています")
        questions[number] = row.get("状態", "")
        for column in QUESTION_COLUMNS[1:]:
            if column not in row:
                continue
            value = row[column]
            if column == "関連する要件ID":
                for m in REQUIREMENT_ID.finditer(value):
                    if m.group(0) not in self.requirements:
                        self.ng(i, f"確認番号「{number}」の関連する要件ID「{m.group(0)}」が要件の表にありません")
                if not value:
                    self.ng(i, f"確認番号「{number}」の「{column}」が未記入です。無いときは「なし」と書く")
            elif is_blank(value):
                self.ng(i, f"確認番号「{number}」の「{column}」が未記入です")
            elif PLACEHOLDER.search(value):
                continue
            elif column == "期限" and not valid_date(value):
                self.ng(i, f"確認番号「{number}」の期限「{value}」が YYYY-MM-DD の形式の実在する日付ではありません")
            elif column == "状態" and not value.startswith(("未解決", "解決済み")):
                self.ng(i, f"確認番号「{number}」の状態「{value}」が「未解決」か「解決済み」で始まっていません")

    def check_wording(self, question_section):
        quoted_before = False
        for i, line in enumerate(self.lines):
            for m in PLACEHOLDER.finditer(line):
                self.ng(i, f"未記入の印「{m.group(0)}」が残っています")
            quoted = not self.in_code[i] and QUOTE.match(line) is not None
            if quoted and not quoted_before:
                self.ng(i, "テンプレートの書き方の説明 (行頭が「>」の引用) が残っています。消す")
            quoted_before = quoted
            if quoted or self.in_code[i] or HEADING.match(line) or i in self.requirement_rows:
                continue
            # 未確認事項には、聞き取った曖昧な言葉をそのまま書けるようにする
            if question_section and question_section[0] <= i < question_section[1]:
                continue
            s = line.strip()
            for part in cells(s) if s.startswith("|") else s.split("。"):
                if not has_measure(part):
                    for word in vague_words(part):
                        self.ng(i, f"数値を伴わない曖昧な表現「{word}」があります")

    def run(self):
        found = self.sections()
        self.check_metadata()
        for title in CATEGORIES:
            if title in found:
                self.check_category(title, *found[title])
        self.check_questions(found.get(UNRESOLVED_SECTION))
        self.check_wording(found.get(UNRESOLVED_SECTION))
        return sorted(self.problems, key=lambda p: -1 if p[0] is None else p[0])


def main(argv):
    if len(argv) != 2:
        print("使い方: nfr-check.py <定義書.md>", file=sys.stderr)
        return 2
    path = argv[1]
    try:
        document = Document(path)
    except (OSError, UnicodeDecodeError) as e:
        print(f"定義書を読めません: {path} ({e})", file=sys.stderr)
        return 2
    problems = document.run()
    print(f"検査: {path}")
    for index, message in problems:
        where = "" if index is None else f"{index + 1}行目: "
        print(f"[NG] {where}{message}")
    for index, rid, column, number in document.unresolved:
        print(f"[未確認] {index + 1}行目: 要件「{rid}」の「{column}」({number})")
    print(f"要件: {len(document.requirements)}件、未確認の欄: {len(document.unresolved)}件")
    print(f"NG: {len(problems)}件")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
