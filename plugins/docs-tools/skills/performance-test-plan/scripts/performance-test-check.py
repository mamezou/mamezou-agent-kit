#!/usr/bin/env python3
"""性能・負荷試験計画書の構成と記載ルールの機械検査。

Markdown の計画書を読み、次の違反を [NG] の行で出す。標準ライブラリだけで動き、
ネットワークには接続しない。

- 必須の8章 (目的と対象範囲、負荷モデル、試験シナリオ、合格基準、
  ボトルネック観測方法、実施環境、実施手順と終了条件、リスクと未確認事項) が
  `##` の見出しで 1回ずつ、この順にない。見出しの先頭の番号 (「1. 」など) は無視する。
  章の中身がない
- 先頭の試験の前提の表に、計画名、対象システム、対象環境、試験責任者、実施予定日、
  最終更新日がないか空である。実施予定日と最終更新日が YYYY-MM-DD の実在する日付でない
- 目的の行、対象と対象外の行がない
- 負荷モデル、試験シナリオ、合格基準、ボトルネック観測方法、実施環境、実施手順、
  リスクと未確認事項の表に必須の列がない。行がない。必須の列が空である
- 負荷モデルの種類、想定同時利用者数、1人あたりの操作間隔、負荷の立ち上げ時間、
  定常負荷時間、想定データ量がない。人数・時間・データ量に数値と単位がない
- シナリオ ID・基準 ID・観測 ID の形式が違うか重複している。シナリオ比率に百分率がないか、
  合計が 100% でない
- 合格基準に全体の行がない。応答時間・スループット・エラー率に数値、単位、合格の向きがない。
  応答時間に集計方法がない。測定区間に時間がない
- 観測方法にアプリケーション、データベース、インフラの層がない。収集間隔に時間がない。
  ボトルネック判定に数値と単位がない
- 実施環境に環境の種類、構成、データ、負荷発生装置、監視がない。構成・データ・負荷発生装置の
  数値がない
- 実施手順と終了条件に、正常終了、中断、再実施の行がないか中身がない
- TODO、TBD、○○、<対象システム>、<service-name> などの未記入の印が残っている。
  ヒアドキュメントとリダイレクト (<<EOF、<input.sql)、比較式 ($3<5、<=、<->、<100 件)、
  型の引数 (List<String>)、主な HTML 要素 (<kbd>、<BR>、</details>) は印とみなさない
- テンプレートの書き方の説明 (行頭が「>」の引用) が残っている

章や表の位置を読むときはコードブロックを見ない。未記入の印は、コマンドの写しに残ることがあるため、
コードブロックとインラインコードの中も見る。検出できないことは SKILL.md の「検査スクリプト」の節に書く。

使い方: performance-test-check.py <計画書.md>
終了コード: 0 は違反なし、1 は違反あり、2 は引数の誤りか読めないファイル
"""
from decimal import Decimal, InvalidOperation
from datetime import datetime
import re
import sys

REQUIRED = (
    "目的と対象範囲", "負荷モデル", "試験シナリオ", "合格基準",
    "ボトルネック観測方法", "実施環境", "実施手順と終了条件", "リスクと未確認事項",
)

REQUIRED_TABLES = {
    "目的と対象範囲": ("区分", "機能または経路", "理由"),
    "負荷モデル": ("項目", "値", "根拠"),
    "試験シナリオ": ("シナリオID", "操作", "比率", "前提データ", "測定対象"),
    "合格基準": ("基準ID", "対象", "応答時間", "スループット", "エラー率", "測定区間"),
    "ボトルネック観測方法": ("観測ID", "層", "指標", "収集方法", "収集間隔", "ボトルネック判定の見方"),
    "実施環境": ("項目", "内容", "本番との差異"),
    "実施手順と終了条件": ("手順", "時点", "作業", "担当", "完了の確認"),
    "リスクと未確認事項": ("番号", "種別", "内容", "対応または確認先", "期限", "状態"),
}

