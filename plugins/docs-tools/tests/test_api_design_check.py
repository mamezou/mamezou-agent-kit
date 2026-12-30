"""api-design-check.py の回帰検査。実行: python3 -m pytest plugins/docs-tools/tests

完成サンプルを1か所ずつ書き換えた文書を一時ディレクトリに作り、[NG] の行番号と文言、終了コードを比べる。
あわせて、テンプレート、README、プラグインマニフェストから Skill を発見できることを確かめる。
ネットワークには接続しない。
"""

from pathlib import Path
import contextlib
import importlib.util
import io
import json
import os
import re
import subprocess
import sys

import pytest


TESTS = Path(__file__).resolve().parent
ROOT = TESTS.parent.parent.parent
PLUGIN = TESTS.parent
PLUGIN_README = PLUGIN / "README.md"
SKILL = PLUGIN / "skills" / "api-design-writer"
CHECK = SKILL / "scripts" / "api-design-check.py"
SAMPLE = SKILL / "samples" / "equipment-booking-sample.md"
TEMPLATE = SKILL / "templates" / "api-design.md"
BAD = TESTS / "fixtures" / "api-design-bad.md"
CHAPTERS = [
    "リソース設計", "エンドポイント一覧", "リクエスト/レスポンス定義", "エラー体系", "認証認可",
    "ページング", "冪等性", "バージョニングと互換性方針", "未確認事項",
]
DELETE_ROW = "| API-008 | DELETE |"
DELETE_POLICY = "| API-008 | 取り消しの操作そのものが冪等 |"


def load_check():
    spec = importlib.util.spec_from_file_location("api_design_check", CHECK)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


MODULE = load_check()


def run(path):
    """(終了コード, 標準出力, 標準エラー) を返す。"""
    stdout, stderr = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
        code = MODULE.main([str(CHECK), str(path)])
    return code, stdout.getvalue(), stderr.getvalue()


def check(tmp_path, text):
    """[(1 から始まる行番号か None, 文言)] を返す。"""
    path = tmp_path / "api-design.md"
    path.write_text(text, encoding="utf-8")
    return [(None if i is None else i + 1, message) for i, message in MODULE.ApiDesign(path).run()]


def without_marks(problems):
    """「TBD」は、欄の未定と未記入の印の両方で出る。未記入の印のほうを除く。"""
    return [problem for problem in problems if not problem[1].startswith("未記入の印")]


def sample_text():
    return SAMPLE.read_text(encoding="utf-8")


def line_of(text, start):
    """start で始まる、ただ1つの行の番号 (1 から) を返す。"""
    found = [i for i, line in enumerate(text.splitlines(), start=1) if line.startswith(start)]
    assert len(found) == 1, f"「{start}」で始まる行が1つだけあるはず: {found}"
    return found[0]


def replaced(old, new, text=None):
    text = text or sample_text()
    assert text.count(old) == 1, f"「{old}」が1回だけあるはず"
    return text.replace(old, new)


def with_cell(start, column, value, text=None):
    """start で始まる行の column 番目 (0 から) のセルを書き換える。"""
    text = text or sample_text()
    lines = text.splitlines()
    index = line_of(text, start) - 1
    row = [cell.strip() for cell in lines[index].strip().strip("|").split("|")]
    row[column] = value
    lines[index] = "| " + " | ".join(row) + " |"
    return "\n".join(lines) + "\n"


def without_line(start, text=None):
    text = text or sample_text()
    lines = text.splitlines()
    del lines[line_of(text, start) - 1]
    return "\n".join(lines) + "\n"


def without_block(heading, text=None):
    """見出しから、同じか上の階層の次の見出しの前までを消す。"""
    text = text or sample_text()
    lines = text.splitlines()
    start = line_of(text, heading) - 1
    level = len(heading) - len(heading.lstrip("#"))
    end = next((i for i in range(start + 1, len(lines)) if re.match(rf"#{{1,{level}}} ", lines[i])), len(lines))
    return "\n".join(lines[:start] + lines[end:]) + "\n"


def split_before(start, text=None):
    """start で始まる行の前で表を2つに分け、同じ見出しと区切りの行を入れる。"""
    text = text or sample_text()
    lines = text.splitlines()
    row = line_of(text, start) - 1
    head = row
    while lines[head - 1].startswith("|"):
        head -= 1
    lines[row:row] = ["", "分けた表。", "", lines[head], lines[head + 1]]
    return "\n".join(lines) + "\n"


def without_paging_items(text):
    """一覧を返す操作から、ページングのパラメーターとレスポンスの項目の行を消す。"""
    return re.sub(r"^\| `(?:limit|cursor|next_cursor)` \|.*\n", "", text, flags=re.MULTILINE)


def before_paging(line):
    return replaced("## ページング\n", f"{line}\n\n## ページング\n")


def messages_of(tmp_path, text):
    return [m for _, m in check(tmp_path, text)]


# ---- サンプル、テンプレート、不良例 ----

def test_sample_passes():
    code, out, err = run(SAMPLE)
    assert (code, err) == (0, ""), out
    assert out.splitlines()[-1] == "NG: 0件"


def test_sample_has_all_chapters_and_no_blanks():
    text = sample_text()
    assert re.findall(r"^## (.*)$", text, flags=re.MULTILINE) == CHAPTERS
    assert not re.search(r"TODO|TBD|未定|未記入|\|[ \t]*\|", text)


def chapter(name):
    return sample_text().split(f"\n## {name}\n", 1)[1].split("\n## ", 1)[0]


def test_sample_roles_cover_every_listed_operation():
    """検査スクリプトでは分からない、一覧の「認可」とロールの「できること」の食い違いを防ぐ。"""
    actions = {
        "API-001": ("備品", "検索"), "API-002": ("備品", "取得"), "API-003": ("備品", "登録"),
        "API-004": ("予約", "取得"), "API-005": ("予約", "作成"), "API-006": ("予約", "取得"),
        "API-007": ("予約", "変更"), "API-008": ("予約", "取り消し"),
    }
    abilities = dict(re.findall(r"^\| (一般利用者|備品管理者) \| [^|]+ \| ([^|]+) \|$", chapter("認証認可"), re.MULTILINE))
    assert set(abilities) == {"一般利用者", "備品管理者"}
    rows = re.findall(r"^\| (API-\d{3}) \|.*\| ([^|]+) \|$", chapter("エンドポイント一覧"), re.MULTILINE)
    assert {op for op, _ in rows} == set(actions)
    for op, authorization in rows:
        resource, action = actions[op]
        for role, ability in abilities.items():
            allowed = any(resource in part and action in part for part in ability.split("。"))
            assert allowed == (role in authorization), (op, role)


