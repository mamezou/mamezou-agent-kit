"""nfr-check.py と、非機能要件定義書のサンプル・テンプレート・質問集の回帰検査。

実行: python3 -m pytest plugins/docs-tools/tests

サンプルを1か所ずつ書き換えた文書を一時ディレクトリに作り、終了コードと [NG] の行を比べる。
あわせて、サンプルの数値が互いに矛盾しないことを計算で確かめる。ネットワークには接続しない。
"""

from pathlib import Path
import ast
import contextlib
import importlib.util
import io
import os
import re
import subprocess
import sys

import pytest


TESTS = Path(__file__).resolve().parent
ROOT = TESTS.parent.parent.parent
PLUGIN_README = TESTS.parent / "README.md"
SKILL = TESTS.parent / "skills" / "nfr-writer"
CHECK = SKILL / "scripts" / "nfr-check.py"
RUNBOOK_CHECK = TESTS.parent / "skills" / "runbook-writer" / "scripts" / "runbook-check.py"
SAMPLE = SKILL / "samples" / "nfr-sample.md"
TEMPLATE = SKILL / "templates" / "nfr.md"
QUESTIONS = SKILL / "references" / "hearing-questions.md"
BAD = TESTS / "fixtures" / "nfr-bad.md"
CATEGORIES = ("可用性", "性能・拡張性", "運用・保守性", "移行性", "セキュリティ", "システム環境")

PRF1_TARGET = "| 95 パーセンタイルで 2 秒以内 |"
PRF1_AGREED = "現行の実績は 4 秒 | 合意済み (2026-03-02) |"


