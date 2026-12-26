#!/usr/bin/env python3
# Skill は単独でコピーして使うため、共通化しない
"""実装タスク計画書 (tasks.md) の構成・スコープ・依存 DAG・記載ルールの機械検査。

Markdown のタスク計画書を読み、次の違反を [NG] の行で出す。Python 3.9 以上の
標準ライブラリだけでオフライン動作し、外部通信や他ファイルの import は行わない。

- 必須の5章 (実装順序と方針、タスク一覧、タスク詳細と完了条件、統合検証チェック、
  ブロッカー・未確認事項) が `##` 見出しで1回ずつ、この順にない。章の中身がない
- 先頭の計画の前提の表 (`| 項目 | 内容 |`) に、計画名、対象システム、対象スコープ、
  仕様変更なし理由、計画責任者、最終更新日がない。最終更新日が YYYY-MM-DD の実在日でない
- 対象スコープが「全体」、「仕様変更なし」、または「REQ-001, REQ-002」形式の列挙でない。
  対象スコープが「仕様変更なし」なのに仕様変更なし理由が「該当なし」や空・未定である。
  対象スコープが「仕様変更なし」以外なのに仕様変更なし理由が「該当なし」でない
- タスク一覧の必須列 (タスクID、タスク名、対応要件・条件ID、関連設計ID、依存タスク、状態) がない。
  タスクID が TASK-001 形式でないか重複している
- 対象スコープが「仕様変更なし」でないときに、各タスクの対応要件・条件ID に REQ-xxx /
  AC-xxx-xx / NFR-xxx が1つもない。対象スコープに個別の REQ-xxx を列挙したときに、
  どのタスクにも割り当てられていない REQ-xxx がある
- 関連設計ID が CMP-* / FLW-* / TBL-* / STM-* / API-* / ADR-* でも「なし (理由)」でもない
- 依存タスクに自己参照、存在しない TASK-xxx 参照、または DAG の循環依存がある
- 状態が「未着手」「進行中」「完了」「保留」のどれでもない。あるタスクが「完了」なのに、
  依存タスクに「完了」でないタスクがある
- タスク詳細と完了条件の `### TASK-001 <タスク名>` 見出しがタスク一覧と 1:1 で一致しない
  (タスク名の不一致を含む)。各詳細節に変更対象:、実装内容:、検証コマンド:、完了条件: がないか、
  空・未定である
- ブロッカー・未確認事項に必須列 (番号、種別、内容、確認先、期限、状態) の表も「なし」もない。
  番号が B-001 / Q-001 形式でない、種別が「ブロッカー」「未確認」でない、期限が実在日でない
- TODO、TBD、○○、<計画名> などの未記入の印、またはテンプレートの引用説明文 (`>`) が残っている

使い方: task-check.py <tasks.md>
終了コード: 0 は違反なし、1 は違反あり、2 は引数の誤りか読めないファイル
"""
from datetime import datetime
import re
import sys

REQUIRED_SECTIONS = (
    "実装順序と方針",
    "タスク一覧",
    "タスク詳細と完了条件",
    "統合検証チェック",
    "ブロッカー・未確認事項",
)

TASK_COLUMNS = (
    "タスクID",
    "タスク名",
    "対応要件・条件ID",
    "関連設計ID",
    "依存タスク",
    "状態",
)

BLOCKER_COLUMNS = (
    "番号",
    "種別",
    "内容",
    "確認先",
    "期限",
    "状態",
)

METADATA_FIELDS = (
    "計画名",
    "対象システム",
    "対象スコープ",
    "仕様変更なし理由",
    "計画責任者",
    "最終更新日",
)

REQUIRED_TASK_LABELS = (
    "変更対象",
    "実装内容",
    "検証コマンド",
    "完了条件",
)

TASK_STATES = ("未着手", "進行中", "完了", "保留")
BLOCKER_TYPES = ("ブロッカー", "未確認")
BLOCKER_STATES = ("未解決", "未対応", "確認中", "対応中", "解決済み")

FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")
HEADING = re.compile(r"^(#{1,6})[ \t]+(.*)$")
NUMBERING = re.compile(r"^[0-9]+(?:\.[0-9]+)*[.．、]?[ \t]*")
SEPARATOR_CELL = re.compile(r"^:?-+:?$")
QUOTE = re.compile(r"^ {0,3}>[ \t]?")
DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
LIST_ITEM = re.compile(r"^[ \t]*(?:[-*+]|[0-9]+[.)])[ \t]+")

