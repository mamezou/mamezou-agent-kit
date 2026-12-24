"""runbook-check.py の回帰検査。実行: python3 -m pytest plugins/docs-tools/tests

完成サンプルを1か所ずつ書き換えた文書を一時ディレクトリに作り、終了コードと [NG] の文言を比べる。
あわせて、完成サンプルの運用条件と README の実行例が実際の出力とずれないことを確かめる。
ネットワークには接続しない。
"""

from pathlib import Path
import importlib.util
import os
import re
import subprocess
import sys

import pytest


TESTS = Path(__file__).resolve().parent
ROOT = TESTS.parent.parent.parent
PLUGIN_README = TESTS.parent / "README.md"
SKILL = TESTS.parent / "skills" / "runbook-writer"
CHECK = SKILL / "scripts" / "runbook-check.py"
SAMPLE = SKILL / "samples" / "runbook-sample.md"
TEMPLATE = SKILL / "templates" / "runbook.md"
BAD = TESTS / "fixtures" / "runbook-bad.md"
NG_LINE = re.compile(r"\[NG\] (?:[0-9]+行目: )?(.*)")


def load_module():
    spec = importlib.util.spec_from_file_location("runbook_check", CHECK)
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
    path = tmp_path / "runbook.md"
    path.write_text(text, encoding="utf-8")
    return run(path)


def run_bad_from_repo_root():
    """README の実行例と同じ相対パスで不良例を検査し、標準出力を返す。"""
    result = subprocess.run(
        [
            sys.executable,
            "plugins/docs-tools/skills/runbook-writer/scripts/runbook-check.py",
            "plugins/docs-tools/tests/fixtures/runbook-bad.md",
        ],
        cwd=ROOT, capture_output=True, text=True, encoding="utf-8", timeout=60,
        env={**os.environ, "PYTHONIOENCODING": "utf-8"},
    )
    output = result.stdout + result.stderr
    assert result.returncode == 1, output
    assert not result.stderr, output
    return result.stdout


def sample_with(old, new):
    text = SAMPLE.read_text(encoding="utf-8")
    assert text.count(old) == 1, f"完成サンプルに「{old}」が1回だけあるはず"
    return text.replace(old, new)


def section_pattern(name):
    return rf"^## {name}\n.*?(?=^## |\Z)"


def drop_section_body(text, name):
    new, count = re.subn(section_pattern(name), f"## {name}\n\n", text, flags=re.MULTILINE | re.DOTALL)
    assert count == 1
    return new


def move_section_before(text, name, before):
    match = re.search(section_pattern(name), text, flags=re.MULTILINE | re.DOTALL)
    assert match
    body = match.group(0)
    rest = text[:match.start()] + text[match.end():]
    marker = f"## {before}\n"
    assert marker in rest
    return rest.replace(marker, body + marker, 1)


def test_sample_passes():
    code, messages, output = run(SAMPLE)
    assert (code, messages) == (0, []), output
    assert output.splitlines()[-1] == "NG: 0件"


def test_template_has_sections_and_detects_unfilled_content():
    """テンプレートは章がそろう。未記入の印と説明文の引用を出す。"""
    code, messages, output = run(TEMPLATE)
    assert code == 1, output
    assert not any(m.startswith("必須の章") for m in messages), output
    assert any(m.startswith("未記入の印「<サービス名>」") for m in messages), output
    assert any(m.startswith("未記入の印「<2026-03-12 の形式の日付>」") for m in messages), output
    assert any(m.startswith("テンプレートの書き方の説明 (行頭が「>」の引用) が残っています") for m in messages), output


def test_bad_example_fails():
    code, messages, output = run(BAD)
    assert code == 1, output
    expected = [
        "必須の章「適用範囲」がありません",
        "運用の前提の表に「対象環境」がありません",
        "最終更新日「2026年3月12日」が 2026-03-12 の形式 (YYYY-MM-DD) の実在する日付ではありません",
        "章「監視ポイント」の表に必須の列「正常値」、「警報の宛先」がありません",
        "エスカレーションの表に行がありません",
        "関係者連絡の表の1行目で「連絡先」が空です",
        "未記入の印「TODO」が残っています",
        "未記入の印「<サービス名>」が残っています",
    ]
    for message in expected:
        assert message in messages, output
    assert any(m.startswith("テンプレートの書き方の説明") for m in messages), output


