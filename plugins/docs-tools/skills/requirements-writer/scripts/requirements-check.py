#!/usr/bin/env python3
"""要件定義書の記入漏れ、曖昧表現、測定できない基準、参照切れの機械検査。

Markdown の要件定義書を読み、次の違反を [NG] の行で出す。標準ライブラリだけで動き、
ネットワークには接続しない。要件定義書は書き換えない。

- 必須の8章の欠落、重複、順序の違い。先頭の表の必須項目と、各章の表の必須の列の欠落
- 必須の欄の空欄、「未定」「-」など。未記入の印とテンプレートの説明文の消し忘れ
- ID の形式の誤り、重複、参照切れ。どの業務フローと制約条件からも参照されない機能要件
- 「利用者と関係者」に無いアクター。「用語定義」に無い、「」で囲んだ用語と英大文字の略語
- 「適宜」「可能なら」など判断を読み手に任せる表現。「高速」など数値を伴わない程度の表現
- 非機能要件の目標値に、単位付きの数値と合否の境が無い。体感や主観で判定している

「未確認 (Q-001)」と書いて未確認事項に載せた欄は違反にせず、[未確認] の行で知らせる。
検出できないことは SKILL.md の「検査スクリプト」の節に書く。

使い方: requirements-check.py <要件定義書.md>
終了コード: 0 は違反なし、1 は違反あり、2 は引数の誤りか読めないファイル
"""
import re
import sys
import unicodedata
from datetime import datetime

# 必須の章と、章の表の必須の列。先頭の列がその表の見出しになる
TABLES = {
    "目的と範囲": ("区分", "内容", "理由"),
    "利用者と関係者": ("アクター", "役割と権限"),
    "用語定義": ("用語", "定義"),
    "業務フロー": ("手順ID", "業務", "アクター", "操作・処理", "対応する要件"),
    "機能要件": ("要件ID", "要件", "アクター", "受け入れ基準", "優先度", "根拠"),
    "非機能要件": ("要件ID", "分類", "要件", "目標値", "測定方法", "優先度", "根拠"),
    "制約条件": ("制約ID", "種別", "内容", "影響する要件"),
    "未確認事項": ("確認番号", "確認すること", "関連ID", "確認先", "期限", "状態"),
}
QUESTIONS = "未確認事項"
METADATA_FIELDS = ("システム名", "対象業務", "合意者", "最終更新日", "版")
PRIORITIES = ("必須", "推奨", "任意")
# 非機能要件の分類と、要件ID に使う略号。nfr-writer と同じ
CATEGORIES = {
    "可用性": "AVL",
    "性能・拡張性": "PRF",
    "運用・保守性": "OPS",
    "移行性": "MIG",
    "セキュリティ": "SEC",
    "システム環境": "ENV",
}
ID_FORMATS = {
    "業務フロー": (re.compile(r"BF-[0-9]{3}"), "BF-001"),
    "機能要件": (re.compile(r"REQ-[0-9]{3}"), "REQ-001"),
    "非機能要件": (re.compile(rf"NFR-(?:{'|'.join(CATEGORIES.values())})-[0-9]{{3}}"), "NFR-PRF-001"),
    "制約条件": (re.compile(r"CON-[0-9]{3}"), "CON-001"),
    "未確認事項": (re.compile(r"Q-[0-9]{3}"), "Q-001"),
}
# 「未確認 (Q-001)」と書ける列
UNRESOLVABLE = ("受け入れ基準", "目標値", "測定方法", "優先度", "根拠")

FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")
HEADING = re.compile(r"^(#{1,6})[ \t]+(.*?)[ \t]*#*[ \t]*$")
NUMBERING = re.compile(r"^[0-9]+(?:\.[0-9]+)*[.．、]?[ \t]*")
SEPARATOR_CELL = re.compile(r"^:?-+:?$")
CELL_DELIMITER = re.compile(r"(?<!\\)\|")
QUOTE = re.compile(r"^ {0,3}>")
INLINE_CODE = re.compile(r"`[^`]*`")
DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
PURPOSE = re.compile(r"^(?:[-*][ \t]+)?目的[ \u3000]*[:：][ \u3000]*(.*)$")
NOT_APPLICABLE = re.compile(
    rf"^(?:[-*][ \t]+)?({'|'.join(CATEGORIES)})は適用外[ \u3000]*[:：][ \u3000]*(.*)$"
)
NONE_LINE = re.compile(r"^(?:[-*][ \t]+)?なし[。]?$")
UNRESOLVED = re.compile(r"未確認[ \u3000]*[(（](Q-[0-9]+)[)）]")
REFERENCE = re.compile(
    r"(?<![A-Za-z0-9_-])(?:REQ|NFR(?:-[A-Z]+)?|BF|CON|Q)-[0-9]+(?![A-Za-z0-9_])"
)

