"""threat-model-check.py の回帰検査。実行: python3 -m pytest plugins/docs-tools/tests

記入済みサンプルを1か所ずつ書き換えた文書を一時ディレクトリに作り、終了コードと [NG] の文言を比べる。
あわせて、テンプレート、カタログ、サンプル、SKILL.md が検査の決まりとずれないことを確かめる。
検査スクリプトは、ソケットの作成を禁止した状態で動かす。
"""

from pathlib import Path
import importlib.util
import re
import subprocess
import sys

import pytest


TESTS = Path(__file__).resolve().parent
ROOT = TESTS.parent.parent.parent
SKILL = TESTS.parent / "skills" / "threat-model-writer"
CHECK = SKILL / "scripts" / "threat-model-check.py"
WEB = SKILL / "samples" / "web-api-sample.md"
LLM = SKILL / "samples" / "llm-agent-sample.md"
TEMPLATE = SKILL / "templates" / "threat-model.md"
CATALOG = SKILL / "references" / "stride-catalog.md"
BAD = TESTS / "fixtures" / "threat-model-bad.md"
NG_LINE = re.compile(r"\[NG\] (?:([0-9]+)行目: )?(.*)")

# ソケットを作ろうとしたら失敗させてから、検査スクリプトを本体として実行する
OFFLINE = (
    "import runpy, socket, sys\n"
    "def refuse(*args, **kwargs):\n"
    "    raise AssertionError('ネットワークに接続してはならない')\n"
    "socket.socket = socket.create_connection = socket.getaddrinfo = refuse\n"
    "sys.argv = sys.argv[1:]\n"
    "runpy.run_path(sys.argv[0], run_name='__main__')\n"
)


def load_module():
    spec = importlib.util.spec_from_file_location("threat_model_check", CHECK)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def execute(*args):
    return subprocess.run(
        [sys.executable, "-X", "utf8", "-c", OFFLINE, str(CHECK), *map(str, args)],
        cwd=ROOT, capture_output=True, text=True, encoding="utf-8", timeout=60,
    )


def run(path):
    """(終了コード, [(行番号か None, 文言)], 出力の全文) を返す。"""
    result = execute(path)
    found = [m.groups() for m in map(NG_LINE.fullmatch, result.stdout.splitlines()) if m]
    problems = [(int(line) if line else None, message) for line, message in found]
    return result.returncode, problems, result.stdout + result.stderr


def run_text(tmp_path, text):
    path = tmp_path / "threat-model.md"
    path.write_text(text, encoding="utf-8")
    return run(path)


def web_with(old, new):
    text = WEB.read_text(encoding="utf-8")
    assert text.count(old) == 1, f"サンプルに「{old}」が1回だけあるはず"
    return text.replace(old, new)


def without_lines(text, *starts):
    """指定した文字列で始まる行を1行ずつ消す。"""
    for start in starts:
        lines = text.split("\n")
        hits = [i for i, line in enumerate(lines) if line.startswith(start)]
        assert len(hits) == 1, f"「{start}」で始まる行が1行だけあるはず"
        del lines[hits[0]]
        text = "\n".join(lines)
    return text


def section(text, name):
    m = re.search(rf"^## {re.escape(name)}\n(.*?)(?=^## |\Z)", text, flags=re.MULTILINE | re.DOTALL)
    assert m, f"「## {name}」がない"
    return m.group(1)


@pytest.mark.parametrize("sample", [WEB, LLM], ids=["web-api", "llm-agent"])
def test_samples_pass(sample):
    code, problems, output = run(sample)
    assert (code, problems) == (0, []), output
    assert output.splitlines()[-1] == "NG: 0件"


def test_bad_example_reports_each_problem_with_location():
    code, problems, output = run(BAD)
    assert code == 1, output
    assert problems == [
        (None, "必須の章「保護資産」がありません"),
        (39, "脅威 ID「T-02」が重複しています (最初は 38行目)"),
        (40, "脅威「T-03」に対策も受容判断もありません"),
        (52, "脅威「T-01」のリスク「低」が、影響度 2 × 発生可能性 3 の判定「高」と違います"),
        (60, "未記入の印「TODO」が残っています"),
        (61, "章「対策と担当・期限」が、脅威一覧に存在しない ID「T-09」を参照しています"),
    ], output


