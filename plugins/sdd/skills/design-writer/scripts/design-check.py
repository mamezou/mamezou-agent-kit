#!/usr/bin/env python3
"""技術設計書 (軽量モード / 詳細モード) の抜けと矛盾の機械検査。

Markdown の技術設計書を読み、次の違反を [NG] の行で出す。Python 3.9 以上の
標準ライブラリだけで動き、ネットワークには接続しない。

- モード別 (軽量 6 章 / 詳細 7 章) の必須章の欠落、重複、順の違い、中身の欠落
- 先頭の設計の前提の表の必須項目 (設計書名、対象システム、設計モード、設計責任者、最終更新日、版) の欠落、
  未定の値、設計モードの値と指定モードの不一致、最終更新日の形式 (YYYY-MM-DD) の誤り
- コンポーネントID (CMP-001 形式)、フローID (FLW-001 形式)、確認番号 (Q-001 形式) の形式違反と重複、
  表外・他列・Mermaid 図からの未定義 CMP-* / FLW-* の参照 (範囲指定を含む)
- コンポーネント表・フロー表の「対応要件ID」列に REQ-001 形式の要件IDが 1 件も含まれない行
- 詳細モードのフロー種別、横断設計方針の必須見出し語、関連設計書・ADRマップの必須区分・状態・参照先
- 軽量モードの主要フロー (Mermaid 図または番号付きステップ)、データ構造と状態 (表または「永続化なし: 理由」)、
  設計判断と未確認事項 (比較表と、未確認事項表または「未確認事項: なし」)
- Mermaid 必須章 (詳細の 1 章・3 章) の mermaid コードブロック欠落と、先頭の図種別の検査
- 空セル、「未定」「調整中」「-」などの未確定値、未記入プレースホルダー (HTML タグ・不等号・型引数は除外)、
  テンプレート引用 (>) の消し忘れ

使い方: design-check.py [--mode auto|light|full] <設計書.md>
終了コード: 0 は違反なし、1 は違反あり、2 は引数の誤りか読めないファイル
"""
# Skill は単独でコピーして使うため、共通化しない
from collections import namedtuple
from datetime import datetime
import html
import re
import sys
import unicodedata

USAGE = "使い方: design-check.py [--mode auto|light|full] <設計書.md>"

METADATA_FIELDS = ("設計書名", "対象システム", "設計モード", "設計責任者", "最終更新日", "版")
MODE_TO_KEY = {"軽量": "light", "詳細": "full"}
KEY_TO_MODE = {"light": "軽量", "full": "詳細"}

LIGHT_REQUIRED = (
    "設計方針と制約",
    "コンポーネント構成",
    "主要フロー",
    "データ構造と状態",
    "インターフェース要点",
    "設計判断と未確認事項",
)
FULL_REQUIRED = (
    "アーキテクチャ概要と方針",
    "コンポーネントと責務境界",
    "業務・画面・非同期フロー",
    "横断設計方針",
    "関連設計書・ADRマップ",
    "トレードオフと制約",
    "未確認事項",
)

LIGHT_COMPONENT_COLUMNS = ("コンポーネントID", "名称", "責務", "対応要件ID")
FULL_COMPONENT_COLUMNS = ("コンポーネントID", "名称", "責務", "対応要件ID", "連携先・方式")
LIGHT_FLOW_COLUMNS = ("フローID", "名称", "対応要件ID", "処理の要点")
FULL_FLOW_COLUMNS = ("フローID", "種別", "名称", "対応要件ID", "正常・異常の要点")
DATA_COLUMNS = ("データ名", "主な項目と型", "制約・状態ルール")
INTERFACE_COLUMNS = ("種別", "識別子・パス", "概要", "主なエラー・制約")
DECISION_COLUMNS = ("判断テーマ", "採用案", "比較した代替案", "採用理由")
OPEN_QUESTION_COLUMNS = ("確認番号", "内容", "確認先", "期限", "状態")
MAP_COLUMNS = ("区分", "参照先または方針", "状態")

FLOW_KINDS = ("画面", "API", "非同期", "バッチ", "業務")
CROSS_CUTTING_LABELS = ("認証・認可", "エラー処理", "トランザクション・冪等性", "ログ・監視")
REQUIRED_MAP_CATEGORIES = ("データ設計", "インターフェース設計", "設計判断 (ADR)")
MAP_STATES = ("作成済み", "作成予定", "対象外")
VALID_MERMAID_TYPES = (
    "flowchart",
    "graph",
    "sequenceDiagram",
    "stateDiagram",
    "stateDiagram-v2",
    "erDiagram",
    "classDiagram",
)

