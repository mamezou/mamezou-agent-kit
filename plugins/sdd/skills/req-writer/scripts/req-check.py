#!/usr/bin/env python3
"""機能要件・受け入れ条件定義書の構造・ID整合・カバレッジ・曖昧表現の機械検査。

Markdown の定義書を読み、次の違反を [NG] の行で出す。標準ライブラリだけで動き、
ネットワークには接続しない。定義書は書き換えない。

- 先頭の前提表に、システム名、対象範囲、合意者、最終更新日 (YYYY-MM-DD)、版がない
- 必須の7章 (目的とスコープ、アクターと用語定義、機能要件一覧、受け入れ条件、
  画面・業務ルール補足、非機能・外部制約への参照、未確認事項) が `##` の見出しで
  この順序で1回ずつない
- 「目的とスコープ」に目的の文がない、または表の区分に「対象」と「対象外」の両方がない
- 「アクターと用語定義」にアクターの表がない、用語の表も「追加の用語定義: なし」もない
- 「機能要件一覧」の要件ID (REQ-001) の形式誤り・重複、未定義アクターの参照、
  優先度・状態・合意状況の形式誤り
- 「受け入れ条件」の条件ID (AC-001-01) の形式誤り・重複、対象要件ID との番号不一致・未定義参照、
  区分・検証方法の形式誤り、状態が「有効」の機能要件に対する受け入れ条件のカバレッジ漏れ (0件)
- 「画面・業務ルール補足」「非機能・外部制約への参照」の空欄や理由のない「該当なし」
- 必須の欄の未記入、「-」「未定」「調整中」などの未確定セル
- 「未確認 (Q-001)」と「未確認事項」の表の不整合 (未掲載、解決済み放置、未確認があるのに合意済み)
- 「高速に」「十分に」「適切に」「使いやすく」などの数値を伴わない曖昧な表現
- TODO、<システム名>、<req-id> などの未記入の印や、テンプレートの説明文 (行頭「>」の引用) の消し忘れ

使い方: req-check.py <定義書.md>
終了コード: 0 は違反なし、1 は違反あり、2 は引数の誤りか読めないファイル
"""
from datetime import datetime
import re
import sys

REQUIRED_SECTIONS = (
    "目的とスコープ",
    "アクターと用語定義",
    "機能要件一覧",
    "受け入れ条件",
    "画面・業務ルール補足",
    "非機能・外部制約への参照",
    "未確認事項",
)

METADATA_FIELDS = ("システム名", "対象範囲", "合意者", "最終更新日", "版")
SCOPE_COLUMNS = ("区分", "機能または業務", "理由")
SCOPE_KINDS = ("対象", "対象外")
ACTOR_COLUMNS = ("アクター", "役割と権限の概要")
TERM_COLUMNS = ("用語", "定義")
REQ_COLUMNS = ("要件ID", "分類", "アクター", "要件", "優先度", "状態", "合意状況")
REQ_UNRESOLVABLE = ("分類", "アクター", "要件", "優先度", "状態")
AC_COLUMNS = ("条件ID", "対象要件ID", "区分", "前提条件", "操作・契機", "期待結果", "検証方法")
AC_UNRESOLVABLE = ("区分", "前提条件", "操作・契機", "期待結果", "検証方法")
QUESTION_COLUMNS = ("確認番号", "確認すること", "関連ID", "確認先", "期限", "状態")

PRIORITIES = ("必須", "推奨", "任意")
REQ_STATES = ("有効", "廃止")
AC_TYPES = ("正常系", "異常系", "境界値")
VERIFICATION_METHODS = ("自動テスト", "統合テスト", "負荷試験", "手動確認")

FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")
HEADING = re.compile(r"^(#{1,6})[ \t]+(.*)$")
NUMBERING = re.compile(r"^[0-9]+(?:\.[0-9]+)*[.．、]?[ \t]*")
SEPARATOR_CELL = re.compile(r"^:?-+:?$")
QUOTE = re.compile(r"^ {0,3}>")
LIST_MARKER = re.compile(r"^[ \t]*(?:[-*+]|[0-9]+[.)])[ \t]+")
DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")

