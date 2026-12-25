#!/usr/bin/env python3
"""監視・SLO設計書の構成と記載ルールの機械検査。

Markdown の設計書を読み、次の違反を [NG] の行で出す。標準ライブラリだけで動き、
ネットワークには接続しない。

- 必須の7章 (対象サービス、監視シグナル、重大度と通知先、アラート設計、
  SLOとエラーバジェット、ダッシュボード、運用と見直し) が `##` の見出しで 1回ずつ、
  この順にない。見出しの先頭の番号 (「1. 」など) は無視する。章の中身がない
- 先頭の設計の前提の表に、対象サービス、対象環境、サービス責任者、運用責任者、
  最終更新日がないか空である。最終更新日が YYYY-MM-DD の実在する日付でない
- 対象サービスの表に、サービスの目的、対象範囲、対象外、利用者への影響がないか空である
- 監視シグナル、重大度と通知先、アラート設計、SLOとエラーバジェット、ダッシュボードの表に
  必須の列がない。行がない。必須の列が空である。
  必須の列がそろう表が章に2つ以上あるときは、書いた順につないで1つの表として見る
- 監視シグナルにメトリクス、ログ、トレースのどれかがない。種別の表記が違う。
  保持期間に数値と単位がない
- SIG/AL/SLO の ID の形式が違うか重複している。存在しない ID を参照している
- 責任者、通知先、エスカレーション、SLI、消耗時の対応などの必須の欄が「未定」「調整中」「TBD」「-」などである。
  アラートの重大度が重大度と通知先の表にない
- アラート条件に単位付きの数値 (式の比較は単位なしでもよい) がないか、評価期間または連続回数がない。
  対応時間、SLO の測定期間、ダッシュボードの更新間隔に数値と単位がない
- SLO の目標値に単位付きの数値と比較の向きがない。エラーバジェットに単位付きの数値がない
- 運用と見直しに、設計の責任者、見直し頻度、通知経路の試験、変更時の確認の行がないか中身がない
- TODO、TBD、○○、<サービス名>、<service-name> などの未記入の印が残っている。
  ヒアドキュメントとリダイレクト (<<EOF、<input.sql)、比較式 ($3<5、<=、<->、<100 件)、
  型の引数 (List<String>)、主な HTML 要素 (<kbd>、<BR>、</details>) は印とみなさない
- テンプレートの書き方の説明 (行頭が「>」の引用) が残っている

章や表の位置を読むときはコードブロックを見ない。未記入の印は、コマンドの写しに残ることがあるため、
コードブロックとインラインコードの中も見る。検出できないことは SKILL.md の「検査スクリプト」の節に書く。

使い方: observability-check.py <設計書.md>
終了コード: 0 は違反なし、1 は違反あり、2 は引数の誤りか読めないファイル
"""
import re
import sys
import unicodedata
from datetime import datetime

REQUIRED = (
    "対象サービス", "監視シグナル", "重大度と通知先", "アラート設計",
    "SLOとエラーバジェット", "ダッシュボード", "運用と見直し",
)

REQUIRED_TABLES = {
    "監視シグナル": ("シグナルID", "種別", "対象", "収集方法", "保持期間", "用途"),
    "重大度と通知先": ("重大度", "定義", "初動の目安", "通知先", "エスカレーション"),
    "アラート設計": ("アラートID", "関連シグナル", "監視対象", "アラート条件", "重大度", "通知先", "対応時間"),
    "SLOとエラーバジェット": ("SLO ID", "関連シグナル", "対象", "SLI", "目標値", "測定期間", "エラーバジェット", "消耗時の対応"),
    "ダッシュボード": ("ダッシュボード", "利用者", "載せる情報", "更新間隔", "関連SLO/アラート"),
}