# 理由の無い「なし」を受け付けない列・見出し語
NEEDS_REASON = (
    "責務",
    "対応要件ID",
    "処理の要点",
    "正常・異常の要点",
    "連携先・方式",
    "採用案",
    "採用理由",
    "参照先または方針",
    "主な項目と型",
    "概要",
) + CROSS_CUTTING_LABELS

FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")
HEADING = re.compile(r"^(#{1,6})[ \t]+(.*)$")
NUMBERING = re.compile(r"^[0-9]+(?:\.[0-9]+)*[.．、]?[ \t]*")
SEPARATOR_CELL = re.compile(r"^:?-+:?$")
QUOTE = re.compile(r"^ {0,3}>[ \t]?")
LIST_ITEM = re.compile(r"^[ \t]*(?:[-*+]|[0-9]+[.)])[ \t]+")
NUMBERED_STEP = re.compile(r"^[ \t]*[0-9]+[.)][ \t]+\S")
DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")

CMP_ID = re.compile(r"CMP-[0-9]{3}")
FLW_ID = re.compile(r"FLW-[0-9]{3}")
QUESTION_ID = re.compile(r"Q-[0-9]{3}")
REQ_ID_TOKEN = re.compile(r"(?:(?<![A-Za-z0-9_-])|(?<=[0-9]-))REQ-[0-9]{3}(?![A-Za-z0-9_])")


def _make_id_patterns(prefix):
    token = re.compile(rf"(?:(?<![A-Za-z0-9_-])|(?<=[0-9]-)){prefix}-[0-9]+(?![A-Za-z0-9_])")
    id_range = re.compile(
        rf"{prefix}-(?P<first>[0-9]{{3}})(?:[ \t]*(?:から|[-~〜‐‑–—])[ \t]*{prefix}-(?P<last>[0-9]{{3}})"
        r"|(?:[ \t]*[~〜][ \t]*|[-‐‑–—])(?P<short>[0-9]{3})"
        r"|[ \t]*から[ \t]*(?P<until>[0-9]{3})(?=[ \t]*(?:$|まで|[、。,|)])))(?![A-Za-z0-9_])"
    )
    return token, id_range


CMP_TOKEN, CMP_RANGE = _make_id_patterns("CMP")
FLW_TOKEN, FLW_RANGE = _make_id_patterns("FLW")