def test_bad_example_output_and_readme_commands():
    """不良例の標準出力全文と、README に実行コマンド例が掲載されていることを確かめる。"""
    script = "plugins/docs-tools/skills/threat-model-writer/scripts/threat-model-check.py"
    sample = "plugins/docs-tools/skills/threat-model-writer/samples/llm-agent-sample.md"
    target = "plugins/docs-tools/tests/fixtures/threat-model-bad.md"
    result = execute(target)
    assert result.returncode == 1, result.stdout + result.stderr
    assert result.stdout.splitlines() == [
        f"検査: {target}",
        "[NG] 必須の章「保護資産」がありません",
        "[NG] 39行目: 脅威 ID「T-02」が重複しています (最初は 38行目)",
        "[NG] 40行目: 脅威「T-03」に対策も受容判断もありません",
        "[NG] 52行目: 脅威「T-01」のリスク「低」が、影響度 2 × 発生可能性 3 の判定「高」と違います",
        "[NG] 60行目: 未記入の印「TODO」が残っています",
        "[NG] 61行目: 章「対策と担当・期限」が、脅威一覧に存在しない ID「T-09」を参照しています",
        "NG: 6件",
    ]
    readme = (TESTS.parent / "README.md").read_text(encoding="utf-8")
    assert f"python3 {script} \\\n  {sample}\n" in readme
    assert f"python3 {script} \\\n  {target}\n" in readme


def test_template_has_all_sections_and_is_reported_as_unfilled():
    code, problems, output = run(TEMPLATE)
    messages = [message for _, message in problems]
    assert code == 1, output
    assert "未記入の印「<対象システム名>」が残っています" in messages, output
    assert any(m.startswith("テンプレートの書き方の説明") for m in messages), output
    # 記入前でも、章、表、図、ID の骨組みには違反がない
    allowed = ("未記入の印", "テンプレートの書き方の説明", "脅威「T-01」に対策も受容判断もありません")
    assert [m for m in messages if not m.startswith(allowed)] == [], output


@pytest.mark.parametrize("name", load_module().REQUIRED)
def test_missing_section(tmp_path, name):
    text = WEB.read_text(encoding="utf-8")
    text = text.replace(f"## {name}\n" + section(text, name), "")
    code, problems, output = run_text(tmp_path, text)
    assert code == 1, output
    assert (None, f"必須の章「{name}」がありません") in problems, output