def load_module(path=CHECK):
    spec = importlib.util.spec_from_file_location(path.stem.replace("-", "_"), path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


MODULE = load_module()


def run(path, cwd=None):
    """(終了コード, [NG] の行の一覧, 出力の全文) を返す。"""
    if cwd is not None:
        result = subprocess.run(
            [sys.executable, str(CHECK), str(path)],
            capture_output=True, text=True, encoding="utf-8", timeout=60, cwd=cwd,
            env={**os.environ, "PYTHONIOENCODING": "utf-8"},
        )
        code, out_text, err_text = result.returncode, result.stdout, result.stderr
    else:
        stdout, stderr = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            code = MODULE.main([str(CHECK), str(path)])
        out_text, err_text = stdout.getvalue(), stderr.getvalue()
    problems = [line for line in out_text.splitlines() if line.startswith("[NG] ")]
    return code, problems, out_text + err_text


def run_text(tmp_path, text):
    path = tmp_path / "nfr.md"
    path.write_text(text, encoding="utf-8")
    return run(path)


def replaced(text, old, new):
    assert text.count(old) == 1, f"「{old}」が1回だけあるはず"
    return text.replace(old, new)


def sample_with(old, new):
    return replaced(SAMPLE.read_text(encoding="utf-8"), old, new)


def line_of(text, fragment):
    return next(i for i, line in enumerate(text.splitlines(), start=1) if fragment in line)


def requirements(path):
    """{要件ID: {列: 値}} を返す。"""
    module = load_module()
    document = module.Document(str(path))
    result = {}
    for _, header, body in document.tables(0, len(document.lines)):
        if "要件ID" in header:
            for _, values in body:
                row = dict(zip(header, values))
                result[row["要件ID"]] = row
    return result


def number(pattern, text):
    m = re.search(pattern, text)
    assert m, f"「{text}」に {pattern} がない"
    return float(m.group(1).replace(",", ""))


# ---- サンプル、不良例、テンプレート ----


def test_sample_passes():
    code, problems, output = run(SAMPLE)
    assert (code, problems) == (0, []), output
    assert output.splitlines()[-2:] == ["要件: 26件、未確認の欄: 0件", "NG: 0件"]


def test_bad_example_reports_every_problem_with_line_and_reason():
    code, problems, output = run(BAD)
    assert code == 1, output
    assert problems == [
        "[NG] 必須の分類「移行性」がありません",
        "[NG] 15行目: 要件ID「NFR-AVL-001」が重複しています (最初は14行目)",
        "[NG] 15行目: 要件「NFR-AVL-001」の「目標値」が未記入です",
        "[NG] 21行目: 要件「NFR-PRF-001」の「目標値」に数値を伴わない曖昧な表現「高速に」があります",
        "[NG] 22行目: 要件「NFR-PRF-002」の「検証方法」が未記入です",
        "[NG] 24行目: 数値を伴わない曖昧な表現「十分に」があります",
        "[NG] 30行目: 未記入の印「TODO」が残っています",
        "[NG] 36行目: 要件「NFR-SEC-001」の「目標値」に確認番号がありません。"
        "「未確認 (Q-001)」の形で書き、未確認事項の表に載せる",
        "[NG] 42行目: 要件「NFR-ENV-001」の優先度「最優先」が「必須」、「推奨」、「任意」のどれでもありません",
    ]
    assert output.splitlines()[-1] == "NG: 9件"


def test_template_has_every_category_and_only_unfilled_problems():
    code, problems, output = run(TEMPLATE)
    assert code == 1, output
    assert any("未記入の印「<目標値" in p or "未記入の印「<稼働率" in p for p in problems), output
    for problem in problems:
        assert "未記入の印" in problem or "テンプレートの書き方の説明" in problem, problem


# ---- サンプルを壊した文書 ----


@pytest.mark.parametrize("title", CATEGORIES)
def test_missing_category_fails(tmp_path, title):
    code, problems, output = run_text(tmp_path, sample_with(f"\n## {title}\n", "\n## 別の章\n"))
    assert code == 1, output
    assert f"[NG] 必須の分類「{title}」がありません" in problems, output


@pytest.mark.parametrize("old, new, expected", [
    pytest.param("| NFR-AVL-002 | サービス時間中の", "| NFR-AVL-001 | サービス時間中の", "要件ID「NFR-AVL-001」が重複しています", id="duplicate-id"),
    pytest.param("| NFR-AVL-002 | サ", "| NFR-SEC-009 | サ", "要件ID「NFR-SEC-009」が分類「可用性」の形式", id="wrong-category-id"),
    pytest.param(PRF1_TARGET, "|  |", "要件「NFR-PRF-001」の「目標値」が未記入です", id="empty-target"),
    pytest.param(PRF1_TARGET, "| 未定 |", "要件「NFR-PRF-001」の「目標値」が未記入です", id="undecided-target"),
    pytest.param(PRF1_TARGET, "| 別途協議 |", "要件「NFR-PRF-001」の「目標値」が未記入です", id="postponed-target"),
    pytest.param("| NFR-PRF-001 の負荷試験で同時に測る |", "| - |",
                 "要件「NFR-PRF-002」の「検証方法」が未記入です", id="empty-verification"),
    pytest.param(PRF1_TARGET, "| 十分に速い |",
                 "要件「NFR-PRF-001」の「目標値」に数値を伴わない曖昧な表現「十分に」があります", id="vague-target"),
    pytest.param("| NFR-PRF-001 の負荷試験で同時に測る |", "| NFR-PRF-001 の負荷試験で適切に測る |",
                 "「検証方法」に数値を伴わない曖昧な表現「適切に」があります", id="id-is-not-a-measure"),
    pytest.param("現行の実績は 4 秒 | 合意済み (2026-03-02) |", "現行の実績は 4 秒 | 合意済み |",
                 "要件「NFR-PRF-001」の合意状況「合意済み」", id="agreed-without-date"),
    pytest.param("| 最終更新日 | 2026-03-12 |", "| 最終更新日 | 2026-02-30 |", "最終更新日「2026-02-30」", id="impossible-date"),
    pytest.param("時刻は日本時間 (JST) で書く。", "時刻は日本時間 (JST) で書く。\n\n> 書き方の説明。",
                 "テンプレートの書き方の説明", id="leftover-quote"),
])
def test_broken_requirement_is_reported_with_line(tmp_path, old, new, expected):
    text = sample_with(old, new)
    code, problems, output = run_text(tmp_path, text)
    assert code == 1, output
    line = line_of(text, new.split("\n")[-1])
    assert any(p.startswith(f"[NG] {line}行目: ") and expected in p for p in problems), output


def test_missing_column_fails(tmp_path):
    text = SAMPLE.read_text(encoding="utf-8").replace("| 検証方法 |", "| 試し方 |", 1)
    code, problems, output = run_text(tmp_path, text)
    assert code == 1, output
    assert any("分類「可用性」の要件の表に必須の列「検証方法」がありません" in p for p in problems), output


# ---- 未確認の扱い ----


def unresolved_sample(state="未解決", agreement="協議中"):
    text = sample_with(PRF1_TARGET, "| 未確認 (Q-001) |")
    text = replaced(text, PRF1_AGREED, f"現行の実績は 4 秒 | {agreement} |")
    return replaced(text, "解決済み。2 秒以内で合意", state)


def test_linked_unresolved_value_is_listed_but_not_a_problem(tmp_path):
    code, problems, output = run_text(tmp_path, unresolved_sample())
    assert (code, problems) == (0, []), output
    assert "要件「NFR-PRF-001」の「目標値」(Q-001)" in output
    assert "未確認の欄: 1件" in output


@pytest.mark.parametrize("text, expected", [
    pytest.param(lambda: unresolved_sample(agreement="合意済み (2026-03-02)"),
                 "「目標値」が未確認なのに、合意済みになっています", id="agreed"),
    pytest.param(lambda: unresolved_sample(state="解決済み"), "確認番号「Q-001」は解決済みなのに", id="already-resolved"),
    pytest.param(lambda: replaced(unresolved_sample(), "未確認 (Q-001)", "未確認 (Q-009)"),
                 "確認番号「Q-009」が未確認事項の表にありません", id="unknown-number"),
    pytest.param(lambda: sample_with("| NFR-OPS-003 | 情報", "| NFR-OPS-099 | 情報"),
                 "関連する要件ID「NFR-OPS-099」が要件の表にありません", id="unknown-requirement"),
    pytest.param(lambda: sample_with("| 受注部門の責任者 | 2026-03-06 |", "|  | 2026-03-06 |"),
                 "確認番号「Q-001」の「確認先」が未記入です", id="no-contact"),
])
def test_inconsistent_questions_fail(tmp_path, text, expected):
    code, problems, output = run_text(tmp_path, text())
    assert code == 1, output
    assert any(expected in p for p in problems), output


# ---- 誤検知しない書き方 ----


@pytest.mark.parametrize("old, new", [
    pytest.param("\n## 性能・拡張性\n", "\n## 2. 性能/拡張性\n", id="numbered-and-slash-title"),
    pytest.param("\n## システム環境\n", "\n## システム環境・エコロジー\n", id="ipa-title"),
    pytest.param("| 受注検索の結果を、電話の応対中に表示する |", "| 受注検索の結果を高速に表示する |", id="vague-word-with-target"),
    pytest.param("時刻は日本時間 (JST) で書く。", "`十分に` は使わない。復旧は三十分に収める。", id="code-and-minutes"),
    pytest.param("時刻は日本時間 (JST) で書く。", "エラー率は <1% で、応答は < 3 秒とする。", id="inequality"),
    pytest.param("受注票から入力し直せる", "受注票 (紙 \\| 電子) から入力し直せる", id="escaped-pipe"),
])
def test_allowed_variations(tmp_path, old, new):
    code, problems, output = run_text(tmp_path, sample_with(old, new))
    assert (code, problems) == (0, []), output


# ---- 単位と未記入の印 ----


@pytest.mark.parametrize("measure", [
    "100 リクエスト/秒", "3 トランザクション", "50 req/s", "200 クエリ", "500 セッション", "4 vCPU", "8 コア", "2 CPU",
    "512 KiB", "256 MiB", "16 GiB", "2 TiB", "1 PB", "10 Tbps", "300 TPS", "3,000 IOPS", "3,600 万件",
])
def test_quantity_units_count_as_measure(tmp_path, measure):
    """実務で使う単位の付いた数値があれば、同じ欄の曖昧な語を違反にしない。"""
    assert load_module().has_measure(measure)
    code, problems, output = run_text(tmp_path, sample_with(PRF1_TARGET, f"| 高速に処理し、{measure} を満たす |"))
    assert (code, problems) == (0, []), output


@pytest.mark.parametrize("text", [
    "リクエストを処理する", "トランザクションを処理する", "GiB 単位", "vCPU を増やす", "NFR-PRF-001 のリクエスト", "1 つのサーバー",
])
def test_words_without_quantity_are_not_measures(text):
    assert not load_module().has_measure(text)


@pytest.mark.parametrize("text, expected", [
    ("<namespace> の <hostname>", ["<namespace>", "<hostname>"]),
    ("<SERVICE_NAME> と <service-name>", ["<SERVICE_NAME>", "<service-name>"]),
    ("＜目標値＞ と <target>", ["＜目標値＞", "<target>"]),
    ("<目標値> と TODO と {{target}}", ["<目標値>", "TODO", "{{target}}"]),
])
def test_unfilled_marks_are_reported(tmp_path, text, expected):
    code, problems, output = run_text(tmp_path, sample_with(PRF1_TARGET, f"| {text} |"))
    assert code == 1, output
    assert [p.split("行目: ", 1)[1] for p in problems] == [f"未記入の印「{mark}」が残っています" for mark in expected], output


@pytest.mark.parametrize("text", [
    '<span title="注意">注意</span>', '<img src="system.png" alt="構成図">', "<https://example.com/手順>",
    "<kbd>Ctrl</kbd>", "<BR>", "List<String>", "API <-> DB", "cat <<EOF > /etc/order/app.conf", "<100 件 で … >2 秒",
])
def test_html_urls_and_operators_are_not_unfilled_marks(tmp_path, text):
    code, problems, output = run_text(tmp_path, sample_with("時刻は日本時間 (JST) で書く。", text))
    assert (code, problems) == (0, []), output


def test_placeholder_rule_matches_runbook_check():
    """Skill ごとに複製している未記入の印の判定が、runbook-check.py とずれていない。"""
    assert load_module().PLACEHOLDER.pattern == load_module(RUNBOOK_CHECK).PLACEHOLDER.pattern


def test_every_template_mark_is_detected():
    pattern = load_module().PLACEHOLDER
    text = TEMPLATE.read_text(encoding="utf-8")
    assert [m for m in re.findall(r"<[^<>\n]+>", text) if not pattern.fullmatch(m)] == []


def category_as_not_applicable(reason):
    text = SAMPLE.read_text(encoding="utf-8")
    text, count = re.subn(r"^## 移行性\n.*?(?=^## )", f"## 移行性\n\n適用外: {reason}\n\n", text,
                          flags=re.MULTILINE | re.DOTALL)
    assert count == 1
    return text


def test_not_applicable_category_needs_reason(tmp_path):
    code, problems, output = run_text(tmp_path, category_as_not_applicable("新しい業務で、移すデータが無い"))
    assert (code, problems) == (0, []), output
    code, problems, output = run_text(tmp_path, category_as_not_applicable(""))
    assert code == 1, output
    assert any("分類「移行性」の適用外の理由が未記入です" in p for p in problems), output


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
    assert imported == {"re", "sys", "datetime"}


# ---- サンプルの数値の整合 ----


def test_sample_covers_every_category():
    module = load_module()
    ids = list(requirements(SAMPLE))
    assert len(ids) >= 15
    for code in module.CATEGORIES.values():
        assert any(rid.startswith(f"NFR-{code}-") for rid in ids), code


def test_sample_uptime_matches_downtime():
    rows = requirements(SAMPLE)
    hours = number(r"月 ([0-9]+) 時間", rows["NFR-AVL-001"]["測定条件"])
    uptime = number(r"([0-9.]+)%", rows["NFR-AVL-001"]["目標値"])
    monthly = number(r"月間 ([0-9]+) 分以内", rows["NFR-AVL-002"]["目標値"])
    once = number(r"1 回の停止は ([0-9]+) 分以内", rows["NFR-AVL-002"]["目標値"])
    assert hours == 15 * 20
    assert hours * 60 * (100 - uptime) / 100 == pytest.approx(monthly)
    assert once <= monthly
    for rid in ("NFR-AVL-003", "NFR-AVL-004"):
        assert number(r"RTO ([0-9]+) 分", rows[rid]["目標値"]) <= once
    # 災害の RTO は許容停止時間を超えるため、稼働率の計算から除いてある
    assert number(r"RTO ([0-9]+) 時間", rows["NFR-AVL-005"]["目標値"]) * 60 > monthly
    assert "災害による停止を除く" in rows["NFR-AVL-001"]["測定条件"]


def test_sample_recovery_matches_backup():
    rows = requirements(SAMPLE)
    alert = rows["NFR-OPS-001"]["目標値"]
    response = number(r"通知まで ([0-9]+) 分", alert) + number(r"着手まで ([0-9]+) 分", alert)
    assert response < number(r"RTO ([0-9]+) 分", rows["NFR-AVL-003"]["目標値"])

    drill = rows["NFR-OPS-004"]["目標値"]
    restore = number(r"戻す作業 ([0-9]+) 分", drill) + number(r"確認 ([0-9]+) 分", drill)
    assert restore <= number(r"RTO ([0-9]+) 分", rows["NFR-AVL-004"]["目標値"])

    local = rows["NFR-OPS-002"]["目標値"]
    local_loss = number(r"([0-9]+) 分間隔", local) + number(r"([0-9]+) 分以内に転送", local)
    assert local_loss <= number(r"RPO ([0-9]+) 分", rows["NFR-AVL-004"]["目標値"])

    remote = rows["NFR-OPS-003"]["目標値"]
    remote_loss = number(r"([0-9]+) 分間隔", remote) + number(r"([0-9]+) 分以内に転送", remote)
    assert local_loss + remote_loss <= number(r"RPO ([0-9]+) 時間", rows["NFR-AVL-005"]["目標値"]) * 60


def test_sample_batch_migration_and_growth_match():
    rows = requirements(SAMPLE)
    # 1:30 から 5:00 までに、再実行を含めて2回分が収まる
    assert number(r"1 回 ([0-9]+) 分以内", rows["NFR-PRF-003"]["目標値"]) * 2 <= 210
    # 金曜日 22:00 から月曜日 7:00 までの 57 時間に、切り替えと切り戻しが収まる
    switch = number(r"([0-9]+) 時間以内", rows["NFR-MIG-001"]["目標値"])
    rollback = number(r"([0-9]+) 時間以内", rows["NFR-MIG-003"]["目標値"])
    assert switch + rollback <= 57
    now, future = rows["NFR-PRF-001"]["測定条件"], rows["NFR-PRF-004"]["目標値"]
    for pattern in (r"同時 ([0-9,]+) 人", r"に ([0-9,]+) リクエスト"):
        assert number(pattern, future) == number(pattern, now) * 1.5
    assert "3,600 万件" in now and 50_000 * 20 * 36 == 36_000_000


# ---- 文書 ----


def test_questions_cover_every_category():
    text = QUESTIONS.read_text(encoding="utf-8")
    for title, code in load_module().CATEGORIES.items():
        section = text.split(f"\n## {title}\n", 1)[1].split("\n## ", 1)[0]
        assert len(re.findall(rf"^\| {code}-[0-9]+ \| .+？?か", section, flags=re.MULTILINE)) >= 5, title
    assert "推測で埋めない" in text and "未確認 (Q-001)" in text


def test_skill_explains_scope_and_related_skills():
    text = (SKILL / "SKILL.md").read_text(encoding="utf-8")
    for name in ("adr-writer", "runbook-writer", "write-postmortem"):
        assert f"`{name}`" in text
    for title in ("対象範囲", "使い分け", "手順", "検査スクリプト"):
        assert f"\n## {title}\n" in text
    assert f"{len(requirements(SAMPLE))} 件の要件" in text


def test_plugin_documents_include_skill():
    for path in (PLUGIN_README, ROOT / "README.md",
                 TESTS.parent / ".claude-plugin" / "plugin.json", ROOT / ".claude-plugin" / "marketplace.json"):
        assert "nfr-writer" in path.read_text(encoding="utf-8"), path


def test_bad_example_output_and_readme_commands():
    """不良例の標準出力全文と、README に実行コマンド例が掲載されていることを確かめる。"""
    bad = BAD.relative_to(ROOT).as_posix()
    sample = SAMPLE.relative_to(ROOT).as_posix()
    script = CHECK.relative_to(ROOT).as_posix()
    code, _, output = run(bad, cwd=ROOT)
    assert code == 1, output
    assert output.splitlines() == [
        f"検査: {bad}",
        "[NG] 必須の分類「移行性」がありません",
        "[NG] 15行目: 要件ID「NFR-AVL-001」が重複しています (最初は14行目)",
        "[NG] 15行目: 要件「NFR-AVL-001」の「目標値」が未記入です",
        "[NG] 21行目: 要件「NFR-PRF-001」の「目標値」に数値を伴わない曖昧な表現「高速に」があります",
        "[NG] 22行目: 要件「NFR-PRF-002」の「検証方法」が未記入です",
        "[NG] 24行目: 数値を伴わない曖昧な表現「十分に」があります",
        "[NG] 30行目: 未記入の印「TODO」が残っています",
        "[NG] 36行目: 要件「NFR-SEC-001」の「目標値」に確認番号がありません。「未確認 (Q-001)」の形で書き、未確認事項の表に載せる",
        "[NG] 42行目: 要件「NFR-ENV-001」の優先度「最優先」が「必須」、「推奨」、「任意」のどれでもありません",
        "要件: 6件、未確認の欄: 0件",
        "NG: 9件",
    ]
    readme = PLUGIN_README.read_text(encoding="utf-8")
    assert f"python3 {script} \\\n  {sample}\n" in readme
    assert f"python3 {script} \\\n  {bad}\n" in readme
