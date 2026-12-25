#!/usr/bin/env python3
"""脅威モデリング報告書の抜け漏れと矛盾の機械検査。

Markdown の報告書を読み、次の違反を [NG] の行で出す。標準ライブラリだけで動き、
ネットワークには接続しない。報告書は書き換えない。

- 必須の7章が `##` の見出しで1回ずつ、決まった順にない。章の中身がない
- 必須の表と列がない。行がない。必須の列が空である
- ID の形式の誤りと重複 (資産 A、信頼境界 B、データフロー F、脅威 T、対策 M)
- 定義の表にない ID を、本文、表、図のどこかで参照している
- 対策も受容判断もない脅威、リスク評価か残存リスクの判断がない脅威
- STRIDE の6分類のうち、脅威も「該当なし」の説明もない分類
- リスクが「影響度 × 発生可能性」の判定と合わない。残存リスクが対策前より高い。
  「追加対策」と判断したのに、残っている対策がない
- 図 (Mermaid) がない。信頼境界かデータフローの ID が図にない
- 日付、担当、判断者の不備。TODO などの未記入の印、テンプレートの説明文の消し忘れ

検出できないことは SKILL.md の「検査スクリプト」の節に書く。

使い方: threat-model-check.py <報告書.md>
終了コード: 0 は違反なし、1 は違反あり、2 は引数の誤りか読めないファイル
"""
import re
import sys
from datetime import datetime

SCOPE = "対象範囲と前提"
ASSETS = "保護資産"
FLOWS = "信頼境界とデータフロー"
THREATS = "脅威一覧"
RISKS = "リスク評価"
MEASURES = "対策と担当・期限"
RESIDUAL = "残存リスクと受容判断"

REQUIRED = (SCOPE, ASSETS, FLOWS, THREATS, RISKS, MEASURES, RESIDUAL)

# 表の名前: (章, 必須の列)
TABLES = {
    "前提": (SCOPE, ("区分", "内容", "根拠・確認方法")),
    "保護資産": (ASSETS, ("ID", "資産", "守りたい性質", "保管場所")),
    "信頼境界": (FLOWS, ("ID", "境界", "信頼が変わる理由")),
    "データフロー": (FLOWS, ("ID", "送信元", "送信先", "データ", "越える境界")),
    "脅威一覧": (THREATS, ("ID", "分類", "対象", "脅威", "想定する影響")),
    "判定基準": (RISKS, ("点", "影響度の基準", "発生可能性の基準")),
    "リスク評価": (RISKS, ("脅威 ID", "影響度", "発生可能性", "リスク", "判定の理由")),
    "対策": (MEASURES, ("ID", "対象の脅威", "対策", "状態", "担当", "期限", "確認方法")),
    "残存リスク": (RESIDUAL, ("脅威 ID", "残存リスク", "判断", "判断者", "判断日", "理由", "見直し条件")),
}

# ID の接頭辞: 定義する表
DEFINITIONS = {"A": "保護資産", "B": "信頼境界", "F": "データフロー", "T": "脅威一覧", "M": "対策"}

METADATA_FIELDS = ("対象システム", "作成責任者", "最終更新日")
STRIDE = ("なりすまし", "改ざん", "否認", "情報漏えい", "サービス拒否", "権限昇格")
PREMISES = ("事実", "仮定", "未確認")
LEVELS = ("低", "中", "高")
POINTS = ("1", "2", "3")
STATES = ("実施済み", "対応中", "予定")
ACCEPT = "受容"
MORE = "追加対策"
DECISIONS = (ACCEPT, MORE)
NO_OWNER = ("未定", "不明", "なし", "-", "ー", "—")

# (表, 列, 使える値)
CHOICES = (
    ("前提", "区分", PREMISES),
    ("脅威一覧", "分類", STRIDE),
    ("リスク評価", "影響度", POINTS),
    ("リスク評価", "発生可能性", POINTS),
    ("リスク評価", "リスク", LEVELS),
    ("対策", "状態", STATES),
    ("残存リスク", "残存リスク", LEVELS),
    ("残存リスク", "判断", DECISIONS),
)
DATES = (("対策", "期限"), ("残存リスク", "判断日"))
OWNERS = (("対策", "担当"), ("残存リスク", "判断者"))

FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")
HEADING = re.compile(r"^(#{1,6})[ \t]+(.*?)[ \t]*#*[ \t]*$")
NUMBERING = re.compile(r"^[0-9]+(?:\.[0-9]+)*[.．、]?[ \t]*")
SEPARATOR_CELL = re.compile(r"^:?-+:?$")
CELL_DELIMITER = re.compile(r"(?<!\\)\|")
QUOTE = re.compile(r"^ {0,3}>[ \t]?")
DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
ID_SEPARATOR = re.compile(r"[、,，\s]+")
ID_IN_TEXT = re.compile(r"(?<![A-Za-z0-9_-])([ABFTM])-([0-9]+)(?![A-Za-z0-9_-])")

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


def cells(row):
    """表の行をセルの一覧にする。`\\|` は列の区切りでなく、セルの中の | として扱う。"""
    s = row.strip()
    if s.startswith("|"):
        s = s[1:]
    if s.endswith("|") and not s.endswith("\\|"):
        s = s[:-1]
    return [c.strip().replace("\\|", "|") for c in CELL_DELIMITER.split(s)]


def plain(value):
    """セルの値から、太字とインラインコードの記号を外す。"""
    return value.strip("`* \t")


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


def risk_level(impact, likelihood):
    """影響度と発生可能性 (1 から 3) の積を、6 以上は高、3 と 4 は中、2 以下は低とする。"""
    score = impact * likelihood
    return "高" if score >= 6 else "中" if score >= 3 else "低"


def fillable(value):
    """値の中身を検査できるか。空と未記入の印は、別の違反として1回だけ出す。"""
    return bool(value) and not PLACEHOLDER.search(value)