TASK_ID_EXACT = re.compile(r"TASK-[0-9]{3}")
REQ_ID_EXACT = re.compile(r"REQ-[0-9]{3}")
AC_ID_EXACT = re.compile(r"AC-[0-9]{3}-[0-9]{2}")
REQ_ID_FIND = re.compile(r"(?<![A-Za-z0-9_-])REQ-[0-9]{3}(?![A-Za-z0-9_-])")
AC_ID_FIND = re.compile(r"(?<![A-Za-z0-9_-])AC-[0-9]{3}-[0-9]{2}(?![A-Za-z0-9_-])")
NFR_ID_FIND = re.compile(r"(?<![A-Za-z0-9_-])NFR-(?:[A-Z]{2,6}-)?[0-9]{3}(?![A-Za-z0-9_-])")

BAD_REQ_TOKEN = re.compile(r"(?<![A-Za-z0-9_-])REQ-(?![0-9]{3}(?![A-Za-z0-9_-]))[A-Za-z0-9_-]*")
BAD_AC_TOKEN = re.compile(r"(?<![A-Za-z0-9_-])AC-(?![0-9]{3}-[0-9]{2}(?![A-Za-z0-9_-]))[A-Za-z0-9_-]*")
BAD_NFR_TOKEN = re.compile(r"(?<![A-Za-z0-9_-])NFR-(?!(?:[A-Z]{2,6}-)?[0-9]{3}(?![A-Za-z0-9_-]))[A-Za-z0-9_-]*")

DESIGN_ID_FIND = re.compile(
    r"(?<![A-Za-z0-9_-])(?:(?:CMP|FLW|TBL|STM|API)-[0-9]{3}|ADR-[0-9]{4})(?![A-Za-z0-9_-])"
)
BAD_DESIGN_TOKEN = re.compile(
    r"(?<![A-Za-z0-9_-])(?:(?:CMP|FLW|TBL|STM|API)-(?![0-9]{3}(?![A-Za-z0-9_-]))"
    r"|ADR-(?![0-9]{4}(?![A-Za-z0-9_-])))[A-Za-z0-9_-]*"
)
DESIGN_NONE_WITH_REASON = re.compile(r"なし[ \t]*[（(]([^()（）]+)[)）]")

_RANGE_SEP = r"(?:[〜~～⋯…‥]|\.\.+|から)"
_HYPHEN_SEP = r"[-‐‑–—―−－ー]"
RANGE_OMISSION_RE = re.compile(
    r"(?<![A-Za-z0-9_-])(?:"
    rf"AC-[0-9]{{3}}-[0-9]{{2}}[ \t]*(?:{_RANGE_SEP}|{_HYPHEN_SEP})[ \t]*(?:AC-[0-9]{{3}}-)?[0-9]{{1,3}}"
    r"|(?:NFR-(?:[A-Z]{2,6}-)?[0-9]{3}|ADR-[0-9]{4}|(?:REQ|CMP|FLW|TBL|STM|API|TASK)-[0-9]{3})"
    rf"(?:[ \t]*{_RANGE_SEP}[ \t]*(?:(?:NFR-(?:[A-Z]{{2,6}}-)?|ADR-|REQ-|CMP-|FLW-|TBL-|STM-|API-|TASK-)?[0-9]{{1,4}})"
    rf"|[ \t]*{_HYPHEN_SEP}[ \t]*(?:(?:NFR-(?:[A-Z]{{2,6}}-)?|ADR-|REQ-|CMP-|FLW-|TBL-|STM-|API-|TASK-)[0-9]{{3,4}}|[0-9]{{3,4}}))"
    r")(?![A-Za-z0-9_-])"
)

BLOCKER_ID_EXACT = re.compile(r"[BQ]-[0-9]{3}")
DETAIL_HEADING = re.compile(r"^(TASK-[0-9]{3})(?:[ \t]+(.*))?$")
TASK_LABEL_LINE = re.compile(
    r"^[ \t]*(?:[-*+][ \t]+)?(?:\*\*)?(変更対象|実装内容|検証コマンド|完了条件)(?:\*\*)?[ \t]*[:：][ \t]*(.*)$"
)
SECTION_NONE_ONLY = re.compile(r"(?:特に)?なし(?:[ \t]*[（(][^()（）]+[)）])?[。.]?")
TOKEN_SPLIT = re.compile(r"[,、\s]+")

NO_OWNER = re.compile(
    r"[\s(（*`【「]*"
    r"(?:(?:(?:担当|判断|判定|確認|責任)者?(?:は|が)?)?"
    r"(?:未定|未確定|未設定|未決(?:定)?|不明|なし|無し|特になし|該当なし|調整中|検討中|協議中|後日決定|要確認|要検討|[nN]/?[aA])"
    r"(?=$|[\s。、,.:：()（）*`】」])"
    r"|[-‐–—―−－ー/／?？…]+[\s)）*`】」]*(?:$|[。(（]))"
)

