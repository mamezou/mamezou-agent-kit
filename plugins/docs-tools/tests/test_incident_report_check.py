"""incident-report-check.py の回帰検査。実行: python3 -m pytest plugins/docs-tools/tests

完成サンプルを1か所ずつ書き換えた文書を一時ディレクトリに作り、終了コードと [NG] の文言を比べる。
あわせて、テンプレート、入力メモ、SKILL.md、README、マニフェストが検査の決まりとずれないことを確かめる。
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
PLUGIN = TESTS.parent
ROOT = PLUGIN.parents[1]
SKILL = PLUGIN / "skills" / "incident-report-writer"
CHECK = SKILL / "scripts" / "incident-report-check.py"
MEMO = SKILL / "samples" / "incident-memo.md"
INTERNAL = SKILL / "samples" / "internal-postmortem-sample.md"
CUSTOMER = SKILL / "samples" / "customer-report-sample.md"
TEMPLATES = (SKILL / "templates" / "internal-postmortem.md", SKILL / "templates" / "customer-report.md")
NG_LINE = re.compile(r"\[NG\] (文書全体|[0-9]+行目): (.*)")


def load_module():
    spec = importlib.util.spec_from_file_location("incident_report_check", CHECK)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


MODULE = load_module()


def run(*paths):
    """(終了コード, [(場所, 文言)], 出力の全文) を返す。"""
    stdout, stderr = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
        code = MODULE.main([str(CHECK), *map(str, paths)])
    found = [m.groups() for m in map(NG_LINE.fullmatch, stdout.getvalue().splitlines()) if m]
    return code, found, stdout.getvalue() + stderr.getvalue()


def replaced(text, old, new):
    assert text.count(old) == 1, f"「{old}」が1回だけあるはず"
    return text.replace(old, new)


def run_changed(tmp_path, sample, *changes):
    """サンプルに (old, new) の置き換えを順に当てて検査する。結果に、書き換えた全文を加えて返す。"""
    text = sample.read_text(encoding="utf-8")
    for old, new in changes:
        text = replaced(text, old, new)
    path = tmp_path / "report.md"
    path.write_text(text, encoding="utf-8")
    return (*run(path), text)


def line_of(text, needle):
    """needle を含む最初の行を「N行目」で返す。"""
    return f"{text[:text.index(needle)].count(chr(10)) + 1}行目"


INVESTIGATING = ("| 原因の状況 | 確定 |", "| 原因の状況 | 調査中 |")
# 完成サンプルを、原因が調査中の正しい文書に書き換える
CUSTOMER_INVESTIGATING = (
    INVESTIGATING,
    ("原因は、夜間に行う集計処理が設定の不備で朝に動き、打刻の登録を妨げたことです。",
     "原因は調査中です。夜間の集計処理が影響した可能性があります。"),
    ("原因は、定時に動く処理の管理の仕組みを前日に切り替えた際、集計処理の時刻の設定に不備があったことです。",
     "原因はまだ特定できていません。2026-09-18 までに改めてご報告します。"),
)


# ---- 合格する文書 ----

@pytest.mark.parametrize("paths", [(INTERNAL,), (CUSTOMER,), (INTERNAL, CUSTOMER)], ids=["internal", "customer", "pair"])
def test_samples_pass(paths):
    code, found, output = run(*paths)
    assert (code, found) == (0, []), output
    assert output.splitlines()[-1] == "NG: 0件"


def test_investigating_report_passes(tmp_path):
    code, found, output, _ = run_changed(tmp_path, CUSTOMER, *CUSTOMER_INVESTIGATING)
    assert (code, found) == (0, []), output


@pytest.mark.parametrize("old, new", [
    pytest.param("## 概要\n", "## 1. 概要\n", id="numbered-heading"),
    pytest.param("発生から復旧まで 33 分かかった。", "発生から復旧まで約 30 分かかった。", id="rounded-duration"),
    pytest.param("発生から復旧まで 33 分かかった。", "復旧時間は３３分だった。", id="full-width-digits"),
    pytest.param("発生から復旧まで 33 分かかった。", "復旧時間の目標は 15 分である。", id="target-duration"),
    pytest.param("発生から復旧まで 33 分かかった。", "次は復旧時間を 15 分以内にする。", id="duration-limit"),
    pytest.param("| 復旧時間 | 33分 |", "| 復旧時間 | 33 分間 |", id="duration-suffix"),
    pytest.param("## 概要\n", "## 概要\n\n```text\nTODO 原因は不明\n```\n", id="code-block"),
    pytest.param("| 2026-09-08 08:52 | 検知 |", "| 2026-09-08 08:47 | 検知 |", id="same-time"),
    pytest.param("## 再発防止策\n", "## 学んだこと\n\n警報が先に届いた。\n\n## 再発防止策\n", id="extra-section"),
])
def test_allowed_variations(tmp_path, old, new):
    code, found, output, _ = run_changed(tmp_path, INTERNAL, (old, new))
    assert (code, found) == (0, []), output


# ---- 種類ごとの違反 ----

@pytest.mark.parametrize("sample", [INTERNAL, CUSTOMER], ids=["internal", "customer"])
@pytest.mark.parametrize("name", MODULE.REQUIRED)
def test_missing_section(tmp_path, sample, name):
    text = sample.read_text(encoding="utf-8")
    text, count = re.subn(rf"^## {name}\n.*?(?=^## |\Z)", "", text, flags=re.MULTILINE | re.DOTALL)
    assert count == 1
    path = tmp_path / "report.md"
    path.write_text(text, encoding="utf-8")
    code, found, output = run(path)
    assert (code, found) == (1, [("文書全体", f"必須の章「{name}」がありません")]), output


@pytest.mark.parametrize("sample", [INTERNAL, CUSTOMER], ids=["internal", "customer"])
def test_section_order(tmp_path, sample):
    """概要を末尾へ移すと、章の順の違反だけが出る。"""
    text = sample.read_text(encoding="utf-8")
    summary = re.search(r"^## 概要\n.*?(?=^## )", text, flags=re.MULTILINE | re.DOTALL).group(0)
    path = tmp_path / "report.md"
    path.write_text(replaced(text, summary, "").rstrip("\n") + "\n\n" + summary, encoding="utf-8")
    code, found, output = run(path)
    order = "、".join(MODULE.REQUIRED)
    assert (code, found) == (1, [("文書全体", f"必須の章の順が違います。{order}の順に並べる")]), output


@pytest.mark.parametrize("name", MODULE.HEADER_ITEMS)
def test_missing_header_item(tmp_path, name):
    text, count = re.subn(rf"^\| {name} \|.*\n", "", CUSTOMER.read_text(encoding="utf-8"), count=1, flags=re.MULTILINE)
    assert count == 1
    path = tmp_path / "report.md"
    path.write_text(text, encoding="utf-8")
    code, found, output = run(path)
    assert (code, found) == (1, [("3行目", f"冒頭の表に「{name}」の行がありません")]), output


@pytest.mark.parametrize("old, new, expected", [
    pytest.param("| 対象のサービス | 勤怠管理サービス (架空の Web サービス) |", "| 対象のサービス | |",
                 "冒頭の表の「対象のサービス」が記入されていません", id="blank-header"),
    pytest.param("| 報告日 | 2026-09-11 |", "| 報告日 | 2026-09-31 |", "冒頭の表の「報告日」の「2026-09-31」が", id="bad-report-date"),
    pytest.param("| 問い合わせ | 47 件 |", "| 問い合わせ | 未定 |", "章「影響範囲」の表の「影響」が記入されていません", id="blank-impact"),
    pytest.param("| 製品の文書、実行ログ |", "| |", "章「原因」の表の「根拠または確認予定」が記入されていません", id="blank-evidence"),
    pytest.param("| 開発チーム | 2026-10-30 | 未着手 |", "| なし | 2026-10-30 | 未着手 |",
                 "章「再発防止策」の表の「担当」が記入されていません", id="no-owner"),
    pytest.param("| 開発チーム | 2026-10-30 | 未着手 |", "| 開発チーム | 来月 | 未着手 |", "の期限「来月」が", id="bad-due"),
    pytest.param("| 問い合わせ | 47 件 |", "| 問い合わせ | TODO |", "未記入の印「TODO」が残っています", id="placeholder"),
    pytest.param("影響を受けたのは、障害の間に打刻をした利用者である。", "> 説明文が残った。",
                 "テンプレートの書き方の説明", id="leftover-quote"),
    pytest.param("| 2026-09-08 09:14 | 対応 |", "| 2026-09-08 09:04 | 対応 |",
                 "時系列が逆転しています。「2026-09-08 09:04」が 51行目の「2026-09-08 09:08」より前です", id="reversed-time"),
    pytest.param("| 2026-09-08 09:14 | 対応 |", "| 9:14 | 対応 |", "時系列の時刻「9:14」が", id="bad-time"),
    pytest.param("| 発生日時 | 2026-09-08 08:47 |", "| 発生日時 | 2026-09-08 08:52 |",
                 "冒頭の表の「発生日時」の「2026-09-08 08:52」が、時系列の「発生」", id="start-mismatch"),
    pytest.param("| 復旧日時 | 2026-09-08 09:20 |", "| 復旧日時 | 2026-09-08 09:15 |",
                 "冒頭の表の「復旧日時」の「2026-09-08 09:15」が、時系列の「復旧」", id="end-mismatch"),
    pytest.param("| 復旧時間 | 33分 |", "| 復旧時間 | 28分 |",
                 "冒頭の表の「復旧時間」の「28分」が、時系列の「発生」", id="duration-mismatch"),
    pytest.param("発生から復旧まで 33 分かかった。", "発生から復旧まで 28 分かかった。",
                 "本文の「発生から復旧まで 28 分」が、時系列の「発生」", id="body-duration-mismatch"),
    pytest.param("発生から復旧まで 33 分かかった。", "復旧時間は約1時間だった。",
                 "本文の「復旧時間は約1時間」が、時系列の「発生」", id="rounded-too-far"),
    pytest.param("処理が通常より長引いた可能性がある", "処理が通常より長引いた",
                 "未確定の原因を断定しています。区分が「推測」の", id="guess-asserted"),
    pytest.param("打刻が消えたという問い合わせ 2 件と、この障害との関係", "打刻が消えた原因は、この障害である",
                 "未確定の原因を断定しています。区分が「未確認」の", id="unknown-asserted"),
    pytest.param("集計バッチは、処理が終わるまで打刻テーブルをロックする。", "集計バッチが打刻テーブルをロックした可能性がある。",
                 "区分が「事実」の", id="guess-labelled-fact"),
])
def test_single_violation(tmp_path, old, new, expected):
    code, found, output, text = run_changed(tmp_path, INTERNAL, (old, new))
    assert code == 1, output
    assert len(found) == 1 and expected in found[0][1], output
    assert found[0][0] == line_of(text, new), output


@pytest.mark.parametrize("kind, expected", [
    ("経過", "時系列に区分「復旧」の行がありません"),
    ("仮復旧", "章「時系列」の表の「区分」の「仮復旧」は使えません"),
])
def test_recovery_row_is_required(tmp_path, kind, expected):
    code, found, output, _ = run_changed(tmp_path, INTERNAL, ("| 2026-09-08 09:20 | 復旧 |", f"| 2026-09-08 09:20 | {kind} |"))
    assert code == 1 and any(expected in message for _, message in found), output


def test_duplicate_recovery_row(tmp_path):
    code, found, output, _ = run_changed(tmp_path, INTERNAL, ("| 2026-09-08 09:40 | 対応 |", "| 2026-09-08 09:40 | 復旧 |"))
    assert code == 1 and len(found) == 1, output
    assert "時系列に区分「復旧」の行が2つあります" in found[0][1]


def test_timeline_recovery_change_reports_every_mismatch(tmp_path):
    """時系列の復旧だけを直すと、冒頭の表の2項目と本文の時間がすべて不一致になる。"""
    code, found, output, _ = run_changed(tmp_path, INTERNAL, ("| 2026-09-08 09:20 | 復旧 |", "| 2026-09-08 09:25 | 復旧 |"))
    assert code == 1 and len(found) == 3, output
    assert "「2026-09-08 09:25」と一致しません" in found[0][1]
    assert all("「38分」と一致しません" in message for _, message in found[1:]), output


@pytest.mark.parametrize("sentence", [
    "原因はデータベースの故障です。",
    "設定の変更が原因で、打刻が失敗しました。",
    "原因を特定しました。",
    "集計処理に起因する障害です。",
    "原因は設定の誤りであり、影響の範囲は調査中です。",
])
def test_investigating_report_rejects_assertion(tmp_path, sentence):
    target = "原因は調査中です。夜間の集計処理が影響した可能性があります。"
    code, found, output, text = run_changed(tmp_path, CUSTOMER, *CUSTOMER_INVESTIGATING, (target, sentence))
    assert code == 1 and len(found) == 1, output
    assert found[0][0] == line_of(text, sentence), output
    assert found[0][1].startswith("未確定の原因を断定しています。原因の状況が「調査中」なのに"), output


def test_confirmed_without_fact_is_rejected(tmp_path):
    code, found, output, text = run_changed(
        tmp_path, INTERNAL,
        ("| 事実 | 新しいスケジューラーは、", "| 推測 | 可能性: 新しいスケジューラーは、"),
        ("| 事実 | 集計バッチは、", "| 推測 | 可能性: 集計バッチは、"),
    )
    assert code == 1 and len(found) == 1, output
    assert found[0][0] == line_of(text, "## 原因\n")
    assert "原因の表に区分が「事実」の行がない" in found[0][1]


@pytest.mark.parametrize("sentence, expected", [
    ("原因は設定の誤りである。", True),
    ("直前の変更が原因だった。", True),
    ("原因が判明した。", True),
    ("原因は設定の誤りと考えられる。", False),
    ("原因は特定に至っていない。", False),
    ("原因は判明しておらず、調べている。", False),
    ("原因は特定できておりません。", False),
    ("何が原因かを調べる。", False),
    ("原因は次の表のとおりである。", False),
    ("原因は、判明次第お知らせします。", False),
    ("原因を特定した後に、対策を決める。", False),
    ("原因の調査を続ける。", False),
])
def test_asserts_cause(sentence, expected):
    assert MODULE.asserts_cause(sentence) is expected


@pytest.mark.parametrize("value, minutes", [
    ("53分", 53), ("53 分間", 53), ("1時間", 60), ("1時間20分", 80), ("1時間半", 90), ("１時間５分", 65),
    ("1日2時間", 1560), ("", None), ("約1時間", None), ("1:20", None),
])
def test_parse_duration(value, minutes):
    assert MODULE.parse_duration(value) == minutes


# ---- 2つの文書の照合 ----

def test_pair_mismatch(tmp_path):
    """単独では正しい顧客向け文書でも、社内向けと原因の状況が違えば出す。"""
    _, found, output, text = run_changed(tmp_path, CUSTOMER, *CUSTOMER_INVESTIGATING)
    assert found == [], output
    path = tmp_path / "report.md"
    code, found, output = run(INTERNAL, path)
    assert code == 1 and len(found) == 1, output
    assert found[0][0] == line_of(text, "| 原因の状況 |")
    assert found[0][1].startswith("「原因の状況」の「調査中」が、障害番号が同じ"), output

    path.write_text(replaced(text, "| 障害番号 | INC-2026-014 |", "| 障害番号 | INC-2026-015 |"), encoding="utf-8")
    assert run(INTERNAL, path)[0] == 0


# ---- 不良例、テンプレート、引数 ----

def test_bad_example_output_and_readme_commands():
    script = "plugins/docs-tools/skills/incident-report-writer/scripts/incident-report-check.py"
    target = "plugins/docs-tools/tests/fixtures/incident-report-bad.md"
    result = subprocess.run(
        [sys.executable, script, target], cwd=ROOT, capture_output=True, text=True, encoding="utf-8", timeout=60,
        env={**os.environ, "PYTHONIOENCODING": "utf-8"},
    )
    assert (result.returncode, result.stderr) == (1, ""), result.stdout
    basis = "時系列の「発生」(31行目) から「復旧」(34行目) までの「33分」と一致しません"
    assert result.stdout.splitlines() == [
        f"検査: {target}",
        "[NG] 文書全体: 必須の章「恒久対応」がありません",
        "[NG] 7行目: 冒頭の表の「対象のサービス」が記入されていません (「」)",
        f"[NG] 10行目: 冒頭の表の「復旧時間」の「20分」が、{basis}",
        f"[NG] 16行目: 本文の「発生から復旧まで 25 分」が、{basis}",
        "[NG] 17行目: 未確定の原因を断定しています。原因の状況が「調査中」なのに「原因はデータベースの故障です。」と言い切っている",
        "[NG] 23行目: 未記入の印「TODO」が残っています",
        "[NG] 33行目: 時系列が逆転しています。「2026-09-08 09:00」が 32行目の「2026-09-08 09:14」より前です。古い順に並べる",
        "[NG] 40行目: 未確定の原因を断定しています。区分が「推測」の「集計処理がデータベースを占有した」に、"
        "「可能性がある」など推測と分かる表現がない",
        "[NG] 50行目: 再発防止策「監視を強化します」の期限「未定」が YYYY-MM-DD の実在する日付ではありません",
        "NG: 9件",
    ]
    readme = (PLUGIN / "README.md").read_text(encoding="utf-8")
    samples = "plugins/docs-tools/skills/incident-report-writer/samples"
    assert (f"python3 {script} \\\n  {samples}/internal-postmortem-sample.md \\\n"
            f"  {samples}/customer-report-sample.md\n") in readme
    assert f"python3 {script} \\\n  {target}\n" in readme


@pytest.mark.parametrize("template", TEMPLATES, ids=[t.stem for t in TEMPLATES])
def test_template_has_every_field_and_fails_until_filled(template):
    """テンプレートは必須の章、表、列がそろい、未記入と説明文だけが違反になる。"""
    code, found, output = run(template)
    assert code == 1, output
    text = template.read_text(encoding="utf-8")
    for name in MODULE.REQUIRED:
        assert f"\n## {name}\n" in text
    messages = [message for _, message in found if not message.startswith("テンプレートの書き方の説明")]
    assert len(messages) < len(found)
    expected = [f"冒頭の表の「{name}」が記入されていません (「」)" for name in MODULE.HEADER_ITEMS[1:]]
    expected += [
        f"章「{name}」の表に行がありません" if name in MODULE.REQUIRED_TABLES else f"章「{name}」に記入がありません"
        for name in MODULE.REQUIRED
    ]
    assert messages == expected, output


def test_usage_and_missing_file(tmp_path):
    assert run()[0] == 2
    code, _, output = run(INTERNAL, tmp_path / "missing.md")
    assert code == 2 and "文書を読めません" in output


# ---- 入力メモ、SKILL.md、README、マニフェスト ----

def test_samples_are_complete_and_traceable_to_memo():
    """3つのサンプルに未記入の印がなく、完成サンプルの件数と時刻が入力メモにある。"""
    memo = MEMO.read_text(encoding="utf-8")
    for path in (MEMO, INTERNAL, CUSTOMER):
        assert not MODULE.PLACEHOLDER.search(path.read_text(encoding="utf-8")), path.name
    for path in (INTERNAL, CUSTOMER):
        text = path.read_text(encoding="utf-8")
        for fact in ("INC-2026-014", "38 社", "1,216 人"):
            assert fact in text and fact in memo, (path.name, fact)
        timeline = re.findall(r"^\| 2026-(09)-(0[78]) ([0-9]{2}:[0-9]{2}) \|", text, flags=re.MULTILINE)
        assert len(timeline) >= 7
        for month, day, clock in timeline:
            assert f"{month}/{day} {clock}" in memo, (path.name, day, clock)


def test_customer_sample_hides_internal_names():
    text = CUSTOMER.read_text(encoding="utf-8")
    for word in ("チーム", "CHG-", "テーブル", "バッチ", "Runbook", "チャット"):
        assert word not in text, word


def test_skill_is_short_and_describes_workflow():
    text = (SKILL / "SKILL.md").read_text(encoding="utf-8")
    _, front, body = text.split("---\n", 2)
    description = re.search(r"^description: (.*)$", front, flags=re.MULTILINE).group(1)
    assert len(description) <= 180, len(description)
    assert len(body) < 5000, len(body)
    for heading in ("## 発動条件と使い分け", "## 入力として必要な情報", "## 事実・推測・未確認の書き分け",
                    "### 社内向けポストモーテム", "### 顧客向け障害報告書"):
        assert f"\n{heading}\n" in body, heading
    # 手順に書いた章の並びは、検査スクリプトが求める並びと同じにする
    assert f"章は「{'、'.join(MODULE.REQUIRED)}」の順に並べる" in body
    for path in re.findall(r"`((?:templates|samples|scripts|references)/[^`]+)`", body):
        assert (SKILL / path).is_file(), path


def test_skill_is_listed_in_readme_and_manifests():
    readme = (PLUGIN / "README.md").read_text(encoding="utf-8")
    for path in (
        "skills/incident-report-writer/SKILL.md",
        "skills/incident-report-writer/templates/*.md",
        "skills/incident-report-writer/samples/*.md",
        "skills/incident-report-writer/references/*.md",
        "skills/incident-report-writer/scripts/incident-report-check.py",
        "tests/test_incident_report_check.py",
    ):
        assert f"| `{path}` |" in readme, f"README の収録物に {path} がない"
    assert "/docs-tools:incident-report-writer" in readme
    assert "/docs-tools:incident-report-writer" in (ROOT / "README.md").read_text(encoding="utf-8")
    manifest = json.loads((PLUGIN / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))
    assert "incident-report-writer" in manifest["description"]
    assert "incident-report" in manifest["keywords"]
    marketplace = json.loads((ROOT / ".claude-plugin" / "marketplace.json").read_text(encoding="utf-8"))
    entry = next(p for p in marketplace["plugins"] if p["name"] == "docs-tools")
    assert "incident-report-writer" in entry["description"]
