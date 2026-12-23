"""adr-writer の検査スクリプト・サンプル・テンプレートのテスト。実行: python3 -m pytest plugins/docs-tools/tests

同梱サンプルを一時ディレクトリへ写し、1か所ずつ壊して、狙った誤りが出ることを確かめる。
"""

from pathlib import Path
import ast
import os
import re
import shutil
import subprocess
import sys

import pytest


SKILL = Path(__file__).resolve().parents[1] / "skills/adr-writer"
SCRIPT = SKILL / "scripts/adr-check.py"
SAMPLES = SKILL / "samples"
TEMPLATES = sorted((SKILL / "templates").glob("*.md"))

VM = "0001-run-on-single-vm.md"
IDP = "0002-use-company-idp-with-oidc.md"
CONTAINER = "0003-move-to-managed-containers.md"
SECTIONS = ("背景", "検討した選択肢", "決定", "影響", "見直し条件")

EXPECTED_LIST = f"""# ADR 一覧

| 番号 | 題 | ステータス | 決定日 | 置き換える ADR | 置き換え先 |
|---|---|---|---|---|---|
| [ADR-0001]({VM}) | 備品予約システムを仮想マシン1台とマネージドデータベースで動かす | 置き換え済み | 2026-04-14 | なし | [ADR-0003]({CONTAINER}) |
| [ADR-0002]({IDP}) | 備品予約システムの認証を社内の認証基盤とのOIDC連携にする | 承認 | 2026-04-21 | なし | なし |
| [ADR-0003]({CONTAINER}) | 備品予約システムの実行環境をマネージドコンテナ2つに切り替える | 承認 | 2026-09-08 | [ADR-0001]({VM}) | なし |
"""


def run(*args):
    return subprocess.run(
        [sys.executable, str(SCRIPT), *map(str, args)],
        capture_output=True, text=True, encoding="utf-8", timeout=60,
        env={**os.environ, "PYTHONUTF8": "1"},
    )


@pytest.fixture
def adr_dir(tmp_path):
    folder = tmp_path / "adr"
    shutil.copytree(SAMPLES, folder)
    return folder


def edit(path, old, new):
    text = path.read_text(encoding="utf-8")
    assert old in text
    path.write_text(text.replace(old, new, 1), encoding="utf-8")


def drop_section(path, name, keep_heading=False):
    """章を消す。keep_heading なら見出しだけを残す。"""
    text = path.read_text(encoding="utf-8")
    new, count = re.subn(
        rf"^## {name}\n.*?(?=^## |\Z)", f"## {name}\n\n" if keep_heading else "",
        text, flags=re.MULTILINE | re.DOTALL,
    )
    assert count == 1
    path.write_text(new, encoding="utf-8")


def assert_fails(folder, *messages):
    result = run(folder)
    assert result.returncode == 1, result.stdout + result.stderr
    assert result.stdout == "", "誤りがあるときは一覧を出さない"
    for message in messages:
        assert message in result.stderr, result.stderr
    return result.stderr


# ---- 同梱サンプルと一覧 ----


def test_samples_pass_and_list_is_printed():
    result = run(SAMPLES)
    assert result.returncode == 0, result.stderr
    assert result.stderr == ""
    assert result.stdout == EXPECTED_LIST


def test_output_in_same_folder_can_be_regenerated(adr_dir):
    index = adr_dir / "README.md"
    for _ in range(2):
        result = run(adr_dir, "--output", index)
        assert (result.returncode, result.stdout, result.stderr) == (0, "", "")
        assert index.read_text(encoding="utf-8") == EXPECTED_LIST


def test_output_in_other_folder_has_working_links(adr_dir):
    index = adr_dir.parent / "index.md"
    assert run(adr_dir, "--output", index).returncode == 0
    hrefs = re.findall(r"\]\(([^)]+)\)", index.read_text(encoding="utf-8"))
    assert len(hrefs) == 5
    assert all((index.parent / href).is_file() for href in hrefs), hrefs


def test_output_is_kept_when_check_fails(adr_dir):
    index = adr_dir / "README.md"
    index.write_text("前回の一覧\n", encoding="utf-8")
    edit(adr_dir / IDP, "ステータス: 承認", "ステータス: 確定")
    assert run(adr_dir, "--output", index).returncode == 1
    assert index.read_text(encoding="utf-8") == "前回の一覧\n"


def test_output_never_overwrites_adr(adr_dir):
    before = (adr_dir / VM).read_text(encoding="utf-8")
    assert run(adr_dir, "--output", adr_dir / VM).returncode == 2
    assert (adr_dir / VM).read_text(encoding="utf-8") == before