METADATA_FIELDS = ("対象サービス", "対象環境", "サービス責任者", "運用責任者", "最終更新日")
SERVICE_FIELDS = ("サービスの目的", "対象範囲", "対象外", "利用者への影響")
# 人や役割、届け先を書く欄。「なし」に理由が続いても、決まっていないとみなす
NOTIFICATION = "通知先"
OWNER_FIELDS = ("サービス責任者", "運用責任者", "設計の責任者")
REQUIRED_LABELS = ("設計の責任者", "見直し頻度", "通知経路の試験", "変更時の確認")
SIGNAL_TYPES = ("メトリクス", "ログ", "トレース", "合成監視")
REQUIRED_SIGNAL_TYPES = ("メトリクス", "ログ", "トレース")

FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")
HEADING = re.compile(r"^(#{1,6})[ \t]+(.*?)[ \t]*#*[ \t]*$")
NUMBERING = re.compile(r"^[0-9]+(?:\.[0-9]+)*[.．、]?[ \t]*")
SEPARATOR_CELL = re.compile(r"^:?-+:?$")
CELL_DELIMITER = re.compile(r"(?<!\\)\|")
QUOTE = re.compile(r"^ {0,3}>[ \t]?")
DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
LIST_ITEM = re.compile(r"^[ \t]*(?:[-*+]|[0-9]+[.)])[ \t]+")

SIG_ID = re.compile(r"SIG-[0-9]{3}")
AL_ID = re.compile(r"AL-[0-9]{3}")
SLO_ID = re.compile(r"SLO-[0-9]{3}")
SIG_REF = re.compile(r"(?<![A-Za-z0-9_-])SIG-[0-9]{3}(?![A-Za-z0-9_-])")
ANY_REF = re.compile(r"(?<![A-Za-z0-9_-])(?:SLO|AL)-[0-9]{3}(?![A-Za-z0-9_-])")
SIG_TOKEN = re.compile(r"(?<![A-Za-z0-9_-])SIG-[0-9]+(?![A-Za-z0-9_-])")
ANY_TOKEN = re.compile(r"(?<![A-Za-z0-9_-])(?:SLO|AL)-[0-9]+(?![A-Za-z0-9_-])")

# 決まっていないことを示す値。全角の英数字と記号を半角に直し、強調とコードの記号を除いた値に当てる (undecided を参照)。
# 語の後の区切りまで見るため、「未定義の値の件数」「不明なエラーの率」のような語の一部には当たらない
UNDECIDED_SUBJECT = (
    r"(?:(?:(?:担当|判断|判定|確認|責任|通知|連絡|対応|当番|宛|窓口|送信|チーム|チャット|役割|方法|内容|詳細|時期)(?:者|先)?){1,3}"
    r"[ \t]*(?:は|が|も|:)?[ \t]*)?(?:現在|現時点では|まだ)?[ \t]*"
)
UNDECIDED_WORD = (
    r"(?:未定|未決(?:定)?|未記入|TBD|TODO|決まっていない"
    r"|別途(?:協議|検討|定める|調整|決定)(?:する)?|後日(?:決定|決める|検討|調整|記入|記載)(?:する)?)"
)
UNSETTLED_WORD = r"(?:未確定|未設定|不明|調整中|検討中|確認中|要確認|要検討|要調整)"
NONE_WORD = r"(?:該当)?(?:なし|無し)|N/?A"
POLITE = r"(?:です|である)?"
OPENING = r"[\s(「【\[]*"
CLOSING = r"[\s)」】\]]*"
BOUNDARY = r"(?=$|[\s。、,.:;()「」【】\[\]])"
DASHES = r"[-‐‑–—―−ーｰ─/?.・]+" + CLOSING + r"(?:$|[。(])"
# 責任者と通知先。「なし。後日決める」「不明 (確認する)」のように説明が続いても、相手が決まっていないとみなす
NO_OWNER = re.compile(
    rf"{OPENING}(?:{UNDECIDED_SUBJECT}(?:{UNDECIDED_WORD}|{UNSETTLED_WORD}|{NONE_WORD}){POLITE}{BOUNDARY}|{DASHES})",
    re.IGNORECASE,
)
# 責任者と通知先のほかの欄。「なし (週次の運用確認で扱う)」のように理由を添えた「なし」と、
# 「未確定 (仮押さえ) の予約件数」のように状態の名前として使った語は、決まった値とみなす
NO_VALUE = re.compile(
    rf"{OPENING}(?:{UNDECIDED_SUBJECT}(?:{UNDECIDED_WORD}{POLITE}{BOUNDARY}"
    rf"|{UNSETTLED_WORD}{POLITE}{CLOSING}(?:\([^()]*\)?)?{CLOSING}(?:$|[。、,.:;])"
    rf"|(?:{NONE_WORD}){POLITE}{CLOSING}[。.]?{CLOSING}$)|{DASHES})",
    re.IGNORECASE,
)
MARKUP = re.compile(r"[*`_~]")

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
    rf"|(?<![A-Za-z0-9<])<(?!(?i:{HTML_TAGS})>)"
    r"(?:[a-z][a-z0-9]*(?:[_-][a-z0-9]+)*|[A-Za-z][A-Za-z0-9]*(?:[_-][A-Za-z0-9]+)+)>"
    rf"|(?<!<)<(?!{NUMBER_WITH_UNIT})(?=[^{NOT_IN_PLACEHOLDER}]*[{JAPANESE}])"
    rf"[^\s!\-{NOT_IN_PLACEHOLDER}][^{NOT_IN_PLACEHOLDER}]{{0,58}}(?<![\s\-])>"
    r"|＜[^\s＜＞、。,]{1,30}＞"
)