class Report:
    def __init__(self, path):
        with open(path, encoding="utf-8-sig") as f:
            self.lines = f.read().split("\n")
        self.in_code = []
        self.headings = []  # (行の添字, 階層, 番号を除いた題)
        self.diagrams = []  # (開始行の添字, 中身)
        self.problems = []  # (行の添字か None, 文言)
        self.rows = {}  # 表の名前: [(行の添字, {列: 値})]。必須の列がそろう表がなければキーがない
        self.defined = {}  # ID の接頭辞: {ID: 行の添字}。定義の表がなければキーがない
        self._scan()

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
                    self.headings.append((i, len(h.group(1)), NUMBERING.sub("", h.group(2)).strip()))
            else:
                self.in_code.append(True)
                if (m and m.group(1)[0] == fence[0] and len(m.group(1)) >= len(fence)
                        and not m.group(2).strip()):
                    if info == "mermaid":
                        self.diagrams.append((start, "\n".join(self.lines[start + 1:i])))
                    fence = None
        if fence is not None:
            self.ng(start, "コードブロックが閉じていません")

    def ng(self, index, message):
        self.problems.append((index, message))

    # ---- 章 ----

    def check_structure(self):
        found = {}
        for k, (i, level, title) in enumerate(self.headings):
            if level != 2 or title not in REQUIRED:
                continue
            end = next((j for j, lv, _ in self.headings[k + 1:] if lv <= 2), len(self.lines))
            if title in found:
                self.ng(i, f"必須の章「{title}」が2回あります。1つにまとめる")
            else:
                found[title] = (i, end)
        for name in REQUIRED:
            if name not in found:
                self.ng(None, f"必須の章「{name}」がありません")
        present = [name for name in REQUIRED if name in found]
        if sorted(present, key=lambda name: found[name][0]) != present:
            self.ng(None, "必須の章の順が違います。" + "、".join(REQUIRED) + "の順に並べる")
        for title, (start, end) in found.items():
            if not self.has_content(start, end):
                self.ng(start, f"章「{title}」の中身がありません")
        return {title: span for title, span in found.items() if self.has_content(*span)}

    def has_content(self, start, end):
        for i in range(start + 1, end):
            s = self.lines[i].strip()
            if s and (self.in_code[i] or not (HEADING.match(s) or QUOTE.match(self.lines[i]))):
                return True
        return False

    # ---- 表 ----

    def tables(self, start, end):
        """範囲の中の表を [(見出しの行の添字, 見出しのセル, [(行の添字, セル)])] で返す。"""
        groups = [[]]
        for i in range(start + 1, end):
            if not self.in_code[i] and self.lines[i].strip().startswith("|"):
                groups[-1].append((i, cells(self.lines[i])))
            elif groups[-1]:
                groups.append([])
        result = []
        for rows in groups:
            if not rows:
                continue
            body = rows[1:]
            if body and all(SEPARATOR_CELL.match(c) for c in body[0][1]):
                body = body[1:]
            result.append((rows[0][0], rows[0][1], body))
        return result

    def read_tables(self, found):
        """必須の表を読む。同じ種類の表が章の中に複数あれば、まとめて1つの表として扱う。"""
        for name, (chapter, columns) in TABLES.items():
            if chapter not in found:
                continue
            start, end = found[chapter]
            tables = self.tables(start, end)
            complete = [t for t in tables if set(columns) <= set(t[1])]
            if not complete:
                self.report_missing_table(name, chapter, columns, start, tables)
                continue
            rows = []
            for _, header, body in complete:
                for i, row in body:
                    if len(row) > len(header):
                        self.ng(i, f"{name}の表の行の列が、見出しより多くあります。セルの中の | は \\| と書く")
                    padded = row + [""] * (len(header) - len(row))
                    rows.append((i, {c: plain(v) for c, v in zip(header, padded)}))
            if not rows:
                self.ng(complete[0][0], f"{name}の表に行がありません")
            for i, row in rows:
                for column in columns:
                    if not row[column]:
                        self.ng(i, f"{name}の表の「{column}」が空です")
            self.rows[name] = rows

    def report_missing_table(self, name, chapter, columns, start, tables):
        others = [set(cols) for other, (ch, cols) in TABLES.items() if ch == chapter and other != name]
        rest = [t for t in tables if not any(cols <= set(t[1]) for cols in others)]
        best = max(rest, key=lambda t: len(set(columns) & set(t[1])), default=None)
        if best is None or not set(columns) & set(best[1]):
            self.ng(start, f"章「{chapter}」に{joined(columns)}の列を持つ{name}の表がありません")
        else:
            missing = [c for c in columns if c not in best[1]]
            self.ng(best[0], f"{name}の表に必須の列{joined(missing)}がありません")

    def check_metadata(self):
        end = next((i for i, level, _ in self.headings if level == 2), len(self.lines))
        fields = {}
        for _, header, body in self.tables(-1, end):
            if "項目" in header and "内容" in header:
                for i, row in body:
                    row = row + [""] * (len(header) - len(row))
                    fields[plain(row[header.index("項目")])] = (i, plain(row[header.index("内容")]))
        for name in METADATA_FIELDS:
            if name not in fields:
                self.ng(None, f"先頭の「項目」と「内容」の表に「{name}」がありません")
            elif not fields[name][1]:
                self.ng(fields[name][0], f"先頭の表の「{name}」が空です")
        i, value = fields.get("最終更新日", (None, ""))
        if fillable(value) and not valid_date(value):
            self.ng(i, f"最終更新日「{value}」が YYYY-MM-DD の形式の実在する日付ではありません")

    def check_values(self):
        for name, column, allowed in CHOICES:
            for i, row in self.rows.get(name, []):
                if fillable(row[column]) and row[column] not in allowed:
                    self.ng(i, f"{name}の表の「{column}」の値「{row[column]}」は使えません。"
                               f"{joined(allowed)}のどれかを書く")
        for name, column in DATES:
            for i, row in self.rows.get(name, []):
                if fillable(row[column]) and not valid_date(row[column]):
                    self.ng(i, f"{name}の表の「{column}」の値「{row[column]}」が "
                               "YYYY-MM-DD の形式の実在する日付ではありません")
        for name, column in OWNERS:
            for i, row in self.rows.get(name, []):
                if row[column] in NO_OWNER:
                    self.ng(i, f"{name}の表の「{column}」が「{row[column]}」です。役割かチーム名を書く")

    # ---- ID ----

    def read_definitions(self):
        for prefix, name in DEFINITIONS.items():
            if name not in self.rows:
                continue
            ids = self.defined[prefix] = {}
            for i, row in self.rows[name]:
                value = row["ID"]
                if not fillable(value):
                    continue
                if not re.fullmatch(prefix + r"-[0-9]{2,}", value):
                    self.ng(i, f"{name}の表の ID「{value}」が {prefix}-01 の形式ではありません")
                elif value in ids:
                    label = "脅威 ID" if prefix == "T" else "ID"
                    self.ng(i, f"{label}「{value}」が重複しています (最初は {ids[value] + 1}行目)")
                else:
                    ids[value] = i

    def id_list(self, name, column, index, value, prefixes, none_allowed=False):
        """参照の列を ID の一覧にする。種類と形式だけを見る。実在するかは check_references が見る。"""
        if not fillable(value) or (none_allowed and value == "なし"):
            return []
        ids = []
        for token in ID_SEPARATOR.split(value):
            token = plain(token)
            if re.fullmatch(f"[{prefixes}]-[0-9]{{2,}}", token):
                ids.append(token)
            else:
                example = "、".join(f"{p}-01" for p in prefixes)
                self.ng(index, f"{name}の表の「{column}」の「{token}」が {example} の形式の ID ではありません。"
                               "複数の ID は「、」で区切り、範囲で書かない")
        return ids

    def check_references(self, found):
        """本文、表、コードブロック、図に出る ID が、定義の表にあるかを見る。"""
        for i, line in enumerate(self.lines):
            reported = set()
            for m in ID_IN_TEXT.finditer(line):
                prefix, value = m.group(1), m.group(0)
                # 脅威以外の1桁は、ID でない略語のことがあるため見ない
                if prefix != "T" and len(m.group(2)) < 2:
                    continue
                if prefix not in self.defined or value in self.defined[prefix] or value in reported:
                    continue
                reported.add(value)
                name = DEFINITIONS[prefix]
                # 定義の行の ID の形式の誤りは read_definitions が出している
                if any(i == j and row["ID"] == value for j, row in self.rows[name]):
                    continue
                chapter = next((t for t, (s, e) in found.items() if s <= i < e), None)
                where = f"章「{chapter}」が、" if chapter else ""
                label = name if prefix == "T" else f"{name}の表"
                self.ng(i, f"{where}{label}に存在しない ID「{value}」を参照しています")

    # ---- 図と、章をまたぐ矛盾 ----

    def check_diagram(self, found):
        if FLOWS not in found:
            return
        start, end = found[FLOWS]
        text = "\n".join(body for i, body in self.diagrams if start <= i < end)
        if not text.strip():
            self.ng(start, f"章「{FLOWS}」に Mermaid の図がありません")
            return
        drawn = {m.group(0) for m in ID_IN_TEXT.finditer(text)}
        for prefix in "BF":
            for value, i in self.defined.get(prefix, {}).items():
                if value not in drawn:
                    self.ng(i, f"{DEFINITIONS[prefix]}「{value}」が Mermaid の図にありません")

    def check_stride(self, found):
        if "脅威一覧" not in self.rows:
            return
        start, end = found[THREATS]
        used = {row["分類"] for _, row in self.rows["脅威一覧"]}
        notes = [line for line in self.lines[start + 1:end]
                 if "該当なし" in line and not line.strip().startswith("|")]
        for category in STRIDE:
            if category not in used and not any(category in line for line in notes):
                self.ng(start, f"STRIDE の分類「{category}」の脅威がありません。"
                               "無いと判断したときは「該当なし」と理由を1行で書く")

    def by_threat(self, name):
        """リスク評価か残存リスクの表を {脅威 ID: (行の添字, 行)} にする。1行に脅威は1つ。"""
        result = {}
        for i, row in self.rows.get(name, []):
            ids = self.id_list(name, "脅威 ID", i, row["脅威 ID"], "T")
            if len(ids) > 1:
                self.ng(i, f"{name}の表の1行に脅威 ID が複数あります。1行に1つ書く")
            for value in ids:
                if value in result:
                    self.ng(i, f"{name}の表に脅威「{value}」の行が2回あります (最初は {result[value][0] + 1}行目)")
                else:
                    result[value] = (i, row)
        return result

    def check_threats(self):
        for i, row in self.rows.get("脅威一覧", []):
            self.id_list("脅威一覧", "対象", i, row["対象"], "AF")
        for i, row in self.rows.get("データフロー", []):
            self.id_list("データフロー", "越える境界", i, row["越える境界"], "B", none_allowed=True)

        measures = {}  # 脅威 ID: [対策の状態]
        for i, row in self.rows.get("対策", []):
            for value in self.id_list("対策", "対象の脅威", i, row["対象の脅威"], "T"):
                if fillable(row["対策"]):
                    measures.setdefault(value, []).append(row["状態"])
        risks = self.by_threat("リスク評価")
        residual = self.by_threat("残存リスク")

        before = {}  # 脅威 ID: 対策前のリスク
        for value, (i, row) in risks.items():
            if row["影響度"] not in POINTS or row["発生可能性"] not in POINTS:
                continue
            level = risk_level(int(row["影響度"]), int(row["発生可能性"]))
            before[value] = level
            if row["リスク"] in LEVELS and row["リスク"] != level:
                self.ng(i, f"脅威「{value}」のリスク「{row['リスク']}」が、影響度 {row['影響度']} × "
                           f"発生可能性 {row['発生可能性']} の判定「{level}」と違います")

        for value, i in self.defined.get("T", {}).items():
            if "リスク評価" in self.rows and value not in risks:
                self.ng(i, f"脅威「{value}」のリスク評価がありません")
            accepted = value in residual and residual[value][1]["判断"] == ACCEPT
            if value not in measures and not accepted:
                self.ng(i, f"脅威「{value}」に対策も受容判断もありません")
            elif value not in residual and "残存リスク" in self.rows:
                self.ng(i, f"脅威「{value}」に残存リスクの判断がありません")

        for value, (i, row) in residual.items():
            after = row["残存リスク"]
            if value in before and after in LEVELS and LEVELS.index(after) > LEVELS.index(before[value]):
                self.ng(i, f"脅威「{value}」の残存リスク「{after}」が、対策前のリスク「{before[value]}」より高くなっています")
            if row["判断"] == MORE and value in measures and set(measures[value]) == {"実施済み"}:
                self.ng(i, f"脅威「{value}」は「{MORE}」と判断していますが、対策がすべて「実施済み」です")

    def check_wording(self):
        quoted_before = False
        for i, line in enumerate(self.lines):
            for m in PLACEHOLDER.finditer(line):
                self.ng(i, f"未記入の印「{m.group(0)}」が残っています")
            quoted = not self.in_code[i] and QUOTE.match(line) is not None
            if quoted and not quoted_before:
                self.ng(i, "テンプレートの書き方の説明 (行頭が「>」の引用) が残っています。消す。"
                           "資料などを引用するときは、コードブロックに入れる")
            quoted_before = quoted

    def run(self):
        found = self.check_structure()
        self.check_metadata()
        self.read_tables(found)
        self.check_values()
        self.read_definitions()
        self.check_references(found)
        self.check_diagram(found)
        self.check_stride(found)
        self.check_threats()
        self.check_wording()
        return sorted(self.problems, key=lambda p: -1 if p[0] is None else p[0])


def main(argv):
    if len(argv) != 2:
        print("使い方: threat-model-check.py <報告書.md>", file=sys.stderr)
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