@pytest.mark.parametrize("old, new, expected", [
    pytest.param("## 目的\n", "## 狙い\n", "必須の章「目的」がありません", id="missing-section"),
    pytest.param("## 目的\n", "### 目的\n", "必須の章「目的」がありません", id="section-not-level-2"),
    pytest.param("## 目的\n", "## 目的\n\n重複した章。\n\n## 目的\n", "必須の章「目的」が2回あります", id="duplicate-section"),
    pytest.param("| 対象環境 | 本番環境 |\n", "", "運用の前提の表に「対象環境」がありません", id="missing-metadata"),
    pytest.param("| 最終更新日 | 2026-03-12 |", "| 最終更新日 | 2026-02-30 |",
                 "最終更新日「2026-02-30」が 2026-03-12 の形式 (YYYY-MM-DD) の実在する日付ではありません", id="impossible-date"),
    pytest.param("| 監視対象 | 正常値 |", "| 対象 | 正常値 |", "章「監視ポイント」の表に必須の列「監視対象」がありません", id="missing-column"),
    pytest.param("| API の 5xx エラー率 | 1% 未満 |", "| API の 5xx エラー率 |  |",
                 "監視ポイントの表の1行目で「正常値」が空です", id="empty-required-cell"),
    pytest.param("予約サイトの本番環境で発生した", "予約サイトの本番環境で発生した TODO",
                 "未記入の印「TODO」が残っています", id="todo"),
    pytest.param("予約サイトの本番環境で発生した", "予約サイトの本番環境で発生した <サービス名>",
                 "未記入の印「<サービス名>」が残っています", id="japanese-placeholder"),
    pytest.param("予約サイトの本番環境で発生した", "予約サイトの本番環境で発生した {{service-name}}",
                 "未記入の印「{{service-name}}」が残っています", id="brace-placeholder"),
    pytest.param("## 目的\n", "## 目的\n\n> 書き方の説明。\n",
                 "テンプレートの書き方の説明 (行頭が「>」の引用) が残っています", id="leftover-quote"),
])
def test_broken_documents(tmp_path, old, new, expected):
    code, messages, output = run_text(tmp_path, sample_with(old, new))
    assert code == 1, output
    assert any(expected in m for m in messages), output


def test_empty_section_fails(tmp_path):
    text = drop_section_body(SAMPLE.read_text(encoding="utf-8"), "復旧手順")
    code, messages, output = run_text(tmp_path, text)
    assert code == 1, output
    assert "章「復旧手順」の中身がありません" in messages, output


def test_section_order_fails(tmp_path):
    text = move_section_before(SAMPLE.read_text(encoding="utf-8"), "監視ポイント", "目的")
    code, messages, output = run_text(tmp_path, text)
    assert code == 1, output
    assert any(m.startswith("必須の章の順が違います。目的、適用範囲") for m in messages), output


def test_table_without_rows_fails(tmp_path):
    text = SAMPLE.read_text(encoding="utf-8")
    match = re.search(section_pattern("エスカレーション"), text, flags=re.MULTILINE | re.DOTALL)
    assert match
    lines = match.group(0).splitlines(keepends=True)
    kept = []
    body = False
    removed = 0
    for line in lines:
        if line.startswith("|---"):
            body = True
            kept.append(line)
            continue
        if body and line.startswith("|"):
            removed += 1
            continue
        kept.append(line)
    assert removed == 5
    text = text[:match.start()] + "".join(kept) + text[match.end():]
    code, messages, output = run_text(tmp_path, text)
    assert code == 1, output
    assert "エスカレーションの表に行がありません" in messages, output


@pytest.mark.parametrize("old, new", [
    pytest.param("## 目的\n", "## 1. 目的\n", id="numbered-heading"),
    pytest.param("## 目的\n", "## 目的\n\n復旧の判定は、エラー率 < 1% で、応答時間 > 3 秒の要求が 0 件の状態が 15 分間続くこととした。\n",
                 id="inequality-signs"),
    pytest.param("## 目的\n", "## 目的\n\n復旧の判定は、エラー率が <1% で応答時間が >3秒の要求を使うこととした。\n",
                 id="inequality-signs-without-spaces"),
    pytest.param("## 目的\n", "## 目的\n\n改行の印は <br>、強調は <strong>、リンクは <https://example.com> と <ops@example.com> の形でも書ける。\n",
                 id="html-and-autolinks"),
    pytest.param("| API の 5xx エラー率 | 1% 未満 |", "| API の 5xx エラー率 (API \\| batch ではない) | 1% 未満 |",
                 id="escaped-pipe"),
])
def test_allowed_variations(tmp_path, old, new):
    code, messages, output = run_text(tmp_path, sample_with(old, new))
    assert (code, messages) == (0, []), output