NUMBER = r"[0-9]+(?:\.[0-9]+)?"
NUMBER_START = r"(?<![A-Za-z0-9_.])"
MEASURED_VALUE = re.compile(
    rf"{NUMBER_START}{NUMBER}[ \t]*(?:%|％|パーセント(?!イル)|件|回|倍|個|台|マイクロ秒|ミリ秒|秒|分|時間|リクエスト/秒|バイト"
    r"|(?:[µμu]s|ms|s|sec|req/s|rps|qps|[kKMGTP]i?B(?:ps)?|[kKMGT]bps)(?![A-Za-z0-9_]))"
)
# PromQL などの式の閾値。インラインコードの中の比較 (`error_rate > 0.01`、`up == 0`) は単位がなくても受け付ける。
# 地の文では、比率と分かる 0.01 のような小数だけを受け付け、「エラー率 > 5」は単位がないとみなす
COMPARISON_OPERATOR = r"(?:>=|<=|==|!=|>|<|≥|≤|≧|≦)"
INLINE_CODE = re.compile(r"`([^`]+)`")
CODE_THRESHOLD = re.compile(rf"{COMPARISON_OPERATOR}[ \t(]*-?{NUMBER}")
RATIO_THRESHOLD = re.compile(rf"{COMPARISON_OPERATOR}[ \t]*0\.[0-9]+(?![0-9.])")

