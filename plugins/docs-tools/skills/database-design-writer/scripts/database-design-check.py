#!/usr/bin/env python3
"""ER図付きデータベース設計書の抜けと矛盾の機械検査。

Markdown の設計書を読み、次の違反を [NG] の行で出す。Python 3.9 以上の標準ライブラリだけで動き、
ネットワークには接続しない。設計書は書き換えない。

- 先頭の前提表 (対象システム、データベース、設計責任者、最終更新日、版) の欠落、未定値、日付形式の誤り
- 必須の9章 (設計方針、テーブル一覧、ER図、テーブル定義、制約・整合性設計、インデックス設計、
  保持期間・個人情報、マイグレーション設計、未確認事項) の欠落、重複、順の違い、中身の欠落
- ER図の Mermaid erDiagram と有効テーブルの対応、テーブル定義と一覧の対応、主キー・外部キー・
  インデックス対象カラムの実在
- 制約・整合性設計の実現方法と検証方法、インデックス設計とテーブル定義の索引名の対応
- 個人情報「あり」テーブルの保護・保持期間・削除/匿名化の言及漏れ
- マイグレーションの管理方式、適用戦略、データ移行、切り戻し、停止可否と、各ステップの順序・
  後方互換・切り戻し・検証方法
- 未定値 (未定、調整中、- など)、プレースホルダー (<...>、TODO、TBD、○○ など)、テンプレート引用 > の消し忘れ

使い方: database-design-check.py <設計書.md>
終了コード: 0 は違反なし、1 は違反あり、2 は引数の誤りか読めないファイル
"""
from collections import namedtuple
from datetime import datetime
import html
import re
import sys
import unicodedata

# Skill は単独でコピーして使うため、共通化しない

POLICY_SECTION = "設計方針"
LIST_SECTION = "テーブル一覧"
ER_SECTION = "ER図"
DETAIL_SECTION = "テーブル定義"
CONSTRAINT_SECTION = "制約・整合性設計"
INDEX_SECTION = "インデックス設計"
RETENTION_SECTION = "保持期間・個人情報"
MIGRATION_SECTION = "マイグレーション設計"
OPEN_Q_SECTION = "未確認事項"

REQUIRED = (
    POLICY_SECTION,
    LIST_SECTION,
    ER_SECTION,
    DETAIL_SECTION,
    CONSTRAINT_SECTION,
    INDEX_SECTION,
    RETENTION_SECTION,
    MIGRATION_SECTION,
    OPEN_Q_SECTION,
)

METADATA_FIELDS = ("対象システム", "データベース", "設計責任者", "最終更新日", "版")
POLICY_LABELS = ("命名規則", "日時とタイムゾーン", "識別子方針", "トランザクション方針", "削除方針")
MIGRATION_LABELS = ("管理方式", "適用戦略", "データ移行", "切り戻し方針", "停止可否")
ALL_LABELS = POLICY_LABELS + MIGRATION_LABELS

TABLE_LIST_COLUMNS = ("テーブルID", "物理名", "論理名", "概要", "個人情報", "状態")
COLUMN_DEF_COLUMNS = ("カラム名", "型", "NULL", "既定値", "制約", "説明")
INDEX_DEF_COLUMNS = ("インデックス名", "対象カラム", "一意性", "目的")
CONSTRAINT_COLUMNS = ("制約ID", "対象", "内容", "実現方法", "検証方法")
QUERY_COLUMNS = ("検索ID", "利用場面", "対象テーブル", "検索条件・並び順", "使用インデックス", "想定頻度")
RETENTION_COLUMNS = ("対象テーブル", "個人情報・保護方針", "保持期間", "削除・匿名化方針")
MIGRATION_COLUMNS = ("ステップID", "対象", "変更内容", "適用順", "後方互換", "切り戻し", "検証方法")
OPEN_Q_COLUMNS = ("確認番号", "内容", "確認先", "期限", "状態")

PII_VALUES = ("あり", "なし")
TABLE_STATES = ("有効", "廃止")
NULL_VALUES = ("不可", "可", "NOT NULL", "NULL")
INDEX_UNIQUENESS = ("一意", "非一意")
CLOSED_STATES = ("解決済み", "解消済み", "確認済み", "完了")

# 理由のない「なし」だけでは未設定とみなす欄
NEEDS_VALUE_COLUMNS = (
    "論理名", "概要", "型", "説明", "対象カラム", "一意性", "目的", "内容", "実現方法",
    "検証方法", "利用場面", "検索条件・並び順", "使用インデックス", "想定頻度",
    "個人情報・保護方針", "保持期間", "削除・匿名化方針", "変更内容", "後方互換",
    "切り戻し", "確認先", "状態",
)

FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")
HEADING = re.compile(r"^(#{1,6})[ \t]+(.*)$")
NUMBERING = re.compile(r"^[0-9]+(?:\.[0-9]+)*[.．、]?[ \t]*")
SEPARATOR_CELL = re.compile(r"^:?-+:?$")
QUOTE = re.compile(r"^ {0,3}>[ \t]?")
LIST_ITEM = re.compile(r"^[ \t]*(?:[-*+]|[0-9]+[.)])[ \t]+")
DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")

TBL_ID = re.compile(r"TBL-[0-9]{3}")
CST_ID = re.compile(r"CST-[0-9]{3}")
QRY_ID = re.compile(r"QRY-[0-9]{3}")
MIG_ID = re.compile(r"MIG-[0-9]{3}")
Q_ID = re.compile(r"Q-[0-9]{3}")
PHYSICAL_NAME = re.compile(r"[a-z][a-z0-9_]*")
COLUMN_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
TBL_TOKEN = re.compile(r"(?<![A-Za-z0-9_-])TBL-[0-9]+(?![A-Za-z0-9_])")
CST_TOKEN = re.compile(r"(?<![A-Za-z0-9_-])CST-[0-9]+(?![A-Za-z0-9_])")
QRY_TOKEN = re.compile(r"(?<![A-Za-z0-9_-])QRY-[0-9]+(?![A-Za-z0-9_])")
MIG_TOKEN = re.compile(r"(?<![A-Za-z0-9_-])MIG-[0-9]+(?![A-Za-z0-9_])")

DETAIL_HEADING = re.compile(r"^(TBL-[0-9]+)(?![A-Za-z0-9_])(?:[ \t:]+(.+))?$")
PK_PATTERN = re.compile(r"(?<![A-Za-z0-9_])PK(?![A-Za-z0-9_])|主キー|(?i:PRIMARY[ \t]+KEY)")
FK_EXPLICIT = re.compile(
    r"(?:(?<![A-Za-z0-9_])FK(?![A-Za-z0-9_])|外部キー|(?i:(?<![A-Za-z0-9_])REFERENCES(?![A-Za-z0-9_])))"
    r"[ \t]*(?:->|→|:|\()?[ \t]*"
    r"(TBL-[0-9]+|[A-Za-z_][A-Za-z0-9_]*)"
    r"(?:\.([A-Za-z_][A-Za-z0-9_]*)|\(([A-Za-z_][A-Za-z0-9_]*)\))?\)?"
)
FK_TBL_ONLY = re.compile(
    r"(?<![A-Za-z0-9_-])(TBL-[0-9]+)(?![A-Za-z0-9_])"
    r"(?:\.([A-Za-z_][A-Za-z0-9_]*)|\(([A-Za-z_][A-Za-z0-9_]*)\))?"
)
FK_WORD = re.compile(r"(?<![A-Za-z0-9_])FK(?![A-Za-z0-9_])|外部キー")