def test_sample_states_list_scope_and_changeable_status():
    detail = chapter("リクエスト/レスポンス定義")
    list_reservations = detail.split("### API-004 ", 1)[1].split("\n### ", 1)[0]
    for text in (list_reservations, chapter("認証認可"), chapter("ページング")):
        assert re.search(r"一般利用者[^。\n]*本人の予約だけ[^。\n]*備品管理者[^。\n]*全員の予約", text)
    change = detail.split("### API-007 ", 1)[1].split("\n### ", 1)[0]
    assert re.search(r"^\| `status` \|.*変更可能な状態のときだけ.*`confirmed`", change, re.MULTILINE)


def test_template_has_all_chapters_and_only_unfilled_marks(tmp_path):
    text = TEMPLATE.read_text(encoding="utf-8")
    assert re.findall(r"^## (.*)$", text, flags=re.MULTILINE) == CHAPTERS
    messages = [m for _, m in check(tmp_path, text)]
    others = [m for m in messages if not m.startswith(("未記入の印「", "テンプレートの書き方の説明"))]
    assert others == []
    assert any(m.startswith("未記入の印「<API名>」") for m in messages)
    assert any(m.startswith("テンプレートの書き方の説明") for m in messages)
    assert run(TEMPLATE)[0] == 1


def test_bad_example_output_and_readme_commands():
    """不良例の標準出力全文 (行番号と件数を含む) と、README に実行コマンド例が掲載されていることを確かめる。"""
    script = "plugins/docs-tools/skills/api-design-writer/scripts/api-design-check.py"
    sample = "plugins/docs-tools/skills/api-design-writer/samples/equipment-booking-sample.md"
    target = "plugins/docs-tools/tests/fixtures/api-design-bad.md"
    result = subprocess.run(
        [sys.executable, script, target], cwd=ROOT, capture_output=True, text=True, encoding="utf-8", timeout=60,
        env={**os.environ, "PYTHONIOENCODING": "utf-8"},
    )
    assert (result.returncode, result.stderr) == (1, ""), result.stdout
    assert result.stdout.splitlines() == [
        f"検査: {target}",
        "[NG] 必須の章「未確認事項」がありません",
        "[NG] 7行目: 設計の前提の表の「設計責任者」が未設定です (「未定」)",
        "[NG] 9行目: 最終更新日「2026年12月25日」が 2026-12-25 の形式 (YYYY-MM-DD) の実在する日付ではありません",
        "[NG] 22行目: エンドポイント一覧「API-002」の「認可」が空です",
        "[NG] 28行目: エンドポイント一覧「API-003」の「認可」が未設定です (「未定(後日決定)」)",
        "[NG] 28行目: エンドポイント「API-003」の詳細定義が、章「リクエスト/レスポンス定義」にありません",
        "[NG] 28行目: 更新系の操作「API-003」(DELETE) の方針が、章「冪等性」の表にありません",
        "[NG] 34行目: 詳細定義「API-001」のリクエストに、オフセット方式のページングのパラメーター (例: offset、page) がありません",
        "[NG] 34行目: 詳細定義「API-001」のリクエストに、1ページの件数のパラメーター (例: limit) がありません",
        "[NG] 50行目: 詳細定義「API-002」の「PUT /v1/reservations」が、エンドポイント一覧の「POST /v1/reservations」 (22行目) と違います",
        "[NG] 67行目: エラーコード「RESERVATION_CONFLICT」がエラー体系の表に定義されていません",
        "[NG] 69行目: 詳細定義「API-009」がエンドポイント一覧にありません",
        "[NG] 69行目: 詳細定義「API-009」に「エラー」の見出しがありません",
        "[NG] 77行目: 詳細定義「API-009」の「レスポンス」が未設定です (「TODO」)",
        "[NG] 77行目: 未記入の印「TODO」が残っています",
        "[NG] 79行目: 章「エラー体系」に、エラーの本文の形がありません。JSON の例か、項目の表 (項目、型、説明) を書く",
        "[NG] 91行目: 「認可の判定」が未設定です (「調整中」)",
        "[NG] 97行目: 章「ページング」に「終端の判定:」の行がありません",
        "[NG] 101行目: 既定の件数 200 件が、上限の件数 100 件より多くなっています",
        "[NG] 111行目: 冪等性「API-002」の「方式」が未設定です (「未定」)",
        "[NG] 121行目: 「廃止の予告期間」に期間の数値と単位 (例: 6 か月) がありません",
        "NG: 21件",
    ]
    readme = PLUGIN_README.read_text(encoding="utf-8")
    assert f"python3 {script} \\\n  {sample}\n" in readme
    assert f"python3 {script} \\\n  {target}\n" in readme


def test_unreadable_file_and_wrong_arguments_return_2(tmp_path):
    code, _, err = run(tmp_path / "missing.md")
    assert code == 2 and "設計書を読めません" in err
    result = subprocess.run([sys.executable, str(CHECK)], capture_output=True, timeout=60)
    assert result.returncode == 2


# ---- 章 ----

@pytest.mark.parametrize("name", CHAPTERS)
def test_missing_chapter_fails(tmp_path, name):
    assert (None, f"必須の章「{name}」がありません") in check(tmp_path, without_block(f"## {name}"))


def test_numbered_chapters_pass(tmp_path):
    text = sample_text()
    for number, name in enumerate(CHAPTERS, start=1):
        text = replaced(f"## {name}\n", f"## {number}. {name}\n", text)
    assert check(tmp_path, text) == []


# ---- 一覧と詳細定義の対応 ----

def test_endpoint_without_detail_fails(tmp_path):
    text = without_block("### API-008 ")
    assert check(tmp_path, text) == [(
        line_of(text, DELETE_ROW), "エンドポイント「API-008」の詳細定義が、章「リクエスト/レスポンス定義」にありません")]


def test_detail_without_endpoint_fails(tmp_path):
    text = without_line(DELETE_ROW)
    assert check(tmp_path, text) == [
        (line_of(text, "### API-008 "), "詳細定義「API-008」がエンドポイント一覧にありません"),
        (line_of(text, DELETE_POLICY), "エンドポイント一覧に存在しない操作ID「API-008」を参照しています"),
    ]