# ---- 必須項目 ----


@pytest.mark.parametrize("name", SECTIONS)
def test_missing_section(adr_dir, name):
    drop_section(adr_dir / IDP, name)
    assert_fails(adr_dir, f"{IDP}: 必須の章「## {name}」がありません", "エラー: 1件")


@pytest.mark.parametrize("name", SECTIONS)
def test_empty_section(adr_dir, name):
    drop_section(adr_dir / IDP, name, keep_heading=True)
    assert_fails(adr_dir, f"{IDP}: 章「## {name}」の中身がありません", "エラー: 1件")


@pytest.mark.parametrize("line, key", [
    ("- ステータス: 承認\n", "ステータス"),
    ("- 決定日: 2026-04-21\n", "決定日"),
    ("- 決定者: 情報システム課長\n", "決定者"),
    ("- 置き換える ADR: なし\n", "置き換える ADR"),
    ("- 置き換え先: なし\n", "置き換え先"),
])
def test_missing_field(adr_dir, line, key):
    edit(adr_dir / IDP, line, "")
    assert_fails(adr_dir, f"{IDP}: 必須の項目「{key}」が無いか、空です", "エラー: 1件")


@pytest.mark.parametrize("old, new, message", [
    pytest.param("ステータス: 承認", "ステータス: 確定", "ステータス「確定」は使えません", id="status"),
    pytest.param("2026-04-21", "2026-02-30", "決定日「2026-02-30」が", id="impossible-date"),
    pytest.param("2026-04-21", "2026/04/21", "決定日「2026/04/21」が", id="date-format"),
    pytest.param("2026-04-21", "未定", "決定日を「未定」にできるのは", id="undecided-date"),
    pytest.param("# ADR-0002: ", "# ", "題がありません", id="title"),
    pytest.param("# ADR-0002: ", "# ADR-0009: ", "題の番号 ADR-0009 とファイル名の番号 0002 が違います", id="number"),
    pytest.param("- 決定者: ", "- 決定日: 2026-04-22\n- 決定者: ", "項目「決定日」が2回以上あります", id="twice"),
    pytest.param("改修に4日かかる", "TODO", "仮置きの文が残っています: TODO", id="todo"),
    pytest.param("改修に4日かかる", "<改修の日数>", "仮置きの文が残っています: <改修の日数>", id="placeholder"),
])
def test_broken_content(adr_dir, old, new, message):
    edit(adr_dir / IDP, old, new)
    assert_fails(adr_dir, f"{IDP}: ", message, "エラー: 1件")


def test_single_option(adr_dir):
    path = adr_dir / IDP
    lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
    path.write_text(
        "".join(line for line in lines if not line.startswith(("| 案A", "| 案C"))), encoding="utf-8"
    )
    assert_fails(adr_dir, "選択肢が2つ以上ありません", "エラー: 1件")


def test_section_only_in_code_or_comment_is_missing(adr_dir):
    path = adr_dir / IDP
    drop_section(path, "影響")
    drop_section(path, "決定")
    with path.open("a", encoding="utf-8") as f:
        f.write("\n```\n## 影響\n\n例\n```\n\n<!--\n## 決定\n\n例\n-->\n")
    assert_fails(adr_dir, "「## 影響」がありません", "「## 決定」がありません", "エラー: 2件")


def test_placeholder_words_in_code_are_allowed(adr_dir):
    edit(adr_dir / IDP, "改修に4日かかる", "改修に4日かかる。`TODO` と `<名前>` は例")
    assert run(adr_dir).returncode == 0


# ---- 番号とファイル名 ----


def test_duplicate_number(adr_dir):
    copy = "0002-another.md"
    shutil.copy(adr_dir / IDP, adr_dir / copy)
    assert_fails(adr_dir, f"番号 0002 が重複しています: {copy}、{IDP}", "エラー: 1件")


@pytest.mark.parametrize("name", ["2-auth.md", "0004 auth.md", "adr-auth.md"])
def test_misnamed_adr_is_not_skipped(adr_dir, name):
    shutil.copy(adr_dir / IDP, adr_dir / name)
    assert_fails(adr_dir, f"{name}: ファイル名が", "エラー: 1件")


def test_not_utf8(adr_dir):
    (adr_dir / IDP).write_bytes("# 題".encode("shift_jis"))
    assert_fails(adr_dir, f"{IDP}: UTF-8 のファイルとして読めません")


def test_empty_folder_and_missing_folder(tmp_path):
    assert_fails(tmp_path, "がありません")
    assert run(tmp_path / "missing").returncode == 2


# ---- 置き換え関係 ----