UNSET_VALUE = re.compile(
    r"[\s(（*`【「]*"
    r"(?:未定|未確定|未設定|未決(?:定)?|不明|なし|無し|特になし|該当なし|調整中|検討中|協議中|後日決定|要確認|要検討|[nN]/?[aA]"
    r"|[-‐–—―−－ー/／?？…]+)"
    r"[\s)）*`】」。.]*"
)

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
    rf"|(?<![A-Za-z0-9<])<(?!(?i:{HTML_TAGS})(?:[ \t>]|/>))"
    r"(?:[a-z][a-z0-9]*(?:[_-][a-z0-9]+)*|[A-Za-z][A-Za-z0-9]*(?:[_-][A-Za-z0-9]+)+)>"
    rf"|(?<![A-Za-z0-9_<])<(?!{NUMBER_WITH_UNIT})(?=[^{NOT_IN_PLACEHOLDER}]*[{JAPANESE}])"
    rf"[^\s!\-{NOT_IN_PLACEHOLDER}][^{NOT_IN_PLACEHOLDER}]{{0,80}}(?<![\s\-])>"
    r"|＜[^\s＜＞、。,]{1,30}＞"
)


def heading_text(raw):
    """ATX 見出しの末尾空白と閉じ `#` 列 (`[ \\t]+#+[ \\t]*$`) を線形時間で取り除く。"""
    s = raw.strip(" \t")
    if s.endswith("#"):
        core = s.rstrip("#")
        if core and core[-1] in " \t":
            s = core.rstrip(" \t")
    return s


def strip_number(title):
    return NUMBERING.sub("", title).strip()


def cells(row):
    """表の行 (| で始まる行) をセルの一覧にする。直前の連続 `\\` が奇数個の `|` はセル内の `|` として扱う。"""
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


