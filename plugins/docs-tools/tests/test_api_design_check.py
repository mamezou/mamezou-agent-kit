"""api-design-check.py の回帰検査。実行: python3 -m pytest plugins/docs-tools/tests

完成サンプルを1か所ずつ書き換えた文書を一時ディレクトリに作り、[NG] の行番号と文言、終了コードを比べる。
あわせて、テンプレート、README、プラグインマニフェストから Skill を発見できることを確かめる。
ネットワークには接続しない。
"""

from pathlib import Path
import importlib.util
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
    """別のプロセスで実行し、(終了コード, 標準出力, 標準エラー) を返す。"""
    result = subprocess.run(
        [sys.executable, str(CHECK), str(path)],
        capture_output=True, text=True, encoding="utf-8", timeout=60,
        env={**os.environ, "PYTHONIOENCODING": "utf-8"},
    )
    return result.returncode, result.stdout, result.stderr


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


def test_bad_example_matches_readme():
    """不良例の出力の全文が、README に載せた出力と同じ。"""
    script = "plugins/docs-tools/skills/api-design-writer/scripts/api-design-check.py"
    target = "plugins/docs-tools/tests/fixtures/api-design-bad.md"
    result = subprocess.run(
        [sys.executable, script, target], cwd=ROOT, capture_output=True, text=True, encoding="utf-8", timeout=60,
        env={**os.environ, "PYTHONIOENCODING": "utf-8"},
    )
    assert (result.returncode, result.stderr) == (1, ""), result.stdout
    command = f"python3 {script} \\\n  {target}\n"
    match = re.search(re.escape(command) + r"((?:# .*\n)+)```", PLUGIN_README.read_text(encoding="utf-8"))
    assert match, "README に api-design-bad.md の実行例と出力がない"
    assert match.group(1) == "".join(f"# {line}\n" for line in result.stdout.splitlines())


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
    "404 の `ITEM_NOT_FOUND` か `NO_SUCH_CODE` を返す。", "409 の `ITEM_NOT_FOUND`、404 の `NO_SUCH_CODE` を返す。",
    '```json\n{"error": {"code": "NO_SUCH_CODE"}}\n```',
    "| エラーコード | 備考 |\n|---|---|\n| ITEM_NOT_FOUND、NO_SUCH_CODE | 補助の表 |",
])
def test_undefined_error_code_elsewhere_fails(tmp_path, line):
    text = replaced("## ページング\n", f"{line}\n\n## ページング\n")
    messages = [m for _, m in check(tmp_path, text)]
    assert messages == ["エラーコード「NO_SUCH_CODE」がエラー体系の表に定義されていません"]


@pytest.mark.parametrize("line", [
    "状態は `CHECKED_OUT` になる。", "404 の `item_id` を記録する。", '```json\n{"code": "PROJECTOR"}\n```',
    "409 の `RESERVATION_CONFLICT` か `VERSION_MISMATCH` を返す。",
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
    text = text.replace("| API-008 | " + method + " | `/v1/reservations/{reservation_id}`", f"| API-008 | {method} | `/v1/cancel`")
    text = text.replace(f"### API-008 {method} /v1/reservations/{{reservation_id}}", f"### API-008 {method} /v1/cancel")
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
    assert check(tmp_path, text) == []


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