REQ_ID = re.compile(r"REQ-([0-9]{3})")
AC_ID = re.compile(r"AC-([0-9]{3})-([0-9]{2})")
REQ_TOKEN = re.compile(r"(?<![A-Za-z0-9_-])REQ-[A-Za-z0-9_-]*")
AC_TOKEN = re.compile(r"(?<![A-Za-z0-9_-])AC-[A-Za-z0-9_-]*")
QUESTION_ID = re.compile(r"Q-[0-9]{3}")
ANY_ID = re.compile(r"(?:REQ|AC|NFR-[A-Z]{3}|ADR|API|Q)-[0-9]{3,4}(?:-[0-9]{2})?")
UNRESOLVED = re.compile(r"未確認[ \u3000]*[(（](Q-[0-9]{3})[)）]")
AGREED = re.compile(r"合意済み[ \u3000]*[(（]([^()（）]*)[)）](.*)$")
NOT_AGREED = re.compile(r"(?:協議中|未確認)(?:[ \u3000]*[(（][^()（）]*[)）]|[。、，,:：/／][ \u3000]*\S.*)?")
NOT_APPLICABLE = re.compile(r"^(?:[-*+][ \t]+)?(?:該当なし|該当無し|適用外)[ \u3000]*[:：][ \u3000]*(.*)$")
BARE_NOT_APPLICABLE = re.compile(r"^(?:[-*+][ \t]+)?(?:該当なし|該当無し|適用外|特になし|なし|無し)[。.]?$")
NO_TERMS = re.compile(r"^(?:[-*+][ \t]+)?追加の用語定義[ \u3000]*[:：][ \u3000]*(.*)$")

# 値を書いていないとみなすセルの全文
BLANK = re.compile(
    r"[-ー—–―/／?？…・]*|なし|無し|未定|未設定|未記入|未確定|調整中|確認中|検討中|保留"
    r"|要確認|要検討|要調整|[nN]/?[aA]|別途(?:協議|検討|定める|調整)(?:する)?"
)
BLANK_ALLOW_NONE = re.compile(
    r"[-ー—–―/／?？…・]*|未定|未設定|未記入|未確定|調整中|確認中|検討中|保留"
    r"|要確認|要検討|要調整|[nN]/?[aA]|別途(?:協議|検討|定める|調整)(?:する)?"
)

# 未記入の印。Skill は単独でコピーして使うため、共通化しない
JAPANESE = "\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff々〆"
HTML_TAGS = (
    "a|abbr|b|blockquote|br|caption|cite|code|dd|del|details|div|dl|dt|em|figcaption|figure"
    "|h[1-6]|hr|i|img|ins|kbd|li|mark|ol|p|picture|pre|q|s|samp|section|small|span|strong"
    "|sub|summary|sup|table|tbody|td|th|thead|tr|u|ul|var|wbr"
)
NUMBER_WITH_UNIT = r"[0-9]+(?:\.[0-9]+)?[ \t]?(?:%|％|秒|分|時間|件|ms|ミリ秒|台|回|日|文字|人|名|円)"
NOT_IN_PLACEHOLDER = r"<>\n=/$&\"'`|\\"

PLACEHOLDER = re.compile(
    r"(?<![A-Za-z])(?:TODO|TBD|FIXME|XXX)(?![A-Za-z])"
    r"|要記入|○○|〇〇|●●|××"
    r"|\{\{[^{}]*\}\}"
    # <req-id>、<SERVICE_NAME> のような英字の印。ヒアドキュメント、型の引数、HTML 要素は除く
    rf"|(?<![A-Za-z0-9<])<(?!(?i:{HTML_TAGS})(?:[ \t>]|/>))"
    r"(?:[a-z][a-z0-9]*(?:[_-][a-z0-9]+)*|[A-Za-z][A-Za-z0-9]*(?:[_-][A-Za-z0-9]+)+)>"
    # <システム名> のような日本語を含む印。不等号の組・矢印・ジェネリクス型引数は除く
    rf"|(?<![A-Za-z0-9_<])<(?!{NUMBER_WITH_UNIT})(?=[^{NOT_IN_PLACEHOLDER}]*[{JAPANESE}])"
    rf"[^\s!\-{NOT_IN_PLACEHOLDER}][^{NOT_IN_PLACEHOLDER}]{{0,58}}(?<![\s\-])>"
    r"|＜[^\s＜＞、。,]{1,30}＞"
)

VAGUE = re.compile(
    # 「三十分に」「数十分に」は時間の長さなので除く
    r"(?<![不一二三四五六七八九十百数])十分(?:に|な|である|とする)"
    r"|高速(?:に|な|で|化)|素早く|すばやく|速く|早めに"
    r"|速やか(?:に|な)?|迅速(?:に|な)?|早急(?:に|な)?|早期に|即座(?:に)?|即時に|直ちに|遅滞なく"
    r"|(?<!不)適切(?:に|な)|適宜|適時|随時|定期的(?:に|な)?"
    r"|可能な(?:限り|範囲)|できる(?:だけ|限り)|なるべく|極力|必要に応じ(?:て)?"
    r"|円滑(?:に|な)?|柔軟(?:に|な|性)?|快適(?:に|な)?|スムーズ(?:に|な)?|ストレスなく|使いやす(?:い|く|さ)"
    r"|安定(?:して|した|的)|堅牢(?:に|な)?|問題(?:なく|ない|のない)"
    r"|大量(?:の|に)|多数(?:の|が)|短時間|長時間|概ね|おおむね"
    r"|高い(?:可用性|信頼性|性能|安全性|セキュリティ|拡張性|保守性)"
)