PERIOD_UNIT = r"(?:秒|分|時間|日|週)"
# 条件が続く長さか、集計する範囲。「5 分間隔で収集」の「5 分間」は収集の間隔なので含めない
EVALUATION_WINDOW = re.compile(
    rf"{NUMBER_START}{NUMBER}[ \t]*(?:"
    rf"{PERIOD_UNIT}間?(?:以上|超|を超えて)?[ \t]*(?:にわた|継続|持続|連続|続)"
    r"|(?:秒|分|日|週)間(?!隔|の間隔)|時間(?!間隔|の間隔))"
    rf"|(?:直近|過去)(?:の)?[ \t]*{NUMBER}[ \t]*{PERIOD_UNIT}(?!間隔)"
    rf"|状態が[ \t]*{NUMBER}[ \t]*{PERIOD_UNIT}(?!間隔)"
    rf"|(?<![A-Za-z0-9_])for:?[ \t]*{NUMBER}[ \t]*[smhd](?![A-Za-z0-9_])"
)
# 収集の間隔と、割合の分母にする時間。閾値の数値とみなさない
INTERVAL = re.compile(rf"{NUMBER_START}{NUMBER}[ \t]*{PERIOD_UNIT}間?(?:の?間隔|ごと|毎|おき|あたり|当たり)")
# 連続回数と、「5 データポイント中 3 回」のような N 回中 M 回
SAMPLE = r"(?:データポイント|評価期間|期間|サンプル|回|点)"
CONSECUTIVE_COUNT = re.compile(
    rf"連続(?:して|で|する)?[ \t]*{NUMBER}[ \t]*{SAMPLE}"
    rf"|{NUMBER_START}{NUMBER}[ \t]*{SAMPLE}(?:以上)?[ \t]*(?:連続|続けて)"
    rf"|{NUMBER_START}{NUMBER}[ \t]*(?:(?:個|つ)の[ \t]*)?{SAMPLE}[ \t]*(?:中|のうち|の内)[ \t、]*(?:の[ \t]*)?"
    rf"{NUMBER}[ \t]*(?:{SAMPLE}|個|つ)"
    rf"|{PERIOD_UNIT}間?(?:内|以内)の[ \t]*{NUMBER}[ \t]*(?:個の[ \t]*)?データポイント"
    rf"|{NUMBER_START}[0-9]+[ \t]*/[ \t]*[0-9]+[ \t]*(?:の[ \t]*)?データポイント"
    rf"|データポイント[ \t]*[:：]?[ \t]*[0-9]+[ \t]*/[ \t]*[0-9]+"
)
DURATION_VALUE = re.compile(
    rf"(?<![A-Za-z0-9_.]){NUMBER}[ \t]*(?:ミリ秒|秒間|秒|分間|分|時間|営業日|日間|日|週間|週"
    rf"|か月間|か月|ヶ月間|ヶ月|ヵ月間|ヵ月|カ月間|カ月|年間|年)"
)
COMPARISON = re.compile(r"以上|以下|以内|未満|超(?:える|過)?|を下回る|>=|<=|>|<|≥|≤|≧|≦")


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


def undecided(value, pattern=NO_VALUE):
    """「未定」「-」などの、決まっていないことを示す値か。強調やコードの記号と、全角・半角の違いは無視する。"""
    text = MARKUP.sub("", unicodedata.normalize("NFKC", value)).strip()
    return bool(text) and pattern.match(text) is not None


def as_dict(header, values):
    """行を {列: 値} にする。足りないセルは空とみなす。"""
    return dict(zip(header, values + [""] * (len(header) - len(values))))


def refs(pattern, value):
    return sorted(set(pattern.findall(value)))


def malformed_refs(token_pattern, valid_pattern, value):
    return sorted(set(token_pattern.findall(value)) - set(valid_pattern.findall(value)))


def measurable(value):
    if MEASURED_VALUE.search(value) or RATIO_THRESHOLD.search(value):
        return True
    return any(CODE_THRESHOLD.search(code) for code in INLINE_CODE.findall(value))


def measurable_alert(value):
    """評価期間と収集の間隔を除いた残りに、閾値として測れる数値があるか。連続回数は閾値なので残す。"""
    return measurable(INTERVAL.sub(" ", EVALUATION_WINDOW.sub(" ", value)))


def duration(value):
    return DURATION_VALUE.search(value) is not None


