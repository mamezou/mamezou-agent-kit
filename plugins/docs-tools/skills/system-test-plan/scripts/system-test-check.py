#!/usr/bin/env python3
"""システムテスト計画書の構成と記載ルールの機械検査。

Markdown の計画書を読み、次の違反を [NG] の行で出す。標準ライブラリだけで動き、
ネットワークには接続しない。

- 必須の10章 (テスト範囲、対象外範囲、テスト種別、環境、テストデータ、体制、
  スケジュール、入退場基準、障害管理、リスク) が `##` の見出しで 1回ずつ、この順にない。
  見出しの先頭の番号 (「1. 」など) は無視する。章の中身がない
- 先頭の計画の前提の表に、計画名、対象システム、テスト責任者、テスト期間、最終更新日がない。
  最終更新日とテスト期間の日付が読めない、または前後関係が矛盾する。
  テスト期間が、準備工程を含むスケジュール全体の最初の開始日から最後の終了日までと一致しない
- 各章の表に必須の列がない。行がない。必須の列が空である。
  必須の列がそろう表が章に2つ以上あるときは、書いた順につないで1つの表として見る
- 範囲ID、種別ID、環境ID、データID、基準ID、リスク番号の形式が違うか重複する。
  リスクの状態が 未対応、対応中、解決済み、受容 のどれでもない
- テスト責任者、管理者、担当、判定者や、根拠・対応などの必須の欄が「未定」「後日決定」「-」などである
- 入退場基準で入場か退場のどちらかがない。基準に数値と単位または件数がない。
  計画したテストケースの総数がテスト種別表の件数の合計と合わない、または各種別で総数へ含めるか分からない
- スケジュール、環境、テストデータ、リスクの日付が YYYY-MM-DD の実在する日付でない。
  依存関係に工程名や ENV/DAT の ID を書いたとき、前工程の終了前に後工程が始まる、
  または環境・データの準備日より前に使う工程が始まる
- 障害管理に必須の見出し語がない。初動連絡と対応期限に時間や営業日の数値がない
- TODO、TBD、○○、<計画名>、<service-name> などの未記入の印が残っている。
  ヒアドキュメントとリダイレクト (<<EOF、<input.sql)、比較式 ($3<5、<=、<100 件)、
  型の引数 (List<String>)、主な HTML 要素 (<kbd>、<BR>、</details>) は印とみなさない
- テンプレートの書き方の説明 (行頭が「>」の引用) が残っている

構造の検査と文字列の検査は分けている。章や表の位置を読むときはコードブロックを見ないため、
コードブロック内の見出しや表は章・表の判定に影響しない。一方、未記入の印はコマンドの写しに残ることがあるため、
コードブロックとインラインコードの中も文字列として見る。検出できないことは SKILL.md の「検査スクリプト」の節に書く。

使い方: system-test-check.py <計画書.md>
終了コード: 0 は違反なし、1 は違反あり、2 は引数の誤りか読めないファイル
"""
import re
import sys
from datetime import datetime

REQUIRED = (
    "テスト範囲", "対象外範囲", "テスト種別", "環境", "テストデータ",
    "体制", "スケジュール", "入退場基準", "障害管理", "リスク",
)

REQUIRED_TABLES = {
    "テスト範囲": ("範囲ID", "機能・対象", "テスト観点", "優先度", "根拠"),
    "対象外範囲": ("対象", "対象外とする理由", "扱う計画または確認先"),
    "テスト種別": ("種別ID", "テスト種別", "目的", "主な実施内容", "完了の確認"),
    "環境": ("環境ID", "用途", "構成", "本番との差異", "準備完了日", "管理者"),
    "テストデータ": ("データID", "データ", "件数または範囲", "作成方法", "個人情報の扱い", "利用開始日"),
    "体制": ("役割", "責任範囲", "担当またはチーム", "連絡先"),
    "スケジュール": ("工程", "開始日", "終了日", "成果物", "担当", "依存関係"),
    "入退場基準": ("基準ID", "区分", "基準", "測定方法", "判定者"),
    "障害管理": ("重大度", "定義", "初動連絡", "対応期限", "退場への影響"),
    "リスク": ("番号", "内容", "影響", "対応", "期限", "状態"),
}

REQUIRED_LABELS = {
    "障害管理": ("障害票の置き場", "重大度の判定者"),
}

