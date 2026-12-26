"""requirements-check.py と、要件定義書のサンプル・テンプレートの回帰検査。

実行: python3 -m pytest plugins/docs-tools/tests

サンプルを1か所ずつ書き換えた文書を一時ディレクトリに作り、終了コードと [NG] の行を比べる。
ネットワークには接続しない。
"""

from pathlib import Path
import ast
import importlib.util
import json
import os
import re
import subprocess
import sys

import pytest


TESTS = Path(__file__).resolve().parent
PLUGIN = TESTS.parent
ROOT = PLUGIN.parent.parent
SKILL = PLUGIN / "skills" / "requirements-writer"
CHECK = SKILL / "scripts" / "requirements-check.py"
RUNBOOK_CHECK = PLUGIN / "skills" / "runbook-writer" / "scripts" / "runbook-check.py"
SAMPLE = SKILL / "samples" / "inspection-report-sample.md"
TEMPLATE = SKILL / "templates" / "requirements.md"
BAD = TESTS / "fixtures" / "requirements-bad.md"
SECTIONS = ("目的と範囲", "利用者と関係者", "用語定義", "業務フロー", "機能要件", "非機能要件", "制約条件", "未確認事項")

PRF1_TARGET = "| 当日の点検予定を表示する | 95 パーセンタイルで 2 秒以内 |"
PRF1_METHOD = "| 同時 45 人、点検記録 36,000 件の条件で、30 分間の負荷試験を行う |"
REQ4_CRITERION = "| 5 枚まで登録でき、6 枚目の追加を拒否する |"
INTRO = "優先度は、必須 (無ければ稼働できない)"