@pytest.mark.parametrize("heading", ["### API-003 PUT /v1/items", "### API-003 POST /v1/item"])
def test_detail_with_different_route_fails(tmp_path, heading):
    text = replaced("### API-003 POST /v1/items\n", heading + "\n")
    problems = check(tmp_path, text)
    assert len(problems) == 1
    assert problems[0][0] == line_of(text, "### API-003 ")
    assert f"「{heading[12:]}」が、エンドポイント一覧の「POST /v1/items」" in problems[0][1]


@pytest.mark.parametrize("name", ["リクエスト", "レスポンス", "エラー"])
def test_missing_detail_part_fails(tmp_path, name):
    text = sample_text()
    head, rest = text.split("### API-002 ", 1)
    rest = rest.replace(f"#### {name}\n", "#### 補足\n", 1)
    text = head + "### API-002 " + rest
    assert check(tmp_path, text) == [
        (line_of(text, "### API-002 "), f"詳細定義「API-002」に「{name}」の見出しがありません")]


def test_duplicate_operation_and_route_fail(tmp_path):
    messages = [m for _, m in check(tmp_path, with_cell("| API-002 | GET |", 0, "API-001"))]
    assert any(m.startswith("操作ID「API-001」が重複しています") for m in messages)
    messages = [m for _, m in check(tmp_path, with_cell("| API-002 | GET |", 2, "/v1/items"))]
    assert any(m.startswith("「GET /v1/items」が重複しています") for m in messages)


# ---- エラーコード ----

def test_undefined_error_code_in_detail_fails(tmp_path):
    start = "| `ASSET_CODE_DUPLICATED` | 同じ資産番号"
    text = with_cell(start, 0, "`ASSET_LOCKED`")
    assert check(tmp_path, text) == [
        (line_of(text, "| `ASSET_LOCKED` |"), "エラーコード「ASSET_LOCKED」がエラー体系の表に定義されていません")]


def test_removed_definition_is_reported_at_every_reference(tmp_path):
    text = without_line("| `VERSION_MISMATCH` | 412 |")
    message = "エラーコード「VERSION_MISMATCH」がエラー体系の表に定義されていません"
    assert check(tmp_path, text) == [
        (line_of(text, "| `VERSION_MISMATCH` |"), message), (line_of(text, "| API-007 | `If-Match`"), message)]


@pytest.mark.parametrize("line", [
    "409 の `NO_SUCH_CODE` を返す。", "409 `NO_SUCH_CODE` を返す。", "エラーコード `NO_SUCH_CODE` を返す。",
    "404 の `ITEM_NOT_FOUND` か `NO_SUCH_CODE` を返す。", "404 の `ITEM_NOT_FOUND`、409 の `NO_SUCH_CODE` を返す。",
    '```json\n{"error": {"code": "NO_SUCH_CODE"}}\n```',
    "| エラーコード | 備考 |\n|---|---|\n| ITEM_NOT_FOUND、NO_SUCH_CODE | 補助の表 |",
])
def test_undefined_error_code_elsewhere_fails(tmp_path, line):
    text = replaced("## ページング\n", f"{line}\n\n## ページング\n")
    messages = [m for _, m in check(tmp_path, text)]
    assert messages == ["エラーコード「NO_SUCH_CODE」がエラー体系の表に定義されていません"]


@pytest.mark.parametrize("line", [
    "状態は `CHECKED_OUT` になる。", "404 の `item_id` を記録する。", '```json\n{"code": "PROJECTOR"}\n```',
    "409 の `RESERVATION_CONFLICT` か `IDEMPOTENCY_IN_PROGRESS` を返す。",
])
def test_words_that_are_not_error_references_pass(tmp_path, line):
    assert check(tmp_path, replaced("## ページング\n", f"{line}\n\n## ページング\n")) == []


def test_error_status_must_be_4xx_or_5xx(tmp_path):
    text = with_cell("| `RATE_LIMITED` | 429 |", 1, "200")
    assert [m for _, m in check(tmp_path, text)] == [
        "エラー体系「RATE_LIMITED」の HTTPステータス「200」が 400 番台か 500 番台ではありません"]


# ---- 認可 ----

def test_blank_authorization_fails(tmp_path):
    text = with_cell("| API-003 | POST |", 4, "")
    assert check(tmp_path, text) == [
        (line_of(text, "| API-003 | POST |"), "エンドポイント一覧「API-003」の「認可」が空です")]


UNDECIDED = [
    "未定", "**未定**", "`未定`", "未定（後日決定）", "（未定）", "未定です", "未定。後で決める", "認可は未定", "調整中", "検討中（1 月に確定）",
    "【検討中】備品管理者", "備品管理者（未定）", "要確認", "TBD", "ＴＢＤ", "N/A", "-", "—", "ー", "…", "?", "後日決定", "___",
]


@pytest.mark.parametrize("value", UNDECIDED + ["なし", "なし。"])
def test_undecided_authorization_fails(tmp_path, value):
    text = with_cell("| API-003 | POST |", 4, value)
    problems = without_marks(check(tmp_path, text))
    assert len(problems) == 1, problems
    assert problems[0][0] == line_of(text, "| API-003 | POST |")
    assert problems[0][1].startswith("エンドポイント一覧「API-003」の「認可」が未設定です")


@pytest.mark.parametrize("value", ["公開 (認証不要)", "認証不要", "なし (公開する一覧のため)", "**備品管理者**だけ"])
def test_decided_authorization_passes(tmp_path, value):
    assert check(tmp_path, with_cell("| API-003 | POST |", 4, value)) == []


def test_unknown_role_fails(tmp_path):
    messages = [m for _, m in check(tmp_path, with_cell("| API-003 | POST |", 4, "監査担当"))]
    assert messages == ["エンドポイント一覧「API-003」の認可「監査担当」に、認証認可の表のロールがありません"]


# ---- 冪等性 ----

def test_missing_idempotency_policy_fails(tmp_path):
    text = without_line(DELETE_POLICY)
    assert check(tmp_path, text) == [
        (line_of(text, DELETE_ROW), "更新系の操作「API-008」(DELETE) の方針が、章「冪等性」の表にありません")]