@pytest.mark.parametrize("old, new, expected", [
    pytest.param("## 保護資産\n", "## 保護資産\n\n## 保護資産\n", "必須の章「保護資産」が2回あります。1つにまとめる", id="duplicate-section"),
    pytest.param("| ID | 資産 |", "| ID | 名前 |", "保護資産の表に必須の列「資産」がありません", id="missing-column"),
    pytest.param("| 作成責任者 | 予約チームの設計担当 |\n", "", "先頭の「項目」と「内容」の表に「作成責任者」がありません", id="missing-metadata"),
    pytest.param("| 最終更新日 | 2026-03-13 |", "| 最終更新日 | 2026-02-30 |",
                 "最終更新日「2026-02-30」が YYYY-MM-DD の形式の実在する日付ではありません", id="impossible-date"),
    pytest.param("| 仮定 | 人気講座", "| 推測 | 人気講座",
                 "前提の表の「区分」の値「推測」は使えません。「事実」、「仮定」、「未確認」のどれかを書く", id="premise-kind"),
    pytest.param("| T-09 | 権限昇格 | A-01、", "| T-08 | 権限昇格 | A-01、", "脅威 ID「T-08」が重複しています", id="duplicate-threat"),
    pytest.param("| M-09 | T-07 |", "| M-08 | T-07 |", "ID「M-08」が重複しています", id="duplicate-measure"),
    pytest.param("| M-03 | T-03 |", "| M-03 | T-03、T-99 |",
                 "章「対策と担当・期限」が、脅威一覧に存在しない ID「T-99」を参照しています", id="unknown-threat-in-table"),
    pytest.param("外れたときは T-07 を", "外れたときは T-98 を",
                 "章「対象範囲と前提」が、脅威一覧に存在しない ID「T-98」を参照しています", id="unknown-threat-in-text"),
    pytest.param("| なりすまし | A-02、F-04 |", "| なりすまし | A-88、F-04 |",
                 "章「脅威一覧」が、保護資産の表に存在しない ID「A-88」を参照しています", id="unknown-asset"),
    pytest.param("| M-04 | T-04、T-09 |", "| M-04 | T-04〜T-09 |",
                 "対策の表の「対象の脅威」の「T-04〜T-09」が T-01 の形式の ID ではありません", id="id-range"),
    pytest.param("| T-01 | 2 | 3 | 高 |", "| T-01 | 2 | 3 | 中 |",
                 "脅威「T-01」のリスク「中」が、影響度 2 × 発生可能性 3 の判定「高」と違います", id="wrong-level"),
    pytest.param("| T-01 | 2 | 3 | 高 |", "| T-01 | 5 | 3 | 高 |",
                 "リスク評価の表の「影響度」の値「5」は使えません", id="point-out-of-range"),
    pytest.param("| T-08 | 低 | 受容 |", "| T-08 | 高 | 受容 |",
                 "脅威「T-08」の残存リスク「高」が、対策前のリスク「低」より高くなっています", id="residual-above-initial"),
    pytest.param("| T-01 | 中 | 受容 |", "| T-01 | 中 | 追加対策 |",
                 "脅威「T-01」は「追加対策」と判断していますが、対策がすべて「実施済み」です", id="no-open-measure"),
    pytest.param("| 予定 | 運用チーム | 2026-04-17 |", "| 予定 | 未定 | 2026-04-17 |",
                 "対策の表の「担当」が「未定」です", id="no-owner"),
    pytest.param("| 予定 | 運用チーム | 2026-04-17 |", "| 予定 | 運用チーム | 4月中旬 |",
                 "対策の表の「期限」の値「4月中旬」が YYYY-MM-DD の形式", id="vague-due-date"),
    pytest.param("| 予定 | 運用チーム | 2026-04-17 |", "| 予定 |  | 2026-04-17 |", "対策の表の「担当」が空です", id="empty-owner"),
    pytest.param("-->|F-03 支払い依頼|", "-->|支払い依頼|", "データフロー「F-03」が Mermaid の図にありません", id="flow-not-drawn"),
    pytest.param("```mermaid\n", "```text\n", "章「信頼境界とデータフロー」に Mermaid の図がありません", id="no-diagram"),
    pytest.param("## 保護資産\n", "## 保護資産\n\n> 説明文。\n", "テンプレートの書き方の説明", id="leftover-quote"),
    pytest.param("| 会員データベース |\n| A-02", "| <保管場所> |\n| A-02", "未記入の印「<保管場所>」が残っています", id="placeholder"),
    pytest.param("## 保護資産\n", "## 保護資産\n\nTODO\n", "未記入の印「TODO」が残っています", id="todo"),
])
def test_broken_documents(tmp_path, old, new, expected):
    code, problems, output = run_text(tmp_path, web_with(old, new))
    assert code == 1, output
    assert any(expected in message for _, message in problems), output


def test_threat_without_measure_or_acceptance(tmp_path):
    """T-08 は対策がなく受容だけなので、受容の行を消すと、どちらもない脅威になる。"""
    text = without_lines(WEB.read_text(encoding="utf-8"), "| T-08 | 低 |")
    line = next(i for i, s in enumerate(text.split("\n"), 1) if s.startswith("| T-08 | サービス拒否 |"))
    code, problems, output = run_text(tmp_path, text)
    assert (code, problems) == (1, [(line, "脅威「T-08」に対策も受容判断もありません")]), output


def test_additional_measure_decision_is_not_acceptance(tmp_path):
    """対策がない脅威を「追加対策」とだけ書いても、対処したことにならない。"""
    code, problems, output = run_text(tmp_path, web_with("| T-08 | 低 | 受容 |", "| T-08 | 低 | 追加対策 |"))
    assert code == 1, output
    assert [m for _, m in problems] == ["脅威「T-08」に対策も受容判断もありません"], output