# Mermaid erDiagram の解析用
ER_ENTITY_PART = r'(?:"([^"\n]+)"|([A-Za-z_][A-Za-z0-9_-]*))(?:\[[^\]\n]*\])?'
ER_REL_OP = r"(?:\|o|o\||\|\||\}o|\}\||o\{|\|\{)(?:--|\.\.)(?:o\||\|o|\|\||o\{|\|\{|\}o|\}\|)"
ER_REL_LINE = re.compile(
    rf"^[ \t]*{ER_ENTITY_PART}[ \t]+{ER_REL_OP}[ \t]+{ER_ENTITY_PART}(?:[ \t]*:.*)?$"
)
ER_BLOCK_INLINE = re.compile(rf"^[ \t]*{ER_ENTITY_PART}[ \t]*\{{[^}}]*\}}[ \t]*$")
ER_BLOCK_OPEN = re.compile(rf"^[ \t]*{ER_ENTITY_PART}[ \t]*\{{[ \t]*$")
ER_STANDALONE = re.compile(rf"^[ \t]*{ER_ENTITY_PART}[ \t]*$")
ER_KEYWORDS = {"erDiagram", "direction", "accTitle", "accDescr", "style", "classDef", "class"}

# 保持期間・個人情報の検査用キーワード
PII_CONTRADICTION_RE = re.compile(r"個人情報(?:は|を|も)?(?:含まない|保持しない|持たない|なし|無し)")
PII_PROTECT_RE = re.compile(
    r"個人情報|PII|氏名|名前|メール|電話|住所|生年月日|マイナンバー"
    r"|保護|暗号|ハッシュ|マスク|マスキング|秘匿|アクセス制御|アクセス制限|閲覧制限|権限"
)
PII_RETENTION_RE = re.compile(
    r"保持|保存|保管|期間|[0-9]+[ \t]*(?:時間|営業日|日|週|[かヶヵカケ]月|年)"
    r"|在籍|退職|退会|解約|卒業|終了後|無期限|永続"
)
PII_DELETE_RE = re.compile(r"削除|消去|破棄|廃棄|匿名化|仮名化|マスキング|パージ|アーカイブ")

# 制約・検索・マイグレーションの実務性を見るキーワード
ENFORCEMENT_RE = re.compile(
    r"CHECK|UNIQUE|一意|外部キー|FK|排他|除外制約|制約|トランザクション|ロック|アプリケーション|バッチ|トリガー",
    re.IGNORECASE,
)
VERIFICATION_RE = re.compile(r"テスト|検証|確認|SQL|クエリ|件数|再現|レビュー|実行計画|EXPLAIN", re.IGNORECASE)
FREQUENCY_RE = re.compile(r"[0-9０-９]+(?:\.[0-9０-９]+)?[ 	]*(?:回|件|rps|RPS|req/s|秒|分|時間|日|週|[かヶヵカケ]月|月)")
INDEX_NAME_IN_TEXT = re.compile(r"(?<![A-Za-z0-9_])(?:idx|uq|ex)_[a-z0-9_]+(?![A-Za-z0-9_])")
COMPATIBILITY_RE = re.compile(r"Expand|expand|拡張|後方互換|互換性|互換")
DESTRUCTIVE_RE = re.compile(r"DROP|drop|削除|廃棄|除去|カラム削除|テーブル削除")
BACKUP_RE = re.compile(r"バックアップ|退避|復元|ロールバック手順|段階的|旧カラム|旧テーブル")
GENERAL_MIGRATION_TARGET_RE = re.compile(r"全体|スキーマ|初期データ|マスタ|権限|拡張|アプリケーション|DB|データベース")

# 決まっていないことを示す値
SUBJECT = (
    r"(?:(?:担当者?|方式|方針|内容|詳細|条件|期限|期間|保持期間|削除方針|保護方針|識別子|命名規則|確認先|値)"
    r"(?:は|が|も|:)?[ \t]*(?:まだ|現在)?[ \t]*)?"
)
STRONG = (
    r"(?:未定|未決定?|未記入|TBD|TBC|TBA|TODO|N/A|(?:決まって|決めて)い(?:ない|ません)"
    r"|(?:後日|後で|別途|今後|追って)(?:検討|協議|調整|決定|確定|連絡|決める|定める|記載|記入)(?:する|します|予定)?)"
)
WEAK = (
    r"(?:未確定|未設定|未確認|未検討|不明|調整中|検討中|確認中|協議中|相談中|保留中?"
    r"|要確認|要検討|要調整|要相談|要協議)"
)
POLITE = r"(?:です|である)?"
DASH = r"[-‐‑–—―−ー─]"
DASHES = (
    rf"[-‐‑–—―−ー─?.・]+$|[(\[【「 \t]*{DASH}+[)\]】」 \t]*(?:$|[(\[【「。、,:;])"
    rf"|{DASH}+(?:[ \t]+\S|(?=[\u3041-\u3096\u30a1-\u30fa\u3400-\u9fff]))"
)


def undecided_pattern(subject):
    return re.compile(
        rf"[(\[【「 \t]*{subject}{STRONG}{POLITE}(?=$|[\s。、,.:;()\[\]】」])"
        rf"|[(\[【「 \t]*{subject}{WEAK}{POLITE}[)\]】」 \t]*(?:\([^()]*\))?[ \t]*(?:$|[。:;])"
        rf"|[(\[【][ \t]*{WEAK}[ \t]*[)\]】]"
        rf"|.*\({subject}(?:{STRONG}|{WEAK}){POLITE}\)[。.]?$"
        rf"|{DASHES}",
        re.IGNORECASE,
    )


UNDECIDED = undecided_pattern(SUBJECT)
UNDECIDED_WORD_ONLY = undecided_pattern("")
UNDECIDED_STATE = re.compile(
    rf"[(\[【「 \t]*(?:状態(?:は|が)?[ \t]*)?(?:{STRONG}|未設定|不明){POLITE}(?=$|[\s。、,.:;()\[\]】」])|{DASHES}",
    re.IGNORECASE,
)
MARKUP = re.compile(r"[*`_~]")
NONE_ONLY = re.compile(r"(?:該当|特に)?(?:なし|無し)(?:です)?[。.]?")
NONE_IN_TEXT = re.compile(
    r"(?:^|[。、:\s])(?:該当|未確認事項)?(?:は|が)?[ \t]*"
    r"(?:なし|無し|ない|無い|ありません)(?:$|[\s。、(])"
)
INDEX_NONE_WITH_REASON = re.compile(
    r"^(?:追加(?:の)?インデックス(?:は)?[ \t]*)?(?:該当|特に)?(?:なし|無し)[ \t]*(?:[(:、]\s*\S|[。.]\s*\S)"
)

# 未記入の印 (HTMLタグ・不等号・型引数は除外)
JAPANESE = "\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff々〆"
HTML_TAGS = (
    "a|abbr|b|blockquote|br|caption|cite|code|dd|del|details|div|dl|dt|em|figcaption|figure"
    "|h[1-6]|hr|i|img|ins|kbd|li|mark|ol|p|picture|pre|q|s|samp|section|small|span|strong"
    "|sub|summary|sup|table|tbody|td|th|thead|tr|u|ul|var|wbr"
)
NUMBER_WITH_UNIT = (
    r"[0-9]+(?:\.[0-9]+)?[ \t]?(?:%|％|秒|分|時間|件|ms|ミリ秒|台|回|日|週|年|文字|バイト|KB|MB|GB|行)"
)
NOT_IN_PLACEHOLDER = r"<>\n=/$&\"'`|\\"
PLACEHOLDER = re.compile(
    r"(?<![A-Za-z])(?:TODO|TBD|FIXME|XXX)(?![A-Za-z])"
    r"|要記入|○○|〇〇|●●|××"
    r"|\{\{[^{}]*\}\}"
    rf"|(?<![A-Za-z0-9<])<(?!(?i:{HTML_TAGS})(?:[ \t>]|/>))"
    r"(?:[a-z][a-z0-9]*(?:[_-][a-z0-9]+)*|[A-Za-z][A-Za-z0-9]*(?:[_-][A-Za-z0-9]+)+)>"
    rf"|(?<![A-Za-z0-9_<])<(?!{NUMBER_WITH_UNIT})(?=[^{NOT_IN_PLACEHOLDER}]*[{JAPANESE}])"
    rf"[^\s!\-{NOT_IN_PLACEHOLDER}][^{NOT_IN_PLACEHOLDER}]{{0,58}}(?<![\s\-])>"
    r"|＜[^\s＜＞、。,]{1,30}＞"
)