def test_auxiliary_table_before_required_table_is_allowed(tmp_path):
    text = sample_with(
        "## 監視ポイント\n\n| 監視対象 |",
        "## 監視ポイント\n\n| 補助 | 値 |\n|---|---|\n| 時間帯 | 日本時間 (JST) |\n\n| 監視対象 |",
    )
    code, messages, output = run_text(tmp_path, text)
    assert (code, messages) == (0, []), output


def test_placeholders_in_code_blocks_are_detected(tmp_path):
    text = SAMPLE.read_text(encoding="utf-8") + "\n```text\nTODO deploy <service-name>\n```\n"
    code, messages, output = run_text(tmp_path, text)
    assert code == 1, output
    assert "未記入の印「TODO」が残っています" in messages, output
    assert "未記入の印「<service-name>」が残っています" in messages, output


def test_usage_errors(tmp_path):
    assert run(tmp_path / "missing.md")[0] == 2
    result = subprocess.run([sys.executable, str(CHECK)], capture_output=True, text=True, timeout=60)
    assert result.returncode == 2


def test_readme_bad_example_output_is_exact():
    """README の不良例の出力は、行番号と件数を含めて実際の出力の全文と同じ。"""
    output = run_bad_from_repo_root()
    command = (
        "python3 plugins/docs-tools/skills/runbook-writer/scripts/runbook-check.py " + "\\" + "\n"
        "  plugins/docs-tools/tests/fixtures/runbook-bad.md\n"
    )
    readme = PLUGIN_README.read_text(encoding="utf-8")
    match = re.search(re.escape(command) + r"((?:# .*\n)+)```", readme)
    assert match, "README に runbook-bad.md の実行例と出力がない"
    documented = "".join(f"# {line}\n" for line in output.splitlines())
    assert match.group(1) == documented


def test_sample_references_cover_operations_tools():
    """初動・復旧で使う画面が、監視ポイントと参照先へそろっている。"""
    text = SAMPLE.read_text(encoding="utf-8")
    monitoring = re.search(section_pattern("監視ポイント"), text, flags=re.MULTILINE | re.DOTALL)
    references = re.search(section_pattern("参照先"), text, flags=re.MULTILINE | re.DOTALL)
    assert monitoring and references
    tools = (
        "運用ポータル",
        "合成監視画面「booking-transactions」",
        "データベースの性能画面",
        "バッチの実行画面「booking-reservation-batch」",
    )
    assert "合成監視画面「booking-transactions」" in monitoring.group(0)
    for tool in tools:
        assert tool in references.group(0), f"参照先に {tool} がない"


def test_sample_escalation_fallback_matches_target():
    """一次・二次が応答しない場合の連絡順と、目的の 20 分の目標が矛盾しない。"""
    text = SAMPLE.read_text(encoding="utf-8")
    purpose = re.search(section_pattern("目的"), text, flags=re.MULTILINE | re.DOTALL)
    escalation = re.search(section_pattern("エスカレーション"), text, flags=re.MULTILINE | re.DOTALL)
    assert purpose and escalation
    assert "20 分以内に運用責任者への連絡と引き継ぎ判断" in purpose.group(0)
    owner_row = next(line for line in escalation.group(0).splitlines() if line.startswith("| 3 |"))
    assert "二次当番が 5 分以内に応答しないとき" in owner_row
    assert "10 分以内" in owner_row


def test_quote_restriction_is_documented():
    """行頭が > の引用を説明文の消し忘れとみなす制約が利用者へ書いてある。"""
    skill = (SKILL / "SKILL.md").read_text(encoding="utf-8")
    assert "行頭が `>` の引用形を使わない" in skill
    assert "行頭が `>` の引用の用途" in skill


def test_cache_alert_reaches_primary_oncall():
    """キャッシュだけの異常でも、初動を担当する一次当番へ警報が届く。"""
    text = SAMPLE.read_text(encoding="utf-8")
    cache_row = next(line for line in text.splitlines() if line.startswith("| キャッシュのヒット率 |"))
    assert "`booking-oncall`" in cache_row
    assert "`booking-infra`" in cache_row