@pytest.mark.parametrize("method", ["POST", "PUT", "PATCH", "DELETE", "delete"])
def test_every_update_method_needs_policy(tmp_path, method):
    text = with_cell(DELETE_ROW, 1, method, without_line(DELETE_POLICY))
    text = text.replace("### API-008 DELETE ", f"### API-008 {method} ")
    # 同じパスの PATCH は API-007 と重なるため、パスも変える
    path = "/v1/cancel/{reservation_id}"
    text = text.replace("| API-008 | " + method + " | `/v1/reservations/{reservation_id}`", f"| API-008 | {method} | `{path}`")
    text = text.replace(f"### API-008 {method} /v1/reservations/{{reservation_id}}", f"### API-008 {method} {path}")
    assert [m for _, m in check(tmp_path, text)] == [
        f"更新系の操作「API-008」({method.upper()}) の方針が、章「冪等性」の表にありません"]


@pytest.mark.parametrize("column, name", [(1, "方式"), (2, "再送したときの結果")])
@pytest.mark.parametrize("value, state", [("", "空です"), ("未定", "未設定です"), ("調整中", "未設定です")])
def test_blank_or_undecided_policy_fails(tmp_path, column, name, value, state):
    text = with_cell(DELETE_POLICY, column, value)
    problems = check(tmp_path, text)
    assert len(problems) == 1, problems
    assert problems[0][0] == line_of(sample_text(), DELETE_POLICY)
    assert problems[0][1].startswith(f"冪等性「API-008」の「{name}」が{state}")


def test_ranges_and_reasoned_none_pass(tmp_path):
    for ids in ("API-003 から API-005", "API-003〜005", "API-003～API-005", "API-003-API-005", "API-003/API-005"):
        assert check(tmp_path, with_cell("| API-003、API-005 |", 0, ids)) == [], ids
    assert check(tmp_path, with_cell(DELETE_POLICY, 1, "なし (二重に実行しても集計で除くため)")) == []


def test_policy_for_unknown_operation_fails(tmp_path):
    for ids in ("API-003、API-005、API-099", "API-003〜099"):
        messages = [m for _, m in check(tmp_path, with_cell("| API-003、API-005 |", 0, ids))]
        assert "エンドポイント一覧に存在しない操作ID「API-099」を参照しています" in messages, ids


# ---- 分けた表 ----

SPLIT_ROWS = [
    "| 予約 (reservations) |", "| API-002 | GET |", "| API-007 | PATCH |", "| `IDEMPOTENCY_KEY_REUSED` | 422 |",
    "| 備品管理者 | 総務", "| API-007 | `If-Match`", "| Q-002 |", "| `VERSION_MISMATCH` | `If-Match`",
]


def split_all():
    text = sample_text()
    for start in SPLIT_ROWS:
        text = split_before(start, text)
    return text


def test_split_tables_pass(tmp_path):
    text = split_all()
    assert text.count("分けた表。") == len(SPLIT_ROWS)
    assert check(tmp_path, text) == []


@pytest.mark.parametrize("start, column, value, expected", [
    (DELETE_ROW, 4, "", "エンドポイント一覧「API-008」の「認可」が空です"),
    (DELETE_ROW, 4, "未定", "エンドポイント一覧「API-008」の「認可」が未設定です (「未定」)"),
    (DELETE_POLICY, 2, "未定", "冪等性「API-008」の「再送したときの結果」が未設定です (「未定」)"),
    ("| `PRECONDITION_REQUIRED` | `If-Match`", 0, "NO_SUCH_CODE",
     "エラーコード「NO_SUCH_CODE」がエラー体系の表に定義されていません"),
    ("| `RATE_LIMITED` | 429 |", 3, "未定", "エラー体系「RATE_LIMITED」の「クライアントの対応」が未設定です (「未定」)"),
    ("| Q-002 |", 3, "2027-02-30",
     "未確認事項「Q-002」の期限「2027-02-30」が 2026-12-25 の形式 (YYYY-MM-DD) の実在する日付ではありません"),
])
def test_violations_in_later_split_tables_are_found(tmp_path, start, column, value, expected):
    assert [m for _, m in check(tmp_path, with_cell(start, column, value, split_all()))] == [expected]


def test_operation_only_in_later_split_table_needs_detail_and_policy(tmp_path):
    row = "| API-009 | POST | /v1/reservations/export | 予約を書き出す | 備品管理者 |"
    text = split_all().replace("| API-008 | DELETE |", row + "\n| API-008 | DELETE |")
    assert check(tmp_path, text) == [
        (line_of(text, "| API-009 |"), "エンドポイント「API-009」の詳細定義が、章「リクエスト/レスポンス定義」にありません"),
        (line_of(text, "| API-009 |"), "更新系の操作「API-009」(POST) の方針が、章「冪等性」の表にありません"),
    ]


def test_split_table_without_authorization_column_fails(tmp_path):
    lines = split_before(DELETE_ROW).splitlines()
    row = next(i for i, line in enumerate(lines) if line.startswith(DELETE_ROW))
    for i in range(row - 2, row + 1):
        lines[i] = lines[i].rstrip("|").rsplit("|", 1)[0] + "|"
    assert check(tmp_path, "\n".join(lines) + "\n") == [
        (row - 1, "エンドポイント一覧の表に必須の列「認可」がありません")]


def test_table_broken_by_blank_line_fails(tmp_path):
    text = replaced(DELETE_ROW, "\n" + DELETE_ROW)
    messages = [m for _, m in check(tmp_path, text)]
    assert any(m.startswith("表に、見出しの行と区切りの行 (|---|) がありません") for m in messages)


# ---- 未定の値と、誤検出しやすい語 ----

@pytest.mark.parametrize("value", UNDECIDED)
def test_undecided_label_fails(tmp_path, value):
    text = re.sub(r"^並び順: .*$", lambda _: f"並び順: {value}", sample_text(), flags=re.MULTILINE)
    problems = without_marks(check(tmp_path, text))
    assert len(problems) == 1, problems
    assert problems[0][0] == line_of(text, "並び順:") and problems[0][1].startswith("「並び順」が未設定です")


@pytest.mark.parametrize("value", [
    "返却日が未定の予約がある", "未確認、承認、却下のどれか", "不明なエラーが起きた", "必須の項目が未記入である", "未定義の分類を指定した",
    "備品の状態が不明", "保留中の予約を指定した",
])
def test_words_inside_sentences_pass(tmp_path, value):
    assert check(tmp_path, with_cell("| `ITEM_NOT_FOUND` | 404 |", 2, value)) == []