def load_module(path=CHECK):
    spec = importlib.util.spec_from_file_location(path.stem.replace("-", "_"), path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def run(path, cwd=None):
    """(終了コード, [NG] の行の一覧, 出力の全文) を返す。"""
    result = subprocess.run(
        [sys.executable, str(CHECK), str(path)],
        capture_output=True, text=True, encoding="utf-8", timeout=60, cwd=cwd,
        env={**os.environ, "PYTHONIOENCODING": "utf-8"},
    )
    problems = [line for line in result.stdout.splitlines() if line.startswith("[NG] ")]
    return result.returncode, problems, result.stdout + result.stderr


def run_text(tmp_path, text):
    path = tmp_path / "requirements.md"
    path.write_text(text, encoding="utf-8")
    return run(path)


def replaced(text, old, new):
    assert text.count(old) == 1, f"「{old}」が1回だけあるはず"
    return text.replace(old, new)


def sample_with(old, new):
    return replaced(SAMPLE.read_text(encoding="utf-8"), old, new)


def line_of(text, fragment):
    return next(i for i, line in enumerate(text.splitlines(), start=1) if fragment in line)


def target(value):
    return f"| 当日の点検予定を表示する | {value} |"


# ---- サンプル、不良例、テンプレート ----


def test_sample_passes():
    code, problems, output = run(SAMPLE)
    assert (code, problems) == (0, []), output
    assert output.splitlines()[-2:] == ["機能要件: 10件、非機能要件: 10件、未確認の欄: 0件", "NG: 0件"]


def test_sample_uptime_matches_downtime():
    text = SAMPLE.read_text(encoding="utf-8")
    uptime, minutes = re.search(r"稼働率 ([0-9.]+)% 以上 \(停止は月間 ([0-9]+) 分以内\)", text).groups()
    hours = re.search(r"月 ([0-9]+) 時間を分母", text).group(1)
    assert int(hours) == 13 * 20
    assert int(hours) * 60 * (100 - float(uptime)) / 100 == pytest.approx(int(minutes))


def test_bad_example_reports_every_problem_with_line_and_reason():
    code, problems, output = run(BAD)
    assert code == 1, output
    assert problems == [
        "[NG] 必須の章「制約条件」がありません",
        "[NG] 7行目: 先頭の表の「合意者」が未記入です",
        "[NG] 11行目: 範囲の表に「対象外」の行がありません",
        "[NG] 35行目: 参照した ID「REQ-009」が、どの表にも定義されていません",
        "[NG] 36行目: 業務フロー「BF-002」のアクター「総務担当」が、利用者と関係者の表にありません",
        "[NG] 36行目: 用語「仮押さえ」が、用語定義の表にありません",
        "[NG] 42行目: 機能要件「REQ-001」の「要件」に曖昧な表現「高速に」があります。条件か数値で書く",
        "[NG] 42行目: 機能要件「REQ-001」の「受け入れ基準」に曖昧な表現「適宜」があります。条件か数値で書く",
        "[NG] 43行目: 機能要件「REQ-002」の優先度「最優先」が「必須」、「推奨」、「任意」のどれでもありません",
        "[NG] 43行目: 機能要件「REQ-002」の「要件」に曖昧な表現「可能なら」があります。条件か数値で書く",
        "[NG] 45行目: 非機能要件に分類「システム環境」がありません。"
        "当てはまらないときは「システム環境は適用外: 理由」と書く",
        "[NG] 49行目: 非機能要件「NFR-AVL-001」の目標値「99.5%」に、合否の境 (以上、以内、未満など) がありません",
        "[NG] 50行目: 非機能要件「NFR-PRF-001」の目標値「十分に速い」に、測定できる単位付きの数値がありません",
        "[NG] 50行目: 非機能要件「NFR-PRF-001」の「測定方法」は「体感」で判定するため、測定できません",
    ]
    assert output.splitlines()[-1] == "NG: 14件"


def test_template_has_every_section_and_only_unfilled_problems():
    code, problems, output = run(TEMPLATE)
    assert code == 1, output
    assert any("未記入の印「<システム名>」" in p for p in problems), output
    for problem in problems:
        assert "未記入の印" in problem or "テンプレートの書き方の説明" in problem, problem


def test_every_template_mark_is_detected():
    pattern = load_module().PLACEHOLDER
    marks = re.findall(r"<[^<>\n]+>", TEMPLATE.read_text(encoding="utf-8"))
    assert marks and [m for m in marks if not pattern.fullmatch(m)] == []


# ---- 章と表 ----


@pytest.mark.parametrize("title", SECTIONS)
def test_missing_section_fails(tmp_path, title):
    code, problems, output = run_text(tmp_path, sample_with(f"\n## {title}\n", "\n## 別の章\n"))
    assert code == 1, output
    assert f"[NG] 必須の章「{title}」がありません" in problems, output


def test_section_order_and_duplicate_fail(tmp_path):
    text = SAMPLE.read_text(encoding="utf-8")
    swapped = text.replace("\n## 用語定義\n", "\n## 仮\n").replace(
        "\n## 利用者と関係者\n", "\n## 用語定義\n").replace("\n## 仮\n", "\n## 利用者と関係者\n")
    _, problems, output = run_text(tmp_path, swapped)
    assert any("章「用語定義」の順序が違います" in p for p in problems), output
    _, problems, output = run_text(tmp_path, text + "\n## 用語定義\n")
    assert any("必須の章「用語定義」が2回あります" in p for p in problems), output


@pytest.mark.parametrize("old, new, expected", [
    pytest.param("| 測定方法 |", "| 測り方 |", "章「非機能要件」の表に必須の列「測定方法」がありません", id="column"),
    pytest.param("\n| REQ-005 |", "\n\n| REQ-005 |", "区切りの行 (|---|) がありません", id="broken-by-blank-line"),
    pytest.param("| 最終更新日 | 2026-12-18 |", "| 最終更新日 | 2026-02-30 |", "最終更新日「2026-02-30」", id="date"),
    pytest.param("| 版 | 1.0 |\n", "", "先頭の表に「版」がありません", id="metadata"),
    pytest.param("\n目的: 紙の", "\n紙の", "「目的:」の行に", id="purpose"),
    pytest.param(PRF1_METHOD, "|  |", "「NFR-PRF-001」の「測定方法」が未記入です", id="empty"),
    pytest.param(PRF1_METHOD, "| 未定 (後日決定) |", "「NFR-PRF-001」の「測定方法」が未記入です", id="undecided"),
    pytest.param(PRF1_METHOD, "| <測定の方法> |", "未記入の印「<測定の方法>」", id="placeholder"),
    pytest.param(INTRO, "> 書き方の説明\n\n" + INTRO, "テンプレートの書き方の説明", id="leftover-quote"),
])
def test_structure_violations_fail(tmp_path, old, new, expected):
    code, problems, output = run_text(tmp_path, sample_with(old, new))
    assert code == 1, output
    assert any(expected in p for p in problems), output


# ---- 曖昧な表現と、測定できない基準 ----


@pytest.mark.parametrize("word", [
    "適宜", "随時", "可能なら", "可能であれば", "可能な限り", "できるだけ", "なるべく", "必要に応じ", "柔軟",
])
def test_discretion_fails_even_with_number(tmp_path, word):
    text = sample_with(REQ4_CRITERION, f"| {word}、5 枚まで登録できる |")
    code, problems, output = run_text(tmp_path, text)
    assert code == 1, output
    line = line_of(text, "| REQ-004 |")
    assert problems == [
        f"[NG] {line}行目: 機能要件「REQ-004」の「受け入れ基準」に曖昧な表現「{word}」があります。条件か数値で書く"
    ], output


@pytest.mark.parametrize("word", ["高速に", "十分に", "速やか", "適切に", "使いやす", "正しく", "期待どおり"])
def test_degree_fails_only_without_number(tmp_path, word):
    code, problems, output = run_text(tmp_path, sample_with(REQ4_CRITERION, f"| 写真を{word}登録する |"))
    assert code == 1, output
    assert any(f"「受け入れ基準」に曖昧な表現「{word}」" in p for p in problems), output
    code, problems, output = run_text(tmp_path, sample_with(REQ4_CRITERION, f"| 5 枚の写真を{word}登録する |"))
    assert (code, problems) == (0, []), output


@pytest.mark.parametrize("line", ["運用の体制は適宜見直す。", "- 画面は使いやすいこと"])
def test_vague_words_outside_requirement_tables_fail(tmp_path, line):
    code, problems, output = run_text(tmp_path, sample_with(INTRO, f"{line}\n\n{INTRO}"))
    assert code == 1 and len(problems) == 1 and "曖昧な表現" in problems[0], output


@pytest.mark.parametrize("value, expected", [
    ("速い", "測定できる単位付きの数値がありません"),
    ("現行より速い", "測定できる単位付きの数値がありません"),
    ("NFR-PRF-002 と同じ", "測定できる単位付きの数値がありません"),
    ("2027-04-01 の水準", "測定できる単位付きの数値がありません"),
    ("2 秒", "合否の境"),
    ("平均 2 秒程度", "合否の境"),
    ("利用者の主観で 2 秒以内", "「主観」で判定するため、測定できません"),
])
def test_unmeasurable_target_fails(tmp_path, value, expected):
    code, problems, output = run_text(tmp_path, sample_with(PRF1_TARGET, target(value)))
    assert code == 1, output
    assert any("NFR-PRF-001" in p and expected in p for p in problems), output


@pytest.mark.parametrize("value", ["2 秒以内", "２秒以内", "0 件", "100%", "１００％", "1 日ごと", "16 GiB 以上", "3 か月以上"])
def test_measurable_targets_pass(tmp_path, value):
    code, problems, output = run_text(tmp_path, sample_with(PRF1_TARGET, target(value)))
    assert (code, problems) == (0, []), output


# ---- 用語、アクター、参照 ----


@pytest.mark.parametrize("old, new, expected", [
    pytest.param(INTRO, "「仮承認」の記録は残さない。\n\n" + INTRO, "用語「仮承認」が、用語定義の表にありません", id="term"),
    pytest.param(INTRO, "SLA は別に定める。\n\n" + INTRO, "略語「SLA」が、用語定義の表にありません", id="acronym"),
    pytest.param("| RTO | 障害の発生から", "| 復旧時間 | 障害の発生から", "略語「RTO」が、用語定義の表にありません", id="removed-term"),
    pytest.param("| BF-006 | 異常対応 | 管理責任者 |", "| BF-006 | 異常対応 | 総務担当 |", "アクター「総務担当」が", id="actor"),
    pytest.param("BF-004、CON-004", "BF-004、CON-044", "参照した ID「CON-044」が", id="broken-reference"),
    pytest.param("I --> J[BF-009", "I --> J[BF-019", "参照した ID「BF-019」が", id="broken-reference-in-diagram"),
    pytest.param("| Q-001 | 「写真", "| Q-1 | 「写真", "ID「Q-1」が Q-001 の形式ではありません", id="id-format"),
    pytest.param("\n| REQ-002 |", "\n| REQ-001 |", "ID「REQ-001」が重複しています", id="duplicate-id"),
    pytest.param("\n| NFR-PRF-002 |", "\n| NFR-SEC-009 |", "分類「性能・拡張性」の形式 (NFR-PRF-001)", id="category-id"),
    pytest.param("修理を依頼する | システム外 |", "修理を依頼する | 電話 |", "「対応する要件」に要件ID がありません", id="flow-link"),
    pytest.param("5 年間保管する | REQ-007、REQ-010 |", "5 年間保管する | REQ-007 |",
                 "機能要件「REQ-010」が、業務フローと制約条件のどこからも参照されていません", id="orphan"),
])
def test_undefined_names_and_broken_links_fail(tmp_path, old, new, expected):
    code, problems, output = run_text(tmp_path, sample_with(old, new))
    assert code == 1, output
    assert any(expected in p for p in problems), output


def drop_category(note):
    text = SAMPLE.read_text(encoding="utf-8")
    text, count = re.subn(r"^\| NFR-MIG-001 .*\n", "", text, flags=re.MULTILINE)
    assert count == 1
    text = replaced(text, "見積もりが要る | NFR-MIG-001 |", "見積もりが要る | なし |")
    return replaced(text, "\n## 制約条件\n", f"\n{note}\n\n## 制約条件\n")


def test_missing_category_needs_reason(tmp_path):
    code, problems, output = run_text(tmp_path, drop_category("移行性は適用外: 移すデータが無い"))
    assert (code, problems) == (0, []), output
    _, problems, output = run_text(tmp_path, drop_category("移行性は適用外:"))
    assert len(problems) == 1 and "「移行性」の適用外の理由が未記入です" in problems[0], output
    _, problems, output = run_text(tmp_path, drop_category(""))
    assert len(problems) == 1 and "非機能要件に分類「移行性」がありません" in problems[0], output


# ---- 未確認の扱い ----


def test_linked_unresolved_value_is_listed_but_not_a_problem(tmp_path):
    code, problems, output = run_text(tmp_path, sample_with(PRF1_TARGET, target("未確認 (Q-002)")))
    assert (code, problems) == (0, []), output
    assert "[未確認]" in output and "非機能要件「NFR-PRF-001」の「目標値」 (Q-002)" in output
    assert "未確認の欄: 1件" in output


@pytest.mark.parametrize("value, expected", [
    ("未確認 (Q-009)", "参照した ID「Q-009」が、どの表にも定義されていません"),
    ("未確認 (Q-001)", "確認番号「Q-001」は解決済みなのに"),
    ("未確認。担当に聞く", "確認番号がありません"),
])
def test_inconsistent_unresolved_values_fail(tmp_path, value, expected):
    code, problems, output = run_text(tmp_path, sample_with(PRF1_TARGET, target(value)))
    assert code == 1, output
    assert any(expected in p for p in problems), output


def test_no_questions_can_be_written_as_none(tmp_path):
    text = SAMPLE.read_text(encoding="utf-8").split("\n## 未確認事項\n", 1)[0]
    code, problems, output = run_text(tmp_path, text + "\n## 未確認事項\n\nなし\n")
    assert (code, problems) == (0, []), output
    code, problems, output = run_text(tmp_path, text + "\n## 未確認事項\n")
    assert code == 1 and "未確認事項が無いときは「なし」と書く" in problems[0], output


# ---- 誤検知しない書き方 ----


@pytest.mark.parametrize("old, new", [
    pytest.param("\n## 機能要件\n", "\n## 5. 機能要件\n", id="numbered-title"),
    pytest.param(INTRO, "`適宜` と `高速に` は使わない。\n\n" + INTRO, id="inline-code"),
    pytest.param(INTRO, "予約の変更が可能なら、変更の画面を開く。\n\n" + INTRO, id="condition-kanou"),
    pytest.param(INTRO, "本人と確認できれば、画面を開く。\n\n" + INTRO, id="condition-dekireba"),
    pytest.param(INTRO, "鍵の長さは AES-256 に従い、判断は ADR-0001 に残す。\n\n" + INTRO, id="other-numbered-names"),
    pytest.param("| 点検の当日に、", "| 点検の当日に (紙 \\| 端末)、", id="escaped-pipe"),
])
def test_allowed_variations(tmp_path, old, new):
    code, problems, output = run_text(tmp_path, sample_with(old, new))
    assert (code, problems) == (0, []), output


def test_placeholder_rule_matches_runbook_check():
    """Skill ごとに複製している未記入の印の判定が、runbook-check.py とずれていない。"""
    assert load_module().PLACEHOLDER.pattern == load_module(RUNBOOK_CHECK).PLACEHOLDER.pattern


def test_usage_errors(tmp_path):
    assert run(tmp_path / "missing.md")[0] == 2
    result = subprocess.run([sys.executable, str(CHECK)], capture_output=True, timeout=60)
    assert result.returncode == 2


def test_script_uses_only_offline_standard_modules():
    imported = set()
    for node in ast.walk(ast.parse(CHECK.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            imported.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            imported.add(node.module)
    assert imported == {"re", "sys", "datetime", "unicodedata"}


# ---- 文書とマニフェスト ----


def test_skill_explains_sections_and_related_skills():
    text = (SKILL / "SKILL.md").read_text(encoding="utf-8")
    assert tuple(load_module().TABLES) == SECTIONS
    for title in SECTIONS:
        assert f"\n| {title} | " in text, title
    for name in ("nfr-writer", "req-writer", "adr-writer", "system-test-plan"):
        assert f"`{name}`" in text, name


def test_plugin_documents_include_skill():
    readme = (PLUGIN / "README.md").read_text(encoding="utf-8")
    for path in ("SKILL.md", "templates/requirements.md", "samples/inspection-report-sample.md",
                 "scripts/requirements-check.py"):
        assert f"`skills/requirements-writer/{path}`" in readme, path
    assert "`tests/test_requirements_check.py`" in readme
    assert "/docs-tools:requirements-writer" in readme
    assert "/docs-tools:requirements-writer" in (ROOT / "README.md").read_text(encoding="utf-8")
    manifest = json.loads((PLUGIN / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))
    assert "requirements-writer" in manifest["description"]
    marketplace = json.loads((ROOT / ".claude-plugin" / "marketplace.json").read_text(encoding="utf-8"))
    entry = next(p for p in marketplace["plugins"] if p["name"] == "docs-tools")
    assert "requirements-writer" in entry["description"]


def test_readme_bad_example_output_is_exact():
    """README の不良例の出力は、実際の出力の全文と同じ。"""
    bad = BAD.relative_to(ROOT).as_posix()
    code, _, output = run(bad, cwd=ROOT)
    assert code == 1, output
    documented = "".join(f"# {line}\n" for line in output.splitlines())
    assert f"  {bad}\n{documented}```" in (PLUGIN / "README.md").read_text(encoding="utf-8")