Table = namedtuple("Table", "line header rows headed")
CodeBlock = namedtuple("CodeBlock", "start end info")
FkRef = namedtuple("FkRef", "line row_name own_col target_table target_col")


def cells(row):
    """表の行をセルの一覧にする。直前の連続 `\\` が奇数個の `|` はセル内の `|` として扱う。"""
    s = row.strip()
    parts = []
    cur = []
    i = 0
    n = len(s)
    while i < n:
        ch = s[i]
        if ch == "\\":
            if i + 1 < n and s[i + 1] in ("\\", "|"):
                cur.append(s[i + 1])
                i += 2
                continue
            cur.append("\\")
            i += 1
        elif ch == "|":
            parts.append("".join(cur))
            cur = []
            i += 1
        else:
            cur.append(ch)
            i += 1
    parts.append("".join(cur))
    if s.startswith("|") and len(parts) >= 2 and parts[0] == "":
        parts = parts[1:]
    if len(parts) >= 2 and parts[-1] == "":
        parts = parts[:-1]
    return [c.strip() for c in parts]


def heading_text(raw):
    """ATX 見出しの末尾空白と閉じ `#` 列 (`[ \\t]+#+[ \\t]*$`) を線形時間で取り除く。"""
    s = raw.strip(" \t")
    if s.endswith("#"):
        core = s.rstrip("#")
        if core and core[-1] in " \t":
            s = core.rstrip(" \t")
    return s


def normalized(value):
    """全角の英数字と記号、HTML の文字参照、強調とコードの記号の違いをなくす。"""
    text = re.sub(r"(?i)<br[ \t]*/?>", "、", html.unescape(value))
    text = unicodedata.normalize("NFKC", text).replace("**", "").replace("`", "")
    return re.sub(r"[ \t]+", " ", text).strip()


def undecided(value, pattern=UNDECIDED):
    """「未定」「-」などの、決まっていないことを示す値か。空の値は空欄として別に出す。"""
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


def extract_fks(constraint):
    """制約欄から ([(参照先テーブル, 参照先カラムかNone)], 参照先欠落フラグ) を返す。"""
    if not constraint or PLACEHOLDER.search(constraint) or NONE_ONLY.fullmatch(constraint):
        return [], False
    refs = []
    spans = []
    for m in FK_EXPLICIT.finditer(constraint):
        spans.append(m.span())
        refs.append((m.group(1), m.group(2) or m.group(3)))
    for m in FK_TBL_ONLY.finditer(constraint):
        if not any(s <= m.start() < e for s, e in spans):
            refs.append((m.group(1), m.group(2) or m.group(3)))
    bare = not refs and FK_WORD.search(constraint) is not None
    return refs, bare


SQL_INDEX_KEYWORDS = {
    "ASC", "DESC", "NULLS", "FIRST", "LAST",
    "NULL", "TRUE", "FALSE", "AND", "OR", "NOT", "IS", "WHERE", "IN",
}


def extract_index_columns(value):
    """対象カラムの欄からカラム名の一覧を取り出す。関数式や昇順・降順の補足に対応する。"""
    text = re.sub(r"[（(][^()（）]*[ぁ-んァ-ヶ一-龠々][^()（）]*[)）]", " ", value)
    text = re.sub(r"昇順|降順", " ", text)
    text = re.sub(r"(?i)\b(?:TIMESTAMPTZ|TIMESTAMP|DATE|TIME|INTERVAL)[ \t]*'[^']*'", " ", text)
    text = re.sub(r"'[^']*'", " ", text)
    text = re.sub(r"::[A-Za-z_][A-Za-z0-9_]*(?:\([0-9, \t]+\))?", " ", text)
    text = re.sub(r"(?i)\bAS[ \t]+[A-Za-z_][A-Za-z0-9_]*(?:\([0-9, \t]+\))?", " ", text)
    cols = []
    for m in re.finditer(r"[A-Za-z_][A-Za-z0-9_]*", text):
        ident = m.group(0)
        rest = text[m.end():].lstrip(" \t")
        if rest.startswith("("):
            continue
        if ident.upper() in SQL_INDEX_KEYWORDS:
            continue
        if ident not in cols:
            cols.append(ident)
    return cols