def test_incident_declaration_conditions_cover_delayed_and_slow_failures():
    """障害を宣言する条件が、応答時間・ワーカー滞留・バッチ失敗にもある。"""
    text = SAMPLE.read_text(encoding="utf-8")
    first_response = re.search(section_pattern("初動対応"), text, flags=re.MULTILINE | re.DOTALL)
    assert first_response
    body = first_response.group(0)
    for condition in (
        "API の応答時間 (95 パーセンタイル) が 2 秒を 10 分間超える",
        "予約確定ワーカーの滞留件数が 500 件を 10 分間超える",
        "予約確定バッチの成功が 30 分間ない",
    ):
        assert condition in body
    assert "キャッシュのヒット率の低下だけでは障害を宣言しない" in body


def test_posting_permission_check_verifies_posting_right():
    """投稿権限の確認方法が、参加者一覧でなく投稿できる権限の確認になっている。"""
    text = SAMPLE.read_text(encoding="utf-8")
    assert "自分の役割が `booking-incident` に「投稿可」として登録されている" in text
    assert "参加者の一覧で自分の名前を確かめる" not in text


def test_sample_operations_include_permission_result_and_failure_action():
    """サンプルの主要な操作が、権限・操作手段・期待結果・失敗時の行動を示す。"""
    text = SAMPLE.read_text(encoding="utf-8")
    required = (
        "運用ポータルの `booking-operator` 権限で「予約参照キャッシュ」の設定画面を開き、参照のキャッシュを 10 分間だけ有効にする",
        "有効化できない、または 10 分待っても接続数が下がらないときは設定を元へ戻し",
        "運用ポータルの `booking-operator` 権限で API の接続制限画面を開き、新規接続の受け入れ率を一時的に 20% へ絞る",
        "5 分待っても接続数が下がらない、または予約の確定の合成監視が 2 回連続で失敗したときは直ちに 100% へ戻し",
        "運用ポータルの `booking-operator` 権限でワーカーを 1 台ずつ再起動する。期待結果は、滞留件数が 10 分ごとに減ることである。10 分後も減らないときは再起動を止め",
        "キャッシュの基盤側の異常として基盤チームへエスカレーションする。期待結果は、基盤チームが 15 分以内に調査を始めることである。15 分以内に応答がないときは運用責任者へ引き上げる",
    )
    for fragment in required:
        assert fragment in text


def test_internal_phone_is_identified_as_role_number():
    """内線が個人の電話番号でなく役割の代表番号だと分かる。"""
    text = SAMPLE.read_text(encoding="utf-8")
    assert "内線 5300、役割の代表番号" in text
    assert "役割の代表番号である内線 5300" in text


def test_required_sections_are_documented():
    """スクリプトの必須の章が、テンプレート・サンプル・SKILL.md と同じ。"""
    module = load_module()
    assert module.REQUIRED == (
        "目的", "適用範囲", "監視ポイント", "初動対応", "エスカレーション",
        "復旧手順", "ロールバック", "関係者連絡", "参照先",
    )
    skill = (SKILL / "SKILL.md").read_text(encoding="utf-8")
    for name in module.REQUIRED:
        for path in (TEMPLATE, SAMPLE):
            assert f"\n## {name}\n" in path.read_text(encoding="utf-8"), f"{path.name} に「## {name}」がない"
        assert f"\n### {name}\n" in skill, f"SKILL.md の各章の書き方に「### {name}」がない"


def test_required_tables_are_documented():
    """スクリプトの必須の列が、テンプレートとサンプルの表と同じ。"""
    module = load_module()
    assert set(module.REQUIRED_TABLES) == {"監視ポイント", "初動対応", "エスカレーション", "関係者連絡"}
    for section, columns in module.REQUIRED_TABLES.items():
        for path in (TEMPLATE, SAMPLE):
            text = path.read_text(encoding="utf-8")
            match = re.search(section_pattern(section), text, flags=re.MULTILINE | re.DOTALL)
            assert match, f"{path.name} に「## {section}」がない"
            header = next(line for line in match.group(0).splitlines() if line.startswith("|"))
            for column in columns:
                assert f"| {column} " in header or header.startswith(f"| {column} |"), (
                    f"{path.name} の {section} の表に列「{column}」がない"
                )