def test_open_question_about_undecided_owner_passes(tmp_path):
    assert check(tmp_path, with_cell("| Q-002 |", 1, "担当者が未定")) == []
    messages = [m for _, m in check(tmp_path, with_cell("| Q-002 |", 1, "未定"))]
    assert messages == ["未確認事項「Q-002」の「内容」が未設定です (「未定」)"]


def test_no_open_questions_and_no_paging_pass(tmp_path):
    text = without_block("## 未確認事項") + "\n## 未確認事項\n\nなし\n"
    assert check(tmp_path, text) == []
    paging = "## ページング\n\n方式: なし (どの一覧も 50 件を超えないため)\n\n## 冪等性\n"
    text = replaced("## 冪等性\n", paging, without_block("## ページング"))
    assert check(tmp_path, without_paging_items(text)) == []
    # ページングをしないのに、カーソルの項目が残っている
    messages = [m for _, m in check(tmp_path, text)]
    assert "詳細定義「API-001」の「cursor」が、章「ページング」の方式「なし」と合いません" in messages
    assert len(messages) == 4


def test_paging_and_version_values(tmp_path):
    text = replaced("既定の件数: 20 件。", "既定の件数: 200 件。")
    assert [m for _, m in check(tmp_path, text)] == ["既定の件数 200 件が、上限の件数 100 件より多くなっています"]
    text = replaced("新しいバージョンの提供から 6 か月とする。", "十分に前もって知らせる。")
    assert [m for _, m in check(tmp_path, text)] == ["「廃止の予告期間」に期間の数値と単位 (例: 6 か月) がありません"]


@pytest.mark.parametrize("mark", ["TODO", "<リソース名>", "<resource-name>"])
def test_unfilled_marks_fail(tmp_path, mark):
    text = replaced("API-001 と API-004 に適用する。", f"API-001 と API-004 に適用する。{mark}")
    assert [m for _, m in check(tmp_path, text)] == [f"未記入の印「{mark}」が残っています"]


@pytest.mark.parametrize("value", ["未定 " * 1000, "(" * 3000, "API-001-" * 1000, "`A_B` か " * 1000, "x" + " " * 3000])
def test_long_values_finish_quickly(tmp_path, value):
    """長い値や同じ文字の繰り返しでも、正規表現の後戻りで遅くならない。"""
    path = tmp_path / "api-design.md"
    path.write_text(with_cell("| API-003 | POST |", 4, value) + f"\n409 の {value}\n", encoding="utf-8")
    assert subprocess.run([sys.executable, str(CHECK), str(path)], capture_output=True, timeout=30).returncode == 1


# ---- 必須の列を一部だけ持つ表 ----

@pytest.mark.parametrize("chapter_name, table, missing", [
    ("エンドポイント一覧", "| 操作ID | メソッド |\n|---|---|\n| API-008 | DELETE |", "「パス」、「概要」、「認可」"),
    ("エンドポイント一覧", "| メソッド | パス |\n|---|---|\n| GET | /v1/x |", "「操作ID」、「概要」、「認可」"),
    ("エラー体系", "| エラーコード | 意味 |\n|---|---|\n| `LOCKED` | ロック中 |", "「HTTPステータス」、「クライアントの対応」"),
    ("認証認可", "| ロール |\n|---|\n| 監査担当 |", "「対象者」、「できること」"),
    ("冪等性", "| 操作ID | 備考 |\n|---|---|\n| API-003 | 備考 |", "「方式」、「再送したときの結果」"),
    ("未確認事項", "| 番号 | 内容 |\n|---|---|\n| Q-003 | 上限 |", "「確認先」、「期限」、「状態」"),
])
def test_split_table_with_few_required_columns_fails(tmp_path, chapter_name, table, missing):
    body = chapter(chapter_name)
    text = sample_text().replace(body, body.rstrip("\n") + f"\n\n{table}\n", 1)
    messages = messages_of(tmp_path, text)
    assert any(m.startswith(f"{chapter_name}の表に必須の列{missing}がありません") for m in messages), messages


def test_detail_table_with_few_required_columns_fails(tmp_path):
    text = replaced("予約者は、アクセストークンの利用者にする。",
                    "| 項目 | 型 |\n|---|---|\n| `note` | 文字列 |\n\n予約者は、アクセストークンの利用者にする。")
    assert messages_of(tmp_path, text) == [
        "API-005 のリクエストの表に必須の列「位置」、「必須」、「説明」がありません。補助の表なら、必須の列と違う列名にする"]


def test_table_without_required_columns_is_auxiliary(tmp_path):
    text = replaced("予約の操作。\n", "| 記号 | 読み方 |\n|---|---|\n| v1 |  |\n\n予約の操作。\n")
    assert check(tmp_path, text) == []


# ---- 説明付きの「-」と、状態の列 ----

DASH_NOTES = ["- (後で決める)", "-（後で決める）", "ー (後で決める)", "— 後で決める", "―後で決める", "－ 担当と相談", "-。後で決める", "(-)"]


@pytest.mark.parametrize("value", DASH_NOTES)
def test_dash_with_note_fails(tmp_path, value):
    for start, column in (("| API-003 | POST |", 4), (DELETE_POLICY, 2), ("| Q-002 |", 1), ("| Q-002 |", 4)):
        messages = messages_of(tmp_path, with_cell(start, column, value))
        assert len(messages) == 1 and "が未設定です" in messages[0], (start, messages)


@pytest.mark.parametrize("value", ["-1 なら上限なし", "-10 度から 40 度", "−5 以上", "`-` で区切った文字列", "--verbose と同じ"])
def test_values_that_only_start_with_minus_pass(tmp_path, value):
    if value.startswith("`-`"):
        value = "文字列。" + value
    assert check(tmp_path, with_cell("| `ITEM_NOT_FOUND` | 404 |", 2, value)) == []


@pytest.mark.parametrize("value", ["未定", "**未定**", "未定 (後日決定)", "-", "—", "TBD", "TODO", "N/A", "未設定", "不明", "後で決める"])
def test_undecided_state_fails(tmp_path, value):
    problems = without_marks(check(tmp_path, with_cell("| Q-002 |", 4, value)))
    assert len(problems) == 1 and problems[0][1].startswith("未確認事項「Q-002」の「状態」が未設定です"), problems