METADATA_FIELDS = ("計画名", "対象システム", "対象環境", "試験責任者", "実施予定日", "最終更新日")
LOAD_ITEMS = ("負荷モデルの種類", "想定同時利用者数", "1人あたりの操作間隔", "負荷の立ち上げ時間", "定常負荷時間", "想定データ量")
ENVIRONMENT_ITEMS = ("環境の種類", "構成", "データ", "負荷発生装置", "監視")
END_LABELS = ("正常終了", "中断", "再実施")
REQUIRED_LAYERS = ("アプリケーション", "データベース", "インフラ")
RISK_TYPES = ("リスク", "未確認")
RISK_STATES = ("未対応", "対応中", "確認中", "解決済み", "受容", "なし")

FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")
HEADING = re.compile(r"^(#{1,6})[ \t]+(.*?)[ \t]*#*[ \t]*$")
NUMBERING = re.compile(r"^[0-9]+(?:\.[0-9]+)*[.．、]?[ \t]*")
SEPARATOR_CELL = re.compile(r"^:?-+:?$")
CELL_DELIMITER = re.compile(r"(?<!\\)\|")
QUOTE = re.compile(r"^ {0,3}>[ \t]?")
DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
LIST_ITEM = re.compile(r"^[ \t]*(?:[-*+]|[0-9]+[.)])[ \t]+")

SC_ID = re.compile(r"SC-[0-9]{3}")
PC_ID = re.compile(r"PC-[0-9]{3}")
OB_ID = re.compile(r"OB-[0-9]{3}")

# 未記入の印とみなす <...> の判定に使う文字の範囲。runbook-check.py と同じ判定にそろえる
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
    rf"|(?<![A-Za-z0-9<])<(?!(?i:{HTML_TAGS})>)"
    r"(?:[a-z][a-z0-9]*(?:[_-][a-z0-9]+)*|[A-Za-z][A-Za-z0-9]*(?:[_-][A-Za-z0-9]+)+)>"
    rf"|(?<!<)<(?!{NUMBER_WITH_UNIT})(?=[^{NOT_IN_PLACEHOLDER}]*[{JAPANESE}])"
    rf"[^\s!\-{NOT_IN_PLACEHOLDER}][^{NOT_IN_PLACEHOLDER}]{{0,58}}(?<![\s\-])>"
    r"|＜[^\s＜＞、。,]{1,30}＞"
)

NUMBER = r"[0-9][0-9,]*(?:\.[0-9]+)?"
NUMBER_START = r"(?<![A-Za-z0-9_.])"
COMPARISON = re.compile(r"以上|以下|以内|未満|超(?:える|過)?|を下回る|>=|<=|>|<|≥|≤|≧|≦")
USER_COUNT = re.compile(rf"{NUMBER_START}{NUMBER}[ \t]*(?:人|名|ユーザー|ユーザ|accounts?)(?![A-Za-z0-9_])", re.IGNORECASE)
DURATION = re.compile(
    rf"{NUMBER_START}{NUMBER}[ \t]*(?:ミリ秒|秒間|秒|分間|分|時間|営業日|日間|日|週間|週"
    rf"|か月間|か月|ヶ月間|ヶ月|ヵ月間|ヵ月|カ月間|カ月)"
)
DATA_VOLUME = re.compile(rf"{NUMBER_START}{NUMBER}[ \t]*(?:件|個|レコード|行|GB|GiB|TB|TiB)(?![A-Za-z0-9_])", re.IGNORECASE)
CONFIG_COUNT = re.compile(rf"{NUMBER_START}{NUMBER}[ \t]*(?:台|式|個|ノード|インスタンス)(?![A-Za-z0-9_])")
TIME_VALUE = re.compile(rf"{NUMBER_START}{NUMBER}[ \t]*(?:ミリ秒|ms|milliseconds?|秒)(?![A-Za-z0-9_])", re.IGNORECASE)
THROUGHPUT_VALUE = re.compile(
    rf"{NUMBER_START}{NUMBER}[ \t]*(?:リクエスト/秒|リクエスト毎秒|トランザクション/秒|件/秒|req/s|rps|tps)(?![A-Za-z0-9_])",
    re.IGNORECASE,
)
PERCENT_VALUE = re.compile(rf"{NUMBER_START}{NUMBER}[ \t]*[%％]")
RESPONSE_STATISTIC = re.compile(
    rf"平均|中央値|最大|{NUMBER_START}{NUMBER}[ \t]*パーセンタイル|p{NUMBER}(?![A-Za-z0-9_])",
    re.IGNORECASE,
)
BOTTLENECK_VALUE = re.compile(
    rf"{NUMBER_START}{NUMBER}[ \t]*(?:%|％|件|個|接続|リクエスト/秒|req/s|rps|ミリ秒|ms|秒|GB|GiB)(?![A-Za-z0-9_])",
    re.IGNORECASE,
)
RATIO = re.compile(rf"^({NUMBER})[ \t]*[%％]$")