# 決まっていないことを示す値
SUBJECT = (
    r"(?:(?:担当者?|方式|方針|内容|詳細|条件|期限|期間|権限|認可|認証|責務|連携先|参照先|状態|値|確認先)"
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
CLOSED_STATES = ("解決済み", "解消済み", "確認済み", "完了")
MARKUP = re.compile(r"[*`_~]")
NONE_ONLY = re.compile(r"(?:該当|特に)?(?:なし|無し)(?:です)?[。.]?")
NONE_IN_TEXT = re.compile(
    r"(?:^|[。、:\s])(?:該当|未確認事項)?(?:は|が|:)?[ \t]*"
    r"(?:特になし|該当なし|なし|無し|ない|無い|ありません)(?:です)?(?:$|[\s。、(])"
)
LIGHT_OPEN_QUESTIONS_NONE = re.compile(
    r"未確認事項[ \t]*(?:[:：]|[はが])[ \t]*(?:特になし|該当なし|なし|無し|ない|無い|ありません)(?:です)?(?=$|[\s。、,.()])"
)
NO_PERSISTENCE = re.compile(r"^永続化(?:は|が)?なし[ \t]*[:：][ \t]*(.*)$")
BARE_NOT_APPLICABLE = re.compile(r"^対象外(?:です)?[。.]?$|^対象外[ \t]*[（(][ \t]*[)）][。.]?$")
STARTS_NOT_APPLICABLE = re.compile(r"^対象外(?=$|[\s(:：、。（])")
DOC_REF_OR_ID = re.compile(
    r"[^\s、。()「」|/]+/[^\s、。()「」|]+"
    r"|[^\s、。()「」|]+\.(?:md|yaml|yml|json|sql|openapi|pu|puml|mmd|txt|adoc)"
    r"|[A-Z]{2,}[A-Z0-9]*-[0-9]{2,}",
    re.IGNORECASE,
)

# 未記入の印。HTML タグ (<br> 等)、不等号 (starts_at < ends_at, < 200ms, <5% 等)、
# ジェネリクス型引数 (List<String>, Map<String, Object>, Array<item_id>, List<予約> 等) は除外する
JAPANESE = "\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff々〆"
HTML_TAGS = (
    "a|abbr|b|blockquote|br|caption|cite|code|dd|del|details|div|dl|dt|em|figcaption|figure"
    "|h[1-6]|hr|i|img|ins|kbd|li|mark|ol|p|picture|pre|q|s|samp|section|small|span|strong"
    "|sub|summary|sup|table|tbody|td|th|thead|tr|u|ul|var|wbr"
)
NUMBER_WITH_UNIT = (
    r"[0-9]+(?:\.[0-9]+)?[ \t]?(?:%|％|秒|分|時間|日|週|年|件|回|台|人|文字|バイト"
    r"|[KMGT]?i?B|ms|us|μs|ns|ミリ秒|マイクロ秒|rps)"
)
NOT_IN_PLACEHOLDER = r"<>\n=/$&\"'`|\\"
PLACEHOLDER = re.compile(
    r"(?<![A-Za-z])(?:TODO|TBD|FIXME|XXX)(?![A-Za-z])"
    r"|要記入|○○|〇〇|●●|××"
    r"|\{\{[^{}]*\}\}"
    rf"|(?<![A-Za-z0-9<])<(?!(?i:{HTML_TAGS})(?:[\s/>]))"
    r"(?:[a-z][a-z0-9]*(?:[_-][a-z0-9]+)*|[A-Za-z][A-Za-z0-9]*(?:[_-][A-Za-z0-9]+)+)>"
    rf"|(?<![A-Za-z0-9_<])<(?!{NUMBER_WITH_UNIT})(?=[^{NOT_IN_PLACEHOLDER}]*[{JAPANESE}])"
    rf"[^\s!\-{NOT_IN_PLACEHOLDER}][^{NOT_IN_PLACEHOLDER}]{{0,58}}(?<![\s\-])>"
    r"|＜[^\s＜＞、。,]{1,30}＞"
)

Table = namedtuple("Table", "line header rows headed")
CodeBlock = namedtuple("CodeBlock", "start end info closed")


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


def id_ranges(value, range_pattern):
    """ID の範囲を [(書いてある文字列, 始まり, 終わり)] で返す。"""
    return [
        (m.group(0), int(m.group("first")), int(m.group("last") or m.group("short") or m.group("until")))
        for m in range_pattern.finditer(value)
    ]


def collect_ids(value, prefix, token_pattern, range_pattern):
    """文の中の ID を集合にする。範囲指定は間の番号も展開する。"""
    ids = set(token_pattern.findall(value))
    for _, first, last in id_ranges(value, range_pattern):
        if first <= last:
            ids.update(f"{prefix}-{number:03d}" for number in range(first, last + 1))
    return ids


def is_mermaid_info(info):
    parts = info.strip().split()
    return bool(parts) and parts[0].lower() == "mermaid"


def match_map_category(raw_category):
    compact = re.sub(r"\s+", "", raw_category)
    if raw_category.startswith("データ設計"):
        return "データ設計"
    if raw_category.startswith("インターフェース設計"):
        return "インターフェース設計"
    if compact == "設計判断(ADR)" or raw_category.startswith("設計判断"):
        return "設計判断 (ADR)"
    return None


class DesignDocument:
    def __init__(self, path, requested_mode="auto"):
        with open(path, encoding="utf-8-sig") as f:
            self.lines = f.read().split("\n")
        self.requested_mode = requested_mode
        self.mode = None  # "light" または "full"
        self.in_code = []
        self.mermaid_lines = set()
        self.headings = []  # (行の添字, 階層, 番号を除いた題)
        self.code_blocks = []  # [CodeBlock]
        self.problems = []  # [(行の添字か None, 文言)]
        self.separator_mismatches = []  # [(区切り行の添字, 区切り列数, 見出し列数)]
        self.components = {}  # {CMP-xxx: row}
        self.flows = {}  # {FLW-xxx: row}
        self.cmp_def_lines = {}  # {行の添字: 定義列の CMP-* 集合}
        self.flw_def_lines = {}  # {行の添字: 定義列の FLW-* 集合}
        self._scan()
        self.all_tables = self._read_tables()

    def _scan(self):
        fence = None
        info = ""
        start = 0
        for i, line in enumerate(self.lines):
            m = FENCE.match(line)
            if fence is None:
                if m:
                    fence, info, start = m.group(1), m.group(2).strip(), i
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
                    block = CodeBlock(start, i, info, True)
                    self.code_blocks.append(block)
                    if is_mermaid_info(info):
                        self.mermaid_lines.update(range(start + 1, i))
                    fence = None
        if fence is not None:
            block = CodeBlock(start, len(self.lines), info, False)
            self.code_blocks.append(block)
            if is_mermaid_info(info):
                self.mermaid_lines.update(range(start + 1, len(self.lines)))

    def _read_tables(self):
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

    def mermaid_blocks(self, start, end):
        return [b for b in self.code_blocks if start < b.start < end and is_mermaid_info(b.info)]

    def region_end(self, index, level):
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

    def _infer_mode_from_headings(self):
        h2_titles = {title for _, level, title in self.headings if level == 2}
        light_hits = sum(1 for name in LIGHT_REQUIRED if name in h2_titles)
        full_hits = sum(1 for name in FULL_REQUIRED if name in h2_titles)
        if full_hits > light_hits:
            return "full"
        if light_hits > full_hits:
            return "light"
        if any(any(word in title for word in ("アーキテクチャ", "ADR", "横断")) for title in h2_titles):
            return "full"
        return "light"

    # ---- 前提表とモード判定 ----

    def check_metadata_and_resolve_mode(self):
        first = next((i for i, level, _ in self.headings if level == 2), len(self.lines))
        fields = {}
        line = None
        for table in self.tables(-1, first):
            if {"項目", "内容"} <= set(table.header):
                line = table.line if line is None else line
                for i, values in table.rows:
                    row = dict(zip(table.header, values))
                    fields[row.get("項目", "")] = (i, row.get("内容", ""))
        declared_mode_key = None
        if line is None:
            self.ng(
                None,
                "先頭に「項目」と「内容」の列を持つ設計の前提の表がありません。"
                + "、".join(METADATA_FIELDS) + "を書く",
            )
        else:
            for name in METADATA_FIELDS:
                if name not in fields:
                    self.ng(line, f"設計の前提の表に「{name}」がありません")
                    continue
                i, value = fields[name]
                if not value:
                    self.ng(i, f"設計の前提の表の「{name}」が空です")
                elif undecided(value):
                    self.ng(i, f"設計の前提の表の「{name}」が未設定です (「{value}」)")
                elif name == "最終更新日":
                    if not valid_date(value) and not PLACEHOLDER.search(value):
                        self.ng(
                            i,
                            f"最終更新日「{value}」が 2026-12-26 の形式 (YYYY-MM-DD) の実在する日付ではありません",
                        )
                elif name == "設計モード":
                    if value in MODE_TO_KEY:
                        declared_mode_key = MODE_TO_KEY[value]
                    elif PLACEHOLDER.search(value):
                        self.ng(i, f"設計の前提の表の「設計モード」が未記入です (「{value}」)")
                    else:
                        self.ng(
                            i,
                            f"設計の前提の表の「設計モード」が「軽量」または「詳細」ではありません (「{value}」)",
                        )

        if self.requested_mode in ("light", "full"):
            self.mode = self.requested_mode
            if declared_mode_key and declared_mode_key != self.requested_mode:
                i, value = fields["設計モード"]
                expected = KEY_TO_MODE[self.requested_mode]
                self.ng(
                    i,
                    f"設計の前提の表の「設計モード」が「{value}」ですが、"
                    f"指定されたモード (--mode {self.requested_mode} / {expected}) と一致しません",
                )
        else:
            self.mode = declared_mode_key or self._infer_mode_from_headings()

    # ---- 章と表の形 ----

    def required_chapters(self):
        return LIGHT_REQUIRED if self.mode == "light" else FULL_REQUIRED

    def check_structure(self):
        required = self.required_chapters()
        found = {}
        for i, level, title in self.headings:
            if level != 2 or title not in required:
                continue
            if title in found:
                self.ng(i, f"必須の章「{title}」が2回あります。1つにまとめる")
            else:
                found[title] = (i, self.region_end(i, 2))
        for name in required:
            if name not in found:
                self.ng(None, f"必須の章「{name}」がありません")
        present = [name for name in required if name in found]
        if sorted(present, key=lambda name: found[name][0]) != present:
            self.ng(None, "必須の章の順が違います。" + "、".join(required) + "の順に並べる")
        for title, (start, end) in found.items():
            texts = self.text_lines(start, end)
            has_table = any(start < t.line < end for t in self.all_tables)
            has_code = any(start < b.start < end for b in self.code_blocks)
            if not texts and not has_table and not has_code:
                self.ng(start, f"章「{title}」の中身がありません")
            elif texts and not has_table and not has_code and all(undecided(t) for _, t in texts):
                self.ng(texts[0][0], f"章「{title}」が未設定です (「{texts[0][1]}」)")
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
        """必須の列を1つでも持つ表を、書いた順につないで読む。(表の一覧, 行の一覧) を返す。"""
        main = [t for t in self.tables(start, end) if any(column in t.header for column in required)]
        result = []
        for table in main:
            missing = [column for column in required if column not in table.header]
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
                for column in required:
                    if column not in missing:
                        self.check_cell(row, column)
                result.append(row)
        return main, result

    def check_cell(self, row, column):
        """空欄と未定の値を出す。未定の値は空にして、形式の違反を重ねて出さない。"""
        value = row[column]
        if not value:
            self.ng(row["_line"], f"{row['_name']}の「{column}」が空です")
            return
        if column in ("確認先", "期限") and row.get("状態") in CLOSED_STATES:
            return
        pattern = {"内容": UNDECIDED_WORD_ONLY, "状態": UNDECIDED_STATE}.get(column, UNDECIDED)
        if undecided(value, pattern) or (column in NEEDS_REASON and NONE_ONLY.fullmatch(value)):
            self.ng(row["_line"], f"{row['_name']}の「{column}」が未設定です (「{value}」)")
            row[column] = ""

    # ---- コンポーネント・フロー・要件ID ----

    def check_req_ids(self, row):
        value = row["対応要件ID"]
        if not value or PLACEHOLDER.search(value):
            return
        if not REQ_ID_TOKEN.search(value):
            self.ng(
                row["_line"],
                f"{row['_name']}の「対応要件ID」に REQ-001 形式の要件IDがありません (「{value}」)",
            )

    def check_components(self, rows):
        for row in rows:
            cid = row["コンポーネントID"]
            self.cmp_def_lines.setdefault(row["_line"], set()).update(CMP_TOKEN.findall(cid))
            if cid and not PLACEHOLDER.search(cid):
                if not CMP_ID.fullmatch(cid):
                    self.ng(row["_line"], f"コンポーネントID「{cid}」が CMP-001 の形式ではありません")
                elif cid in self.components:
                    first = self.components[cid]["_line"] + 1
                    self.ng(row["_line"], f"コンポーネントID「{cid}」が重複しています (最初は{first}行目)")
                else:
                    self.components[cid] = row
            self.check_req_ids(row)

    def check_flows(self, rows, check_kind=False):
        for row in rows:
            fid = row["フローID"]
            self.flw_def_lines.setdefault(row["_line"], set()).update(FLW_TOKEN.findall(fid))
            if fid and not PLACEHOLDER.search(fid):
                if not FLW_ID.fullmatch(fid):
                    self.ng(row["_line"], f"フローID「{fid}」が FLW-001 の形式ではありません")
                elif fid in self.flows:
                    first = self.flows[fid]["_line"] + 1
                    self.ng(row["_line"], f"フローID「{fid}」が重複しています (最初は{first}行目)")
                else:
                    self.flows[fid] = row
            if check_kind:
                kind = row["種別"]
                if kind and not PLACEHOLDER.search(kind) and kind not in FLOW_KINDS:
                    self.ng(
                        row["_line"],
                        f"{row['_name']}の「種別」が{joined(FLOW_KINDS)}のどれでもありません (「{kind}」)",
                    )
            self.check_req_ids(row)

    # ---- Mermaid とフロー表現 ----

    def _first_mermaid_statement(self, block):
        i = block.start + 1
        end = block.end
        while i < end and not self.lines[i].strip():
            i += 1
        if i < end and self.lines[i].strip() == "---":
            j = i + 1
            while j < end and self.lines[j].strip() != "---":
                j += 1
            if j < end:
                i = j + 1
        in_directive = False
        while i < end:
            s = self.lines[i].strip()
            if not s:
                i += 1
                continue
            if in_directive:
                if "%%" in s:
                    in_directive = False
                i += 1
                continue
            if s.startswith("%%{") and not s.endswith("}%%"):
                in_directive = True
                i += 1
                continue
            if s.startswith("%%"):
                i += 1
                continue
            m = re.match(r"^([A-Za-z][A-Za-z0-9_-]*)", s)
            token = m.group(1) if m else s.split()[0]
            return i, token
        return None, None

    def check_all_mermaid_blocks(self):
        for block in self.code_blocks:
            if not is_mermaid_info(block.info):
                continue
            if not block.closed:
                self.ng(block.start, "mermaid コードブロックが閉じられていません")
            stmt_line, token = self._first_mermaid_statement(block)
            if stmt_line is None:
                self.ng(block.start, "mermaid コードブロックの中身がありません")
            elif token not in VALID_MERMAID_TYPES:
                self.ng(
                    stmt_line,
                    f"mermaid コードブロックの先頭「{token}」が有効な図種別"
                    f" ({'、'.join(VALID_MERMAID_TYPES)}) ではありません",
                )

    def check_light_flow_steps(self, start, end):
        if self.mermaid_blocks(start, end):
            return
        for i in range(start + 1, end):
            line = self.lines[i]
            if not self.in_code[i] and not QUOTE.match(line) and NUMBERED_STEP.match(line):
                return
        self.ng(start, "章「主要フロー」に mermaid コードブロックまたは番号付きステップ (1. ...) がありません")

    # ---- モード別の各章検査 ----

    def check_light_data(self, start, end):
        tables, _ = self.read_rows("データ構造と状態", DATA_COLUMNS, start, end)
        if tables:
            return
        for i, text in self.text_lines(start, end):
            m = NO_PERSISTENCE.match(text)
            if m:
                reason = m.group(1).strip()
                if not reason or undecided(reason) or NONE_ONLY.fullmatch(reason):
                    self.ng(i, "「永続化なし」の理由が空か未設定です。「永続化なし: 理由」の形で書く")
                return
        self.ng(
            start,
            f"章「データ構造と状態」に{joined(DATA_COLUMNS)}の列を持つ表、"
            "または「永続化なし: 理由」の記載がありません",
        )

    def check_cross_cutting_labels(self, start, end):
        def match(i, names):
            pattern = "|".join(map(re.escape, names))
            return re.match(rf"(?:[-*+] )?(?:{pattern}) ?: ?(.*)$", normalized(self.lines[i]))

        for label in CROSS_CUTTING_LABELS:
            found_line = None
            parts = []
            for i in range(start + 1, end):
                m = None if self.in_code[i] or QUOTE.match(self.lines[i]) else match(i, (label,))
                if not m:
                    continue
                found_line = i
                parts = [m.group(1).strip()]
                blank = False
                for j in range(i + 1, end):
                    line = self.lines[j]
                    if not line.strip():
                        blank = True
                        continue
                    item = LIST_ITEM.match(line)
                    if (self.in_code[j] or line.strip().startswith("|") or HEADING.match(line)
                            or QUOTE.match(line) or match(j, CROSS_CUTTING_LABELS) or (blank and not item)):
                        break
                    parts.append(normalized(LIST_ITEM.sub("", line)))
                    blank = False
                parts = [p for p in parts if p]
                break
            if found_line is None:
                self.ng(start, f"章「横断設計方針」に「{label}:」の行がありません")
                continue
            if not parts:
                self.ng(found_line, f"「{label}」の中身がありません。同じ行か、次の箇条書きに書く")
                continue
            bad = [p for p in parts if undecided(p)]
            if not bad and NONE_ONLY.fullmatch(parts[0]) and len(parts) == 1:
                bad = parts
            if bad:
                self.ng(found_line, f"「{label}」が未設定です (「{bad[0]}」)")

    def check_related_map(self, tables, rows, start):
        if not tables:
            self.ng(start, f"章「関連設計書・ADRマップ」に{joined(MAP_COLUMNS)}の列を持つ表がありません")
            return
        seen_categories = set()
        for row in rows:
            category = row["区分"]
            ref = row["参照先または方針"]
            state = row["状態"]
            matched_cat = match_map_category(category) if category else None
            if matched_cat:
                seen_categories.add(matched_cat)
            if state and not PLACEHOLDER.search(state) and state not in MAP_STATES:
                self.ng(
                    row["_line"],
                    f"{row['_name']}の「状態」が{joined(MAP_STATES)}のどれでもありません (「{state}」)",
                )
            if ref and not PLACEHOLDER.search(ref):
                if BARE_NOT_APPLICABLE.fullmatch(ref):
                    self.ng(
                        row["_line"],
                        f"{row['_name']}の「参照先または方針」は「対象外 (理由)」のように理由を添えて書く",
                    )
                elif state in ("作成済み", "作成予定") and STARTS_NOT_APPLICABLE.match(ref):
                    self.ng(
                        row["_line"],
                        f"{row['_name']}の「参照先または方針」が対象外ですが、「状態」が「{state}」になっています",
                    )
                elif state == "作成済み" and not DOC_REF_OR_ID.search(ref):
                    self.ng(
                        row["_line"],
                        f"{row['_name']}の「参照先または方針」に参照先のファイルパスまたは ID がありません",
                    )
        for req_cat in REQUIRED_MAP_CATEGORIES:
            if req_cat not in seen_categories:
                self.ng(
                    tables[0].line,
                    f"関連設計書・ADRマップの表の「区分」に「{req_cat}」の行がありません",
                )

    def check_open_questions(self, title, tables, rows, start, end, light_combined=False):
        if not tables:
            if light_combined:
                has_none = any(LIGHT_OPEN_QUESTIONS_NONE.search(text) for _, text in self.text_lines(start, end))
                if not has_none:
                    for i, level, sub in self.headings:
                        if start < i < end and level >= 3 and "未確認事項" in sub:
                            sub_end = self.region_end(i, level)
                            if any(NONE_IN_TEXT.search(t) for _, t in self.text_lines(i, sub_end)):
                                has_none = True
                                break
                if not has_none:
                    self.ng(
                        start,
                        f"章「{title}」に未確認事項の表{joined(OPEN_QUESTION_COLUMNS)}、"
                        "または「未確認事項: なし」の記載がありません",
                    )
            else:
                if not any(NONE_IN_TEXT.search(text) for _, text in self.text_lines(start, end)):
                    self.ng(
                        start,
                        f"章「{title}」に{joined(OPEN_QUESTION_COLUMNS)}の列を持つ表がありません。"
                        "無いときは「なし」と書く",
                    )
        seen_qids = {}
        for row in rows:
            qid = row["確認番号"]
            if qid and not PLACEHOLDER.search(qid):
                if not QUESTION_ID.fullmatch(qid):
                    self.ng(row["_line"], f"確認番号「{qid}」が Q-001 の形式ではありません")
                elif qid in seen_qids:
                    self.ng(
                        row["_line"],
                        f"確認番号「{qid}」が重複しています (最初は{seen_qids[qid] + 1}行目)",
                    )
                else:
                    seen_qids[qid] = row["_line"]
            deadline = row["期限"]
            if not deadline or undecided(deadline) or PLACEHOLDER.search(deadline):
                continue
            if NONE_ONLY.fullmatch(deadline):
                if row.get("状態") not in CLOSED_STATES:
                    self.ng(row["_line"], f"{row['_name']}の「期限」が未設定です (「{deadline}」)")
            elif not valid_date(deadline):
                self.ng(
                    row["_line"],
                    f"{row['_name']}の期限「{deadline}」が 2026-12-26 の形式 (YYYY-MM-DD) の実在する日付ではありません",
                )

    # ---- 参照整合と文言検査 ----

    def check_references(self):
        for i, line in enumerate(self.lines):
            if self.in_code[i] and i not in self.mermaid_lines:
                continue
            if not self.in_code[i] and QUOTE.match(line):
                continue
            text = normalized(line)
            for written, first, last in id_ranges(text, CMP_RANGE):
                if first > last:
                    self.ng(i, f"コンポーネントID の範囲「{written}」の始まりが、終わりより後の番号です")
            for cid in sorted(collect_ids(text, "CMP", CMP_TOKEN, CMP_RANGE) - self.cmp_def_lines.get(i, set())):
                if cid not in self.components:
                    self.ng(i, f"コンポーネント表に存在しないコンポーネントID「{cid}」を参照しています")

            for written, first, last in id_ranges(text, FLW_RANGE):
                if first > last:
                    self.ng(i, f"フローID の範囲「{written}」の始まりが、終わりより後の番号です")
            for fid in sorted(collect_ids(text, "FLW", FLW_TOKEN, FLW_RANGE) - self.flw_def_lines.get(i, set())):
                if fid not in self.flows:
                    self.ng(i, f"フロー表に存在しないフローID「{fid}」を参照しています")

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
                    "人の発言などを引用するときは、コードブロックに入れる",
                )
            quoted_before = quoted

    def run(self):
        self.check_metadata_and_resolve_mode()
        found = self.check_structure()
        self.check_table_shapes()
        self.check_all_mermaid_blocks()

        if self.mode == "light":
            if "コンポーネント構成" in found:
                tables, rows = self.read_rows("コンポーネント構成", LIGHT_COMPONENT_COLUMNS, *found["コンポーネント構成"])
                if not tables:
                    self.ng(
                        found["コンポーネント構成"][0],
                        f"章「コンポーネント構成」に{joined(LIGHT_COMPONENT_COLUMNS)}の列を持つ表がありません",
                    )
                self.check_components(rows)
            if "主要フロー" in found:
                tables, rows = self.read_rows("主要フロー", LIGHT_FLOW_COLUMNS, *found["主要フロー"])
                if not tables:
                    self.ng(
                        found["主要フロー"][0],
                        f"章「主要フロー」に{joined(LIGHT_FLOW_COLUMNS)}の列を持つ表がありません",
                    )
                self.check_flows(rows, check_kind=False)
                self.check_light_flow_steps(*found["主要フロー"])
            if "データ構造と状態" in found:
                self.check_light_data(*found["データ構造と状態"])
            if "インターフェース要点" in found:
                tables, _ = self.read_rows("インターフェース要点", INTERFACE_COLUMNS, *found["インターフェース要点"])
                if not tables:
                    self.ng(
                        found["インターフェース要点"][0],
                        f"章「インターフェース要点」に{joined(INTERFACE_COLUMNS)}の列を持つ表がありません",
                    )
            if "設計判断と未確認事項" in found:
                span = found["設計判断と未確認事項"]
                dec_tables, _ = self.read_rows("設計判断", DECISION_COLUMNS, *span)
                if not dec_tables:
                    self.ng(
                        span[0],
                        f"章「設計判断と未確認事項」に{joined(DECISION_COLUMNS)}の列を持つ比較表がありません",
                    )
                q_tables, q_rows = self.read_rows("未確認事項", OPEN_QUESTION_COLUMNS, *span)
                self.check_open_questions("設計判断と未確認事項", q_tables, q_rows, *span, light_combined=True)
        else:
            if "アーキテクチャ概要と方針" in found:
                span = found["アーキテクチャ概要と方針"]
                if not self.mermaid_blocks(*span):
                    self.ng(span[0], "章「アーキテクチャ概要と方針」に mermaid コードブロックがありません")
            if "コンポーネントと責務境界" in found:
                span = found["コンポーネントと責務境界"]
                tables, rows = self.read_rows("コンポーネントと責務境界", FULL_COMPONENT_COLUMNS, *span)
                if not tables:
                    self.ng(
                        span[0],
                        f"章「コンポーネントと責務境界」に{joined(FULL_COMPONENT_COLUMNS)}の列を持つ表がありません",
                    )
                self.check_components(rows)
            if "業務・画面・非同期フロー" in found:
                span = found["業務・画面・非同期フロー"]
                tables, rows = self.read_rows("業務・画面・非同期フロー", FULL_FLOW_COLUMNS, *span)
                if not tables:
                    self.ng(
                        span[0],
                        f"章「業務・画面・非同期フロー」に{joined(FULL_FLOW_COLUMNS)}の列を持つ表がありません",
                    )
                self.check_flows(rows, check_kind=True)
                if not self.mermaid_blocks(*span):
                    self.ng(span[0], "章「業務・画面・非同期フロー」に mermaid コードブロックがありません")
            if "横断設計方針" in found:
                self.check_cross_cutting_labels(*found["横断設計方針"])
            if "関連設計書・ADRマップ" in found:
                span = found["関連設計書・ADRマップ"]
                tables, rows = self.read_rows("関連設計書・ADRマップ", MAP_COLUMNS, *span)
                self.check_related_map(tables, rows, span[0])
            if "未確認事項" in found:
                span = found["未確認事項"]
                q_tables, q_rows = self.read_rows("未確認事項", OPEN_QUESTION_COLUMNS, *span)
                self.check_open_questions("未確認事項", q_tables, q_rows, *span, light_combined=False)

        self.check_references()
        self.check_wording()
        return sorted(self.problems, key=lambda p: -1 if p[0] is None else p[0])


def parse_args(argv):
    mode = "auto"
    paths = []
    i = 1
    while i < len(argv):
        arg = argv[i]
        if arg == "--mode":
            if i + 1 >= len(argv):
                return None, None
            mode = argv[i + 1]
            i += 2
        elif arg.startswith("--mode="):
            mode = arg.split("=", 1)[1]
            i += 1
        elif arg.startswith("-"):
            return None, None
        else:
            paths.append(arg)
            i += 1
    if mode not in ("auto", "light", "full") or len(paths) != 1:
        return None, None
    return mode, paths[0]


def main(argv):
    mode, path = parse_args(argv)
    if path is None:
        print(USAGE, file=sys.stderr)
        return 2
    try:
        document = DesignDocument(path, requested_mode=mode)
    except (OSError, UnicodeDecodeError) as e:
        print(f"設計書を読めません: {path} ({e})", file=sys.stderr)
        return 2
    problems = document.run()
    print(f"検査: {path}")
    for index, message in problems:
        where = "" if index is None else f"{index + 1}行目: "
        print(f"[NG] {where}{message}")
    print(f"コンポーネント: {len(document.components)}件、フロー: {len(document.flows)}件")
    print(f"NG: {len(problems)}件")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