@pytest.mark.parametrize("value", ["確認中", "解消済み", "解決済み", "未確認", "未対応", "保留", "調整中", "回答待ち", "確認中 (2 回目)"])
def test_valid_state_passes(tmp_path, value):
    assert check(tmp_path, with_cell("| Q-002 |", 4, value)) == []


def test_closed_question_does_not_need_owner(tmp_path):
    assert check(tmp_path, with_cell("| Q-002 |", 2, "-", with_cell("| Q-002 |", 4, "解消済み"))) == []


# ---- 操作ID とロールの参照 ----

def test_reference_in_definition_row_is_checked(tmp_path):
    text = with_cell("| API-003 | POST |", 3, "API-099 の結果を返す")
    assert check(tmp_path, text) == [
        (line_of(text, "| API-003 | POST |"), "エンドポイント一覧に存在しない操作ID「API-099」を参照しています")]
    assert check(tmp_path, with_cell("| API-003 | POST |", 3, "API-001 の一覧に備品を足す")) == []


@pytest.mark.parametrize("written", ["API-003〜005", "API-003～005", "API-003 から API-005", "API-003-API-005", "API-003–005", "API-003 から 005 まで"])
def test_range_reference_is_expanded(tmp_path, written):
    text = before_paging(f"{written} で使う。").replace("API-004", "API-014")
    assert messages_of(tmp_path, text) == ["エンドポイント一覧に存在しない操作ID「API-004」を参照しています"]


def test_range_in_idempotency_reports_middle_ids(tmp_path):
    messages = messages_of(tmp_path, with_cell("| API-007 | `If-Match`", 0, "API-007〜010"))
    for op in ("API-009", "API-010"):
        assert messages.count(f"エンドポイント一覧に存在しない操作ID「{op}」を参照しています") == 1


def test_reversed_range_fails(tmp_path):
    assert messages_of(tmp_path, before_paging("API-005〜003 で使う。")) == [
        "操作ID の範囲「API-005〜003」の始まりが、終わりより後の番号です"]


@pytest.mark.parametrize("line", [
    "API-003 から 200 を返す。", "API-003 - 201 Created を返す。", "REST-API-099 とは別の番号。", "API-001、API-003 を使う。",
    "API-001〜003 と API-005 から API-008 まで。",
])
def test_numbers_that_are_not_ranges_pass(tmp_path, line):
    assert check(tmp_path, before_paging(line)) == []


def renamed_role(text):
    """ロールの表と一覧の「備品管理者」を「管理者」に変える。"""
    return re.sub(r"備品管理者(?= \||$)", "管理者", re.sub(r"^\| 備品管理者 \|", "| 管理者 |", text, flags=re.MULTILINE), flags=re.MULTILINE)


def test_role_is_not_matched_as_part_of_another_name(tmp_path):
    text = renamed_role(sample_text())
    assert check(tmp_path, text) == []
    assert messages_of(tmp_path, with_cell("| API-003 | POST |", 4, "備品管理者", text)) == [
        "エンドポイント一覧「API-003」の認可「備品管理者」に、認証認可の表のロールがありません"]
    assert messages_of(tmp_path, with_cell("| API-001 | GET |", 4, "一般利用者、備品管理者", text)) == [
        "エンドポイント一覧「API-001」の認可の「備品管理者」が、認証認可の表のロールにありません"]


@pytest.mark.parametrize("value", [
    "一般利用者と備品管理者", "一般利用者または備品管理者", "備品管理者のみ", "一般利用者以上", "一般利用者/備品管理者", "一般利用者・備品管理者",
    "一般利用者 (本人、代理人の予約だけ)、備品管理者", "備品管理者。ただし本人の部署の備品に限る", "一般利用者 (承認不要)", "`備品管理者`",
])
def test_role_notations_pass(tmp_path, value):
    assert check(tmp_path, with_cell("| API-003 | POST |", 4, value)) == []


@pytest.mark.parametrize("value, expected", [
    ("備品管理者、監査担当", "認可の「監査担当」が、認証認可の表のロールにありません"),
    ("監査担当 (承認不要)", "認可「監査担当 (承認不要)」に、認証認可の表のロールがありません"),
    ("備品管理者グループ", "認可「備品管理者グループ」に、認証認可の表のロールがありません"),
    ("公開担当者", "認可「公開担当者」に、認証認可の表のロールがありません"),
    ("総務/備品管理者", "認可の「総務」が、認証認可の表のロールにありません"),
])
def test_unknown_role_beside_known_role_fails(tmp_path, value, expected):
    messages = messages_of(tmp_path, with_cell("| API-003 | POST |", 4, value))
    assert len(messages) == 1 and expected in messages[0], messages


# ---- HTTP ステータスとエラーの本文 ----

@pytest.mark.parametrize("line", [
    "409 の `VERSION_MISMATCH` を返す。", "409 `VERSION_MISMATCH` を返す。", "409 Conflict の `VERSION_MISMATCH` を返す。",
    "**409** の `VERSION_MISMATCH` を返す。", "`VERSION_MISMATCH` (409) を返す。", "`VERSION_MISMATCH`（HTTP 409）を返す。",
    "409 の `RESERVATION_CONFLICT` か `VERSION_MISMATCH` を返す。",
    '```json\n{"error": {"code": "VERSION_MISMATCH", "status": 409}}\n```',
    "| エラーコード | HTTPステータス |\n|---|---|\n| `VERSION_MISMATCH` | 409 |",
])
def test_status_that_differs_from_error_table_fails(tmp_path, line):
    assert messages_of(tmp_path, before_paging(line)) == [
        "エラーコード「VERSION_MISMATCH」のステータス 409 が、エラー体系の表の 412 と違います"]


@pytest.mark.parametrize("line", [
    "412 の `VERSION_MISMATCH` を返す。", "`VERSION_MISMATCH` (412) を返す。", "412 Precondition Failed の `VERSION_MISMATCH`。",
    "409 か 412 を返す。`VERSION_MISMATCH` は版の違いを表す。",
])
def test_status_that_matches_error_table_passes(tmp_path, line):
    assert check(tmp_path, before_paging(line)) == []


@pytest.mark.parametrize("value", ["429abc", "4290", "429/503", "42", "4xx", "429、500"])
def test_malformed_error_status_fails(tmp_path, value):
    assert messages_of(tmp_path, with_cell("| `RATE_LIMITED` | 429 |", 1, value)) == [
        f"エラー体系「RATE_LIMITED」の HTTPステータス「{value}」が 400 番台か 500 番台ではありません"]