def strip_number(title):
    return NUMBERING.sub("", title).strip()


def cells(row):
    """表の行をセルの一覧にする。`\\|` は列の区切りでなく、セルの中の | として扱う。"""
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


def as_dict(header, values):
    return dict(zip(header, values + [""] * (len(header) - len(values))))


def decimal_text(value):
    """Decimal を 95 や 99.5 の読みやすい表記にする。"""
    return format(value.normalize(), "f")


class PerformanceTestPlan:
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

    def has_content(self, start, end):
        """章に、見出しと引用の説明文と空行以外の中身があるか。"""
        for i in range(start + 1, end):
            s = self.lines[i].strip()
            if not s or HEADING.match(s) or QUOTE.match(self.lines[i]):
                continue
            return True
        return False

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

    def check_metadata(self):
        first_section = len(self.lines)
        for i, level, _ in self.headings:
            if level == 2:
                first_section = i
                break
        table = self.first_table(-1, first_section)
        if table is None:
            self.ng(None, "先頭に試験の前提の表がありません。計画名、対象システム、対象環境、試験責任者、実施予定日、最終更新日を書く")
            return
        table_line, header, body = table
        if "項目" not in header or "内容" not in header:
            self.ng(table_line, "試験の前提の表は「項目」と「内容」の列で書く")
            return
        item_col, content_col = header.index("項目"), header.index("内容")
        fields = {}
        for i, row in body:
            if item_col >= len(row):
                continue
            key = row[item_col]
            value = row[content_col] if content_col < len(row) else ""
            if key in fields:
                self.ng(i, f"試験の前提の表に項目「{key}」が2回あります")
            fields[key] = (i, value)
        for name in METADATA_FIELDS:
            if name not in fields:
                self.ng(table_line, f"試験の前提の表に「{name}」がありません")
                continue
            i, value = fields[name]
            if not value.strip():
                self.ng(i, f"試験の前提の表の「{name}」が空です")
        for name in ("実施予定日", "最終更新日"):
            if name in fields:
                i, value = fields[name]
                if value.strip() and not PLACEHOLDER.search(value) and not valid_date(value.strip()):
                    self.ng(i, f"{name}「{value}」が 2026-07-10 の形式 (YYYY-MM-DD) の実在する日付ではありません")

    def check_required_table(self, title, start, end):
        """必須の列を持つ表を検査し、行を (行の添字を含む辞書) の一覧で返す。"""
        required = REQUIRED_TABLES[title]
        tables = self.tables(start, end)
        complete = None
        candidate = None
        missing = list(required)
        if tables:
            scored = sorted(
                tables,
                key=lambda table: sum(column in table[1] for column in required),
                reverse=True,
            )
            candidate = scored[0]
            missing = [column for column in required if column not in candidate[1]]
            if not missing:
                complete = candidate
        if complete is None:
            if candidate is None:
                self.ng(start, f"章「{title}」に{joined(required)}の列を持つ表がありません")
            else:
                self.ng(candidate[0], f"章「{title}」の表に必須の列{joined(missing)}がありません")
            return None

        _, header, body = complete
        if not body:
            self.ng(start, f"{title}の表に行がありません")
            return None
        rows = []
        for number, (i, values) in enumerate(body, start=1):
            row = as_dict(header, values)
            row["_line"] = i
            row["_number"] = number
            rows.append(row)
            for column in required:
                value = row.get(column, "")
                if not value.strip():
                    self.ng(i, f"{title}の表の{number}行目で「{column}」が空です")
        return rows

    def check_label(self, title, start, end, label, require_duration=False):
        found = False
        content = ""
        found_line = start
        for i in range(start + 1, end):
            if self.in_code[i]:
                continue
            m = re.match(rf"^[ \t]*{re.escape(label)}[ \t]*[:：][ \t]*(.*)$", self.lines[i])
            if not m:
                continue
            found = True
            found_line = i
            content = m.group(1).strip()
            if not content:
                for j in range(i + 1, end):
                    s = self.lines[j].strip()
                    if not s:
                        continue
                    if LIST_ITEM.match(self.lines[j]):
                        content = LIST_ITEM.sub("", self.lines[j]).strip()
                    break
            break
        if not found:
            self.ng(start, f"章「{title}」に「{label}:」の行がありません")
            return ""
        if not content:
            self.ng(found_line, f"「{label}」の中身がありません。同じ行か、次の箇条書きに書く")
        elif require_duration and not DURATION.search(content):
            self.ng(found_line, f"「{label}」に数値と時間の単位 (例: 60 分) がありません")
        return content

    def row_map(self, rows, key_column, table_name):
        result = {}
        for row in rows:
            key = row.get(key_column, "").strip()
            if not key:
                continue
            if key in result:
                self.ng(row["_line"], f"{table_name}に項目「{key}」が2回あります")
            result[key] = row
        return result

    def check_scope(self, rows, start, end):
        self.check_label("目的と対象範囲", start, end, "目的")
        kinds = [row.get("区分", "").strip() for row in rows]
        if "対象" not in kinds:
            self.ng(start, "目的と対象範囲の表に区分「対象」の行がありません")
        if "対象外" not in kinds:
            self.ng(start, "目的と対象範囲の表に区分「対象外」の行がありません")

    def check_load_model(self, rows):
        items = self.row_map(rows, "項目", "負荷モデルの表")
        first_line = rows[0]["_line"] if rows else None
        for name in LOAD_ITEMS:
            if name not in items:
                self.ng(first_line, f"負荷モデルの表に「{name}」がありません")
        if "負荷モデルの種類" in items:
            row = items["負荷モデルの種類"]
            value = row["値"].strip()
            if value and not any(kind in value for kind in ("閉鎖型", "開放型", "混合")):
                self.ng(row["_line"], f"負荷モデル「負荷モデルの種類」の値「{value}」が「閉鎖型」、「開放型」、「混合」のどれでもありません")
        numeric_rules = (
            ("想定同時利用者数", USER_COUNT, "人数の数値と単位 (例: 600 人)"),
            ("1人あたりの操作間隔", DURATION, "数値と時間の単位 (例: 平均 12 秒)"),
            ("負荷の立ち上げ時間", DURATION, "数値と時間の単位 (例: 10 分)"),
            ("定常負荷時間", DURATION, "数値と時間の単位 (例: 60 分)"),
            ("想定データ量", DATA_VOLUME, "数値とデータ量の単位 (例: 商品 200000 件、50 GB)"),
        )
        for name, pattern, example in numeric_rules:
            if name not in items:
                continue
            row = items[name]
            value = row["値"].strip()
            if value and not PLACEHOLDER.search(value) and not pattern.search(value):
                self.ng(row["_line"], f"負荷モデル「{name}」の値「{value}」に{example} がありません")

    def check_ids(self, rows, column, pattern, label):
        seen = {}
        for row in rows:
            value = row.get(column, "").strip()
            if not value:
                continue
            if not pattern.fullmatch(value):
                self.ng(row["_line"], f"{column}「{value}」が {label} の形式ではありません")
            elif value in seen:
                self.ng(row["_line"], f"{column}「{value}」が重複しています (最初は{seen[value] + 1}行目)")
            else:
                seen[value] = row["_line"]

    def check_scenarios(self, rows):
        self.check_ids(rows, "シナリオID", SC_ID, "SC-001")
        if len(rows) < 2:
            line = rows[0]["_line"] if rows else None
            self.ng(line, "試験シナリオの表には2行以上のシナリオを書く")
        total = Decimal("0")
        for row in rows:
            scenario = row.get("シナリオID", "").strip() or f"{row['_number']}行目"
            value = row.get("比率", "").strip()
            m = RATIO.fullmatch(value) if value else None
            if not m:
                if value:
                    self.ng(row["_line"], f"シナリオ「{scenario}」の比率「{value}」に百分率 (例: 45%) がありません")
                continue
            try:
                ratio = Decimal(m.group(1).replace(",", ""))
            except InvalidOperation:
                self.ng(row["_line"], f"シナリオ「{scenario}」の比率「{value}」が数値ではありません")
                continue
            if ratio <= 0 or ratio > 100:
                self.ng(row["_line"], f"シナリオ「{scenario}」の比率「{value}」が 0% より大きく 100% 以下の値ではありません")
            total += ratio
        if abs(total - Decimal("100")) > Decimal("0.01"):
            self.ng(rows[0]["_line"] if rows else None,
                    f"シナリオ比率の合計が {decimal_text(total)}% です。100% になるように各シナリオの比率を見直す")

    def check_criteria(self, rows):
        self.check_ids(rows, "基準ID", PC_ID, "PC-001")
        if not any("全体" in row.get("対象", "") for row in rows):
            self.ng(rows[0]["_line"] if rows else None, "合格基準の表に対象「全体」の行がありません")
        for row in rows:
            criteria = row.get("基準ID", "").strip() or f"{row['_number']}行目"
            response = row.get("応答時間", "").strip()
            if response and not PLACEHOLDER.search(response):
                if not TIME_VALUE.search(response):
                    self.ng(row["_line"], f"合格基準「{criteria}」の応答時間「{response}」に数値と時間の単位 (例: 95 パーセンタイルで 2 秒以内) がありません")
                if not RESPONSE_STATISTIC.search(response):
                    self.ng(row["_line"], f"合格基準「{criteria}」の応答時間「{response}」に集計方法 (例: 平均、95 パーセンタイル) がありません")
                if not COMPARISON.search(response):
                    self.ng(row["_line"], f"合格基準「{criteria}」の応答時間「{response}」に合格の向き (以上、以下、以内、未満など) がありません")
            throughput = row.get("スループット", "").strip()
            if throughput and not PLACEHOLDER.search(throughput):
                if not THROUGHPUT_VALUE.search(throughput):
                    self.ng(row["_line"], f"合格基準「{criteria}」のスループット「{throughput}」に数値と単位 (例: 50 リクエスト/秒以上) がありません")
                if not COMPARISON.search(throughput):
                    self.ng(row["_line"], f"合格基準「{criteria}」のスループット「{throughput}」に合格の向き (以上、以下、以内、未満など) がありません")
            error_rate = row.get("エラー率", "").strip()
            if error_rate and not PLACEHOLDER.search(error_rate):
                if not PERCENT_VALUE.search(error_rate):
                    self.ng(row["_line"], f"合格基準「{criteria}」のエラー率「{error_rate}」に百分率の数値 (例: 0.1% 未満) がありません")
                if not COMPARISON.search(error_rate):
                    self.ng(row["_line"], f"合格基準「{criteria}」のエラー率「{error_rate}」に合格の向き (以上、以下、以内、未満など) がありません")
            window = row.get("測定区間", "").strip()
            if window and not PLACEHOLDER.search(window) and not DURATION.search(window):
                self.ng(row["_line"], f"合格基準「{criteria}」の測定区間「{window}」に数値と時間の単位 (例: 中央 50 分) がありません")

    def check_observations(self, rows):
        self.check_ids(rows, "観測ID", OB_ID, "OB-001")
        for layer in REQUIRED_LAYERS:
            if not any(layer in row.get("層", "") for row in rows):
                self.ng(rows[0]["_line"] if rows else None, f"ボトルネック観測方法に層「{layer}」の行がありません")
        for row in rows:
            observation = row.get("観測ID", "").strip() or f"{row['_number']}行目"
            interval = row.get("収集間隔", "").strip()
            if interval and not PLACEHOLDER.search(interval) and not DURATION.search(interval):
                self.ng(row["_line"], f"観測「{observation}」の収集間隔「{interval}」に数値と時間の単位 (例: 10 秒) がありません")
            judgement = row.get("ボトルネック判定の見方", "").strip()
            if judgement and not PLACEHOLDER.search(judgement) and not BOTTLENECK_VALUE.search(judgement):
                self.ng(row["_line"], f"観測「{observation}」のボトルネック判定の見方に数値と単位 (例: CPU 85% 以上が 3 分続く) がありません")

    def check_environment(self, rows):
        items = self.row_map(rows, "項目", "実施環境の表")
        first_line = rows[0]["_line"] if rows else None
        for name in ENVIRONMENT_ITEMS:
            if name not in items:
                self.ng(first_line, f"実施環境の表に「{name}」がありません")
        numeric_rules = (
            ("構成", CONFIG_COUNT, "数値と構成の単位 (例: アプリケーション 3 台)"),
            ("データ", DATA_VOLUME, "数値とデータ量の単位 (例: 商品 200000 件)"),
            ("負荷発生装置", CONFIG_COUNT, "数値と台数 (例: 専用ワーカー 3 台)"),
        )
        for name, pattern, example in numeric_rules:
            if name not in items:
                continue
            row = items[name]
            value = row["内容"].strip()
            if value and not PLACEHOLDER.search(value) and not pattern.search(value):
                self.ng(row["_line"], f"実施環境「{name}」の内容「{value}」に{example} がありません")

    def check_procedure(self, start, end):
        for label in END_LABELS:
            self.check_label("実施手順と終了条件", start, end, label, require_duration=(label == "正常終了"))

    def check_risks(self, rows):
        for row in rows:
            number = row.get("番号", "").strip() or f"{row['_number']}行目"
            risk_type = row.get("種別", "").strip()
            if risk_type and risk_type not in RISK_TYPES:
                self.ng(row["_line"], f"リスクと未確認事項「{number}」の種別「{risk_type}」が「リスク」、「未確認」のどれでもありません")
            state = row.get("状態", "").strip()
            if state and state not in RISK_STATES:
                self.ng(row["_line"], f"リスクと未確認事項「{number}」の状態「{state}」が「未対応」、「対応中」、「確認中」、「解決済み」、「受容」、「なし」のどれでもありません")
            deadline = row.get("期限", "").strip()
            if deadline and not PLACEHOLDER.search(deadline) and not valid_date(deadline):
                self.ng(row["_line"], f"リスクと未確認事項「{number}」の期限「{deadline}」が 2026-07-17 の形式 (YYYY-MM-DD) の実在する日付ではありません")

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
        tables = {}
        for title in REQUIRED_TABLES:
            if title in found:
                rows = self.check_required_table(title, *found[title])
                if rows is not None:
                    tables[title] = rows
        if "目的と対象範囲" in tables:
            self.check_scope(tables["目的と対象範囲"], *found["目的と対象範囲"])
        if "負荷モデル" in tables:
            self.check_load_model(tables["負荷モデル"])
        if "試験シナリオ" in tables:
            self.check_scenarios(tables["試験シナリオ"])
        if "合格基準" in tables:
            self.check_criteria(tables["合格基準"])
        if "ボトルネック観測方法" in tables:
            self.check_observations(tables["ボトルネック観測方法"])
        if "実施環境" in tables:
            self.check_environment(tables["実施環境"])
        if "実施手順と終了条件" in tables:
            self.check_procedure(*found["実施手順と終了条件"])
        if "リスクと未確認事項" in tables:
            self.check_risks(tables["リスクと未確認事項"])
        self.check_wording()
        return sorted(self.problems, key=lambda p: -1 if p[0] is None else p[0])


def main(argv):
    if len(argv) != 2:
        print("使い方: performance-test-check.py <計画書.md>", file=sys.stderr)
        return 2
    path = argv[1]
    try:
        document = PerformanceTestPlan(path)
    except (OSError, UnicodeDecodeError) as e:
        print(f"計画書を読めません: {path} ({e})", file=sys.stderr)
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
