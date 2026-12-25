"""cutover-check.py の回帰検査。実行: python3 -m pytest plugins/docs-tools/tests

記入済みサンプルを1か所ずつ書き換えた文書を一時ディレクトリに作り、終了コードと [NG] の文言を比べる。
あわせて、テンプレート・サンプル・SKILL.md・README・マニフェストが検査スクリプトの必須の章や列とずれないことを確かめる。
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
PLUGIN = TESTS.parent
ROOT = PLUGIN.parent.parent
SKILL = PLUGIN / "skills" / "cutover-plan"
CHECK = SKILL / "scripts" / "cutover-check.py"
SAMPLE = SKILL / "samples" / "cutover-plan-sample.md"
TEMPLATE = SKILL / "templates" / "cutover-plan.md"
BAD = TESTS / "fixtures" / "cutover-bad.md"
NG_LINE = re.compile(r"\[NG\] (?:[0-9]+行目: )?(.*)")

# 計画書に書いてはならない、実在の組織やサービスを思わせる語。サンプルは架空の題材で書く
REAL_NAMES = ("AWS", "Azure", "Google", "Oracle", "PostgreSQL", "MySQL", "SQL Server", "Aurora", "RDS", "mamezou", "豆蔵")


def load_module():
    spec = importlib.util.spec_from_file_location("cutover_check", CHECK)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def run(path):
    """(終了コード, 行番号を除いた [NG] の文言の一覧, 出力の全文) を返す。"""
    result = subprocess.run(
        [sys.executable, str(CHECK), str(path)],
        capture_output=True, text=True, encoding="utf-8", timeout=60,
        env={**os.environ, "PYTHONIOENCODING": "utf-8"},
    )
    messages = [m.group(1) for m in map(NG_LINE.fullmatch, result.stdout.splitlines()) if m]
    return result.returncode, messages, result.stdout + result.stderr


def run_text(tmp_path, text):
    path = tmp_path / "cutover.md"
    path.write_text(text, encoding="utf-8")
    return run(path)


def sample_text():
    return SAMPLE.read_text(encoding="utf-8")


def sample_with(old, new):
    text = sample_text()
    assert text.count(old) == 1, f"記入済みサンプルに「{old}」が1回だけあるはず"
    return text.replace(old, new)


def section_pattern(name):
    return rf"^## {re.escape(name)}\n.*?(?=^## |\Z)"


def section_of(text, name):
    match = re.search(section_pattern(name), text, flags=re.MULTILINE | re.DOTALL)
    assert match, f"「## {name}」がない"
    return match


def drop_section(text, name):
    match = section_of(text, name)
    return text[:match.start()] + text[match.end():]


def drop_section_body(text, name):
    match = section_of(text, name)
    return text[:match.start()] + f"## {name}\n\n" + text[match.end():]


def test_sample_passes():
    code, messages, output = run(SAMPLE)
    assert (code, messages) == (0, []), output
    assert output.splitlines()[-1] == "NG: 0件"


def test_template_has_sections_and_detects_unfilled_content():
    """テンプレートは章・表・見出し語がそろう。未記入の印と説明文の引用だけを出す。"""
    code, messages, output = run(TEMPLATE)
    assert code == 1, output
    assert not any(m.startswith("必須の章") for m in messages), output
    assert not any(m.startswith("章「") for m in messages), output
    assert not any(m.startswith("タイムライン") for m in messages), output
    assert any(m.startswith("未記入の印「<計画名>」") for m in messages), output
    assert any(m.startswith("未記入の印「<T+3時間 の形の時点と日時。") for m in messages), output
    assert any(m.startswith("テンプレートの書き方の説明 (行頭が「>」の引用) が残っています") for m in messages), output
    assert all(
        m.startswith("未記入の印") or m.startswith("テンプレートの書き方の説明") for m in messages
    ), output


def test_bad_example_fails():
    code, messages, output = run(BAD)
    assert code == 1, output
    expected = [
        "必須の章「連絡体制」がありません",
        "章「切り戻し手順」に「手順」、「作業」、「担当」、「完了の確認」の列を持つ表がありません",
        "章「切り戻し手順」に「切り戻しを判断する条件:」の行がありません",
        "章「切り戻し手順」に「切り戻しの判断者:」の行がありません",
        "章「切り戻し手順」に「切り戻しの判断期限:」の行がありません",
        "未記入の印「TODO」が残っています",
        "未記入の印「<合格の基準>」が残っています",
    ]
    assert sorted(messages) == sorted(expected), output


@pytest.mark.parametrize("name", [
    "移行範囲", "前提条件", "タイムライン", "作業手順と担当", "Go/No-Go 判定基準",
    "切り戻し手順", "切り替え後の確認項目", "連絡体制",
])
def test_missing_required_section_fails(tmp_path, name):
    code, messages, output = run_text(tmp_path, drop_section(sample_text(), name))
    assert code == 1, output
    assert f"必須の章「{name}」がありません" in messages, output


def test_empty_rollback_section_fails(tmp_path):
    """切り戻し手順の見出しだけを残すと、中身・表・見出し語の欠落を全部出す。"""
    code, messages, output = run_text(tmp_path, drop_section_body(sample_text(), "切り戻し手順"))
    assert code == 1, output
    for message in (
        "章「切り戻し手順」の中身がありません",
        "章「切り戻し手順」に「手順」、「作業」、「担当」、「完了の確認」の列を持つ表がありません",
        "章「切り戻し手順」に「切り戻しを判断する条件:」の行がありません",
        "章「切り戻し手順」に「切り戻しの判断者:」の行がありません",
        "章「切り戻し手順」に「切り戻しの判断期限:」の行がありません",
    ):
        assert message in messages, output


@pytest.mark.parametrize("old, new, expected", [
    pytest.param("切り戻しの判断期限: T+3時間", "期限: T+3時間",
                 "章「切り戻し手順」に「切り戻しの判断期限:」の行がありません", id="no-rollback-deadline"),
    pytest.param("切り戻しの判断者: 移行責任者。判断に迷うときは切り戻す。", "切り戻しの判断者:",
                 "「切り戻しの判断者」の中身がありません。同じ行か、次の箇条書きに書く", id="empty-rollback-owner"),
    pytest.param("切り戻しを判断する条件:", "切り戻す場合:",
                 "章「切り戻し手順」に「切り戻しを判断する条件:」の行がありません", id="no-rollback-conditions"),
    pytest.param(
        "切り戻しの判断期限: T+3時間 (2026-11-15 01:00)。T+4時間 に一般公開した後は利用者が新 DB へ書き込むため、"
        "切り戻すと利用者の書き込みが失われる。この期限を過ぎた後に起きた問題は、切り戻さずに新 DB の上で直す。",
        "切り戻しの判断期限: 切り替え後の確認が終わるまで。",
                 "「切り戻しの判断期限」に T-1日、T0、T+30分 の形 (T、符号、数、単位の日・時間・分) の時点がありません",
                 id="rollback-deadline-without-point"),
    pytest.param("切り戻しの判断期限: T+3時間", "切り戻しの判断期限: T-30分",
                 "切り戻しの判断期限「T-30分」が T0 より後の時点ではありません。切り替えを始めた後の、切り戻すかを決める最後の時点を書く",
                 id="rollback-deadline-before-t0"),
    pytest.param("切り戻しの判断期限: T+3時間", "切り戻しの判断期限: T+5時間",
                 "「切り戻しの判断期限」の時点「T+5時間」がタイムラインにありません。タイムラインに行を足す",
                 id="rollback-deadline-not-in-timeline"),
    pytest.param("| 手順 | 作業 | 担当 | 完了の確認 |", "| 順 | 作業 | 担当 | 完了の確認 |",
                 "章「切り戻し手順」の表に必須の列「手順」がありません", id="rollback-table-column"),
    pytest.param("判定の時点: T-2時間", "判定の時点: T+1時間",
                 "Go/No-Go の判定の時点「T+1時間」が T0 より後です。切り替えを始める前か T0 に判定する", id="go-after-t0"),
    pytest.param("判定者: 移行責任者。", "決める人: 移行責任者。",
                 "章「Go/No-Go 判定基準」に「判定者:」の行がありません", id="no-go-owner"),
    pytest.param("| T0 の日時 | 2026-11-14 22:00 |", "| T0 の日時 | 2026-11-14 21:00 |",
                 "タイムラインの T0 の日時「2026-11-14 22:00」が計画の前提の表の「T0 の日時」と違います", id="t0-mismatch"),
    pytest.param("| T0 の日時 | 2026-11-14 22:00 |", "| T0 の日時 | 2026-11-31 22:00 |",
                 "T0 の日時「2026-11-31 22:00」が 2026-11-14 22:00 の形式 (YYYY-MM-DD HH:MM、24時間制) の実在する日時ではありません",
                 id="impossible-t0"),
    pytest.param("| 最終更新日 | 2026-11-07 |", "| 最終更新日 | 2026年11月7日 |",
                 "最終更新日「2026年11月7日」が 2026-11-07 の形式 (YYYY-MM-DD) の実在する日付ではありません", id="bad-updated-date"),
    pytest.param("| 移行責任者 | 会員ポータル運用チームの移行責任者 (役割) |\n", "",
                 "計画の前提の表に「移行責任者」がありません", id="missing-metadata"),
    pytest.param("| T+30分 | 2026-11-14 22:30 |", "| T-3時間 | 2026-11-14 22:30 |",
                 "タイムラインの時点「T-3時間」が前の行より前です。古い順に並べる", id="timeline-order"),
    pytest.param("| T+30分 | 2026-11-14 22:30 |", "| T+30分 | 2026-11-14 21:30 |",
                 "タイムラインの日時「2026-11-14 21:30」が前の行より前です。古い順に並べる", id="timeline-time-order"),
    pytest.param("| T+30分 | 2026-11-14 22:30 |", "| 30分後 | 2026-11-14 22:30 |",
                 "タイムラインの時点「30分後」が T-1日、T0、T+30分 の形 (T、符号、数、単位の日・時間・分) ではありません",
                 id="timeline-point-form"),
    pytest.param("| T+30分 | 2026-11-14 22:30 |", "| T+30分 | 11/14 22:30 |",
                 "タイムラインの日時「11/14 22:30」が 2026-11-14 22:00 の形式 (YYYY-MM-DD HH:MM、24時間制) の実在する日時ではありません",
                 id="timeline-time-form"),
    pytest.param("| 5 | T+30分 |", "| 5 | T+1時間30分 |",
                 "作業手順と担当の表の5行目の時点「T+1時間30分」が T-1日、T0、T+30分 の形 (T、符号、数、単位の日・時間・分) ではありません",
                 id="step-point-form"),
    pytest.param("| 接続先 | 会員ポータルの稼働の確認の画面 |", "| 接続先 |  |",
                 "切り替え後の確認項目の表の1行目で「確認方法」が空です", id="empty-check-cell"),
    pytest.param("| 役割 | 連絡先 | 連絡する場面 |", "| 役割 | 連絡する場面 |",
                 "章「連絡体制」の表に必須の列「連絡先」がありません", id="contact-column"),
    pytest.param("## 連絡体制\n", "## 連絡体制\n\n重複した章。\n\n## 連絡体制\n",
                 "必須の章「連絡体制」が2回あります。1つにまとめる", id="duplicate-section"),
    pytest.param("新 DB に、15 分以内に直せない障害が起きる", "新 DB に、15 分以内に直せない障害が起きる。TODO",
                 "未記入の印「TODO」が残っています", id="todo"),
    pytest.param("判定者: 移行責任者。", "判定者: TBD。",
                 "未記入の印「TBD」が残っています", id="tbd"),
    pytest.param("| ログイン | 確認用のアカウントでログインする |", "| ログイン | <確認の方法> |",
                 "未記入の印「<確認の方法>」が残っています", id="japanese-placeholder"),
    pytest.param("## 移行範囲\n", "## 移行範囲\n\n> 書き方の説明。\n",
                 "テンプレートの書き方の説明 (行頭が「>」の引用) が残っています。消す。人の発言などを引用するときは、コードブロックに入れる",
                 id="leftover-quote"),
])
def test_broken_documents(tmp_path, old, new, expected):
    code, messages, output = run_text(tmp_path, sample_with(old, new))
    assert code == 1, output
    assert expected in messages, output


def test_section_order_fails(tmp_path):
    text = sample_text()
    match = section_of(text, "連絡体制")
    body = match.group(0)
    rest = text[:match.start()] + text[match.end():]
    rest = rest.replace("## 移行範囲\n", body + "## 移行範囲\n", 1)
    code, messages, output = run_text(tmp_path, rest)
    assert code == 1, output
    assert any(m.startswith("必須の章の順が違います。移行範囲、前提条件") for m in messages), output


@pytest.mark.parametrize("prefix, expected", [
    pytest.param("| T-", "タイムラインに切り替え前 (T-) の時点がありません。準備と Go/No-Go の判定の時点を書く", id="no-before"),
    pytest.param("| T+", "タイムラインに切り替え後 (T+) の時点がありません。切り戻しの判断期限と切り替え後の確認の時点を書く", id="no-after"),
    pytest.param("| T0 |", "タイムラインに T0 (切り替えの開始) の行がありません", id="no-t0"),
])
def test_timeline_must_span_before_and_after_t0(tmp_path, prefix, expected):
    """タイムラインの行は T- と T+ で始まる行だけ。消すと、T-n から T+n までがそろわない。"""
    text = sample_text()
    match = section_of(text, "タイムライン")
    kept = [line for line in match.group(0).split("\n") if not line.startswith(prefix)]
    text = text[:match.start()] + "\n".join(kept) + text[match.end():]
    code, messages, output = run_text(tmp_path, text)
    assert code == 1, output
    assert expected in messages, output


@pytest.mark.parametrize("old, new", [
    pytest.param("## 移行範囲\n", "## 1. 移行範囲\n", id="numbered-heading"),
    pytest.param("切り戻しの判断期限: T+3時間", "切り戻しの判断期限：T+3時間", id="fullwidth-colon"),
    pytest.param("判定の時点: T-2時間 (2026-11-14 20:00)", "判定の時点: T-120分 (2026-11-14 20:00)", id="same-point-other-unit"),
    pytest.param("切り戻しの判断者: 移行責任者。判断に迷うときは切り戻す。",
                 "切り戻しの判断者:\n\n- 移行責任者。判断に迷うときは切り戻す", id="owner-as-list"),
    pytest.param("## 連絡体制\n", "## 参照先\n\n- リハーサルの記録: `docs/cutover/rehearsal-20261031.md`\n\n## 連絡体制\n",
                 id="extra-section"),
    pytest.param("## 移行範囲\n", "## 移行範囲\n\n移行の後の判定は、エラー率 < 1% で、応答時間が >2 秒の要求が 0 件の状態とする。\n",
                 id="inequality-signs"),
    pytest.param("## 移行範囲\n", "## 移行範囲\n\n```sh\ncat <<EOF > /etc/member/db.conf\nhost=member-db-cloud.db.example.com\nEOF\n```\n",
                 id="heredoc-in-code"),
])
def test_allowed_variations(tmp_path, old, new):
    code, messages, output = run_text(tmp_path, sample_with(old, new))
    assert (code, messages) == (0, []), output


def test_placeholders_in_code_blocks_are_detected(tmp_path):
    text = sample_text() + "\n```sh\nswitch-db --target <db-name> # TODO\n```\n"
    code, messages, output = run_text(tmp_path, text)
    assert code == 1, output
    assert "未記入の印「<db-name>」が残っています" in messages, output
    assert "未記入の印「TODO」が残っています" in messages, output


@pytest.mark.parametrize("text, minutes", [
    ("T0", 0), ("T-1日", -1440), ("T-2時間", -120), ("T-30分", -30),
    ("T+30分", 30), ("T+3時間", 180), ("T+1日", 1440), ("T−1日", -1440),
])
def test_point_of_reads_relative_times(text, minutes):
    assert load_module().point_of(text) == minutes


@pytest.mark.parametrize("text", ["T+3時", "T-1d", "1日前", "T+1時間30分", "T00", "T", "t+1日", "T+-1日"])
def test_point_of_rejects_other_forms(text):
    assert load_module().point_of(text) is None


def test_usage_errors(tmp_path):
    assert run(tmp_path / "missing.md")[0] == 2
    result = subprocess.run([sys.executable, str(CHECK)], capture_output=True, text=True, timeout=60)
    assert result.returncode == 2


def test_required_sections_are_documented():
    """スクリプトの必須の章が、テンプレート・サンプル・SKILL.md と同じ。"""
    module = load_module()
    assert module.REQUIRED == (
        "移行範囲", "前提条件", "タイムライン", "作業手順と担当", "Go/No-Go 判定基準",
        "切り戻し手順", "切り替え後の確認項目", "連絡体制",
    )
    skill = (SKILL / "SKILL.md").read_text(encoding="utf-8")
    for name in module.REQUIRED:
        for path in (TEMPLATE, SAMPLE):
            assert f"\n## {name}\n" in path.read_text(encoding="utf-8"), f"{path.name} に「## {name}」がない"
        assert f"\n### {name}\n" in skill, f"SKILL.md の各章の書き方に「### {name}」がない"


def test_required_tables_and_labels_are_in_template_and_sample():
    """スクリプトの必須の列と見出し語が、テンプレートとサンプルにある。"""
    module = load_module()
    for path in (TEMPLATE, SAMPLE):
        text = path.read_text(encoding="utf-8")
        for section, columns in module.REQUIRED_TABLES.items():
            body = section_of(text, section).group(0)
            header = next(line for line in body.splitlines() if line.startswith("|"))
            for column in columns:
                assert f"| {column} |" in header, f"{path.name} の {section} の表に列「{column}」がない"
        for section, labels in module.REQUIRED_LABELS.items():
            body = section_of(text, section).group(0)
            for label in labels:
                assert f"\n{label}:" in body, f"{path.name} の {section} に「{label}:」の行がない"


def test_sample_rollback_deadline_leaves_time_to_roll_back():
    """サンプルの切り戻しの判断期限は一般公開より前で、切り戻しの実測を足しても計画停止の枠に収まる。"""
    module = load_module()
    text = sample_text()
    rollback = section_of(text, "切り戻し手順").group(0)
    deadline = re.search(r"^切り戻しの判断期限: (\S+)", rollback, flags=re.MULTILINE)
    assert deadline and deadline.group(1) == "T+3時間"
    assert "切り戻しはリハーサルで 50 分かかった" in rollback
    timeline = section_of(text, "タイムライン").group(0)
    assert "| T+4時間 | 2026-11-15 02:00 | 会員ポータルを一般に公開し" in timeline
    assert "| T+8時間 | 2026-11-15 06:00 | 計画停止の枠が終わる" in timeline
    assert module.point_of("T+3時間") + 50 < module.point_of("T+4時間") < module.point_of("T+8時間")


def test_sample_is_fictional():
    """サンプルは架空の題材で、実在の組織名や製品名を含まない。URL とメールは example.com だけ。"""
    text = sample_text()
    assert "架空" in text
    for name in REAL_NAMES:
        assert name not in text, f"サンプルに「{name}」がある"
    for host in re.findall(r"[A-Za-z0-9.-]+\.(?:com|net|org|jp)\b", text):
        assert host == "example.com" or host.endswith(".example.com"), host


def test_readme_bad_example_output_is_exact():
    """README の不良例の出力は、行番号と件数を含めて実際の出力の全文と同じ。"""
    result = subprocess.run(
        [
            sys.executable,
            "plugins/docs-tools/skills/cutover-plan/scripts/cutover-check.py",
            "plugins/docs-tools/tests/fixtures/cutover-bad.md",
        ],
        cwd=ROOT, capture_output=True, text=True, encoding="utf-8", timeout=60,
        env={**os.environ, "PYTHONIOENCODING": "utf-8"},
    )
    assert result.returncode == 1, result.stdout + result.stderr
    assert not result.stderr, result.stderr
    command = (
        "python3 plugins/docs-tools/skills/cutover-plan/scripts/cutover-check.py " + "\\" + "\n"
        "  plugins/docs-tools/tests/fixtures/cutover-bad.md\n"
    )
    readme = (PLUGIN / "README.md").read_text(encoding="utf-8")
    match = re.search(re.escape(command) + r"((?:# .*\n)+)```", readme)
    assert match, "README に cutover-bad.md の実行例と出力がない"
    documented = "".join(f"# {line}\n" for line in result.stdout.splitlines())
    assert match.group(1) == documented


def test_skill_is_listed_in_readme_and_manifests():
    """新しい Skill が、プラグインの README の収録物と使い方、リポジトリの README、マニフェストに載っている。"""
    readme = (PLUGIN / "README.md").read_text(encoding="utf-8")
    for path in (
        "`skills/cutover-plan/SKILL.md`",
        "`skills/cutover-plan/templates/cutover-plan.md`",
        "`skills/cutover-plan/samples/cutover-plan-sample.md`",
        "`skills/cutover-plan/scripts/cutover-check.py`",
        "`tests/test_cutover_check.py`",
    ):
        assert f"| {path} |" in readme, f"README の収録物に {path} がない"
    assert "## カットオーバー計画書の作成と検査 (cutover-plan)" in readme
    assert "cp -r mamezou-agent-kit/plugins/docs-tools/skills/cutover-plan .github/skills/" in readme
    assert "/docs-tools:cutover-plan" in readme
    assert "cutover-plan" in (ROOT / "README.md").read_text(encoding="utf-8")
    manifest = json.loads((PLUGIN / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))
    assert "cutover-plan" in manifest["description"]
    assert "cutover" in manifest["keywords"]
    marketplace = json.loads((ROOT / ".claude-plugin" / "marketplace.json").read_text(encoding="utf-8"))
    entry = next(p for p in marketplace["plugins"] if p["name"] == "docs-tools")
    assert "cutover-plan" in entry["description"]