METADATA_FIELDS = ("計画名", "対象システム", "テスト責任者", "テスト期間", "最終更新日")
OWNER_FIELD = "テスト責任者"
OWNER_COLUMNS = ("担当", "担当またはチーム", "管理者", "判定者")
OWNER_LABELS = ("重大度の判定者",)

ID_FORMATS = {
    "範囲ID": ("TR", "範囲ID"),
    "種別ID": ("TT", "種別ID"),
    "環境ID": ("ENV", "環境ID"),
    "データID": ("DAT", "データID"),
    "基準ID": ("CR", "基準ID"),
    "番号": ("RSK", "リスク番号"),
}

RISK_STATES = ("未対応", "対応中", "解決済み", "受容")

FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")
HEADING = re.compile(r"^(#{1,6})[ \t]+(.*?)[ \t]*#*[ \t]*$")
NUMBERING = re.compile(r"^[0-9]+(?:\.[0-9]+)*[.．、]?[ \t]*")
SEPARATOR_CELL = re.compile(r"^:?-+:?$")
CELL_DELIMITER = re.compile(r"(?<!\\)\|")
QUOTE = re.compile(r"^ {0,3}>[ \t]?")
DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
PERIOD = re.compile(
    r"^\s*([0-9]{4}-[0-9]{2}-[0-9]{2})\s*(?:から|[-‐‑–—~〜])\s*([0-9]{4}-[0-9]{2}-[0-9]{2})\s*(?:まで)?\s*$"
)
LIST_ITEM = re.compile(r"^[ \t]*(?:[-*+]|[0-9]+[.)])[ \t]+")

# 担当や管理者が決まっていないことを示す値。「未定義の値の担当」のような語の一部と、
# 「- 基盤チーム」のような記号の後に中身がある値は含まない。
NO_OWNER = re.compile(
    r"[\s(（*`]*"
    r"(?:(?:(?:担当|判断|判定|確認|責任|管理)者?(?:は|が)?)?"
    r"(?:未定|未確定|未設定|未決(?:定)?|不明|なし|無し|調整中|検討中|確認中|要確認|要検討"
    r"|後日(?:決定|記入)|別途検討|[nN]/?[aA])(?:です|である|する|します)?(?=$|[\s。、,.:：()（）*`])"
    r"|[-‐‑–—―−－ー/／?？…]+[\s)）*`]*(?:$|[。(（]))"
)
# 人以外の必須の欄で、決まっていないことを示す値。「なし」は依存関係や差異の説明で使えるため含めない。
NO_VALUE = re.compile(
    r"(?:未定|未確定|未設定|未決(?:定)?|未記入|不明|調整中|検討中|確認中|要確認|要検討|後日(?:決定|記入)|別途検討)"
    r"(?:です|である|する|します)?(?=$|[\s。、,.:：()（）*`])",
    re.IGNORECASE,
)
# 記号だけの値は、人以外の欄でも未記入とみなす。
DASH_ONLY = re.compile(r"^[\s(（*`]*[-‐‑–—―−－ー/／?？…]+[\s)）*`]*[。.]?$")

# 入退場基準の定量性。件数、割合、人数、期間、時間、残数のどれかを要求する。
NUMBER = r"[0-9][0-9,]*(?:\.[0-9]+)?"
QUANTIFIED = re.compile(
    rf"(?<![A-Za-z0-9_.]){NUMBER}[ \t]*(?:%|％|パーセント|件|個|本|回|人|名|日|営業日|時間|分|秒|件/|ケース)"
)
TIME_QUANTITY = re.compile(rf"(?<![A-Za-z0-9_.]){NUMBER}[ \t]*(?:分|時間|営業日|日)")
TEST_CASE_TOTAL = re.compile(r"計画したテストケース[ \t]*([0-9][0-9,]*)[ \t]*件")
TEST_CASE_COUNT = re.compile(r"テストケース[ \t]*([0-9][0-9,]*)[ \t]*件")
TEST_CASE_EXCLUDED = re.compile(r"全体計画のテストケース(?:件数|総数)には含めない")

# スケジュールの依存関係は「、」またはコンマで区切る。ID の範囲は DAT-001 から DAT-004 の形を展開する。
DEPENDENCY_SEPARATOR = re.compile(r"[、,，]")
DEPENDENCY_ID = re.compile(r"^(ENV|DAT)-[0-9]{3}$")
DEPENDENCY_ID_RANGE = re.compile(r"^(ENV|DAT)-([0-9]{3})\s*から\s*(?:(ENV|DAT)-)?([0-9]{3})$")