class TaskPlan:
    def __init__(self, path):
        with open(path, encoding="utf-8-sig") as f:
            self.lines = f.read().split("\n")
        self.in_code = []
        self.headings = []  # (行の添字, 階層, 番号除去後の題, 元の題)
        self.problems = []  # (行の添字か None, 文言)
        self.checked_table_shapes = set()
        self.total_tasks = 0
        self.done_tasks = 0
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
                    raw = heading_text(h.group(2))
                    self.headings.append((i, len(h.group(1)), strip_number(raw), raw))
            else:
                self.in_code.append(True)
                if (
                    m
                    and m.group(1)[0] == fence[0]
                    and len(m.group(1)) >= len(fence)
                    and not m.group(2).strip()
                ):
                    fence = None

    def ng(self, index, message):
        self.problems.append((index, message))

    def sections(self):
        """`##` の章を (題, 見出し行の添字, 章の終わりの添字) で返す。"""
        result = []
        for k, (i, level, title, _) in enumerate(self.headings):
            if level != 2:
                continue
            end = len(self.lines)
            for j, lv, _, _ in self.headings[k + 1 :]:
                if lv <= 2:
                    end = j
                    break
            result.append((title, i, end))
        return result

    def tables(self, start, end):
        """範囲内の表を [(最初の行の添字, 見出しセル, [(行の添字, セル)])] で返す。"""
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
            rest = rows[1:]
            first_check = header_line not in self.checked_table_shapes
            self.checked_table_shapes.add(header_line)
            if not rest or not (rest[0][1] and all(SEPARATOR_CELL.match(c) for c in rest[0][1])):
                if first_check:
                    self.ng(header_line, "表の見出しの下に区切り行 (|---|) がありません")
                body = rest
            else:
                sep_line, sep_cells = rest[0]
                if first_check and len(sep_cells) != len(header):
                    self.ng(
                        sep_line,
                        f"表の区切り行の列数 ({len(sep_cells)}) が見出しの列数 ({len(header)}) と一致していません",
                    )
                body = rest[1:]
            if first_check:
                for r_line, r_cells in body:
                    if len(r_cells) > len(header):
                        self.ng(
                            r_line,
                            f"表の列数 ({len(r_cells)}) が見出しの列数 ({len(header)}) より多い行があります",
                        )
            result.append((header_line, header, body))
        return result

    def has_content(self, start, end):
        """章に見出し・引用説明文・空行以外の中身があるか。"""
        for i in range(start + 1, end):
            if self.in_code[i]:
                return True
            s = self.lines[i].strip()
            if not s or HEADING.match(s) or QUOTE.match(self.lines[i]):
                continue
            return True
        return False

    def check_structure(self):
        found = {}
        for title, start, end in self.sections():
            if title not in REQUIRED_SECTIONS:
                continue
            if title in found:
                self.ng(start, f"必須の章「{title}」が2回あります。1つにまとめる")
            else:
                found[title] = (start, end)
        for name in REQUIRED_SECTIONS:
            if name not in found:
                self.ng(None, f"必須の章「{name}」がありません")
        present = [name for name in REQUIRED_SECTIONS if name in found]
        if sorted(present, key=lambda name: found[name][0]) != present:
            self.ng(
                None,
                "必須の章の順が違います。" + "、".join(REQUIRED_SECTIONS) + "の順に並べる",
            )
        for title, (start, end) in found.items():
            if not self.has_content(start, end):
                self.ng(start, f"章「{title}」の中身がありません")
        return found

    def check_owner(self, index, value, where):
        if value and not PLACEHOLDER.search(value) and NO_OWNER.match(value):
            self.ng(index, f"{where}が「{value}」です。個人名ではなく役割またはチーム名を書く")

    def check_not_unset(self, index, value, where):
        if value and not PLACEHOLDER.search(value) and UNSET_VALUE.fullmatch(value):
            self.ng(index, f"{where}が「{value}」です。具体的な内容を書く")

    def check_metadata(self):
        """先頭の前提表を検査し、(scope_mode, scope_reqs, scope_line) を返す。"""
        first_section = len(self.lines)
        for i, level, _, _ in self.headings:
            if level == 2:
                first_section = i
                break
        tables = self.tables(-1, first_section)
        if not tables:
            self.ng(
                None,
                "先頭に計画の前提の表がありません。" + "、".join(METADATA_FIELDS) + "を書く",
            )
            return "unknown", [], None
        table_line, header, body = tables[0]
        if "項目" not in header or "内容" not in header:
            self.ng(table_line, "計画の前提の表は「項目」と「内容」の列で書く")
            return "unknown", [], table_line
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
                if (
                    name == "仕様変更なし理由"
                    and "対象スコープ" in fields
                    and fields["対象スコープ"][1] == "仕様変更なし"
                ):
                    self.ng(
                        fields[name][0],
                        "対象スコープが「仕様変更なし」ですが、「仕様変更なし理由」が空です。具体的な理由を書く",
                    )
                else:
                    self.ng(fields[name][0], f"計画の前提の表の「{name}」が空です")

        for text_field in ("計画名", "対象システム"):
            if text_field in fields:
                i, val = fields[text_field]
                self.check_not_unset(i, val, f"計画の前提の表の「{text_field}」")

        if "計画責任者" in fields:
            i, val = fields["計画責任者"]
            self.check_owner(i, val, "計画の前提の表の「計画責任者」")

        if "最終更新日" in fields:
            i, val = fields["最終更新日"]
            if val and not PLACEHOLDER.search(val) and not valid_date(val):
                self.ng(
                    i,
                    f"最終更新日「{val}」が 2026-12-26 の形式 (YYYY-MM-DD) の実在する日付ではありません",
                )

        scope_mode = "unknown"
        scope_targets = []
        scope_line = table_line
        if "対象スコープ" in fields:
            scope_line, scope_val = fields["対象スコープ"]
            if scope_val and not PLACEHOLDER.search(scope_val):
                if scope_val == "全体":
                    scope_mode = "all"
                elif scope_val == "仕様変更なし":
                    scope_mode = "no_spec_change"
                else:
                    range_hits = [m.group(0) for m in RANGE_OMISSION_RE.finditer(scope_val)]
                    if range_hits:
                        scope_mode = "invalid"
                        for hit in range_hits:
                            self.ng(
                                scope_line,
                                f"対象スコープに範囲省略記法「{hit}」は使えません。省略せず個別の ID を列挙して書く",
                            )
                    else:
                        tokens = [t for t in TOKEN_SPLIT.split(scope_val) if t]
                        if tokens and all(
                            REQ_ID_EXACT.fullmatch(t) or AC_ID_EXACT.fullmatch(t) for t in tokens
                        ):
                            scope_mode = "partial"
                            seen_targets = set()
                            for target in tokens:
                                if target in seen_targets:
                                    self.ng(
                                        scope_line,
                                        f"対象スコープに「{target}」が重複して指定されています",
                                    )
                                else:
                                    seen_targets.add(target)
                                    scope_targets.append(target)
                        else:
                            scope_mode = "invalid"
                            self.ng(
                                scope_line,
                                f"対象スコープ「{scope_val}」が不正です。"
                                "「全体」、「仕様変更なし」、または「REQ-001, REQ-002」「AC-001-01」のように対象の REQ-xxx / AC-xxx-xx を列挙して書く",
                            )

        if "仕様変更なし理由" in fields:
            reason_line, reason_val = fields["仕様変更なし理由"]
            if reason_val and not PLACEHOLDER.search(reason_val):
                if scope_mode == "no_spec_change":
                    if UNSET_VALUE.fullmatch(reason_val):
                        self.ng(
                            reason_line,
                            f"対象スコープが「仕様変更なし」ですが、「仕様変更なし理由」が「{reason_val}」です。"
                            "外部仕様を変更しない具体的な理由を書く",
                        )
                elif scope_mode in ("all", "partial"):
                    if reason_val != "該当なし":
                        self.ng(
                            reason_line,
                            f"対象スコープが「仕様変更なし」以外のときは、「仕様変更なし理由」は「該当なし」と書く（現在: 「{reason_val}」）",
                        )

        return scope_mode, scope_targets, scope_line

    def check_required_table(self, title, start, end, required_columns):
        """章内の必須列を1つでも持つ表（補助表を除く）を検査し、行の一覧を返す。"""
        tables = self.tables(start, end)
        main = [table for table in tables if any(col in table[1] for col in required_columns)]
        if not main:
            self.ng(start, f"章「{title}」に{joined(required_columns)}の列を持つ表がありません")
            return None
        rows = []
        for table_line, header, body in main:
            missing = [col for col in required_columns if col not in header]
            if missing:
                self.ng(table_line, f"章「{title}」の表に必須の列{joined(missing)}がありません")
            if not body:
                self.ng(table_line, f"章「{title}」の表に行がありません")
            present_required = [col for col in required_columns if col in header]
            for number, (i, values) in enumerate(body, start=1):
                padded = values + [""] * max(0, len(header) - len(values))
                row = dict.fromkeys(required_columns, "")
                row.update(zip(header, padded))
                rows.append((i, number, row))
                for col in present_required:
                    if not row[col]:
                        self.ng(i, f"章「{title}」の表の{number}行目で「{col}」が空です")
        return rows if rows else None

    def check_tasks_table(self, start, end, scope_mode, scope_targets, scope_line):
        """タスク一覧の表・スコープ整合・依存 DAG・状態順序を検査し、task_map を返す。"""
        rows = self.check_required_table("タスク一覧", start, end, TASK_COLUMNS)
        if not rows:
            return {}

        self.total_tasks = len(rows)
        self.done_tasks = sum(1 for _, _, r in rows if r["状態"] == "完了")

        task_map = {}
        task_order = []
        raw_deps = {}
        all_referenced_reqs = set()
        all_referenced_acs = set()
        reqs_covered_by_ac = set()

        for i, number, row in rows:
            tid = row["タスクID"]
            name = row["タスク名"]
            req_cell = row["対応要件・条件ID"]
            design_cell = row["関連設計ID"]
            dep_cell = row["依存タスク"]
            status = row["状態"]

            valid_tid = False
            if tid and not PLACEHOLDER.search(tid):
                if not TASK_ID_EXACT.fullmatch(tid):
                    self.ng(i, f"タスク一覧の{number}行目のタスクID「{tid}」は TASK-001 の形式 (3桁番号) で書く")
                elif tid in task_map:
                    self.ng(i, f"タスクID「{tid}」が重複しています")
                else:
                    valid_tid = True
            elif tid and PLACEHOLDER.search(tid):
                valid_tid = False

            label = f"タスク「{tid}」" if tid else f"タスク一覧の{number}行目"

            if name:
                self.check_not_unset(i, name, f"{label}のタスク名")

            if req_cell and not PLACEHOLDER.search(req_cell):
                req_ranges = [m.group(0) for m in RANGE_OMISSION_RE.finditer(req_cell)]
                for hit in req_ranges:
                    self.ng(
                        i,
                        f"{label}の対応要件・条件IDに範囲省略記法「{hit}」は使えません。省略せず個別の ID を列挙して書く",
                    )
                scrubbed_req = RANGE_OMISSION_RE.sub(" ", req_cell)
                bad_tokens = (
                    BAD_REQ_TOKEN.findall(scrubbed_req)
                    + BAD_AC_TOKEN.findall(scrubbed_req)
                    + BAD_NFR_TOKEN.findall(scrubbed_req)
                )
                for bad in bad_tokens:
                    self.ng(
                        i,
                        f"{label}の対応要件・条件IDに形式が不正な ID「{bad}」があります "
                        "(REQ-001、AC-001-01、NFR-PRF-001 の形式で書く)",
                    )
                found_reqs = REQ_ID_FIND.findall(scrubbed_req)
                found_acs = AC_ID_FIND.findall(scrubbed_req)
                found_nfrs = NFR_ID_FIND.findall(scrubbed_req)
                all_referenced_reqs.update(found_reqs)
                all_referenced_acs.update(found_acs)
                for acid in found_acs:
                    reqs_covered_by_ac.add(f"REQ-{acid[3:6]}")
                if scope_mode == "no_spec_change":
                    if UNSET_VALUE.fullmatch(req_cell) and req_cell not in ("なし", "該当なし"):
                        self.ng(i, f"{label}の対応要件・条件IDが「{req_cell}」です")
                else:
                    if not (found_reqs or found_acs or found_nfrs) and not bad_tokens and not req_ranges:
                        self.ng(
                            i,
                            f"{label}の対応要件・条件ID「{req_cell}」に有効な要件・条件ID "
                            "(REQ-xxx、AC-xxx-xx、NFR-xxx) がありません",
                        )

            if design_cell and not PLACEHOLDER.search(design_cell):
                none_match = DESIGN_NONE_WITH_REASON.fullmatch(design_cell)
                if none_match:
                    inner_reason = none_match.group(1).strip()
                    if not inner_reason or UNSET_VALUE.fullmatch(inner_reason):
                        self.ng(
                            i,
                            f"{label}の関連設計ID「{design_cell}」の括弧内に具体的な理由がありません",
                        )
                elif design_cell == "なし":
                    self.ng(
                        i,
                        f"{label}の関連設計IDが「なし」だけです。関連する設計要素がない場合は「なし (理由)」の形式で書く",
                    )
                else:
                    design_ranges = [m.group(0) for m in RANGE_OMISSION_RE.finditer(design_cell)]
                    for hit in design_ranges:
                        self.ng(
                            i,
                            f"{label}の関連設計IDに範囲省略記法「{hit}」は使えません。省略せず個別の ID を列挙して書く",
                        )
                    scrubbed_design = RANGE_OMISSION_RE.sub(" ", design_cell)
                    bad_designs = BAD_DESIGN_TOKEN.findall(scrubbed_design)
                    for bad in bad_designs:
                        self.ng(
                            i,
                            f"{label}の関連設計IDに形式が不正な ID「{bad}」があります "
                            "(CMP-001、FLW-001、TBL-001、STM-001、API-001、ADR-0001 の形式で書く)",
                        )
                    found_designs = DESIGN_ID_FIND.findall(scrubbed_design)
                    if not found_designs and not bad_designs and not design_ranges:
                        self.ng(
                            i,
                            f"{label}の関連設計ID「{design_cell}」に有効な設計ID "
                            "(CMP-* / FLW-* / TBL-* / STM-* / API-* / ADR-*) または「なし (理由)」がありません",
                        )

            parsed_deps = []
            if dep_cell and not PLACEHOLDER.search(dep_cell):
                if dep_cell != "なし":
                    dep_ranges = [m.group(0) for m in RANGE_OMISSION_RE.finditer(dep_cell)]
                    if dep_ranges:
                        for hit in dep_ranges:
                            self.ng(
                                i,
                                f"{label}の依存タスクに範囲省略記法「{hit}」は使えません。省略せず個別の ID を列挙して書く",
                            )
                    scrubbed_dep = RANGE_OMISSION_RE.sub(" ", dep_cell) if dep_ranges else dep_cell
                    dep_tokens = [t for t in TOKEN_SPLIT.split(scrubbed_dep) if t]
                    if (not dep_tokens and not dep_ranges) or not all(
                        TASK_ID_EXACT.fullmatch(t) for t in dep_tokens
                    ):
                        self.ng(
                            i,
                            f"{label}の依存タスク「{dep_cell}」は「なし」または「TASK-001, TASK-002」の形式で書く",
                        )
                    else:
                        seen_deps = set()
                        for dep in dep_tokens:
                            if dep in seen_deps:
                                self.ng(i, f"{label}の依存タスクに「{dep}」が重複しています")
                            else:
                                seen_deps.add(dep)
                                parsed_deps.append(dep)

            if status and not PLACEHOLDER.search(status):
                if status not in TASK_STATES:
                    self.ng(
                        i,
                        f"{label}の状態「{status}」は{joined(TASK_STATES)}のどれかで書く",
                    )

            if valid_tid:
                task_map[tid] = {
                    "line": i,
                    "name": name,
                    "status": status,
                }
                task_order.append(tid)
                raw_deps[tid] = parsed_deps

        if scope_mode == "partial":
            for target in scope_targets:
                if target.startswith("REQ-"):
                    if target not in all_referenced_reqs and target not in reqs_covered_by_ac:
                        self.ng(
                            scope_line,
                            f"対象スコープに指定された「{target}」がどのタスクの「対応要件・条件ID」にも割り当てられていません",
                        )
                elif target.startswith("AC-"):
                    if target not in all_referenced_acs:
                        self.ng(
                            scope_line,
                            f"対象スコープに指定された「{target}」がどのタスクの「対応要件・条件ID」にも割り当てられていません",
                        )

        graph = {}
        for tid in task_order:
            t_line = task_map[tid]["line"]
            valid_neighbors = []
            for dep in raw_deps[tid]:
                if dep == tid:
                    self.ng(t_line, f"タスク「{tid}」の依存タスクに自分自身「{tid}」は指定できません")
                elif dep not in task_map:
                    self.ng(t_line, f"タスク「{tid}」の依存タスク「{dep}」がタスク一覧に存在しません")
                else:
                    valid_neighbors.append(dep)
            graph[tid] = valid_neighbors

        self._check_dag_cycles(task_order, task_map, graph)
        self._check_status_order(task_order, task_map, graph)
        return task_map

    def _check_dag_cycles(self, task_order, task_map, graph):
        state = {tid: 0 for tid in task_order}  # 0: 未訪問, 1: 探索中, 2: 完了
        reported = set()

        for start_tid in task_order:
            if state[start_tid] != 0:
                continue
            state[start_tid] = 1
            path = [start_tid]
            pos_in_path = {start_tid: 0}
            frames = [(start_tid, iter(graph.get(start_tid, ())))]
            while frames:
                _, neighbors = frames[-1]
                for v in neighbors:
                    if state[v] == 0:
                        state[v] = 1
                        pos_in_path[v] = len(path)
                        path.append(v)
                        frames.append((v, iter(graph.get(v, ()))))
                        break
                    if state[v] == 1:
                        cycle = path[pos_in_path[v] :]
                        min_idx = min(range(len(cycle)), key=lambda idx: cycle[idx])
                        canonical = tuple(cycle[min_idx:] + cycle[:min_idx])
                        if canonical not in reported:
                            reported.add(canonical)
                            chain = " → ".join([*canonical, canonical[0]])
                            self.ng(
                                task_map[canonical[0]]["line"],
                                f"タスクの依存関係に循環依存があります: {chain}",
                            )
                else:
                    done_tid, _ = frames.pop()
                    path.pop()
                    del pos_in_path[done_tid]
                    state[done_tid] = 2

    def _check_status_order(self, task_order, task_map, graph):
        for tid in task_order:
            info = task_map[tid]
            if info["status"] != "完了":
                continue
            for dep in graph.get(tid, ()):
                dep_status = task_map[dep]["status"]
                if dep_status and not PLACEHOLDER.search(dep_status) and dep_status != "完了":
                    self.ng(
                        info["line"],
                        f"タスク「{tid}」は状態が「完了」ですが、依存タスク「{dep}」が完了していません（状態: {dep_status}）",
                    )

    def check_task_details(self, start, end, task_map):
        """タスク詳細と完了条件の `### TASK-xxx <タスク名>` と必須見出し語を検査する。"""
        h3_headings = [
            (i, raw)
            for i, level, _, raw in self.headings
            if level == 3 and start < i < end
        ]
        if not h3_headings and task_map:
            self.ng(start, "章「タスク詳細と完了条件」に「### TASK-001 タスク名」の詳細節がありません")

        detail_sections = {}
        for idx, (h_line, raw_title) in enumerate(h3_headings):
            sub_end = h3_headings[idx + 1][0] if idx + 1 < len(h3_headings) else end
            m = DETAIL_HEADING.match(raw_title)
            if not m:
                self.ng(
                    h_line,
                    f"章「タスク詳細と完了条件」の見出し「### {raw_title}」は「### TASK-001 タスク名」の形式で書く",
                )
                continue
            tid = m.group(1)
            detail_name = (m.group(2) or "").strip()
            if not detail_name:
                self.ng(h_line, f"詳細節「### {tid}」にタスク名がありません。「### {tid} タスク名」の形式で書く")
            if tid in detail_sections:
                self.ng(h_line, f"章「タスク詳細と完了条件」に「{tid}」の詳細節が2回あります")
                continue
            detail_sections[tid] = (h_line, detail_name, sub_end)
            self._check_detail_labels(tid, h_line, sub_end)

        for tid, info in task_map.items():
            if tid not in detail_sections:
                self.ng(
                    start,
                    f"タスク一覧の「{tid}」に対応する詳細節「### {tid} {info['name']}」がありません",
                )
            else:
                h_line, detail_name, _ = detail_sections[tid]
                if (
                    detail_name
                    and info["name"]
                    and not PLACEHOLDER.search(detail_name)
                    and not PLACEHOLDER.search(info["name"])
                    and detail_name != info["name"]
                ):
                    self.ng(
                        h_line,
                        f"詳細節「{tid}」のタスク名「{detail_name}」がタスク一覧のタスク名「{info['name']}」と一致しません",
                    )

        for tid, (h_line, _, _) in detail_sections.items():
            if task_map and tid not in task_map:
                self.ng(h_line, f"詳細節の「{tid}」がタスク一覧に存在しません")

    def _check_detail_labels(self, tid, sub_start, sub_end):
        seen_labels = {}
        i = sub_start + 1
        while i < sub_end:
            if self.in_code[i]:
                i += 1
                continue
            m = TASK_LABEL_LINE.match(self.lines[i])
            if not m:
                i += 1
                continue
            label = m.group(1)
            inline_val = m.group(2).strip()
            label_line = i
            items = []
            j = i + 1
            while j < sub_end and not self.in_code[j] and not self.lines[j].strip():
                j += 1
            while (
                j < sub_end
                and not self.in_code[j]
                and LIST_ITEM.match(self.lines[j])
                and not TASK_LABEL_LINE.match(self.lines[j])
            ):
                item = LIST_ITEM.sub("", self.lines[j], count=1).strip()
                if item:
                    items.append(item)
                j += 1
            content = inline_val if inline_val else "、".join(items)
            if label in seen_labels:
                self.ng(label_line, f"詳細節「{tid}」に「{label}:」が2回あります")
            else:
                seen_labels[label] = (label_line, content)
                if not content:
                    self.ng(label_line, f"詳細節「{tid}」の「{label}:」の中身が空です")
                else:
                    self.check_not_unset(label_line, content, f"詳細節「{tid}」の「{label}:」")
            i = j if items else i + 1

        for label in REQUIRED_TASK_LABELS:
            if label not in seen_labels:
                self.ng(sub_start, f"詳細節「{tid}」に「{label}:」の行がありません")

    def check_blockers(self, start, end):
        """ブロッカー・未確認事項の表または「なし」を検査する。"""
        tables = self.tables(start, end)
        if not tables:
            body_lines = []
            for i in range(start + 1, end):
                if self.in_code[i] or QUOTE.match(self.lines[i]):
                    continue
                s = self.lines[i].strip()
                if s:
                    body_lines.append((i, s))
            if not body_lines:
                return
            if len(body_lines) == 1 and SECTION_NONE_ONLY.fullmatch(body_lines[0][1]):
                return
            self.ng(
                body_lines[0][0],
                "章「ブロッカー・未確認事項」には必須の表を書くか、該当がない場合は「なし」と書く",
            )
            return

        rows = self.check_required_table("ブロッカー・未確認事項", start, end, BLOCKER_COLUMNS)
        if not rows:
            return

        seen_ids = set()
        for i, number, row in rows:
            bid = row["番号"]
            btype = row["種別"]
            content = row["内容"]
            owner = row["確認先"]
            deadline = row["期限"]
            status = row["状態"]

            if bid and not PLACEHOLDER.search(bid):
                if not BLOCKER_ID_EXACT.fullmatch(bid):
                    self.ng(
                        i,
                        f"ブロッカー・未確認事項の{number}行目の番号「{bid}」は B-001 または Q-001 の形式で書く",
                    )
                elif bid in seen_ids:
                    self.ng(i, f"ブロッカー・未確認事項の番号「{bid}」が重複しています")
                else:
                    seen_ids.add(bid)

            label = f"ブロッカー・未確認事項「{bid}」" if bid else f"ブロッカー・未確認事項の{number}行目"

            if btype and not PLACEHOLDER.search(btype) and btype not in BLOCKER_TYPES:
                self.ng(i, f"{label}の種別「{btype}」は{joined(BLOCKER_TYPES)}のどれかで書く")

            if content:
                self.check_not_unset(i, content, f"{label}の内容")

            if owner:
                self.check_owner(i, owner, f"{label}の確認先")

            if deadline and not PLACEHOLDER.search(deadline) and not valid_date(deadline):
                self.ng(
                    i,
                    f"{label}の期限「{deadline}」が 2027-01-15 の形式 (YYYY-MM-DD) の実在する日付ではありません",
                )

            if status and not PLACEHOLDER.search(status) and status not in BLOCKER_STATES:
                self.ng(i, f"{label}の状態「{status}」は{joined(BLOCKER_STATES)}のどれかで書く")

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
                self.ng(
                    i,
                    "テンプレートの書き方の説明 (行頭が「>」の引用) が残っています。消す。"
                    "外部文面などを引用するときは、コードブロックに入れる",
                )
            quoted_before = quoted

    def run(self):
        found = self.check_structure()
        scope_mode, scope_targets, scope_line = self.check_metadata()
        task_map = {}
        if "タスク一覧" in found:
            task_map = self.check_tasks_table(
                *found["タスク一覧"], scope_mode, scope_targets, scope_line
            )
        if "タスク詳細と完了条件" in found:
            self.check_task_details(*found["タスク詳細と完了条件"], task_map)
        if "ブロッカー・未確認事項" in found:
            self.check_blockers(*found["ブロッカー・未確認事項"])
        self.check_wording()
        return sorted(self.problems, key=lambda p: -1 if p[0] is None else p[0])


def main(argv):
    if len(argv) != 2:
        print("使い方: task-check.py <tasks.md>", file=sys.stderr)
        return 2
    path = argv[1]
    try:
        plan = TaskPlan(path)
    except (OSError, UnicodeDecodeError) as e:
        print(f"タスク計画書を読めません: {path} ({e})", file=sys.stderr)
        return 2
    problems = plan.run()
    print(f"検査: {path}")
    for index, message in problems:
        where = "" if index is None else f"{index + 1}行目: "
        print(f"[NG] {where}{message}")
    print(f"タスク: {plan.total_tasks}件 (完了: {plan.done_tasks}件)")
    print(f"NG: {len(problems)}件")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