CALENDAR_DATE = re.compile(
    r"[0-9]{4}[-/][0-9]{1,2}[-/][0-9]{1,2}|[0-9]{4}年(?:[0-9]{1,2}月)?(?:[0-9]{1,2}日)?"
)
MEASURE = re.compile(
    r"[0-9０-９][0-9０-９,.]*[ \t]*(?:[千万億兆][ \t]*)?"
    r"(?:%|％|ミリ秒|ms|秒|分|時間|営業日|日|週|[かヶカケ]月|年|件|回|人|名|台|円|版|世代|倍|拠点"
    r"|文字|桁|行|ページ|画面|項目|バイト|byte|bytes"
    r"|リクエスト|req|トランザクション|クエリ|セッション|コア|v?CPU"
    r"|[KMGTP]i?B|[KMGT]bps|km|rps|tps|qps|RPS|TPS|QPS|IOPS|以上|以下|以内|未満)"
    r"|[0-9]{1,2}:[0-9]{2}"
)
INLINE_CODE = re.compile(r"`[^`]*`")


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


def section_title(raw):
    title = NUMBERING.sub("", heading_text(raw)).strip()
    return re.sub(r"[ \u3000]*[/／][ \u3000]*", "・", title)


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
    cleaned = CALENDAR_DATE.sub("", ANY_ID.sub("", text))
    return MEASURE.search(cleaned) is not None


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
        self.headings = []          # (行の添字, 階層, 題)
        self.problems = []          # (行の添字か None, 文言)
        self.unresolved = []        # (行の添字, 種別, ID, 列, 確認番号, 親要件IDかNone)
        self.actors = {}            # アクター名 → 最初の行の添字
        self.actor_has_placeholder = False
        self.requirements = {}      # 要件ID → {"line": int, "state": str, "agreed": bool}
        self.req_has_placeholder = False
        self.acceptances = {}       # 条件ID → 最初の行の添字
        self.ac_by_req = {}         # 要件ID → [条件ID, ...]
        self.checked_rows = set()
        self.separator_rows = set()
        self.checked_separators = set()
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
        """必須の7章を {題: (見出しの行の添字, 章の終わりの添字)} で返す。欠落・重複・順序違いを検査する。"""
        found = {}
        for k, (start, level, title) in enumerate(self.headings):
            if level != 2 or title not in REQUIRED_SECTIONS:
                continue
            if title in found:
                self.ng(start, f"必須の章「{title}」が2回あります。1つにまとめる")
                continue
            end = next((j for j, lv, _ in self.headings[k + 1:] if lv <= 2), len(self.lines))
            found[title] = (start, end)
        for title in REQUIRED_SECTIONS:
            if title not in found:
                self.ng(None, f"必須の章「{title}」がありません")
        present = [title for title in REQUIRED_SECTIONS if title in found]
        if sorted(present, key=lambda t: found[t][0]) != present:
            self.ng(None, "必須の章の順が違います。" + "、".join(REQUIRED_SECTIONS) + "の順に並べる")
        return found

    def tables(self, start, end):
        """範囲の中の表を [(見出しの行の添字, 見出しのセル, [(行の添字, セル)], 区切り行があるか)] で返す。"""
        result = []
        rows = []
        for i in range(start, end + 1):
            if i < end and not self.in_code[i] and self.lines[i].strip().startswith("|"):
                rows.append((i, cells(self.lines[i])))
                continue
            if rows:
                line, header = rows[0]
                rest = rows[1:]
                headed = bool(rest) and bool(rest[0][1]) and all(SEPARATOR_CELL.match(c) for c in rest[0][1])
                if headed:
                    sep_line, sep_cells = rest[0]
                    self.separator_rows.add(sep_line)
                    if sep_line not in self.checked_separators:
                        self.checked_separators.add(sep_line)
                        if len(sep_cells) != len(header):
                            self.ng(
                                sep_line,
                                f"表の区切り行の列数 ({len(sep_cells)}) が見出しの列数 ({len(header)}) と一致していません",
                            )
                    body = rest[1:]
                else:
                    body = rest
                result.append((line, header, body, headed))
                rows = []
        return result

    def mark_checked(self, line, body):
        self.checked_rows.add(line)
        for i, _ in body:
            self.checked_rows.add(i)

    def prose_lines(self, start, end):
        """表・コード・見出し・引用・空行を除いた本文の行添字を返す。"""
        result = []
        for i in range(start + 1, end):
            s = self.lines[i].strip()
            if self.in_code[i] or not s or s.startswith("|") or HEADING.match(self.lines[i]) or QUOTE.match(self.lines[i]):
                continue
            result.append(i)
        return result

    def check_table_common(self, label, required_cols, line, header, body, headed):
        """表の見出し区切り、必須列、空表、余分なセルを検査し、連結用の行辞書一覧を返す。"""
        self.mark_checked(line, body)
        if not headed:
            self.ng(line, f"{label}の表に見出しと区切りの行 (|---|) がありません")
            return [], set(required_cols)
        missing = [c for c in required_cols if c not in header]
        if missing:
            self.ng(line, f"{label}の表に必須の列{joined(missing)}がありません")
        if not body:
            self.ng(line, f"{label}の表に行がありません")
        parsed = []
        for i, values in body:
            if len(values) > len(header):
                self.ng(i, "表のセルが見出しより多くあります。セルの中の | は \\| と書く")
            row = {c: "" for c in required_cols if c in header}
            row.update(zip(header, values))
            parsed.append((i, row))
        return parsed, set(missing)

    def check_vague_cell(self, i, subject_label, column, value, context=None):
        target = value if context is None else context
        if not has_measure(target):
            for word in vague_words(value):
                self.ng(i, f"{subject_label}の「{column}」に数値を伴わない曖昧な表現「{word}」があります")

    def check_metadata(self):
        end = next((i for i, level, _ in self.headings if level == 2), len(self.lines))
        table = next((t for t in self.tables(0, end) if "項目" in t[1] and "内容" in t[1]), None)
        if table is None:
            self.ng(None, f"先頭に「項目」と「内容」の列の表がありません。{joined(METADATA_FIELDS)}を書く")
            return
        line, header, body, headed = table
        self.mark_checked(line, body)
        if not headed:
            self.ng(line, "先頭の表に見出しと区切りの行 (|---|) がありません")
            return
        fields = {}
        for i, values in body:
            if len(values) > len(header):
                self.ng(i, "表のセルが見出しより多くあります。セルの中の | は \\| と書く")
            row = dict(zip(header, values))
            fields[row.get("項目", "")] = (i, row.get("内容", ""))
            content = row.get("内容", "")
            if content and not is_blank(content) and not PLACEHOLDER.search(content):
                self.check_vague_cell(i, f"先頭の表の「{row.get('項目', '内容')}」", "内容", content)
        for name in METADATA_FIELDS:
            if name not in fields:
                self.ng(line, f"先頭の表に「{name}」がありません")
                continue
            i, value = fields[name]
            if is_blank(value):
                self.ng(i, f"先頭の表の「{name}」が未記入です")
            elif name == "最終更新日" and not PLACEHOLDER.search(value) and not valid_date(value):
                self.ng(i, f"最終更新日「{value}」が YYYY-MM-DD の形式の実在する日付ではありません")

    def check_scope(self, start, end):
        prose = self.prose_lines(start, end)
        if not prose:
            self.ng(start, "章「目的とスコープ」に目的の文がありません")
        elif all(is_blank(LIST_MARKER.sub("", self.lines[i]).strip()) for i in prose):
            self.ng(prose[0], "章「目的とスコープ」の目的の文が未記入です")

        scope_tables = [t for t in self.tables(start + 1, end) if any(c in t[1] for c in SCOPE_COLUMNS)]
        if not scope_tables:
            self.ng(start, f"章「目的とスコープ」に{joined(SCOPE_COLUMNS)}の列を持つ対象・対象外の表がありません")
            return

        seen_kinds = set()
        first_line = scope_tables[0][0]
        has_kind_col = False
        for line, header, body, headed in scope_tables:
            rows, missing = self.check_table_common("目的とスコープ", SCOPE_COLUMNS, line, header, body, headed)
            if "区分" not in missing:
                has_kind_col = True
            for i, row in rows:
                for col in SCOPE_COLUMNS:
                    if col in missing:
                        continue
                    val = row[col]
                    if is_blank(val):
                        self.ng(i, f"目的とスコープの表の「{col}」が未記入です")
                    elif PLACEHOLDER.search(val):
                        continue
                    elif col == "区分":
                        if val not in SCOPE_KINDS:
                            self.ng(i, f"目的とスコープの区分「{val}」が{joined(SCOPE_KINDS)}のどれでもありません")
                        else:
                            seen_kinds.add(val)
                    else:
                        self.check_vague_cell(i, "目的とスコープの表", col, val)

        if has_kind_col and any(b for _, _, b, _ in scope_tables):
            for kind in SCOPE_KINDS:
                if kind not in seen_kinds:
                    self.ng(first_line, f"目的とスコープの表の「区分」に「{kind}」の行がありません")

    def check_actors_and_terms(self, start, end):
        all_tables = self.tables(start + 1, end)
        actor_tables = [t for t in all_tables if any(c in t[1] for c in ACTOR_COLUMNS)]
        term_tables = [t for t in all_tables if t not in actor_tables]

        if not actor_tables:
            self.ng(start, f"章「アクターと用語定義」に{joined(ACTOR_COLUMNS)}の列を持つアクターの表がありません")
        for line, header, body, headed in actor_tables:
            rows, missing = self.check_table_common("アクター", ACTOR_COLUMNS, line, header, body, headed)
            for i, row in rows:
                actor = row.get("アクター", "")
                if "アクター" not in missing:
                    if is_blank(actor):
                        self.ng(i, "アクターの表の「アクター」が未記入です")
                    elif PLACEHOLDER.search(actor):
                        self.actor_has_placeholder = True
                    elif actor in self.actors:
                        self.ng(i, f"アクター「{actor}」が重複しています (最初は{self.actors[actor] + 1}行目)")
                    else:
                        self.actors[actor] = i
                if "役割と権限の概要" not in missing:
                    desc = row.get("役割と権限の概要", "")
                    if is_blank(desc):
                        self.ng(i, f"アクター「{actor or '未記入'}」の「役割と権限の概要」が未記入です")
                    elif not PLACEHOLDER.search(desc):
                        self.check_vague_cell(i, f"アクター「{actor}」", "役割と権限の概要", desc)

        no_terms_found = False
        for i in self.prose_lines(start, end):
            m = NO_TERMS.match(self.lines[i].strip())
            if m:
                no_terms_found = True
                reason = m.group(1).strip().rstrip("。.")
                if not reason or BLANK_ALLOW_NONE.fullmatch(reason):
                    self.ng(i, "追加の用語定義が未記入です。用語が無いときは「追加の用語定義: なし」と書く")

        if not term_tables and not no_terms_found:
            self.ng(start, "章「アクターと用語定義」に用語の表がありません。"
                           "追加の用語が無いときは「追加の用語定義: なし」と書く")
        for line, header, body, headed in term_tables:
            effective_cols = ("用語", "説明") if "説明" in header and "定義" not in header else TERM_COLUMNS
            rows, missing = self.check_table_common("用語定義", effective_cols, line, header, body, headed)
            for i, row in rows:
                for col in effective_cols:
                    if col in missing:
                        continue
                    val = row[col]
                    if is_blank(val):
                        self.ng(i, f"用語定義の表の「{col}」が未記入です")
                    elif not PLACEHOLDER.search(val):
                        self.check_vague_cell(i, "用語定義の表", col, val)

    def check_requirements(self, start, end):
        req_tables = [t for t in self.tables(start + 1, end) if any(c in t[1] for c in REQ_COLUMNS)]
        if not req_tables:
            self.ng(start, f"章「機能要件一覧」に{joined(REQ_COLUMNS)}の列を持つ機能要件の表がありません")
            return
        for line, header, body, headed in req_tables:
            rows, missing = self.check_table_common("機能要件一覧", REQ_COLUMNS, line, header, body, headed)
            for i, row in rows:
                self.check_requirement_row(i, row, missing)

    def check_requirement_row(self, i, row, missing):
        rid = row.get("要件ID", "")
        label = f"要件「{rid}」" if rid and not is_blank(rid) else "要件"
        if "要件ID" not in missing:
            if is_blank(rid):
                self.ng(i, "要件ID が未記入です")
            elif PLACEHOLDER.search(rid):
                self.req_has_placeholder = True
            else:
                if not REQ_ID.fullmatch(rid):
                    self.ng(i, f"要件ID「{rid}」が REQ-001 の形式ではありません")
                if rid in self.requirements:
                    self.ng(i, f"要件ID「{rid}」が重複しています (最初は{self.requirements[rid]['line'] + 1}行目)")
                else:
                    self.requirements[rid] = {"line": i, "state": row.get("状態", ""), "agreed": False}

        state = row.get("状態", "")
        is_deprecated = state == "廃止"
        open_columns = []
        for column in REQ_COLUMNS[1:]:
            if column in missing:
                continue
            value = row[column]
            m = UNRESOLVED.fullmatch(value)
            if column in REQ_UNRESOLVABLE and m:
                open_columns.append(column)
                self.unresolved.append((i, "要件", rid, column, m.group(1), rid))
            elif is_blank(value):
                self.ng(i, f"{label}の「{column}」が未記入です")
            elif column in REQ_UNRESOLVABLE and value.startswith("未確認"):
                self.ng(i, f"{label}の「{column}」に確認番号がありません。"
                           "「未確認 (Q-001)」の形で書き、未確認事項の表に載せる")
            elif PLACEHOLDER.search(value):
                continue
            elif column == "アクター":
                actors = [a.strip() for a in re.split(r"[、,，/／]", value) if a.strip()]
                if not actors:
                    self.ng(i, f"{label}の「アクター」が未記入です")
                elif self.actors and not self.actor_has_placeholder:
                    for actor in actors:
                        if actor not in self.actors:
                            self.ng(i, f"{label}のアクター「{actor}」が章「アクターと用語定義」の表に定義されていません")
            elif column == "優先度":
                if value not in PRIORITIES:
                    self.ng(i, f"{label}の優先度「{value}」が{joined(PRIORITIES)}のどれでもありません")
            elif column == "状態":
                if value not in REQ_STATES:
                    self.ng(i, f"{label}の状態「{value}」が{joined(REQ_STATES)}のどれでもありません")
            elif column == "合意状況":
                agreed = self.check_agreement(i, label, value, open_columns, is_deprecated=is_deprecated)
                if rid in self.requirements and self.requirements[rid]["line"] == i:
                    self.requirements[rid]["agreed"] = agreed
            else:
                self.check_vague_cell(i, label, column, value)

    def check_agreement(self, i, label, value, open_columns, is_deprecated=False):
        del is_deprecated
        m = AGREED.fullmatch(value)
        if m:
            inner = m.group(1).strip()
            raw_tail = m.group(2)
            date_part = inner[:10] if len(inner) >= 10 else inner
            sep_chars = " \u3000、，,。.:：;；/／-ー—―"
            inner_ok = (
                len(inner) == 10
                or (len(inner) > 10 and inner[10] in sep_chars and bool(inner[10:].lstrip(sep_chars)))
            )
            tail_stripped = raw_tail.strip()
            tail_ok = (
                raw_tail == ""
                or tail_stripped in ("。", ".")
                or (raw_tail[0] in (sep_chars + "(（") and bool(raw_tail.strip(sep_chars)))
            )
            if valid_date(date_part) and inner_ok and tail_ok:
                if open_columns:
                    self.ng(i, f"{label}は{joined(open_columns)}が未確認なのに、合意済みになっています")
                return True
        if not NOT_AGREED.fullmatch(value):
            self.ng(i, f"{label}の合意状況「{value}」が「合意済み (YYYY-MM-DD)」、「協議中」、「未確認」のどれでもありません")
        return False

    def check_acceptances(self, start, end, req_section_present):
        ac_tables = [t for t in self.tables(start + 1, end) if any(c in t[1] for c in AC_COLUMNS)]
        if not ac_tables:
            self.ng(start, f"章「受け入れ条件」に{joined(AC_COLUMNS)}の列を持つ受け入れ条件の表がありません")
            return
        for line, header, body, headed in ac_tables:
            rows, missing = self.check_table_common("受け入れ条件", AC_COLUMNS, line, header, body, headed)
            for i, row in rows:
                self.check_acceptance_row(i, row, missing, req_section_present)

    def check_acceptance_row(self, i, row, missing, req_section_present):
        acid = row.get("条件ID", "")
        label = f"受け入れ条件「{acid}」" if acid and not is_blank(acid) else "受け入れ条件"
        ac_match = None
        if "条件ID" not in missing:
            if is_blank(acid):
                self.ng(i, "条件ID が未記入です")
            elif not PLACEHOLDER.search(acid):
                ac_match = AC_ID.fullmatch(acid)
                if not ac_match:
                    self.ng(i, f"条件ID「{acid}」が AC-001-01 の形式ではありません")
                if acid in self.acceptances:
                    self.ng(i, f"条件ID「{acid}」が重複しています (最初は{self.acceptances[acid] + 1}行目)")
                else:
                    self.acceptances[acid] = i

        target_rid = row.get("対象要件ID", "")
        if "対象要件ID" not in missing:
            if is_blank(target_rid):
                self.ng(i, f"{label}の「対象要件ID」が未記入です")
            elif not PLACEHOLDER.search(target_rid):
                req_match = REQ_ID.fullmatch(target_rid)
                if not req_match:
                    self.ng(i, f"{label}の対象要件ID「{target_rid}」が REQ-001 の形式ではありません")
                else:
                    if ac_match and ac_match.group(1) != req_match.group(1):
                        self.ng(i, f"条件ID「{acid}」の番号 ({ac_match.group(1)}) と対象要件ID「{target_rid}」が一致していません")
                    if req_section_present and not self.req_has_placeholder and target_rid not in self.requirements:
                        self.ng(i, f"{label}の対象要件ID「{target_rid}」が機能要件一覧にありません")
                    self.ac_by_req.setdefault(target_rid, []).append(acid)

        for column in AC_COLUMNS[2:]:
            if column in missing:
                continue
            value = row[column]
            m = UNRESOLVED.fullmatch(value)
            if column in AC_UNRESOLVABLE and m:
                self.unresolved.append((i, "受け入れ条件", acid, column, m.group(1), target_rid))
            elif is_blank(value):
                self.ng(i, f"{label}の「{column}」が未記入です")
            elif column in AC_UNRESOLVABLE and value.startswith("未確認"):
                self.ng(i, f"{label}の「{column}」に確認番号がありません。"
                           "「未確認 (Q-001)」の形で書き、未確認事項の表に載せる")
            elif PLACEHOLDER.search(value):
                continue
            elif column == "区分":
                if value not in AC_TYPES:
                    self.ng(i, f"{label}の区分「{value}」が{joined(AC_TYPES)}のどれでもありません")
            elif column == "検証方法":
                if not any(method in value for method in VERIFICATION_METHODS):
                    self.ng(i, f"{label}の検証方法「{value}」に{joined(VERIFICATION_METHODS)}のどれも含まれていません")
                self.check_vague_cell(i, label, column, value)
            else:
                self.check_vague_cell(i, label, column, value)

    def check_coverage(self):
        for rid, info in self.requirements.items():
            if info["state"] == "有効" and not self.ac_by_req.get(rid):
                self.ng(info["line"], f"有効な機能要件「{rid}」に対する受け入れ条件が1件もありません")

    def check_supplemental(self, title, start, end):
        section_tables = self.tables(start + 1, end)
        prose = self.prose_lines(start, end)
        if not section_tables and not prose:
            self.ng(start, f"章「{title}」に内容がありません。該当しないときは「該当なし: 理由」と書く")
            return

        for i in prose:
            s = self.lines[i].strip()
            m = NOT_APPLICABLE.match(s)
            if m:
                if is_blank(m.group(1)):
                    self.ng(i, f"章「{title}」の該当なしの理由が未記入です。「該当なし: 理由」の形で書く")
                continue
            if BARE_NOT_APPLICABLE.match(s):
                self.ng(i, f"章「{title}」を該当なしにするときは「該当なし: 理由」の形で理由を書いてください")
                continue
            cleaned = LIST_MARKER.sub("", s).strip()
            if is_blank(cleaned):
                self.ng(i, f"章「{title}」の内容が未記入です")

        for line, header, body, headed in section_tables:
            self.mark_checked(line, body)
            if not headed:
                self.ng(line, f"章「{title}」の表に見出しと区切りの行 (|---|) がありません")
                continue
            if not body:
                self.ng(line, f"章「{title}」の表に行がありません")
            for i, values in body:
                if len(values) > len(header):
                    self.ng(i, "表のセルが見出しより多くあります。セルの中の | は \\| と書く")
                for col_idx, col_name in enumerate(header):
                    val = values[col_idx] if col_idx < len(values) else ""
                    m = UNRESOLVED.fullmatch(val)
                    if m:
                        self.unresolved.append((i, f"章「{title}」", col_name, col_name, m.group(1), None))
                    elif is_blank(val):
                        self.ng(i, f"章「{title}」の表の「{col_name}」が未記入です")
                    elif not PLACEHOLDER.search(val):
                        self.check_vague_cell(i, f"章「{title}」の表", col_name, val)

    def check_questions(self, section, req_section_present, ac_section_present):
        """未確認事項の表を読み、「未確認 (Q-001)」との対応と合意状況の矛盾を確かめる。"""
        questions = {}  # 確認番号 → 状態
        if section is not None:
            start, end = section
            q_tables = [t for t in self.tables(start + 1, end) if any(c in t[1] for c in QUESTION_COLUMNS)]
            none = any(
                re.fullmatch(r"(?:[-*+][ \t]+)?なし[。.]?", self.lines[i].strip())
                for i in self.prose_lines(start, end)
            )
            if not none and not any(body for _, _, body, _ in q_tables):
                self.ng(start, "未確認事項の表に行がありません。未確認事項が無いときは「なし」と書く")
            for line, header, body, headed in q_tables:
                rows, missing = self.check_table_common("未確認事項", QUESTION_COLUMNS, line, header, body, headed)
                for i, row in rows:
                    self.check_question_row(i, row, missing, questions, req_section_present, ac_section_present)

        reported_parent_agreed = set()
        for i, kind_label, item_id, column, number, parent_rid in self.unresolved:
            if number not in questions:
                self.ng(i, f"{kind_label}「{item_id}」の「{column}」の確認番号「{number}」が未確認事項の表にありません")
            elif questions[number].startswith("解決済み"):
                self.ng(i, f"確認番号「{number}」は解決済みなのに、{kind_label}「{item_id}」の「{column}」が未確認のままです")
            if (kind_label == "受け入れ条件" and parent_rid in self.requirements
                    and self.requirements[parent_rid]["agreed"]
                    and (parent_rid, item_id, column) not in reported_parent_agreed):
                reported_parent_agreed.add((parent_rid, item_id, column))
                req_line = self.requirements[parent_rid]["line"]
                self.ng(req_line, f"要件「{parent_rid}」は受け入れ条件「{item_id}」の「{column}」が未確認なのに、合意済みになっています")

    def check_question_row(self, i, row, missing, questions, req_section_present, ac_section_present):
        number = row.get("確認番号", "")
        if "確認番号" not in missing:
            if is_blank(number):
                self.ng(i, "未確認事項の「確認番号」が未記入です")
            elif not PLACEHOLDER.search(number):
                if not QUESTION_ID.fullmatch(number):
                    self.ng(i, f"確認番号「{number}」が Q-001 の形式ではありません")
                if number in questions:
                    self.ng(i, f"確認番号「{number}」が重複しています")
        questions[number] = row.get("状態", "")

        label = f"確認番号「{number}」" if number and not is_blank(number) else "未確認事項"
        for column in QUESTION_COLUMNS[1:]:
            if column in missing:
                continue
            value = row[column]
            if column == "関連ID":
                if not value or BLANK_ALLOW_NONE.fullmatch(value):
                    self.ng(i, f"{label}の「関連ID」が未記入です。無いときは「なし」と書く")
                elif value != "なし" and not PLACEHOLDER.search(value):
                    req_tokens = REQ_TOKEN.findall(value)
                    ac_tokens = AC_TOKEN.findall(value)
                    if not req_tokens and not ac_tokens:
                        self.ng(i, f"{label}の関連ID「{value}」に REQ-001 または AC-001-01 の形式の ID がありません。"
                                   "無いときは「なし」と書く")
                    reqs = []
                    for tok in req_tokens:
                        if not REQ_ID.fullmatch(tok):
                            self.ng(i, f"{label}の関連ID「{tok}」が REQ-001 の形式ではありません")
                        else:
                            reqs.append(tok)
                    acs = []
                    for tok in ac_tokens:
                        if not AC_ID.fullmatch(tok):
                            self.ng(i, f"{label}の関連ID「{tok}」が AC-001-01 の形式ではありません")
                        else:
                            acs.append(tok)
                    if req_section_present and not self.req_has_placeholder:
                        for rid in reqs:
                            if rid not in self.requirements:
                                self.ng(i, f"{label}の関連ID「{rid}」が機能要件一覧にありません")
                    if ac_section_present and self.acceptances:
                        for acid in acs:
                            if acid not in self.acceptances:
                                self.ng(i, f"{label}の関連ID「{acid}」が受け入れ条件の表にありません")
            elif is_blank(value):
                self.ng(i, f"{label}の「{column}」が未記入です")
            elif PLACEHOLDER.search(value):
                continue
            elif column == "期限" and not valid_date(value):
                self.ng(i, f"{label}の期限「{value}」が YYYY-MM-DD の形式の実在する日付ではありません")
            elif column == "状態" and not value.startswith(("未解決", "解決済み")):
                self.ng(i, f"{label}の状態「{value}」が「未解決」か「解決済み」で始まっていません")

    def check_wording(self, question_section):
        quoted_before = False
        for i, line in enumerate(self.lines):
            for m in PLACEHOLDER.finditer(line):
                self.ng(i, f"未記入の印「{m.group(0)}」が残っています")
            quoted = not self.in_code[i] and QUOTE.match(line) is not None
            if quoted and not quoted_before:
                self.ng(i, "テンプレートの書き方の説明 (行頭が「>」の引用) が残っています。消す")
            quoted_before = quoted
            if (quoted or self.in_code[i] or HEADING.match(line)
                    or i in self.checked_rows or i in self.separator_rows):
                continue
            # 未確認事項には、聞き取った曖昧な言葉をそのまま記録できるようにする
            if question_section and question_section[0] <= i < question_section[1]:
                continue
            s = line.strip()
            if not s:
                continue
            for part in cells(s) if s.startswith("|") else s.split("。"):
                if not has_measure(part):
                    for word in vague_words(part):
                        self.ng(i, f"数値を伴わない曖昧な表現「{word}」があります")

    def run(self):
        found = self.sections()
        self.check_metadata()
        if "目的とスコープ" in found:
            self.check_scope(*found["目的とスコープ"])
        if "アクターと用語定義" in found:
            self.check_actors_and_terms(*found["アクターと用語定義"])
        if "機能要件一覧" in found:
            self.check_requirements(*found["機能要件一覧"])
        if "受け入れ条件" in found:
            self.check_acceptances(*found["受け入れ条件"], "機能要件一覧" in found)
            if "機能要件一覧" in found:
                self.check_coverage()
        for title in ("画面・業務ルール補足", "非機能・外部制約への参照"):
            if title in found:
                self.check_supplemental(title, *found[title])
        self.check_questions(
            found.get("未確認事項"),
            "機能要件一覧" in found,
            "受け入れ条件" in found,
        )
        self.check_wording(found.get("未確認事項"))
        return sorted(self.problems, key=lambda p: -1 if p[0] is None else p[0])


def main(argv):
    if len(argv) != 2:
        print("使い方: req-check.py <定義書.md>", file=sys.stderr)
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
    for index, kind_label, item_id, column, number, _ in document.unresolved:
        print(f"[未確認] {index + 1}行目: {kind_label}「{item_id}」の「{column}」({number})")
    active_count = sum(1 for r in document.requirements.values() if r["state"] == "有効")
    print(
        f"機能要件: {len(document.requirements)}件 (有効: {active_count}件)、"
        f"受け入れ条件: {len(document.acceptances)}件、"
        f"未確認の欄: {len(document.unresolved)}件"
    )
    print(f"NG: {len(problems)}件")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