# 未記入の印とみなす <...> の判定に使う文字の範囲。cutover-check.py の判定を元にし、数値で始まる日本語の印も検出する。
JAPANESE = "\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff々〆"
HTML_TAGS = (
    "a|abbr|b|blockquote|br|caption|cite|code|dd|del|details|div|dl|dt|em|figcaption|figure"
    "|h[1-6]|hr|i|img|ins|kbd|li|mark|ol|p|picture|pre|q|s|samp|section|small|span|strong"
    "|sub|summary|sup|table|tbody|td|th|thead|tr|u|ul|var|wbr"
)
NOT_IN_PLACEHOLDER = r"<>\n=/$&\"'`|\\"
PLACEHOLDER = re.compile(
    r"(?<![A-Za-z])(?:TODO|TBD|FIXME|XXX)(?![A-Za-z])"
    r"|未記入|要記入|○○|〇〇|●●|××"
    r"|\{\{[^{}]*\}\}"
    rf"|(?<![A-Za-z0-9<])<(?!(?i:{HTML_TAGS})>)"
    r"(?:[a-z][a-z0-9]*(?:[_-][a-z0-9]+)*|[A-Za-z][A-Za-z0-9]*(?:[_-][A-Za-z0-9]+)+)>"
    rf"|(?<!<)<(?=[^{NOT_IN_PLACEHOLDER}]*[{JAPANESE}])"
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


def parse_date(value):
    if not valid_date(value):
        return None
    return datetime.strptime(value, "%Y-%m-%d").date()


def joined(values):
    return "、".join(f"「{value}」" for value in values)


class SystemTestPlan:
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
        """先頭の計画の前提の表を見る。"""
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
        period = None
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
        if "最終更新日" in fields:
            i, value = fields["最終更新日"]
            if value and not PLACEHOLDER.search(value) and not valid_date(value):
                self.ng(i, f"最終更新日「{value}」が 2026-07-10 の形式 (YYYY-MM-DD) の実在する日付ではありません")
        if "テスト期間" in fields:
            i, value = fields["テスト期間"]
            if value and not PLACEHOLDER.search(value):
                m = PERIOD.fullmatch(value)
                if not m:
                    self.ng(i, f"テスト期間「{value}」が 2026-07-27 から 2026-08-28 の形式ではありません")
                else:
                    start, end = parse_date(m.group(1)), parse_date(m.group(2))
                    if start is None or end is None:
                        self.ng(i, f"テスト期間「{value}」に実在しない日付があります")
                    elif start > end:
                        self.ng(i, f"テスト期間「{value}」は開始日が終了日より後です")
                    else:
                        period = (start, end)
        return period

    def check_owner(self, index, value, where):
        """担当や判定者の値が「未定」「-」などなら違反にする。空と未記入の印は、別の違反として出す。"""
        if value and not PLACEHOLDER.search(value) and NO_OWNER.match(value):
            self.ng(index, f"{where}が「{value}」です。役割かチーム名を書く")

    def check_value(self, index, value, where):
        """必須の欄の値が「未定」「後日決定」などなら違反にする。"""
        if value and not PLACEHOLDER.search(value) and (NO_VALUE.search(value) or DASH_ONLY.match(value)):
            self.ng(index, f"{where}が「{value}」です。確認先と期限を決めて記入する")

    def check_owner_columns(self, title, start, end):
        """章の中のすべての表で、担当や管理者の列を見る。必須の列の空欄は check_required_table が出す。"""
        required = REQUIRED_TABLES.get(title, ())
        for _, header, body in self.tables(start, end):
            complete = bool(required) and set(required) <= set(header)
            for i, row in body:
                padded = row + [""] * (len(header) - len(row))
                for column, value in zip(header, padded):
                    if column in OWNER_COLUMNS:
                        if not value and not (complete and column in required):
                            self.ng(i, f"{title}の表の「{column}」が空です")
                        self.check_owner(i, value, f"{title}の表の「{column}」")
                    elif complete and column in required:
                        self.check_value(i, value, f"{title}の表の「{column}」")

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

    def check_ids(self, title, table):
        """ID の形式と重複を見る。"""
        required = REQUIRED_TABLES[title]
        id_column = next((column for column in required if column in ID_FORMATS), None)
        if id_column is None:
            return
        prefix, display = ID_FORMATS[id_column]
        seen = {}
        pattern = re.compile(rf"^{prefix}-[0-9]{{3}}$")
        for i, _, row in table[1]:
            value = row[id_column]
            if not value or PLACEHOLDER.search(value):
                continue
            if not pattern.fullmatch(value):
                self.ng(i, f"{display}「{value}」が {prefix}-001 の形式ではありません")
                continue
            if value in seen:
                self.ng(i, f"{display}「{value}」が重複しています (最初は{seen[value] + 1}行目)")
            else:
                seen[value] = i

    def check_date_column(self, title, table, column, example):
        for i, number, row in table[1]:
            value = row[column]
            if value and not PLACEHOLDER.search(value) and not valid_date(value):
                self.ng(i, f"{title}の表の{number}行目の「{column}」の値「{value}」が {example} の形式 (YYYY-MM-DD) の実在する日付ではありません")

    def check_schedule(self, table):
        for i, number, row in table[1]:
            start_value, end_value = row["開始日"], row["終了日"]
            start = end = None
            if start_value and not PLACEHOLDER.search(start_value):
                start = parse_date(start_value)
                if start is None:
                    self.ng(i, f"スケジュールの表の{number}行目の開始日「{start_value}」が YYYY-MM-DD の実在する日付ではありません")
            if end_value and not PLACEHOLDER.search(end_value):
                end = parse_date(end_value)
                if end is None:
                    self.ng(i, f"スケジュールの表の{number}行目の終了日「{end_value}」が YYYY-MM-DD の実在する日付ではありません")
            if start is not None and end is not None and start > end:
                self.ng(i, f"スケジュールの表の{number}行目は開始日「{start_value}」が終了日「{end_value}」より後です")

    def dependency_items(self, token):
        """依存関係の1項目を、検査する単位へ展開する。DAT-001 から DAT-004 のような範囲は個々の ID にする。"""
        match = DEPENDENCY_ID_RANGE.fullmatch(token)
        if match and (match.group(3) is None or match.group(3) == match.group(1)):
            first, last = int(match.group(2)), int(match.group(4))
            if first <= last:
                return [f"{match.group(1)}-{number:03d}" for number in range(first, last + 1)]
        return [token]

    def id_dates(self, table, id_column, date_column):
        """表の ID と、読めた準備日または利用日を返す。重複や形式の違反は check_ids と check_date_column が出す。"""
        ids = set()
        dates = {}
        if table is None:
            return ids, dates
        for _, _, row in table[1]:
            value = row[id_column]
            if not value or PLACEHOLDER.search(value):
                continue
            ids.add(value)
            raw_date = row[date_column]
            if raw_date and not PLACEHOLDER.search(raw_date):
                parsed = parse_date(raw_date)
                if parsed is not None:
                    dates[value] = (parsed, raw_date)
        return ids, dates

    def check_schedule_dependencies(self, table, environment_table, data_table):
        """依存関係のうち、工程名または ENV/DAT の ID と一致する項目の日付の前後関係を見る。

        「○○の一部完了後」のような説明文は工程名と一致しないため検査しない。
        依存関係に書かなかった前提や、日程が実現可能かどうかは検査できない。
        """
        processes = {}
        for i, number, row in table[1]:
            process = row["工程"]
            if process and not PLACEHOLDER.search(process) and process not in processes:
                processes[process] = (i, number, row)
        environment_ids, environment_dates = self.id_dates(environment_table, "環境ID", "準備完了日")
        data_ids, data_dates = self.id_dates(data_table, "データID", "利用開始日")

        for i, number, row in table[1]:
            dependency = row["依存関係"]
            start_value = row["開始日"]
            if not dependency or PLACEHOLDER.search(dependency) or PLACEHOLDER.search(start_value):
                continue
            start = parse_date(start_value)
            if start is None:
                continue
            process = row["工程"] or f"{number}行目"
            for token in (part.strip() for part in DEPENDENCY_SEPARATOR.split(dependency) if part.strip()):
                for item in self.dependency_items(token):
                    if item in processes:
                        if item == row["工程"]:
                            self.ng(i, f"スケジュールの表の{number}行目「{process}」が自分自身に依存しています。依存関係を修正する")
                            continue
                        _, _, dependency_row = processes[item]
                        end_value = dependency_row["終了日"]
                        end = parse_date(end_value) if end_value and not PLACEHOLDER.search(end_value) else None
                        if end is not None and start <= end:
                            self.ng(i, f"スケジュールの表の{number}行目「{process}」の開始日「{start_value}」が、"
                                       f"依存する工程「{item}」の終了日「{end_value}」より後ではありません。依存関係か日程を修正する")
                        continue
                    if not DEPENDENCY_ID.fullmatch(item):
                        continue
                    if item.startswith("ENV"):
                        kind, ids, dates, date_name = "環境", environment_ids, environment_dates, "準備完了日"
                    else:
                        kind, ids, dates, date_name = "テストデータ", data_ids, data_dates, "利用開始日"
                    if ids and item not in ids:
                        self.ng(i, f"スケジュールの表の{number}行目の依存関係「{item}」に対応する{kind}の行がありません")
                    elif item in dates:
                        ready, ready_value = dates[item]
                        if ready > start:
                            self.ng(i, f"スケジュールの表の{number}行目「{process}」の開始日「{start_value}」が、"
                                       f"依存する{kind}「{item}」の{date_name}「{ready_value}」以降ではありません。依存関係か日程を修正する")

    def check_schedule_period(self, table, period):
        """テスト期間を、準備工程を含むスケジュール全体の最初の開始日と最後の終了日へ照合する。"""
        starts = []
        ends = []
        for i, number, row in table[1]:
            start_value, end_value = row["開始日"], row["終了日"]
            if start_value and not PLACEHOLDER.search(start_value):
                start = parse_date(start_value)
                if start is not None:
                    starts.append((start, i, start_value))
            if end_value and not PLACEHOLDER.search(end_value):
                end = parse_date(end_value)
                if end is not None:
                    ends.append((end, i, end_value))
        if starts:
            first = min(starts, key=lambda item: item[0])
            if first[0] != period[0]:
                self.ng(first[1], f"スケジュールの最初の開始日「{first[2]}」がテスト期間の開始日「{period[0].isoformat()}」と一致しません。"
                                  "テスト期間は、準備工程を含む最初の工程の開始日から最後の工程の終了日までを書く")
        if ends:
            last = max(ends, key=lambda item: item[0])
            if last[0] != period[1]:
                self.ng(last[1], f"スケジュールの最後の終了日「{last[2]}」がテスト期間の終了日「{period[1].isoformat()}」と一致しません。"
                                 "テスト期間は、準備工程を含む最初の工程の開始日から最後の工程の終了日までを書く")

    def check_entry_exit(self, table):
        kinds = set()
        for i, number, row in table[1]:
            kind = row["区分"]
            criterion_id = row["基準ID"] or f"{number}行目"
            if kind in ("入場", "退場"):
                kinds.add(kind)
            elif kind and not PLACEHOLDER.search(kind):
                self.ng(i, f"入退場基準「{criterion_id}」の区分「{kind}」は「入場」または「退場」と書く")
            criterion = row["基準"]
            if criterion and not PLACEHOLDER.search(criterion) and not QUANTIFIED.search(criterion):
                self.ng(i, f"入退場基準「{criterion_id}」の基準「{criterion}」に数値と単位または件数がありません。"
                           "完了率、件数、未解決障害数などで書く")
        if table[1]:
            if "入場" not in kinds:
                self.ng(table[0], "入退場基準に区分「入場」の行がありません")
            if "退場" not in kinds:
                self.ng(table[0], "入退場基準に区分「退場」の行がありません")

    def check_test_case_totals(self, types_table, criteria_table):
        """入退場基準のテストケース総数を、テスト種別表の件数へ照合する。

        総数を使う基準があるときは、各種別の「完了の確認」に `テストケース N 件` を書くか、
        全体計画の総数へ含めないことを明記させる。件数は「完了の確認」だけから読み、
        実施内容と完了の確認へ同じ件数を書いても二重に数えない。
        """
        totals = []
        for i, number, row in criteria_table[1]:
            criterion_id = row["基準ID"] or f"{number}行目"
            for match in TEST_CASE_TOTAL.finditer(row["基準"]):
                totals.append((i, criterion_id, int(match.group(1).replace(",", ""))))
        if not totals:
            return

        counted_total = 0
        unaccounted = []
        for i, number, row in types_table[1]:
            type_id = row["種別ID"] or f"{number}行目"
            counts = TEST_CASE_COUNT.findall(row["完了の確認"])
            if counts:
                counted_total += int(counts[0].replace(",", ""))
            elif not any(TEST_CASE_EXCLUDED.search(value) for value in row.values()):
                unaccounted.append((i, type_id))

        for i, type_id in unaccounted:
            self.ng(i, f"テスト種別「{type_id}」の完了の確認にテストケース件数がなく、全体計画の総数へ含めるかどうかも分かりません。"
                       "入退場基準で総数を使うため、件数または総数に含めないことを明記する")
        if unaccounted:
            return
        for i, criterion_id, total in totals:
            if counted_total != total:
                self.ng(i, f"入退場基準「{criterion_id}」の計画したテストケース {total} 件と、"
                           f"テスト種別表の合計 {counted_total} 件が一致しません。内訳または総数を修正する")

    def check_incidents(self, table):
        for i, number, row in table[1]:
            severity = row["重大度"] or f"{number}行目"
            for column in ("初動連絡", "対応期限"):
                value = row[column]
                if value and not PLACEHOLDER.search(value) and not TIME_QUANTITY.search(value):
                    self.ng(i, f"障害管理の重大度「{severity}」の「{column}」「{value}」に時間または営業日の数値がありません")

    def check_risks(self, table):
        for i, number, row in table[1]:
            risk_id = row["番号"] or f"{number}行目"
            state = row["状態"]
            if state and not PLACEHOLDER.search(state) and state not in RISK_STATES:
                self.ng(i, f"リスク「{risk_id}」の状態「{state}」は{joined(RISK_STATES)}のどれかで書く")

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
        """必須の見出し語の行を見る。"""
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
            if label in OWNER_LABELS:
                self.check_owner(i, content, f"「{label}」")
            else:
                self.check_value(i, content, f"「{label}」")

    def risk_is_none(self, start, end):
        """リスク章が「なし」だけか。"""
        contents = []
        for i in range(start + 1, end):
            if self.in_code[i] or QUOTE.match(self.lines[i]):
                continue
            s = self.lines[i].strip()
            if s and not HEADING.match(s):
                contents.append(s)
        return len(contents) == 1 and contents[0].rstrip("。") in ("なし", "無し")

    def check_wording(self):
        quoted_before = False
        for i, line in enumerate(self.lines):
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
        test_period = self.check_metadata()
        tables = {}
        for title in REQUIRED_TABLES:
            if title not in found:
                continue
            if title == "リスク" and self.risk_is_none(*found[title]):
                continue
            tables[title] = self.check_required_table(title, *found[title])
        for title in found:
            self.check_owner_columns(title, *found[title])
        for title, table in tables.items():
            if table is None:
                continue
            self.check_ids(title, table)
        if tables.get("環境") is not None:
            self.check_date_column("環境", tables["環境"], "準備完了日", "2026-07-31")
        if tables.get("テストデータ") is not None:
            self.check_date_column("テストデータ", tables["テストデータ"], "利用開始日", "2026-07-30")
        if tables.get("リスク") is not None:
            self.check_date_column("リスク", tables["リスク"], "期限", "2026-07-29")
            self.check_risks(tables["リスク"])
        if tables.get("スケジュール") is not None:
            self.check_schedule(tables["スケジュール"])
            self.check_schedule_dependencies(tables["スケジュール"], tables.get("環境"), tables.get("テストデータ"))
            if test_period is not None:
                self.check_schedule_period(tables["スケジュール"], test_period)
        if tables.get("入退場基準") is not None:
            self.check_entry_exit(tables["入退場基準"])
            if tables.get("テスト種別") is not None:
                self.check_test_case_totals(tables["テスト種別"], tables["入退場基準"])
        if "障害管理" in found:
            self.check_labels("障害管理", *found["障害管理"])
            if tables.get("障害管理") is not None:
                self.check_incidents(tables["障害管理"])
        self.check_wording()
        return sorted(self.problems, key=lambda p: -1 if p[0] is None else p[0])


def main(argv):
    if len(argv) != 2:
        print("使い方: system-test-check.py <計画書.md>", file=sys.stderr)
        return 2
    path = argv[1]
    try:
        plan = SystemTestPlan(path)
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