def test_error_status_with_reason_phrase_passes(tmp_path):
    for value in ("429 Too Many Requests", "`429`", "429 (Too Many Requests)"):
        assert check(tmp_path, with_cell("| `RATE_LIMITED` | 429 |", 1, value)) == [], value


def with_error_body(description):
    """エラー体系の章の、本文の形の説明と JSON の例を置き換える。"""
    head, rest = sample_text().split("エラーの本文は、どの操作でも次の形にする。", 1)
    return head + description + rest[rest.index("| エラーコード | HTTPステータス |") - 2:]


@pytest.mark.parametrize("description", ["", "エラーのときは次の表のコードを返す。", "本文の形は、操作ごとに決める。"])
def test_missing_error_body_format_fails(tmp_path, description):
    text = with_error_body(description)
    assert check(tmp_path, text) == [(
        line_of(text, "## エラー体系"), "章「エラー体系」に、エラーの本文の形がありません。JSON の例か、項目の表 (項目、型、説明) を書く")]


@pytest.mark.parametrize("description", [
    "| 項目 | 型 | 説明 |\n|---|---|---|\n| `code` | 文字列 | エラーコード |", "| フィールド | 意味 |\n|---|---|\n| `code` | エラーコード |",
    "本文は JSON で、`code` と `message` を必ず入れる。", "RFC 9457 の形にする。", "`application/problem+json` で返す。",
])
def test_error_body_format_notations_pass(tmp_path, description):
    assert check(tmp_path, with_error_body(description)) == []


# ---- パスの変数とページング ----

def test_path_variable_without_parameter_fails(tmp_path):
    text = without_line("| `item_id` | パス |")
    messages = messages_of(tmp_path, text)
    assert "詳細定義「API-002」のパスの変数「{item_id}」が、リクエストの表にありません。位置を「パス」にした行を書く" in messages
    text = with_cell("| `item_id` | パス |", 1, "クエリ")
    assert messages_of(tmp_path, text) == [
        "詳細定義「API-002」のパスの変数「{item_id}」が、リクエストの表にありません。位置を「パス」にした行を書く"]


def test_unused_path_parameter_fails(tmp_path):
    text = with_cell("| `item_id` | パス |", 0, "`id`")
    assert messages_of(tmp_path, text) == [
        "詳細定義「API-002」のパスの変数「{item_id}」が、リクエストの表にありません。位置を「パス」にした行を書く",
        "詳細定義「API-002」のパスパラメーター「id」が、パス「/v1/items/{item_id}」にありません"]
    text = with_cell("| `category` | クエリ |", 1, "パス")
    assert messages_of(tmp_path, text) == ["詳細定義「API-001」のパスパラメーター「category」が、パス「/v1/items」にありません"]


def test_path_parameter_notations_pass(tmp_path):
    assert check(tmp_path, with_cell("| `item_id` | パス |", 1, "パスパラメーター")) == []
    assert check(tmp_path, with_cell("| `item_id` | パス |", 1, "path")) == []
    assert check(tmp_path, with_cell("| `item_id` | パス |", 0, "`{item_id}`")) == []
    assert check(tmp_path, sample_text().replace("/v1/items/{item_id}", "/v1/items/:item_id")) == []


def as_offset(text):
    """ページングをオフセット方式に書き換える。"""
    text = re.sub(r"^方式: カーソル方式.*$", "方式: オフセット方式", text, flags=re.MULTILINE)
    text = re.sub(r"^\| `cursor` \|.*$", "| `offset` | クエリ | 整数 | 任意 | 読み飛ばす件数 |", text, flags=re.MULTILINE)
    return re.sub(r"^\| `next_cursor` \|.*$", "| `total` | 整数 | 総件数 |", text, flags=re.MULTILINE)


def test_offset_paging_passes(tmp_path):
    text = as_offset(sample_text())
    assert check(tmp_path, text) == []
    assert check(tmp_path, text.replace("`offset`", "`page`").replace("`limit` | クエリ", "`per_page` | クエリ")) == []


def test_paging_method_that_differs_from_operations_fails(tmp_path):
    text = re.sub(r"^方式: カーソル方式.*$", "方式: オフセット方式", sample_text(), flags=re.MULTILINE)
    assert messages_of(tmp_path, text) == [
        f"詳細定義「{op}」の「{name}」が、章「ページング」の方式「オフセット方式」と合いません"
        for op in ("API-001", "API-004") for name in ("cursor", "next_cursor")]
    text = re.sub(r"^方式: オフセット方式$", "方式: カーソル方式", as_offset(sample_text()), flags=re.MULTILINE)
    assert messages_of(tmp_path, text) == [
        f"詳細定義「{op}」の「offset」が、章「ページング」の方式「カーソル方式」と合いません" for op in ("API-001", "API-004")]


def test_missing_paging_item_fails(tmp_path):
    lines = sample_text().splitlines()
    for start, expected in (
        ("| `cursor` |", "のリクエストに、カーソル方式のページングのパラメーター (例: cursor) がありません"),
        ("| `next_cursor` |", "のレスポンスに、次のページを示す項目 (例: next_cursor) がありません"),
    ):
        index = next(i for i, line in enumerate(lines) if line.startswith(start))
        text = "\n".join(lines[:index] + lines[index + 1:]) + "\n"
        assert messages_of(tmp_path, text) == ["詳細定義「API-001」" + expected]
    text = as_offset(sample_text())
    for name, expected in (("offset", "オフセット方式のページングのパラメーター (例: offset、page)"), ("limit", "1ページの件数のパラメーター (例: limit)")):
        broken = re.sub(rf"^\| `{name}` \|.*\n", "", text, count=1, flags=re.MULTILINE)
        assert messages_of(tmp_path, broken) == [f"詳細定義「API-001」のリクエストに、{expected} がありません"], name


NO_REQUEST_CURSOR = "のリクエストに、カーソル方式のページングのパラメーター (例: cursor) がありません"
NO_RESPONSE_CURSOR = "のレスポンスに、次のページを示す項目 (例: next_cursor) がありません"