class DatabaseDesign:
    def __init__(self, path):
        with open(path, encoding="utf-8-sig") as f:
            self.lines = f.read().split("\n")
        self.in_code = []
        self.headings = []  # (行の添字, 階層, 番号を除いた題)
        self.code_blocks = []  # [CodeBlock]
        self.problems = []  # (行の添字か None, 文言)
        self.separator_mismatches = []  # [(区切り行の添字, 区切り列数, 見出し列数)]

        self.table_list_rows = []
        self.tables_by_id = {}  # {TBL-xxx: row}
        self.tables_by_phys = {}  # {物理名: row}
        self.has_placeholder_phys = False

        self.seen_details = {}  # {TBL-xxx: 見出し行の添字}
        self.columns_by_tbl = {}  # {TBL-xxx: {カラム名: 行の添字}}
        self.tbl_has_placeholder_col = set()
        self.pending_fks = []  # [FkRef]

        self.indexes_by_tbl = {}  # {TBL-xxx: {インデックス名}}
        self.constraints_by_id = {}  # {CST-xxx: row}
        self.queries_by_id = {}  # {QRY-xxx: row}
        self.migrations_by_id = {}  # {MIG-xxx: row}
        self.constraint_count = 0
        self.query_count = 0
        self.migration_count = 0
        self.defined_id_lines = {}  # {行の添字: 定義または見出しの ID 集合}
        self.checked_fk_lines = set()

        self._scan()
        self.all_tables = self._read_tables()

    def _scan(self):
        fence = None
        start = 0
        info = ""
        for i, line in enumerate(self.lines):
            m = FENCE.match(line)
            if fence is None:
                if m:
                    fence, start, info = m.group(1), i, m.group(2).strip()
                    self.in_code.append(True)
                    continue
                self.in_code.append(False)
                h = HEADING.match(line)
                if h:
                    title = NUMBERING.sub("", normalized(heading_text(h.group(2)))).strip()
                    self.headings.append((i, len(h.group(1)), title))
            else:
                self.in_code.append(True)
                if (m and m.group(1)[0] == fence[0] and len(m.group(1)) >= len(fence)
                        and not m.group(2).strip()):
                    self.code_blocks.append(CodeBlock(start, i, info))
                    fence = None
        if fence is not None:
            self.ng(start, "コードブロックが閉じていません")
            self.code_blocks.append(CodeBlock(start, len(self.lines) - 1, info))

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
            headed = len(rows) > 1 and bool(rows[1][1]) and all(SEPARATOR_CELL.match(c) for c in rows[1][1])
            if headed and len(rows[1][1]) != len(header):
                self.separator_mismatches.append((rows[1][0], len(rows[1][1]), len(header)))
            tables.append(Table(
                line,
                [re.sub(r"\s", "", normalized(c)) for c in header],
                [(i, [normalized(c) for c in values]) for i, values in rows[2 if headed else 1:]],
                headed,
            ))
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

    def has_content(self, start, end):
        for i in range(start + 1, end):
            s = self.lines[i].strip()
            if s and (self.in_code[i] or not (HEADING.match(self.lines[i]) or QUOTE.match(self.lines[i]))):
                return True
        return False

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

    @property
    def total_tables(self):
        return len(self.table_list_rows)

    @property
    def active_tables(self):
        return sum(1 for r in self.table_list_rows if r.get("状態") == "有効")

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
            if not self.has_content(start, end):
                self.ng(start, f"章「{title}」の中身がありません")
        return found

    def check_table_shapes(self):
        for sep_line, sep_cols, header_cols in self.separator_mismatches:
            self.ng(
                sep_line,
                f"表の区切り行の列数 ({sep_cols}) が見出しの列数 ({header_cols}) と一致していません",
            )
        for table in self.all_tables:
            if not table.headed:
                self.ng(
                    table.line,
                    "表に、見出しの行と区切りの行 (|---|) がありません。"
                    "表の途中の空行を消すか、分けた表にも見出しを書く",
                )
                continue
            for i, values in table.rows:
                if len(values) > len(table.header):
                    self.ng(i, "表の行のセルが見出しの列より多くあります。セルの中の | は \\| と書く")

    def read_rows(self, name, required, start, end):
        """必須の列を1つでも持つ表を、書いた順につないで読む。(表の数, 行の一覧) を返す。"""
        main = [t for t in self.tables(start, end) if any(col in t.header for col in required)]
        result = []
        for table in main:
            missing = [col for col in required if col not in table.header]
            if missing:
                hint = "。補助の表なら、必須の列と違う列名にする" if 2 * len(missing) >= len(required) else ""
                self.ng(table.line, f"{name}の表に必須の列{joined(missing)}がありません{hint}")
            if not table.rows:
                self.ng(table.line, f"{name}の表に行がありません")
            for number, (i, values) in enumerate(table.rows, start=1):
                row = dict.fromkeys(required, "")
                row.update(zip(table.header, values))
                key = row[required[0]] or f"表の{number}行目"
                row["_line"] = i
                row["_name"] = f"{name}「{key}」"
                for col in required:
                    if col not in missing:
                        self.check_cell(row, col, table_kind=name)
                result.append(row)
        return len(main), result

    def check_cell(self, row, column, table_kind=""):
        """空欄と未定の値を出す。未定の値は空にして、後の形式違反を重ねて出さない。"""
        value = row[column]
        if not value:
            self.ng(row["_line"], f"{row['_name']}の「{column}」が空です")
            return
        if table_kind == OPEN_Q_SECTION and column in ("確認先", "期限") and row.get("状態") in CLOSED_STATES:
            return
        if PLACEHOLDER.search(value):
            return
        if table_kind == OPEN_Q_SECTION and column == "状態":
            pattern = UNDECIDED_STATE
        elif column == "内容":
            pattern = UNDECIDED_WORD_ONLY
        else:
            pattern = UNDECIDED
        bare_none = column in NEEDS_VALUE_COLUMNS and NONE_ONLY.fullmatch(value) is not None
        if undecided(value, pattern) or bare_none:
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
            self.ng(
                None,
                "先頭に「項目」と「内容」の列を持つ前提の表がありません。" + "、".join(METADATA_FIELDS) + "を書く",
            )
            return
        for name in METADATA_FIELDS:
            if name not in fields:
                self.ng(line, f"先頭の前提の表に「{name}」がありません")
                continue
            i, value = fields[name]
            if not value:
                self.ng(i, f"先頭の前提の表の「{name}」が空です")
            elif PLACEHOLDER.search(value):
                continue
            elif undecided(value) or NONE_ONLY.fullmatch(value):
                self.ng(i, f"先頭の前提の表の「{name}」が未設定です (「{value}」)")
            elif name == "最終更新日" and not valid_date(value):
                self.ng(i, f"最終更新日「{value}」が 2026-12-25 の形式 (YYYY-MM-DD) の実在する日付ではありません")

    # ---- 第1章: 設計方針 ----

    def label_content(self, start, end, label):
        """見出し語の行の添字と中身を返す。同じ行と、続く箇条書きを読む。"""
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
            return i, [p for p in parts if p]
        return None, []

    def check_policy(self, start, end):
        for label in POLICY_LABELS:
            line, parts = self.label_content(start, end, label)
            if line is None:
                self.ng(start, f"章「{POLICY_SECTION}」に「{label}:」の行がありません")
                continue
            if not parts:
                self.ng(line, f"「{label}」の中身がありません。同じ行か、次の箇条書きに書く")
                continue
            text = "、".join(parts)
            if PLACEHOLDER.search(text):
                continue
            bad = [p for p in parts if undecided(p)]
            if not bad and len(parts) == 1 and NONE_ONLY.fullmatch(parts[0]):
                bad = parts
            if bad:
                self.ng(line, f"「{label}」が未設定です (「{bad[0]}」)")

    # ---- 第2章: テーブル一覧 ----

    def check_table_list(self, start, end):
        count, rows = self.read_rows(LIST_SECTION, TABLE_LIST_COLUMNS, start, end)
        if not count:
            self.ng(start, f"章「{LIST_SECTION}」に{joined(TABLE_LIST_COLUMNS)}の列を持つ表がありません")
            return
        self.table_list_rows = rows
        for row in rows:
            line = row["_line"]
            tbl_id = row["テーブルID"]
            phys = row["物理名"]
            pii = row["個人情報"]
            state = row["状態"]

            self.defined_id_lines.setdefault(line, set()).update(TBL_TOKEN.findall(tbl_id))

            if tbl_id and not PLACEHOLDER.search(tbl_id):
                if not TBL_ID.fullmatch(tbl_id):
                    self.ng(line, f"テーブルID「{tbl_id}」が TBL-001 の形式ではありません")
                elif tbl_id in self.tables_by_id:
                    first = self.tables_by_id[tbl_id]["_line"] + 1
                    self.ng(line, f"テーブルID「{tbl_id}」が重複しています (最初は{first}行目)")
                else:
                    self.tables_by_id[tbl_id] = row

            if phys:
                if PLACEHOLDER.search(phys):
                    self.has_placeholder_phys = True
                elif not PHYSICAL_NAME.fullmatch(phys):
                    self.ng(line, f"{row['_name']}の物理名「{phys}」が英小文字のスネークケース ([a-z][a-z0-9_]*) ではありません")
                elif phys in self.tables_by_phys:
                    first = self.tables_by_phys[phys]["_line"] + 1
                    self.ng(line, f"物理名「{phys}」が重複しています (最初は{first}行目)")
                else:
                    self.tables_by_phys[phys] = row

            if pii and not PLACEHOLDER.search(pii) and pii not in PII_VALUES:
                self.ng(line, f"{row['_name']}の個人情報「{pii}」は使えません。{joined(PII_VALUES)}のどれかを書く")

            if state and not PLACEHOLDER.search(state) and state not in TABLE_STATES:
                self.ng(line, f"{row['_name']}の状態「{state}」は使えません。{joined(TABLE_STATES)}のどれかを書く")

    # ---- 第3章: ER図 ----

    def check_er_diagram(self, start, end):
        er_blocks = []
        for block in self.code_blocks:
            if not (start < block.start < end):
                continue
            lang = (block.info.split()[0].lower() if block.info.split() else "")
            if lang != "mermaid":
                continue
            for idx in range(block.start + 1, block.end):
                s = self.lines[idx].strip()
                if not s or s.startswith("%%"):
                    continue
                if re.match(r"^erDiagram(?:\s|$)", s):
                    er_blocks.append(block)
                break

        if not er_blocks:
            self.ng(start, f"章「{ER_SECTION}」に Mermaid の erDiagram コードブロックがありません")
            return

        seen_entities = []  # [(エンティティ名, 行の添字)]

        for block in er_blocks:
            in_entity_body = False
            for idx in range(block.start + 1, block.end):
                raw = self.lines[idx]
                s = raw.strip()
                if not s or s.startswith("%%"):
                    continue
                if in_entity_body:
                    if "}" in s:
                        in_entity_body = False
                    continue
                first_word = s.split()[0]
                if first_word in ER_KEYWORDS or first_word.startswith("accTitle:") or first_word.startswith("accDescr:"):
                    if "{" in s and "}" not in s:
                        in_entity_body = True
                    continue
                m_rel = ER_REL_LINE.match(raw)
                if m_rel:
                    left = m_rel.group(1) or m_rel.group(2)
                    right = m_rel.group(3) or m_rel.group(4)
                    for ent in (left, right):
                        seen_entities.append((ent, idx))
                    continue
                m_inline = ER_BLOCK_INLINE.match(raw)
                if m_inline:
                    ent = m_inline.group(1) or m_inline.group(2)
                    seen_entities.append((ent, idx))
                    continue
                m_open = ER_BLOCK_OPEN.match(raw)
                if m_open:
                    ent = m_open.group(1) or m_open.group(2)
                    seen_entities.append((ent, idx))
                    in_entity_body = True
                    continue
                m_solo = ER_STANDALONE.match(raw)
                if m_solo:
                    ent = m_solo.group(1) or m_solo.group(2)
                    if ent not in ER_KEYWORDS:
                        seen_entities.append((ent, idx))

        present_names = {ent for ent, _ in seen_entities}
        active_phys = {phys: row for phys, row in self.tables_by_phys.items() if row.get("状態") == "有効"}

        for row in self.table_list_rows:
            phys = row.get("物理名", "")
            if row.get("状態") == "有効" and phys in active_phys and phys not in present_names:
                self.ng(
                    row["_line"],
                    f"有効なテーブル「{phys}」({row['テーブルID']}) が章「{ER_SECTION}」の erDiagram にありません",
                )

        reported = set()
        for ent, idx in seen_entities:
            if PLACEHOLDER.search(ent) or (idx, ent) in reported:
                continue
            if ent not in active_phys:
                reported.add((idx, ent))
                if ent in self.tables_by_phys and self.tables_by_phys[ent].get("状態") == "廃止":
                    self.ng(
                        idx,
                        f"erDiagram のエンティティ「{ent}」は状態が「廃止」のテーブルです。有効なテーブルだけを記載する",
                    )
                elif not self.has_placeholder_phys:
                    self.ng(idx, f"erDiagram に有効なテーブル一覧にないエンティティ「{ent}」があります")

    # ---- 第4章: テーブル定義 ----

    def check_table_details(self, start, end):
        seen_indexes = {}
        for i, level, title in self.headings:
            if not (start < i < end) or level != 3:
                continue
            m = DETAIL_HEADING.match(title)
            if not m:
                self.ng(i, f"章「{DETAIL_SECTION}」の見出し「{title}」に TBL-001 形式のテーブルIDがありません")
                continue
            tbl_id, written_raw = m.group(1), (m.group(2) or "").strip()
            self.defined_id_lines.setdefault(i, set()).add(tbl_id)
            if not TBL_ID.fullmatch(tbl_id):
                self.ng(i, f"詳細定義のテーブルID「{tbl_id}」が TBL-001 の形式ではありません")
            if tbl_id in self.seen_details:
                self.ng(i, f"詳細定義「{tbl_id}」が重複しています (最初は{self.seen_details[tbl_id] + 1}行目)")
            else:
                self.seen_details[tbl_id] = i

            if tbl_id not in self.tables_by_id:
                if not any(PLACEHOLDER.search(r.get("テーブルID", "")) for r in self.table_list_rows):
                    self.ng(i, f"詳細定義「{tbl_id}」が{LIST_SECTION}にありません")
            else:
                list_row = self.tables_by_id[tbl_id]
                expected_phys = list_row.get("物理名", "")
                if not written_raw:
                    example = expected_phys or "<物理名>"
                    self.ng(i, f"詳細定義「{tbl_id}」の見出しに物理名がありません。「### {tbl_id} {example}」の形で書く")
                elif (expected_phys and not PLACEHOLDER.search(written_raw)
                      and not PLACEHOLDER.search(expected_phys) and written_raw != expected_phys):
                    self.ng(
                        i,
                        f"詳細定義「{tbl_id}」の物理名「{written_raw}」が、"
                        f"{LIST_SECTION}の「{expected_phys}」({list_row['_line'] + 1}行目) と違います",
                    )

            detail_end = self.region_end(i, 3)
            self._check_columns_subsection(tbl_id, i, detail_end)
            self._check_indexes_subsection(tbl_id, i, detail_end, seen_indexes)

    def _check_columns_subsection(self, tbl_id, start, end):
        regions = [
            (i, self.region_end(i, level))
            for i, level, title in self.headings
            if start < i < end and level == 4 and re.match(r"カラム定義(?:$|[ (:])", title)
        ]
        if not regions:
            self.ng(start, f"詳細定義「{tbl_id}」に「カラム定義」の見出しがありません")
            return

        count, rows, texts = 0, [], []
        for region in regions:
            found, region_rows = self.read_rows(f"{tbl_id} のカラム定義", COLUMN_DEF_COLUMNS, *region)
            count += found
            rows += region_rows
            texts += self.text_lines(*region)

        for line_idx, text in texts:
            if not PLACEHOLDER.search(text) and undecided(text):
                self.ng(line_idx, f"詳細定義「{tbl_id}」の「カラム定義」が未設定です (「{text}」)")

        heading_line = regions[0][0]
        if not count:
            self.ng(heading_line, f"詳細定義「{tbl_id}」の「カラム定義」に{joined(COLUMN_DEF_COLUMNS)}の列を持つ表がありません")
            return

        cols = self.columns_by_tbl.setdefault(tbl_id, {})
        has_pk = False
        constraint_has_placeholder = False

        for row in rows:
            line = row["_line"]
            col_name = row["カラム名"]
            null_val = row["NULL"]
            constraint = row["制約"]

            if col_name:
                if PLACEHOLDER.search(col_name):
                    self.tbl_has_placeholder_col.add(tbl_id)
                elif not COLUMN_NAME.fullmatch(col_name):
                    self.ng(line, f"{row['_name']}のカラム名「{col_name}」が英数字とアンダースコアの識別子ではありません")
                elif col_name in cols:
                    self.ng(line, f"詳細定義「{tbl_id}」のカラム名「{col_name}」が重複しています (最初は{cols[col_name] + 1}行目)")
                else:
                    cols[col_name] = line

            if null_val and not PLACEHOLDER.search(null_val):
                norm_null = null_val.upper() if re.search(r"[A-Za-z]", null_val) else null_val
                if norm_null not in NULL_VALUES:
                    self.ng(line, f"{row['_name']}の NULL「{null_val}」は使えません。{joined(NULL_VALUES)}のどれかを書く")

            if constraint:
                if PLACEHOLDER.search(constraint):
                    constraint_has_placeholder = True
                    if PK_PATTERN.search(constraint):
                        has_pk = True
                else:
                    if PK_PATTERN.search(constraint):
                        has_pk = True
                    fks, bare_fk = extract_fks(constraint)
                    if bare_fk:
                        self.ng(
                            line,
                            f"{row['_name']}の制約「{constraint}」に外部キーの参照先がありません。"
                            "「FK -> <物理名>.<カラム名>」の形で書く",
                        )
                    for target_table, target_col in fks:
                        self.checked_fk_lines.add(line)
                        self.pending_fks.append(FkRef(line, row["_name"], col_name, target_table, target_col))

        if rows and not has_pk and not constraint_has_placeholder:
            self.ng(
                heading_line,
                f"詳細定義「{tbl_id}」の「カラム定義」に主キー (制約列の「PK」または「主キー」) がありません",
            )

    def _check_indexes_subsection(self, tbl_id, start, end, seen_indexes):
        regions = [
            (i, self.region_end(i, level))
            for i, level, title in self.headings
            if start < i < end and level == 4 and re.match(r"インデックス(?:$|[ (:])", title)
        ]
        if not regions:
            self.ng(start, f"詳細定義「{tbl_id}」に「インデックス」の見出しがありません")
            return

        count, rows, texts = 0, [], []
        for region in regions:
            found, region_rows = self.read_rows(f"{tbl_id} のインデックス", INDEX_DEF_COLUMNS, *region)
            count += found
            rows += region_rows
            texts += self.text_lines(*region)

        heading_line = regions[0][0]
        if not count:
            bad = [(idx, text) for idx, text in texts if not PLACEHOLDER.search(text) and undecided(text)]
            for idx, text in bad:
                self.ng(idx, f"詳細定義「{tbl_id}」の「インデックス」が未設定です (「{text}」)")
            if bad:
                return
            if any(PLACEHOLDER.search(text) for _, text in texts):
                return
            if any(INDEX_NONE_WITH_REASON.search(text) for _, text in texts):
                self.indexes_by_tbl.setdefault(tbl_id, set())
                return
            bare = next((idx for idx, text in texts if NONE_ONLY.fullmatch(text)), None)
            if bare is not None:
                self.ng(bare, f"詳細定義「{tbl_id}」の「インデックス」が「なし」だけです。「なし (理由)」の形で理由を書く")
            else:
                self.ng(
                    heading_line,
                    f"詳細定義「{tbl_id}」の「インデックス」に{joined(INDEX_DEF_COLUMNS)}の列を持つ表がありません。"
                    "追加インデックスが不要なときは「なし (理由)」と書く",
                )
            return

        defined_cols = self.columns_by_tbl.get(tbl_id, {})
        skip_col_check = tbl_id not in self.columns_by_tbl or tbl_id in self.tbl_has_placeholder_col

        for row in rows:
            line = row["_line"]
            idx_name = row["インデックス名"]
            target_raw = row["対象カラム"]

            if idx_name and not PLACEHOLDER.search(idx_name):
                if idx_name in seen_indexes:
                    self.ng(line, f"インデックス名「{idx_name}」が重複しています (最初は{seen_indexes[idx_name] + 1}行目)")
                else:
                    seen_indexes[idx_name] = line
                    self.indexes_by_tbl.setdefault(tbl_id, set()).add(idx_name)

            uniqueness = row["一意性"]
            if uniqueness and not PLACEHOLDER.search(uniqueness) and uniqueness not in INDEX_UNIQUENESS:
                self.ng(line, f"{row['_name']}の一意性「{uniqueness}」は使えません。{joined(INDEX_UNIQUENESS)}のどれかを書く")

            if target_raw and not PLACEHOLDER.search(target_raw) and not skip_col_check:
                target_cols = extract_index_columns(target_raw)
                if not target_cols:
                    self.ng(line, f"{row['_name']}の対象カラム「{target_raw}」からカラム名を読めません")
                for col in target_cols:
                    if col not in defined_cols:
                        self.ng(
                            line,
                            f"{row['_name']}の対象カラム「{col}」が詳細定義「{tbl_id}」のカラム定義にありません",
                        )

    def check_missing_details(self):
        for row in self.table_list_rows:
            tbl_id = row.get("テーブルID", "")
            phys = row.get("物理名", "")
            if row.get("状態") == "有効" and tbl_id in self.tables_by_id and tbl_id not in self.seen_details:
                self.ng(
                    row["_line"],
                    f"有効なテーブル「{tbl_id}」({phys}) の詳細定義が、章「{DETAIL_SECTION}」にありません",
                )

    def check_foreign_keys(self):
        for fk in self.pending_fks:
            target_ref = fk.target_table
            if target_ref.startswith("TBL-"):
                target_row = self.tables_by_id.get(target_ref)
            else:
                target_row = self.tables_by_phys.get(target_ref)

            if target_row is None:
                if not self.has_placeholder_phys:
                    self.ng(
                        fk.line,
                        f"{fk.row_name}の外部キー参照先テーブル「{target_ref}」が{LIST_SECTION}にありません",
                    )
                continue

            if target_row.get("状態") == "廃止":
                self.ng(
                    fk.line,
                    f"{fk.row_name}の外部キー参照先テーブル「{target_ref}」は状態が「廃止」です",
                )
                continue

            target_tbl_id = target_row.get("テーブルID", "")
            target_phys = target_row.get("物理名", "")
            if target_tbl_id not in self.seen_details or target_tbl_id in self.tbl_has_placeholder_col:
                continue

            target_cols = self.columns_by_tbl.get(target_tbl_id, {})
            if fk.target_col:
                if fk.target_col not in target_cols:
                    self.ng(
                        fk.line,
                        f"{fk.row_name}の外部キー参照先カラム「{target_ref}.{fk.target_col}」が"
                        f"テーブル「{target_phys}」({target_tbl_id}) のカラム定義にありません",
                    )
            else:
                self.ng(
                    fk.line,
                    f"{fk.row_name}の外部キー参照「{target_ref}」に参照先カラムがありません。"
                    f"「FK -> {target_phys}.<カラム名>」の形で書く",
                )

    # ---- 共通: 対象テーブル参照 ----

    def table_refs_in_text(self, text):
        """文またはセルに書かれた既知のテーブル参照を (TBL-ID, 物理名) の組で返す。"""
        refs = []
        for tbl_id in TBL_TOKEN.findall(text):
            row = self.tables_by_id.get(tbl_id)
            if row is not None:
                refs.append((tbl_id, row.get("物理名", "")))
        for phys, row in self.tables_by_phys.items():
            if re.search(rf"(?<![A-Za-z0-9_]){re.escape(phys)}(?![A-Za-z0-9_])", text):
                pair = (row.get("テーブルID", ""), phys)
                if pair not in refs:
                    refs.append(pair)
        return refs

    def check_table_target(self, line, row_name, target, allow_general=False):
        """対象欄の TBL-ID と物理名を確かめ、既知のテーブル参照の一覧を返す。"""
        if not target or PLACEHOLDER.search(target):
            return []
        for tbl_id in sorted(set(TBL_TOKEN.findall(target))):
            if tbl_id not in self.tables_by_id:
                self.ng(line, f"{row_name}の対象に、{LIST_SECTION}に存在しないテーブルID「{tbl_id}」があります")
        refs = self.table_refs_in_text(target)
        if not refs and not (allow_general and GENERAL_MIGRATION_TARGET_RE.search(target)):
            self.ng(
                line,
                f"{row_name}の対象「{target}」に、{LIST_SECTION}のテーブルIDか物理名がありません",
            )
        return refs

    # ---- 第5章: 制約・整合性設計 ----

    def check_constraints(self, start, end):
        count, rows = self.read_rows(CONSTRAINT_SECTION, CONSTRAINT_COLUMNS, start, end)
        if not count:
            self.ng(start, f"章「{CONSTRAINT_SECTION}」に{joined(CONSTRAINT_COLUMNS)}の列を持つ表がありません")
            return
        self.constraint_count = len(rows)
        for row in rows:
            line = row["_line"]
            cst_id = row["制約ID"]
            self.defined_id_lines.setdefault(line, set()).update(CST_TOKEN.findall(cst_id))
            if cst_id and not PLACEHOLDER.search(cst_id):
                if not CST_ID.fullmatch(cst_id):
                    self.ng(line, f"制約ID「{cst_id}」が CST-001 の形式ではありません")
                elif cst_id in self.constraints_by_id:
                    first = self.constraints_by_id[cst_id]["_line"] + 1
                    self.ng(line, f"制約ID「{cst_id}」が重複しています (最初は{first}行目)")
                else:
                    self.constraints_by_id[cst_id] = row

            self.check_table_target(line, row["_name"], row["対象"])
            if row["実現方法"] and not PLACEHOLDER.search(row["実現方法"]) and not ENFORCEMENT_RE.search(row["実現方法"]):
                self.ng(
                    line,
                    f"{row['_name']}の実現方法に、DB 制約、トランザクション、アプリケーション、バッチなどの実現手段がありません",
                )
            if row["検証方法"] and not PLACEHOLDER.search(row["検証方法"]) and not VERIFICATION_RE.search(row["検証方法"]):
                self.ng(
                    line,
                    f"{row['_name']}の検証方法に、テスト、SQL、件数確認などの確認手段がありません",
                )

    # ---- 第6章: インデックス設計 ----

    def resolve_target_table(self, text):
        """対象テーブルの記述から、最初に見つかった既知の (TBL-ID, 物理名) を返す。"""
        refs = self.table_refs_in_text(text)
        return refs[0] if refs else (None, None)

    def check_index_design(self, start, end):
        count, rows = self.read_rows(INDEX_SECTION, QUERY_COLUMNS, start, end)
        if not count:
            self.ng(start, f"章「{INDEX_SECTION}」に{joined(QUERY_COLUMNS)}の列を持つ表がありません")
            return
        self.query_count = len(rows)
        for row in rows:
            line = row["_line"]
            qry_id = row["検索ID"]
            target = row["対象テーブル"]
            use_indexes = row["使用インデックス"]
            self.defined_id_lines.setdefault(line, set()).update(QRY_TOKEN.findall(qry_id))

            if qry_id and not PLACEHOLDER.search(qry_id):
                if not QRY_ID.fullmatch(qry_id):
                    self.ng(line, f"検索ID「{qry_id}」が QRY-001 の形式ではありません")
                elif qry_id in self.queries_by_id:
                    first = self.queries_by_id[qry_id]["_line"] + 1
                    self.ng(line, f"検索ID「{qry_id}」が重複しています (最初は{first}行目)")
                else:
                    self.queries_by_id[qry_id] = row

            refs = self.check_table_target(line, row["_name"], target)
            tbl_id, _phys = refs[0] if refs else (None, None)

            if use_indexes and not PLACEHOLDER.search(use_indexes):
                index_names = sorted(set(INDEX_NAME_IN_TEXT.findall(use_indexes)))
                if not index_names:
                    if NONE_ONLY.fullmatch(use_indexes):
                        self.ng(
                            line,
                            f"{row['_name']}の使用インデックスが「なし」だけです。「なし (理由)」の形で理由を書く",
                        )
                    elif not re.match(r"^(?:なし|無し)[ \t]*[(:、]", use_indexes):
                        self.ng(
                            line,
                            f"{row['_name']}の使用インデックス「{use_indexes}」に idx_ / uq_ / ex_ で始まるインデックス名がありません",
                        )
                elif tbl_id in self.indexes_by_tbl:
                    defined = self.indexes_by_tbl[tbl_id]
                    for index_name in index_names:
                        if index_name not in defined:
                            self.ng(
                                line,
                                f"{row['_name']}の使用インデックス「{index_name}」が"
                                f"テーブル「{tbl_id}」のテーブル定義にありません",
                            )

            frequency = row["想定頻度"]
            if frequency and not PLACEHOLDER.search(frequency) and not FREQUENCY_RE.search(frequency):
                self.ng(
                    line,
                    f"{row['_name']}の想定頻度「{frequency}」に回数や件数の数値がありません",
                )

    # ---- 第7章: 保持期間・個人情報 ----

    def check_retention_and_pii(self, start, end):
        count, rows = self.read_rows(RETENTION_SECTION, RETENTION_COLUMNS, start, end)
        if not count:
            self.ng(start, f"章「{RETENTION_SECTION}」に{joined(RETENTION_COLUMNS)}の列を持つ表がありません")
            return

        covered = {}
        for row in rows:
            line = row["_line"]
            target = row["対象テーブル"]
            refs = self.check_table_target(line, row["_name"], target)
            target_ids = sorted({tbl_id for tbl_id, _phys in refs if tbl_id})
            for tbl_id in target_ids:
                covered.setdefault(tbl_id, []).append(row)

            whole_row = " ".join(row.get(col, "") for col in RETENTION_COLUMNS)
            for tbl_id in target_ids:
                table_row = self.tables_by_id.get(tbl_id, {})
                if table_row.get("個人情報") != "あり" or PLACEHOLDER.search(whole_row):
                    continue
                if PII_CONTRADICTION_RE.search(whole_row):
                    self.ng(
                        line,
                        f"テーブル「{tbl_id}」({table_row.get('物理名', '')}) は一覧で個人情報が「あり」ですが、"
                        f"章「{RETENTION_SECTION}」で個人情報なしと記載されています",
                    )
                    continue
                missing_aspects = []
                if not PII_PROTECT_RE.search(row["個人情報・保護方針"]):
                    missing_aspects.append("保護措置")
                if not PII_RETENTION_RE.search(row["保持期間"]):
                    missing_aspects.append("保持期間")
                if not PII_DELETE_RE.search(row["削除・匿名化方針"]):
                    missing_aspects.append("削除/匿名化")
                if missing_aspects:
                    self.ng(
                        line,
                        f"個人情報が「あり」のテーブル「{tbl_id}」({table_row.get('物理名', '')}) について、"
                        f"章「{RETENTION_SECTION}」に{joined(missing_aspects)}の言及がありません",
                    )

        for table_row in self.table_list_rows:
            if table_row.get("状態") != "有効":
                continue
            tbl_id = table_row.get("テーブルID", "")
            target_text = tbl_id + " " + table_row.get("物理名", "")
            if tbl_id in self.tables_by_id and tbl_id not in covered and not PLACEHOLDER.search(target_text):
                self.ng(
                    table_row["_line"],
                    f"有効なテーブル「{tbl_id}」({table_row.get('物理名', '')}) の保持期間と削除方針が"
                    f"章「{RETENTION_SECTION}」にありません",
                )

    # ---- 第8章: マイグレーション設計 ----

    def check_migration(self, start, end):
        label_parts = {}
        for label in MIGRATION_LABELS:
            line, parts = self.label_content(start, end, label)
            if line is None:
                self.ng(start, f"章「{MIGRATION_SECTION}」に「{label}:」の行がありません")
                continue
            if not parts:
                self.ng(line, f"「{label}」の中身がありません。同じ行か、次の箇条書きに書く")
                continue
            text = "、".join(parts)
            label_parts[label] = (line, text)
            if PLACEHOLDER.search(text):
                continue
            bad = [p for p in parts if undecided(p)]
            if not bad and len(parts) == 1 and NONE_ONLY.fullmatch(parts[0]):
                bad = parts
            if bad:
                self.ng(line, f"「{label}」が未設定です (「{bad[0]}」)")

        if "適用戦略" in label_parts:
            line, text = label_parts["適用戦略"]
            if not PLACEHOLDER.search(text) and not COMPATIBILITY_RE.search(text):
                self.ng(line, "「適用戦略」に後方互換または Expand-Contract などの互換性方針がありません")

        count, rows = self.read_rows(MIGRATION_SECTION, MIGRATION_COLUMNS, start, end)
        if not count:
            self.ng(start, f"章「{MIGRATION_SECTION}」に{joined(MIGRATION_COLUMNS)}の列を持つ表がありません")
            return
        self.migration_count = len(rows)
        orders = {}
        for row in rows:
            line = row["_line"]
            mig_id = row["ステップID"]
            order = row["適用順"]
            compatibility = row["後方互換"]
            change = row["変更内容"]
            rollback = row["切り戻し"]
            verification = row["検証方法"]
            self.defined_id_lines.setdefault(line, set()).update(MIG_TOKEN.findall(mig_id))

            if mig_id and not PLACEHOLDER.search(mig_id):
                if not MIG_ID.fullmatch(mig_id):
                    self.ng(line, f"ステップID「{mig_id}」が MIG-001 の形式ではありません")
                elif mig_id in self.migrations_by_id:
                    first = self.migrations_by_id[mig_id]["_line"] + 1
                    self.ng(line, f"ステップID「{mig_id}」が重複しています (最初は{first}行目)")
                else:
                    self.migrations_by_id[mig_id] = row

            if order and not PLACEHOLDER.search(order):
                if not re.fullmatch(r"[0-9]+", order):
                    self.ng(line, f"{row['_name']}の適用順「{order}」が正の整数ではありません")
                elif int(order) < 1:
                    self.ng(line, f"{row['_name']}の適用順「{order}」が正の整数ではありません")
                elif int(order) in orders:
                    self.ng(line, f"適用順「{int(order)}」が重複しています (最初は{orders[int(order)] + 1}行目)")
                else:
                    orders[int(order)] = line

            if compatibility and not PLACEHOLDER.search(compatibility):
                compatible = re.match(r"^あり(?:$|[ \t]*[(:、。])", compatibility)
                incompatible_with_reason = re.match(r"^なし[ \t]*[(:、]", compatibility)
                if not (compatible or incompatible_with_reason):
                    self.ng(
                        line,
                        f"{row['_name']}の後方互換「{compatibility}」は使えません。"
                        "「あり (理由)」または「なし (停止または移行手順の理由)」の形で書く",
                    )

            self.check_table_target(line, row["_name"], row["対象"], allow_general=True)

            if verification and not PLACEHOLDER.search(verification) and not VERIFICATION_RE.search(verification):
                self.ng(
                    line,
                    f"{row['_name']}の検証方法に、テスト、SQL、件数確認などの確認手段がありません",
                )
            if rollback and not PLACEHOLDER.search(rollback):
                if re.search(r"できない|できません|不可|不可能", rollback) and not BACKUP_RE.search(rollback):
                    self.ng(
                        line,
                        f"{row['_name']}の切り戻しができない内容ですが、バックアップ、退避、復元の扱いがありません",
                    )
                if change and DESTRUCTIVE_RE.search(change) and not BACKUP_RE.search(rollback + " " + verification):
                    self.ng(
                        line,
                        f"{row['_name']}は破壊的な変更ですが、切り戻しまたは検証方法にバックアップ・退避・復元の扱いがありません",
                    )

    # ---- 第9章: 未確認事項 ----

    def check_open_questions(self, start, end):
        count, rows = self.read_rows(OPEN_Q_SECTION, OPEN_Q_COLUMNS, start, end)
        texts = self.text_lines(start, end)

        if not count:
            bad = [(idx, text) for idx, text in texts if not PLACEHOLDER.search(text) and undecided(text)]
            for idx, text in bad:
                self.ng(idx, f"章「{OPEN_Q_SECTION}」が未設定です (「{text}」)")
            if bad:
                return
            if not any(NONE_IN_TEXT.search(text) or PLACEHOLDER.search(text) for _, text in texts):
                self.ng(
                    start,
                    f"章「{OPEN_Q_SECTION}」に{joined(OPEN_Q_COLUMNS)}の列を持つ表がありません。"
                    "無いときは「なし」と書く",
                )
            return

        seen_q = {}
        for row in rows:
            line = row["_line"]
            q_id = row["確認番号"]
            deadline = row["期限"]

            if q_id and not PLACEHOLDER.search(q_id):
                if not Q_ID.fullmatch(q_id):
                    self.ng(line, f"確認番号「{q_id}」が Q-001 の形式ではありません")
                elif q_id in seen_q:
                    self.ng(line, f"確認番号「{q_id}」が重複しています (最初は{seen_q[q_id] + 1}行目)")
                else:
                    seen_q[q_id] = line

            if (deadline and not undecided(deadline) and not NONE_ONLY.fullmatch(deadline)
                    and not PLACEHOLDER.search(deadline) and not valid_date(deadline)):
                self.ng(
                    line,
                    f"{row['_name']}の期限「{deadline}」が 2026-12-25 の形式 (YYYY-MM-DD) の実在する日付ではありません",
                )

    # ---- ID 参照と未記入の印 ----

    def check_references(self):
        """本文と表の TBL/CST/QRY/MIG ID が定義にあるかを見る。"""
        groups = (
            (TBL_TOKEN, self.tables_by_id, LIST_SECTION, "テーブルID"),
            (CST_TOKEN, self.constraints_by_id, CONSTRAINT_SECTION, "制約ID"),
            (QRY_TOKEN, self.queries_by_id, INDEX_SECTION, "検索ID"),
            (MIG_TOKEN, self.migrations_by_id, MIGRATION_SECTION, "ステップID"),
        )
        for i, line in enumerate(self.lines):
            if self.in_code[i]:
                continue
            text = normalized(line)
            for pattern, defined, section, label in groups:
                if not defined:
                    continue
                for ref in sorted(set(pattern.findall(text)) - self.defined_id_lines.get(i, set())):
                    if ref not in defined:
                        self.ng(i, f"{section}に存在しない{label}「{ref}」を参照しています")

    def check_wording(self):
        quoted_before = False
        for i, line in enumerate(self.lines):
            for m in PLACEHOLDER.finditer(line):
                self.ng(i, f"未記入の印「{m.group(0)}」が残っています")
            quoted = not self.in_code[i] and QUOTE.match(line) is not None
            if quoted and not quoted_before:
                self.ng(
                    i,
                    "テンプレートの書き方の説明 (行頭が「>」の引用) が残っています。消す。"
                    "資料などを引用するときは、コードブロックに入れる",
                )
            quoted_before = quoted

    def run(self):
        found = self.check_structure()
        self.check_table_shapes()
        self.check_metadata()
        if POLICY_SECTION in found:
            self.check_policy(*found[POLICY_SECTION])
        if LIST_SECTION in found:
            self.check_table_list(*found[LIST_SECTION])
        if ER_SECTION in found:
            self.check_er_diagram(*found[ER_SECTION])
        if DETAIL_SECTION in found:
            self.check_table_details(*found[DETAIL_SECTION])
        if LIST_SECTION in found and DETAIL_SECTION in found:
            self.check_missing_details()
        self.check_foreign_keys()
        if CONSTRAINT_SECTION in found:
            self.check_constraints(*found[CONSTRAINT_SECTION])
        if INDEX_SECTION in found:
            self.check_index_design(*found[INDEX_SECTION])
        if RETENTION_SECTION in found:
            self.check_retention_and_pii(*found[RETENTION_SECTION])
        if MIGRATION_SECTION in found:
            self.check_migration(*found[MIGRATION_SECTION])
        if OPEN_Q_SECTION in found:
            self.check_open_questions(*found[OPEN_Q_SECTION])
        self.check_references()
        self.check_wording()
        return sorted(self.problems, key=lambda p: -1 if p[0] is None else p[0])


def main(argv):
    if len(argv) != 2:
        print("使い方: database-design-check.py <設計書.md>", file=sys.stderr)
        return 2
    path = argv[1]
    try:
        document = DatabaseDesign(path)
    except (OSError, UnicodeDecodeError) as e:
        print(f"設計書を読めません: {path} ({e})", file=sys.stderr)
        return 2
    problems = document.run()
    print(f"検査: {path}")
    for index, message in problems:
        where = "" if index is None else f"{index + 1}行目: "
        print(f"[NG] {where}{message}")
    print(
        f"テーブル: {document.total_tables}件 (有効: {document.active_tables}件)、"
        f"制約: {document.constraint_count}件、検索: {document.query_count}件、"
        f"マイグレーション: {document.migration_count}件"
    )
    print(f"NG: {len(problems)}件")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