# 値を書いていないとみなすセルの全文。「未定 (後日決定)」のような補足が付いた形も含む
BLANK = re.compile(
    r"(?:[-ー—–―/／?？…]*|なし|未定|未設定|未記入|未確認|要確認|要検討|検討中|調整中|協議中|後日決定|[nN]/?[aA]"
    r"|別途(?:協議|検討|定める|調整)(?:する)?)"
    r"(?:[ \u3000]*[(（].*[)）])?"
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

# するかどうかの判断を読み手に任せる表現。数値があっても合否が決まらないため、常に違反にする
DISCRETION = re.compile(
    r"適宜|適時|随時|必要に応じ|場合によって|場合により|臨機応変|柔軟"
    # 「取り消しが可能なら」のような、事実を条件にする書き方は除く
    r"|(?<!が)可能(?:なら|であれば)|可能な(?:限り|範囲)"
    # 「確認できれば」は条件なので除く
    r"|(?:^|(?<=[、。 \u3000]))できれば|できる(?:だけ|限り)|なるべく|極力"
)
# 程度の表現。同じ欄に単位付きの数値があれば違反にしない
DEGREE = re.compile(
    # 「三十分に」「数十分に」は時間の長さなので除く
    r"(?<![不一二三四五六七八九十百数])十分(?:に|な|である|とする)"
    r"|高速(?:に|な|で|化)?|素早く|すばやく|速く|早めに"
    r"|速やか|迅速|早急|早期に|即座|即時に|直ちに|遅滞なく"
    r"|(?<!不)適切(?:に|な)|定期的|大幅に"
    r"|円滑|快適|スムーズ|ストレスなく|使いやす|見やす|[分わ]かりやす"
    r"|安定(?:して|した|的)|堅牢|問題(?:なく|ない|のない)"
    r"|大量(?:の|に)|多数(?:の|が)|短時間|長時間|概ね|おおむね"
    r"|高い(?:可用性|信頼性|性能|安全性|セキュリティ|拡張性|保守性)"
)
# 受け入れ基準では、何を見て合格とするかが分からない表現
UNVERIFIABLE = re.compile(r"正しく|正常に|(?:期待|想定)(?:どおり|通り)")
SUBJECTIVE = re.compile(r"体感|感覚|主観|印象|(?:担当者|利用者|責任者)[のが]判断")

# 日付と版は、目標を示す数値として数えない
CALENDAR_DATE = re.compile(r"[0-9]{4}[-/][0-9]{1,2}[-/][0-9]{1,2}|[0-9]{4}年(?:[0-9]{1,2}月)?(?:[0-9]{1,2}日)?")
MEASURE = re.compile(
    r"[0-9][0-9,.]*[ \t]*(?:[千万億兆][ \t]*)?"
    r"(?:%|ミリ秒|ms|秒|分|時間|営業日|日|週|[かヶカケ]月|年|件|回|人|名|台|枚|円|版|世代|倍|拠点|画面|項目|文字|種類"
    r"|リクエスト|req|トランザクション|クエリ|セッション|コア|v?CPU"
    r"|[KMGTP]i?B|[KMGT]bps|km|rps|tps|qps|RPS|TPS|QPS|IOPS|以上|以下|以内|未満)"
)
# 合格と不合格の境が分かる書き方。0 件と 100% は、そのまま境になる
BOUND = re.compile(
    r"以上|以下|以内|未満|以降|以前|まで|超え|ごと|間隔|毎[日時分秒週月年]|上限|下限|最大|最小"
    r"|(?<![0-9.,])0[ \t]*(?:件|回|人|名|台|分|秒|時間|日|%)"
    r"|(?<![0-9.,])100[ \t]*%"
)

QUOTED_TERM = re.compile(r"「([^「」]+)」")
ACRONYM = re.compile(r"(?<![A-Za-z0-9_])[A-Z]{2,}[0-9]*(?![A-Za-z0-9_])")
# ADR-0001、AES-256 のような、番号の付いた名前
NUMBERED_NAME = re.compile(r"[A-Z]+(?:-[A-Z]+)*-[0-9]+")
# 用語定義に書かなくてよい、一般的な略語と単位
COMMON_ACRONYMS = frozenset(
    "ID URL URI API CSV PDF HTML CSS XML JSON HTTP HTTPS TLS SSL TCP UDP IP DNS VPN LAN WAN SQL DB UI "
    "OS PC CPU GPU RAM SSD HDD USB QR GPS JST UTC ISO JIS KB MB GB TB PB SMS FAQ IT AI OK NG AM PM "
    "REQ NFR BF CON RPS TPS QPS IOPS".split()
)


def cells(row):
    """表の行をセルの一覧にする。`\\|` は列の区切りでなく、セルの中の | として扱う。"""
    s = row.strip()
    if s.startswith("|"):
        s = s[1:]
    if s.endswith("|") and not s.endswith("\\|"):
        s = s[:-1]
    return [c.strip().replace("\\|", "|") for c in CELL_DELIMITER.split(s)]


def is_blank(value):
    return BLANK.fullmatch(value.strip().strip("【】").strip()) is not None


def valid_date(value):
    if not DATE.fullmatch(value):
        return False
    try:
        datetime.strptime(value, "%Y-%m-%d")
    except ValueError:
        return False
    return True


def measurable_text(text):
    """数値の判定に使う文字列。全角の数字と記号を半角にし、ID と日付を除く。"""
    text = unicodedata.normalize("NFKC", text)
    return CALENDAR_DATE.sub("", NUMBERED_NAME.sub("", text))


def has_measure(text):
    return MEASURE.search(measurable_text(text)) is not None


def has_bound(text):
    return BOUND.search(measurable_text(text)) is not None


def unique(values):
    return list(dict.fromkeys(values))


def found_words(pattern, text):
    """当たった表現を、重複を除いて出た順に返す。インラインコードの中は見ない。"""
    return unique(m.group(0) for m in pattern.finditer(INLINE_CODE.sub("", text)))


def joined(values):
    return "、".join(f"「{value}」" for value in values)


def names_of(value):
    """「受注残 (BO)」「取消/キャンセル」のような書き方から、使える名前をすべて取り出す。"""
    parts = re.split(r"[、,/／()（）]", value.replace("`", ""))
    return {value} | {part.strip() for part in parts if part.strip()}


class Document:
    def __init__(self, path):
        with open(path, encoding="utf-8-sig") as f:
            self.lines = f.read().split("\n")
        self.in_code = []
        self.headings = []    # (行の添字, 階層, 題)
        self.problems = []    # (行の添字か None, 文言)
        self.unresolved = []  # (行の添字, 欄の名前, 確認番号)
        self.rows = {title: [] for title in TABLES}  # 章 → [(行の添字, {列: 値})]
        self.ids = {}         # ID → 最初の行の添字
        self.worded = set()   # 曖昧表現を欄ごとに調べ終えた行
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
                    self.headings.append((i, len(h.group(1)), NUMBERING.sub("", h.group(2)).strip()))
            else:
                self.in_code.append(True)
                if (m and m.group(1)[0] == fence[0] and len(m.group(1)) >= len(fence)
                        and not m.group(2).strip()):
                    fence = None

    def ng(self, index, message):
        self.problems.append((index, message))

    # ---- 章と表 ----

    def find_sections(self):
        """必須の章を {題: (見出しの行の添字, 章の終わりの添字)} で返す。"""
        found = {}
        for k, (start, level, title) in enumerate(self.headings):
            if level != 2 or title not in TABLES:
                continue
            if title in found:
                self.ng(start, f"必須の章「{title}」が2回あります。1つにまとめる")
                continue
            end = next((j for j, lv, _ in self.headings[k + 1:] if lv <= 2), len(self.lines))
            found[title] = (start, end)
        for title in TABLES:
            if title not in found:
                self.ng(None, f"必須の章「{title}」がありません")
        expected = [title for title in TABLES if title in found]
        for actual, wanted in zip(found, expected):
            if actual != wanted:
                self.ng(found[actual][0], f"章「{actual}」の順序が違います。ここには「{wanted}」を書く")
                break
        return found

    def tables(self, start, end):
        """範囲の中の表を [(見出しの行の添字, 見出しのセル, [(行の添字, セル)])] で返す。"""
        result = []
        block = []
        for i in range(start, end + 1):
            if i < end and not self.in_code[i] and self.lines[i].strip().startswith("|"):
                block.append((i, cells(self.lines[i])))
                continue
            if block:
                if len(block) < 2 or not all(SEPARATOR_CELL.match(c) for c in block[1][1]):
                    self.ng(block[0][0], "表に見出しの行と区切りの行 (|---|) がありません。表の途中の空行も消す")
                else:
                    result.append((block[0][0], block[0][1], block[2:]))
                block = []
        return result

    def check_metadata(self):
        end = next((i for i, level, _ in self.headings if level == 2), len(self.lines))
        table = next((t for t in self.tables(0, end) if "項目" in t[1] and "内容" in t[1]), None)
        if table is None:
            self.ng(None, f"先頭に「項目」と「内容」の列の表がありません。{joined(METADATA_FIELDS)}を書く")
            return
        line, header, body = table
        fields = {}
        for i, values in body:
            row = dict(zip(header, values))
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

    def read_rows(self, title, start, end):
        columns = TABLES[title]
        tables = [t for t in self.tables(start + 1, end) if columns[0] in t[1]]
        if title == QUESTIONS and not tables:
            if any(NONE_LINE.match(self.lines[i].strip()) for i in range(start + 1, end)):
                return
        if not tables:
            hint = "。未確認事項が無いときは「なし」と書く" if title == QUESTIONS else ""
            self.ng(start, f"章「{title}」に、列「{columns[0]}」を持つ表がありません{hint}")
            return
        for line, header, body in tables:
            missing = [c for c in columns if c not in header]
            if missing:
                self.ng(line, f"章「{title}」の表に必須の列{joined(missing)}がありません")
            if not body:
                self.ng(line, f"章「{title}」の表に行がありません")
            for i, values in body:
                if len(values) > len(header):
                    self.ng(i, "表のセルが見出しより多くあります。セルの中の | は \\| と書く")
                row = {c: "" for c in header}
                row.update(zip(header, values))
                self.rows[title].append((i, row))

    # ---- 行ごとの検査 ----

    def filled_cells(self, title, i, row, label):
        """必須の欄の未記入を違反にし、中身を調べられる欄だけを {列: 値} で返す。"""
        filled = {}
        for column in TABLES[title]:
            if column not in row:
                continue
            value = row[column]
            m = UNRESOLVED.fullmatch(value)
            if m and column in UNRESOLVABLE:
                self.unresolved.append((i, f"{label}の「{column}」", m.group(1)))
            elif column == "関連ID" and value == "なし":
                continue
            elif is_blank(value):
                self.ng(i, f"{label}の「{column}」が未記入です")
            elif column in UNRESOLVABLE and value.startswith("未確認"):
                self.ng(i, f"{label}の「{column}」に確認番号がありません。"
                           "「未確認 (Q-001)」の形で書き、未確認事項の表に載せる")
            elif not PLACEHOLDER.search(value):  # 未記入の印は別に出す
                filled[column] = value
        return filled

    def define_id(self, title, i, value):
        pattern, example = ID_FORMATS[title]
        if not pattern.fullmatch(value):
            self.ng(i, f"章「{title}」の ID「{value}」が {example} の形式ではありません")
        if value in self.ids:
            self.ng(i, f"ID「{value}」が重複しています (最初は{self.ids[value] + 1}行目)")
        else:
            self.ids[value] = i

    def check_rows(self, sections):
        filled_rows = {title: [] for title in TABLES}
        for title, rows in self.rows.items():
            for i, row in rows:
                key = row[TABLES[title][0]]
                label = f"{title}「{key}」"
                filled = self.filled_cells(title, i, row, label)
                filled_rows[title].append((i, label, filled))
                if title in ID_FORMATS and TABLES[title][0] in filled:
                    self.define_id(title, i, key)

        self.check_scope(sections, filled_rows["目的と範囲"])
        self.check_actors(filled_rows)
        for i, label, filled in filled_rows["業務フロー"]:
            self.check_links(i, label, filled, "対応する要件", ("REQ-", "NFR-"), "システム外")
        for i, label, filled in filled_rows["制約条件"]:
            self.check_links(i, label, filled, "影響する要件", ("REQ-", "NFR-"), "全体")
        for i, label, filled in filled_rows["機能要件"]:
            self.check_priority(i, label, filled)
            self.check_requirement_words(i, label, filled, "受け入れ基準")
        for i, label, filled in filled_rows["非機能要件"]:
            self.check_priority(i, label, filled)
            self.check_category(i, label, filled)
            self.check_target(i, label, filled)
            self.check_requirement_words(i, label, filled, "目標値")
        self.check_coverage(sections, filled_rows)
        self.check_questions(filled_rows[QUESTIONS])

    def check_scope(self, sections, rows):
        if "目的と範囲" not in sections:
            return
        start, end = sections["目的と範囲"]
        purposes = [m.group(1) for i in range(start + 1, end) if not self.in_code[i]
                    for m in [PURPOSE.match(self.lines[i].strip())] if m]
        if not purposes or is_blank(purposes[0]):
            self.ng(start, "「目的:」の行に、解決する業務の課題がありません")
        if self.rows["目的と範囲"]:
            kinds = {filled.get("区分") for _, _, filled in rows}
            for kind in ("対象", "対象外"):
                if kind not in kinds:
                    self.ng(start, f"範囲の表に「{kind}」の行がありません")
        for i, _, filled in rows:
            if filled.get("区分", "対象") not in ("対象", "対象外"):
                self.ng(i, f"区分「{filled['区分']}」が「対象」、「対象外」のどちらでもありません")

    def check_actors(self, filled_rows):
        known = {"システム"}
        for i, row in self.rows["利用者と関係者"]:
            known |= names_of(row["アクター"])
        if len(known) == 1:
            return  # 表が無いことは別に出す
        for title in ("業務フロー", "機能要件"):
            for i, label, filled in filled_rows[title]:
                for name in re.split(r"[、,，]", filled.get("アクター", "")):
                    if name.strip() and name.strip() not in known:
                        self.ng(i, f"{label}のアクター「{name.strip()}」が、利用者と関係者の表にありません")

    def check_links(self, i, label, filled, column, prefixes, exemption):
        value = filled.get(column)
        if value is None or value.startswith(exemption):
            return
        if not any(ref.startswith(prefixes) for ref in REFERENCE.findall(value)):
            self.ng(i, f"{label}の「{column}」に要件ID がありません。要件が無いときは「{exemption}」と書く")

    def check_priority(self, i, label, filled):
        value = filled.get("優先度")
        if value is not None and value not in PRIORITIES:
            self.ng(i, f"{label}の優先度「{value}」が{joined(PRIORITIES)}のどれでもありません")

    def check_category(self, i, label, filled):
        category, rid = filled.get("分類"), filled.get("要件ID")
        if category is None:
            return
        if category not in CATEGORIES:
            self.ng(i, f"{label}の分類「{category}」が{joined(CATEGORIES)}のどれでもありません")
        elif rid and ID_FORMATS["非機能要件"][0].fullmatch(rid) and rid.split("-")[1] != CATEGORIES[category]:
            self.ng(i, f"{label}の ID が、分類「{category}」の形式 (NFR-{CATEGORIES[category]}-001) ではありません")

    def check_target(self, i, label, filled):
        value = filled.get("目標値")
        if value is None:
            return
        if not has_measure(value):
            self.ng(i, f"{label}の目標値「{value}」に、測定できる単位付きの数値がありません")
        elif not has_bound(value):
            self.ng(i, f"{label}の目標値「{value}」に、合否の境 (以上、以内、未満など) がありません")

    def check_requirement_words(self, i, label, filled, goal):
        """要件の行の曖昧表現を、欄ごとに調べる。要件の文は、同じ行の基準に数値があれば測れるとみなす。"""
        self.worded.add(i)
        for column, value in filled.items():
            words = found_words(DISCRETION, value)
            context = f"{value} {filled.get(goal, '')}" if column == "要件" else value
            # 目標値に数値が無いことは check_target で出す
            if column != "目標値" and not has_measure(context):
                words += found_words(DEGREE, value)
                if column == "受け入れ基準":
                    words += found_words(UNVERIFIABLE, value)
            for word in unique(words):
                self.ng(i, f"{label}の「{column}」に曖昧な表現「{word}」があります。条件か数値で書く")
            if column in ("受け入れ基準", "目標値", "測定方法"):
                for word in found_words(SUBJECTIVE, value):
                    self.ng(i, f"{label}の「{column}」は「{word}」で判定するため、測定できません")

    def check_coverage(self, sections, filled_rows):
        """どこからも参照されない機能要件と、触れていない非機能要件の分類を出す。"""
        if "業務フロー" in sections:
            used = set()
            for title, column in (("業務フロー", "対応する要件"), ("制約条件", "影響する要件")):
                for _, _, filled in filled_rows[title]:
                    used |= set(REFERENCE.findall(filled.get(column, "")))
            for i, label, filled in filled_rows["機能要件"]:
                if "要件ID" in filled and filled["要件ID"] not in used:
                    self.ng(i, f"{label}が、業務フローと制約条件のどこからも参照されていません")
        if "非機能要件" not in sections:
            return
        start, end = sections["非機能要件"]
        covered = {row.get("分類") for _, row in self.rows["非機能要件"]}
        for i in range(start + 1, end):
            m = None if self.in_code[i] else NOT_APPLICABLE.match(self.lines[i].strip())
            if m:
                covered.add(m.group(1))
                if is_blank(m.group(2)):
                    self.ng(i, f"非機能要件の分類「{m.group(1)}」の適用外の理由が未記入です")
        for category in CATEGORIES:
            if category not in covered:
                self.ng(start, f"非機能要件に分類「{category}」がありません。"
                               f"当てはまらないときは「{category}は適用外: 理由」と書く")

    def check_questions(self, rows):
        states = {}
        for i, label, filled in rows:
            if "確認番号" in filled:
                states[filled["確認番号"]] = filled.get("状態", "")
            if "期限" in filled and not valid_date(filled["期限"]):
                self.ng(i, f"{label}の期限「{filled['期限']}」が YYYY-MM-DD の形式の実在する日付ではありません")
            if "状態" in filled and not filled["状態"].startswith(("未解決", "解決済み")):
                self.ng(i, f"{label}の状態「{filled['状態']}」が「未解決」か「解決済み」で始まっていません")
        for i, cell, number in self.unresolved:
            # 表に無い確認番号は、参照切れとして check_references で出す
            if states.get(number, "").startswith("解決済み"):
                self.ng(i, f"確認番号「{number}」は解決済みなのに、{cell}が未確認のままです")

    # ---- 文書全体の検査 ----

    def check_references(self):
        """本文、表、コードブロックの図の中の ID が、どこかの表で定義されているかを見る。"""
        for i, line in enumerate(self.lines):
            if self.is_quote(i):
                continue
            text = line if self.in_code[i] else INLINE_CODE.sub("", line)
            for ref in unique(REFERENCE.findall(text)):
                if ref not in self.ids:
                    self.ng(i, f"参照した ID「{ref}」が、どの表にも定義されていません")

    def is_quote(self, i):
        return not self.in_code[i] and QUOTE.match(self.lines[i]) is not None

    def check_terms(self, sections):
        known = set(TABLES) | set(CATEGORIES)
        for title, column in (("用語定義", "用語"), ("利用者と関係者", "アクター")):
            for _, row in self.rows[title]:
                known |= names_of(row[column]) | set(ACRONYM.findall(row[column]))
        reported = set()
        for title, (start, end) in sections.items():
            if title == QUESTIONS:
                continue
            for i in range(start + 1, end):
                if self.in_code[i] or self.is_quote(i):
                    continue
                text = PLACEHOLDER.sub("", INLINE_CODE.sub("", self.lines[i]))
                for term in QUOTED_TERM.findall(text):
                    if term not in known and term not in reported:
                        reported.add(term)
                        self.ng(i, f"用語「{term}」が、用語定義の表にありません")
                for word in ACRONYM.findall(NUMBERED_NAME.sub("", text)):
                    if word not in known and word not in COMMON_ACRONYMS and word not in reported:
                        reported.add(word)
                        self.ng(i, f"略語「{word}」が、用語定義の表にありません")

    def check_wording(self, sections):
        questions = sections.get(QUESTIONS, (0, 0))
        for i, line in enumerate(self.lines):
            for m in PLACEHOLDER.finditer(line):
                self.ng(i, f"未記入の印「{m.group(0)}」が残っています")
            if self.is_quote(i):
                if i == 0 or not self.is_quote(i - 1):
                    self.ng(i, "テンプレートの書き方の説明 (行頭が「>」の引用) が残っています。消す")
                continue
            # 未確認事項には、聞き取った曖昧な言葉をそのまま書けるようにする
            if self.in_code[i] or HEADING.match(line) or i in self.worded or questions[0] < i < questions[1]:
                continue
            s = line.strip()
            for part in cells(s) if s.startswith("|") else s.split("。"):
                words = found_words(DISCRETION, part)
                if not has_measure(part):
                    words += found_words(DEGREE, part)
                for word in unique(words):
                    self.ng(i, f"曖昧な表現「{word}」があります。条件か数値で書く")

    def run(self):
        sections = self.find_sections()
        self.check_metadata()
        for title in TABLES:
            if title in sections:
                self.read_rows(title, *sections[title])
        self.check_rows(sections)
        self.check_references()
        self.check_terms(sections)
        self.check_wording(sections)
        return sorted(self.problems, key=lambda p: -1 if p[0] is None else p[0])


def main(argv):
    if len(argv) != 2:
        print("使い方: requirements-check.py <要件定義書.md>", file=sys.stderr)
        return 2
    path = argv[1]
    try:
        document = Document(path)
    except (OSError, UnicodeDecodeError) as e:
        print(f"要件定義書を読めません: {path} ({e})", file=sys.stderr)
        return 2
    problems = document.run()
    print(f"検査: {path}")
    for index, message in problems:
        where = "" if index is None else f"{index + 1}行目: "
        print(f"[NG] {where}{message}")
    for index, cell, number in document.unresolved:
        print(f"[未確認] {index + 1}行目: {cell} ({number})")
    print(f"機能要件: {len(document.rows['機能要件'])}件、非機能要件: {len(document.rows['非機能要件'])}件、"
          f"未確認の欄: {len(document.unresolved)}件")
    print(f"NG: {len(problems)}件")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