class ObservabilityDesign:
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

    def check_required_table(self, title, start, end):
        """必須の列と空欄と未定の値を見る。必須の列がそろう表の行を、書いた順につないで返す。

        「API」と「バッチ」のように表を分けてあっても、1つの表として扱う。
        [(行の添字, {列: 値})] を返し、行が無ければ None を返す。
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
                row = as_dict(header, values)
                rows.append((i, row))
                for column in required:
                    if not row[column]:
                        self.ng(i, f"{title}の表の{number}行目で「{column}」が空です")
                    elif column != NOTIFICATION and undecided(row[column]):
                        self.ng(i, f"{title}の表の{number}行目で「{column}」が未設定です (「{row[column]}」)")
                        row[column] = ""  # 同じ値で、単位や形式の違反を重ねて出さない
        return rows or None

    def check_auxiliary_tables(self, title, start, end):
        """必須の列が欠けた補助の表でも、通知先の列は空欄と未定の値を見る。"""
        required = REQUIRED_TABLES.get(title, ())
        for _, header, body in self.tables(start, end):
            if NOTIFICATION not in header or (required and set(required) <= set(header)):
                continue
            for i, values in body:
                value = as_dict(header, values)[NOTIFICATION]
                if not value:
                    self.ng(i, f"{title}の表の「{NOTIFICATION}」が空です")
                self.check_notification(i, f"{title}の表", value, f"{title}の表")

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

    def key_value_table(self, table, table_name, fields):
        if table is None:
            return {}
        table_line, header, body = table
        if "項目" not in header or "内容" not in header:
            self.ng(table_line, f"{table_name}は「項目」と「内容」の列で書く")
            return {}
        item_col, content_col = header.index("項目"), header.index("内容")
        fields_found = {}
        for i, row in body:
            if item_col >= len(row):
                continue
            key = row[item_col]
            value = row[content_col] if content_col < len(row) else ""
            if key in fields_found:
                self.ng(i, f"{table_name}に項目「{key}」が2回あります")
            fields_found[key] = (i, value)
        for name in fields:
            if name not in fields_found:
                self.ng(table_line, f"{table_name}に「{name}」がありません")
                continue
            i, value = fields_found[name]
            if not value.strip():
                self.ng(i, f"{table_name}の「{name}」が空です")
            elif name != "最終更新日" and undecided(value, NO_OWNER if name in OWNER_FIELDS else NO_VALUE):
                self.ng(i, f"{table_name}の「{name}」が未設定です (「{value.strip()}」)")
        return fields_found

    def check_metadata(self):
        first_section = len(self.lines)
        for i, level, _ in self.headings:
            if level == 2:
                first_section = i
                break
        table = self.first_table(-1, first_section)
        if table is None:
            self.ng(None, "先頭に設計の前提の表がありません。対象サービス、対象環境、サービス責任者、運用責任者、最終更新日を書く")
            return
        fields = self.key_value_table(table, "設計の前提の表", METADATA_FIELDS)
        if "最終更新日" in fields:
            i, value = fields["最終更新日"]
            if value.strip() and not PLACEHOLDER.search(value) and not valid_date(value.strip()):
                self.ng(i, f"最終更新日「{value}」が 2026-12-14 の形式 (YYYY-MM-DD) の実在する日付ではありません")

    def check_service_section(self, start, end):
        table = self.first_table(start, end)
        if table is None:
            self.ng(start, "章「対象サービス」に「項目」と「内容」の列を持つ表がありません")
            return
        self.key_value_table(table, "対象サービスの表", SERVICE_FIELDS)

    def check_id_column(self, rows, id_column, pattern, label):
        ids = {}
        for i, row in rows:
            value = row[id_column].strip()
            if not value:
                continue
            if not pattern.fullmatch(value):
                self.ng(i, f"{label}「{value}」が {pattern.pattern} の形式ではありません")
                continue
            if value in ids:
                self.ng(i, f"{label}「{value}」が重複しています (最初は{ids[value] + 1}行目)")
            else:
                ids[value] = i
        return ids

    def check_notification(self, i, owner, value, table_title):
        if undecided(value, NO_OWNER):
            self.ng(i, f"{owner}の「通知先」が未設定です (「{value.strip()}」)。{table_title}に実際に届く役割、チーム、チャット、呼び出しの名前を書く")

    def check_signals(self, rows):
        ids = self.check_id_column(rows, "シグナルID", SIG_ID, "シグナルID")
        types = set()
        for i, row in rows:
            sid = row["シグナルID"].strip() or f"{i + 1}行目"
            kind = row["種別"].strip()
            if kind:
                if kind not in SIGNAL_TYPES:
                    self.ng(i, f"監視シグナル「{sid}」の種別「{kind}」が{joined(SIGNAL_TYPES)}のどれでもありません")
                else:
                    types.add(kind)
            retention = row["保持期間"]
            if retention.strip() and not duration(retention):
                self.ng(i, f"監視シグナル「{sid}」の保持期間「{retention}」に数値と単位 (例: 400 日、3 か月) がありません")
        missing = [kind for kind in REQUIRED_SIGNAL_TYPES if kind not in types]
        if missing:
            self.ng(None, f"監視シグナルに種別{joined(missing)}がありません。メトリクス、ログ、トレースをそれぞれ1行以上書く")
        return ids

    def check_severities(self, rows):
        severities = {}
        for i, row in rows:
            severity = row["重大度"].strip()
            if severity:
                if severity in severities:
                    self.ng(i, f"重大度「{severity}」が重複しています (最初は{severities[severity] + 1}行目)")
                else:
                    severities[severity] = i
            self.check_notification(i, f"重大度「{severity or '未記入'}」", row["通知先"], "重大度と通知先の表")
            initial = row["初動の目安"]
            if initial.strip() and not duration(initial):
                self.ng(i, f"重大度「{severity or '未記入'}」の初動の目安「{initial}」に数値と単位 (例: 5 分以内、1 営業日以内) がありません")
        return severities

    def check_alerts(self, rows, signal_ids, severities):
        ids = self.check_id_column(rows, "アラートID", AL_ID, "アラートID")
        for i, row in rows:
            alert_id = row["アラートID"].strip() or f"{i + 1}行目"
            signal_text = row["関連シグナル"]
            signal_refs = refs(SIG_REF, signal_text)
            if not signal_refs:
                self.ng(i, f"アラート「{alert_id}」の「関連シグナル」に SIG-001 の形式の参照がありません")
            for ref in malformed_refs(SIG_TOKEN, SIG_REF, signal_text):
                self.ng(i, f"アラート「{alert_id}」の「関連シグナル」の ID「{ref}」が SIG-001 の形式ではありません")
            for ref in signal_refs:
                if ref not in signal_ids:
                    self.ng(i, f"アラート「{alert_id}」が監視シグナルの表に存在しない ID「{ref}」を参照しています")

            condition = row["アラート条件"]
            if condition.strip():
                if not measurable_alert(condition):
                    self.ng(i, f"アラート「{alert_id}」の条件に単位付きの数値 (例: 5%、800 ミリ秒、10 件) がありません")
                if not (EVALUATION_WINDOW.search(condition) or CONSECUTIVE_COUNT.search(condition)):
                    self.ng(i, f"アラート「{alert_id}」の条件に評価期間 (例: 5 分間) または連続回数 (例: 連続 3 回) がありません")

            severity = row["重大度"].strip()
            if severity and severity not in severities:
                self.ng(i, f"アラート「{alert_id}」の重大度「{severity}」が重大度と通知先の表にありません")
            self.check_notification(i, f"アラート「{alert_id}」", row["通知先"], "アラート設計の表")
            response = row["対応時間"]
            if response.strip() and not duration(response):
                self.ng(i, f"アラート「{alert_id}」の対応時間「{response}」に数値と単位 (例: 5 分以内、1 営業日以内) がありません")
        return ids

    def check_slos(self, rows, signal_ids):
        ids = self.check_id_column(rows, "SLO ID", SLO_ID, "SLO ID")
        for i, row in rows:
            slo_id = row["SLO ID"].strip() or f"{i + 1}行目"
            signal_text = row["関連シグナル"]
            signal_refs = refs(SIG_REF, signal_text)
            if not signal_refs:
                self.ng(i, f"SLO「{slo_id}」の「関連シグナル」に SIG-001 の形式の参照がありません")
            for ref in malformed_refs(SIG_TOKEN, SIG_REF, signal_text):
                self.ng(i, f"SLO「{slo_id}」の「関連シグナル」の ID「{ref}」が SIG-001 の形式ではありません")
            for ref in signal_refs:
                if ref not in signal_ids:
                    self.ng(i, f"SLO「{slo_id}」が監視シグナルの表に存在しない ID「{ref}」を参照しています")

            target = row["目標値"]
            if target.strip():
                if not measurable(target):
                    self.ng(i, f"SLO「{slo_id}」の目標値に単位付きの数値 (例: 99.9%、800 ミリ秒) がありません")
                if not COMPARISON.search(target):
                    self.ng(i, f"SLO「{slo_id}」の目標値に比較の向き (以上、以内、未満など) がありません")
            period = row["測定期間"]
            if period.strip() and not duration(period):
                self.ng(i, f"SLO「{slo_id}」の測定期間「{period}」に数値と単位 (例: 30 日間、28 日間) がありません")
            budget = row["エラーバジェット"]
            if budget.strip() and not measurable(budget):
                self.ng(i, f"SLO「{slo_id}」のエラーバジェットに単位付きの数値 (例: 43.2 分、5%、10 回) がありません")
        return ids

    def check_dashboards(self, rows, alert_ids, slo_ids):
        known = set(alert_ids) | set(slo_ids)
        for i, row in rows:
            name = row["ダッシュボード"].strip() or f"{i + 1}行目"
            interval = row["更新間隔"]
            if interval.strip() and not duration(interval):
                self.ng(i, f"ダッシュボード「{name}」の更新間隔「{interval}」に数値と単位 (例: 1 分、1 時間) がありません")
            ref_text = row["関連SLO/アラート"]
            references = refs(ANY_REF, ref_text)
            if not references:
                self.ng(i, f"ダッシュボード「{name}」の「関連SLO/アラート」に SLO-001 または AL-001 の形式の参照がありません")
            for ref in malformed_refs(ANY_TOKEN, ANY_REF, ref_text):
                self.ng(i, f"ダッシュボード「{name}」の「関連SLO/アラート」の ID「{ref}」が SLO-001 または AL-001 の形式ではありません")
            for ref in references:
                if ref not in known:
                    self.ng(i, f"ダッシュボード「{name}」が存在しない ID「{ref}」を参照しています")

    def check_operations(self, start, end):
        for label in REQUIRED_LABELS:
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
                self.ng(start, f"章「運用と見直し」に「{label}:」の行がありません")
                continue
            if not content:
                self.ng(found_line, f"「{label}」の中身がありません。同じ行か、次の箇条書きに書く")
            elif undecided(content, NO_OWNER if label in OWNER_FIELDS else NO_VALUE):
                self.ng(found_line, f"「{label}」が未設定です (「{content}」)")
            elif label == "見直し頻度" and not duration(content):
                self.ng(found_line, f"「見直し頻度」に数値と単位 (例: 3 か月ごと) がありません")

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
        if "対象サービス" in found:
            self.check_service_section(*found["対象サービス"])

        tables = {}
        for title in REQUIRED_TABLES:
            if title in found:
                rows = self.check_required_table(title, *found[title])
                if rows is not None:
                    tables[title] = rows
        for title in found:
            self.check_auxiliary_tables(title, *found[title])

        signal_ids = self.check_signals(tables["監視シグナル"]) if "監視シグナル" in tables else {}
        severities = self.check_severities(tables["重大度と通知先"]) if "重大度と通知先" in tables else {}
        alert_ids = self.check_alerts(tables["アラート設計"], signal_ids, severities) if "アラート設計" in tables else {}
        slo_ids = self.check_slos(tables["SLOとエラーバジェット"], signal_ids) if "SLOとエラーバジェット" in tables else {}
        if "ダッシュボード" in tables:
            self.check_dashboards(tables["ダッシュボード"], alert_ids, slo_ids)
        if "運用と見直し" in found:
            self.check_operations(*found["運用と見直し"])
        self.check_wording()
        return sorted(self.problems, key=lambda p: -1 if p[0] is None else p[0])


def main(argv):
    if len(argv) != 2:
        print("使い方: observability-check.py <設計書.md>", file=sys.stderr)
        return 2
    path = argv[1]
    try:
        document = ObservabilityDesign(path)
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