def with_cursor_rows(request=None, response=None):
    """API-001 と API-004 の、カーソルの項目の行を書き換える。request と response は (項目, 型)。"""
    text = sample_text()
    if request:
        text = re.sub(r"^\| `cursor` \|.*$", f"| `{request[0]}` | クエリ | {request[1]} | 任意 | ページングの指定 |", text, flags=re.MULTILINE)
    if response:
        text = re.sub(r"^\| `next_cursor` \|.*$", f"| `{response[0]}` | {response[1]} | ページングの情報 |", text, flags=re.MULTILINE)
    return text


@pytest.mark.parametrize("name, kind", [
    ("cursor_enabled", "真偽値"), ("cursor_enabled", "文字列"), ("cursorEnabled", "boolean"), ("use_cursor", "文字列"),
    ("has_cursor", "真偽値"), ("is_cursor", "文字列"), ("cursor", "boolean"), ("cursor_type", "文字列"), ("previous_cursor", "文字列"),
])
def test_request_item_that_is_not_a_cursor_fails(tmp_path, name, kind):
    assert messages_of(tmp_path, with_cursor_rows(request=(name, kind))) == [
        f"詳細定義「{op}」{NO_REQUEST_CURSOR}" for op in ("API-001", "API-004")]


@pytest.mark.parametrize("name, kind", [
    ("has_cursor", "真偽値"), ("has_cursor", "文字列"), ("hasCursor", "boolean"), ("has_next_page", "真偽値"), ("page_info.has_next_page", "文字列"),
    ("previous_cursor", "文字列または null"), ("prev_cursor", "文字列"), ("previousCursor", "string"), ("previous_page_token", "文字列"),
    ("start_cursor", "文字列"), ("cursor_enabled", "真偽値"), ("next_cursor", "boolean"),
])
def test_response_item_that_is_not_a_next_cursor_fails(tmp_path, name, kind):
    assert messages_of(tmp_path, with_cursor_rows(response=(name, kind))) == [
        f"詳細定義「{op}」{NO_RESPONSE_CURSOR}" for op in ("API-001", "API-004")]


@pytest.mark.parametrize("name", [
    "cursor", "page_cursor", "after", "page_token", "pageToken", "starting_after", "page[cursor]", "issue_cursor", "hash_cursor",
])
def test_request_cursor_names_pass(tmp_path, name):
    assert check(tmp_path, with_cursor_rows(request=(name, "文字列"))) == []


@pytest.mark.parametrize("name", [
    "next_cursor", "nextCursor", "end_cursor", "page_info.end_cursor", "next_page_token", "cursor", "meta.next_cursor", "links.next",
])
def test_response_cursor_names_pass(tmp_path, name):
    assert check(tmp_path, with_cursor_rows(response=(name, "文字列または null"))) == []


def test_previous_cursor_beside_next_cursor_passes(tmp_path):
    row = "| `next_cursor` | 文字列または null |"
    text = sample_text().replace(row, "| `previous_cursor` | 文字列または null | 前のページの値 |\n| `has_cursor` | 真偽値 | 続きの有無 |\n" + row)
    assert check(tmp_path, text) == []


def test_operation_out_of_paging_scope_passes(tmp_path):
    lines = without_paging_items(sample_text()).replace(
        "API-001 と API-004 に適用する。", "API-001 と API-004 には適用しない。").splitlines()
    text = "\n".join(line for line in lines if not line.startswith("ページに分ける前に"))
    assert check(tmp_path, text) == []


def test_paging_target_is_guessed_from_summary(tmp_path):
    """章に対象の操作ID が無いときは、概要が「一覧」の GET を対象にする。"""
    text = replaced("API-001 と API-004 に適用する。\n", "全部の一覧に適用する。\n")
    text = "\n".join(line for line in without_paging_items(text).splitlines() if not line.startswith("ページに分ける前に"))
    messages = messages_of(tmp_path, text)
    assert {m[:13] for m in messages} == {"詳細定義「API-001」", "詳細定義「API-004」"} and len(messages) == 4, messages


# ---- 204 の書き方 ----

@pytest.mark.parametrize("note", [
    "レスポンスボディなし。", "レスポンスボディはない。", "レスポンス本文なし。", "レスポンスのボディーはありません。", "本文は返さない。", "ボディは空。",
    "(レスポンスボディなし)", "レスポンスボディを含まない。", "本文なし。",
])
def test_no_content_notations_pass(tmp_path, note):
    assert check(tmp_path, replaced("204 を返す。本文なし。", f"204 を返す。{note}")) == []
    assert check(tmp_path, replaced("204 を返す。本文なし。", f"204 No Content を返し、{note}")) == []


def test_missing_response_table_still_fails(tmp_path):
    for note in ("200 を返す。", "200 を返す。本文は空の配列になることがある。", "200 を返す。本文なしのときは 404 にする。"):
        messages = messages_of(tmp_path, replaced("204 を返す。本文なし。", note))
        assert len(messages) == 1 and "の列を持つ表がありません" in messages[0], (note, messages)


# ---- SKILL.md、README、マニフェスト ----

def test_skill_describes_required_sections():
    text = (SKILL / "SKILL.md").read_text(encoding="utf-8")
    for heading in ("起動条件", "入力の聞き取り項目", "作成手順", "検査手順", "完了条件"):
        assert f"\n## {heading}\n" in text


def test_skill_is_listed_in_readme_and_manifests():
    readme = PLUGIN_README.read_text(encoding="utf-8")
    for path in (
        "skills/api-design-writer/SKILL.md",
        "skills/api-design-writer/templates/api-design.md",
        "skills/api-design-writer/samples/equipment-booking-sample.md",
        "skills/api-design-writer/scripts/api-design-check.py",
        "tests/test_api_design_check.py",
    ):
        assert f"| `{path}` |" in readme, f"README の収録物に {path} がない"
    count = len([p for p in (PLUGIN / "skills").iterdir() if (p / "SKILL.md").is_file()])
    assert f"Skill {count} 本" in readme
    assert "/docs-tools:api-design-writer" in readme
    assert "/docs-tools:api-design-writer" in (ROOT / "README.md").read_text(encoding="utf-8")
    manifest = json.loads((PLUGIN / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))
    assert "api-design-writer" in manifest["description"]
    assert {"api-design", "rest-api"} <= set(manifest["keywords"])
    marketplace = json.loads((ROOT / ".claude-plugin" / "marketplace.json").read_text(encoding="utf-8"))
    entry = next(p for p in marketplace["plugins"] if p["name"] == "docs-tools")
    assert "api-design-writer" in entry["description"]