def test_missing_risk_and_residual_rows(tmp_path):
    text = without_lines(WEB.read_text(encoding="utf-8"), "| T-01 | 2 | 3 |", "| T-01 | 中 |")
    code, problems, output = run_text(tmp_path, text)
    assert code == 1, output
    assert [m for _, m in problems] == [
        "脅威「T-01」のリスク評価がありません",
        "脅威「T-01」に残存リスクの判断がありません",
    ], output


def test_uncovered_stride_category(tmp_path):
    """使っていない分類は違反になり、「該当なし」と理由を書くと合格する。"""
    text = web_with("| T-04 | 否認 |", "| T-04 | 改ざん |")
    code, problems, output = run_text(tmp_path, text)
    assert code == 1, output
    assert len(problems) == 1 and problems[0][1].startswith("STRIDE の分類「否認」の脅威がありません"), output

    explained = text.replace("## 脅威一覧\n", "## 脅威一覧\n\n- 否認: 該当なし。操作の記録は別の報告書で評価する\n")
    code, problems, output = run_text(tmp_path, explained)
    assert (code, problems) == (0, []), output


@pytest.mark.parametrize("old, new", [
    pytest.param("## 保護資産\n", "## 2. 保護資産\n", id="numbered-heading"),
    pytest.param("## 保護資産\n", "## 保護資産\n\n通信は TLS 1.3 と AES-256、文字は UTF-8。ADR-0003 を参照。応答は < 3 秒 で、要求は > 100 件。\n",
                 id="similar-to-id"),
    pytest.param("会員データベース、セッション保管", "会員データベース \\| セッション保管", id="escaped-pipe"),
    pytest.param("| T-01 | 2 | 3 | 高 |", "| `T-01` | 2 | 3 | **高** |", id="decorated-cells"),
])
def test_allowed_variations(tmp_path, old, new):
    code, problems, output = run_text(tmp_path, web_with(old, new))
    assert (code, problems) == (0, []), output


def test_usage_errors(tmp_path):
    assert execute().returncode == 2
    assert execute(tmp_path / "missing.md").returncode == 2


def test_risk_matrix_matches_skill():
    """SKILL.md のリスクの表が、スクリプトの判定と同じ。"""
    module = load_module()
    text = (SKILL / "SKILL.md").read_text(encoding="utf-8")
    for impact in (1, 2, 3):
        row = " | ".join(f"{module.risk_level(impact, k)} ({impact * k})" for k in (1, 2, 3))
        assert f"| {impact} | {row} |" in text


def test_catalog_covers_stride():
    """6分類すべてに、脅威、対策、確認方法のそろった例が3件以上ある。"""
    text = CATALOG.read_text(encoding="utf-8")
    titles = re.findall(r"^## (\S+) \([A-Z]", text, flags=re.MULTILINE)
    assert tuple(titles) == load_module().STRIDE
    for title in titles:
        body = re.search(rf"^## {title} \(.*?\n(.*?)(?=^## |\Z)", text, flags=re.MULTILINE | re.DOTALL).group(1)
        assert "| 番号 | 脅威の例 | 対策の例 | 確認方法 |" in body
        rows = [line.strip("|").split("|") for line in body.splitlines() if re.match(r"\| [A-Z]-[0-9]+ \|", line)]
        assert len(rows) >= 3, title
        assert all(len(row) == 4 and all(cell.strip() for cell in row) for row in rows), title
    # 防御の目的に限るため、コードブロックを置かない
    assert "```" not in text


def test_llm_sample_covers_agent_threats():
    threats = section(LLM.read_text(encoding="utf-8"), "脅威一覧")
    rows = [line for line in threats.splitlines() if line.startswith("| T-")]
    assert any("間接的なプロンプトインジェクション" in row for row in rows)
    assert any("直接的なプロンプトインジェクション" in row for row in rows)
    assert any("過剰な権限付与" in row for row in rows)


def test_skill_documents_usage():
    text = (SKILL / "SKILL.md").read_text(encoding="utf-8")
    usage = section(text, "使い分け")
    for name in ("adr-writer", "write-postmortem", "runbook-writer"):
        assert f"`/docs-tools:{name}`" in usage
    for name in ("入力として確認すべき情報", "作成手順", "事実、仮定、未確認を分ける"):
        assert section(text, name).strip()
    for name in load_module().REQUIRED:
        assert f"\n### {name}\n" in text