LINK_VM = f"[ADR-0001]({VM})"
LINK_CONTAINER = f"[ADR-0003]({CONTAINER})"


@pytest.mark.parametrize("name, old, new, message", [
    pytest.param(CONTAINER, f"置き換える ADR: {LINK_VM}", "置き換える ADR: なし",
                 f"{CONTAINER} の「置き換える ADR」に {VM} がありません", id="no-forward-link"),
    pytest.param(VM, f"置き換え先: {LINK_CONTAINER}", "置き換え先: なし",
                 f"{VM} の「置き換え先」に {CONTAINER} がありません", id="no-back-link"),
    pytest.param(VM, "ステータス: 置き換え済み", "ステータス: 承認",
                 "ステータスが「置き換え済み」ではなく「承認」です", id="old-still-accepted"),
    pytest.param(IDP, "ステータス: 承認", "ステータス: 置き換え済み",
                 "「置き換え先」が「なし」です", id="superseded-without-link"),
    pytest.param(CONTAINER, "ステータス: 承認", "ステータス: 提案",
                 f"置き換え先 {CONTAINER} のステータスが「提案」です", id="replaced-by-proposal"),
    pytest.param(CONTAINER, f"置き換える ADR: {LINK_VM}", "置き換える ADR: [ADR-0009](0009-none.md)",
                 "リンク先が置き場にありません: 0009-none.md", id="broken-link"),
    pytest.param(CONTAINER, f"置き換える ADR: {LINK_VM}", f"置き換える ADR: [ADR-0002]({VM})",
                 "番号 ADR-0002 とリンク先", id="link-number"),
    pytest.param(CONTAINER, f"置き換える ADR: {LINK_VM}", "置き換える ADR: ADR-0001",
                 "「置き換える ADR」は「なし」か", id="not-a-link"),
    pytest.param(CONTAINER, "置き換え先: なし", f"置き換え先: {LINK_CONTAINER}",
                 "自分自身を置き換える関係になっています", id="self"),
])
def test_broken_relation(adr_dir, name, old, new, message):
    edit(adr_dir / name, old, new)
    assert_fails(adr_dir, message)


def test_cycle(adr_dir):
    """両側のリンクとステータスがそろっていても、循環は誤りにする。"""
    edit(adr_dir / VM, "置き換える ADR: なし", f"置き換える ADR: {LINK_CONTAINER}")
    edit(adr_dir / CONTAINER, "置き換え先: なし", f"置き換え先: {LINK_VM}")
    edit(adr_dir / CONTAINER, "ステータス: 承認", "ステータス: 置き換え済み")
    assert_fails(adr_dir, f"置き換え関係が循環しています: {VM}、{CONTAINER}", "エラー: 1件")


def test_proposal_does_not_require_changing_old_adr(adr_dir):
    """SKILL.md の手順どおり、新しい側が提案の間は、古い側を承認のまま残せる。"""
    edit(adr_dir / CONTAINER, "ステータス: 承認", "ステータス: 提案")
    edit(adr_dir / CONTAINER, "決定日: 2026-09-08", "決定日: 未定")
    edit(adr_dir / VM, "ステータス: 置き換え済み", "ステータス: 承認")
    edit(adr_dir / VM, f"置き換え先: {LINK_CONTAINER}", "置き換え先: なし")
    result = run(adr_dir)
    assert result.returncode == 0, result.stderr


# ---- テンプレートとスクリプトの作り ----


def test_two_templates_exist():
    assert [path.name for path in TEMPLATES] == ["adr-full.md", "adr-light.md"]


@pytest.mark.parametrize("template", TEMPLATES, ids=lambda path: path.stem)
def test_template_fails_until_filled(tmp_path, template):
    target = tmp_path / "0001-example.md"
    text = template.read_text(encoding="utf-8")
    target.write_text(text, encoding="utf-8")
    assert_fails(tmp_path, "仮置きの文が残っています", "題がありません")

    filled = re.sub(r"<[^<>\n]+>", "記入済み", text.replace("ADR-NNNN", "ADR-0001"))
    target.write_text(filled, encoding="utf-8")
    result = run(tmp_path)
    assert result.returncode == 0, result.stderr
    assert "| 記入済み | 提案 | 未定 | なし | なし |" in result.stdout


def test_script_imports_only_offline_standard_library():
    """外部のライブラリと、通信や別のコマンドの実行に使うモジュールを読み込まない。"""
    imported = set()
    for node in ast.walk(ast.parse(SCRIPT.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            imported.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            imported.add(node.module)
    assert imported <= {"argparse", "datetime", "os", "re", "sys", "pathlib"}
