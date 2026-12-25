"""performance-test-check.py の回帰検査。実行: python3 -m pytest plugins/docs-tools/tests

記入済みサンプルを1か所ずつ書き換えた文書を一時ディレクトリに作り、終了コードと [NG] の文言を比べる。
あわせて、テンプレート、README、プラグインマニフェストから Skill を発見できることを確かめる。
ネットワークには接続しない。
"""

from pathlib import Path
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
ROOT_README = ROOT / "README.md"
SKILL = PLUGIN / "skills" / "performance-test-plan"
CHECK = SKILL / "scripts" / "performance-test-check.py"
SAMPLE = SKILL / "samples" / "ec-site-sample.md"
TEMPLATE = SKILL / "templates" / "performance-test-plan.md"
BAD = TESTS / "fixtures" / "performance-test-bad.md"
NG_LINE = re.compile(r"\[NG\] (?:[0-9]+行目: )?(.*)")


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
    path = tmp_path / "performance-test-plan.md"
    path.write_text(text, encoding="utf-8")
    return run(path)


def sample_text():
    return SAMPLE.read_text(encoding="utf-8")


def sample_with(old, new):
    text = sample_text()
    assert text.count(old) == 1, f"記入済みサンプルに「{old}」が1回だけあるはず"
    return text.replace(old, new, 1)


def drop_row(text, key):
    lines = text.splitlines(keepends=True)
    matches = [line for line in lines if line.startswith(key)]
    assert len(matches) == 1, f"行「{key}」が1回だけあるはず"
    lines.remove(matches[0])
    return "".join(lines)


def section_pattern(name):
    return rf"^## {re.escape(name)}\n.*?(?=^## |\Z)"


def drop_section(text, name):
    new, count = re.subn(section_pattern(name), "", text, flags=re.MULTILINE | re.DOTALL)
    assert count == 1
    return new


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


def test_sample_defines_required_performance_decisions():
    """記入済みサンプルは、利用者数・比率・合格基準・観測・環境・終了条件を具体値で示す。"""
    text = sample_text()
    assert "| 想定同時利用者数 | 600 人 |" in text
    assert "| SC-001 | 商品一覧を開き、検索語で商品検索を行う | 45% |" in text
    assert "| PC-001 | 全体 | 95 パーセンタイルで 2 秒以内 | 50 リクエスト/秒以上 | 0.1% 未満 |" in text
    assert "| OB-002 | アプリケーション |" in text
    assert "| OB-003 | データベース |" in text
    assert "| OB-004 | インフラ |" in text
    assert "| 負荷発生装置 | 専用ワーカー 3 台" in text
    assert "正常終了: 定常負荷時間 60 分" in text
    assert "中断: 対象環境外へ影響が出た場合" in text
    assert "再実施: 負荷不足、監視の欠測" in text


def test_template_has_structure_and_detects_unfilled_content():
    """テンプレートは章・表・見出し語がそろう。未記入の印と説明文の引用を出す。"""
    code, messages, output = run(TEMPLATE)
    assert code == 1, output
    assert not any(m.startswith("必須の章") for m in messages), output
    assert not any("の列を持つ表がありません" in m for m in messages), output
    assert not any("の行がありません" in m for m in messages), output
    assert any(m.startswith("未記入の印「<計画名>」") for m in messages), output
    assert any(m.startswith("未記入の印「<性能・負荷試験の対象システム>」") for m in messages), output
    assert any(m.startswith("テンプレートの書き方の説明 (行頭が「>」の引用) が残っています") for m in messages), output
    assert any(m.startswith("シナリオ比率の合計が 0% です") for m in messages), output


def test_bad_example_fails():
    code, messages, output = run(BAD)
    assert code == 1, output
    expected = [
        "必須の章「実施環境」がありません",
        "試験の前提の表に「試験責任者」がありません",
        "目的と対象範囲の表に区分「対象外」の行がありません",
        "負荷モデルの表に「想定同時利用者数」がありません",
        "シナリオ比率の合計が 80% です。100% になるように各シナリオの比率を見直す",
        "合格基準「PC-001」の応答時間「速い」に数値と時間の単位 (例: 95 パーセンタイルで 2 秒以内) がありません",
        "合格基準「PC-001」のスループット「十分な件数」に数値と単位 (例: 50 リクエスト/秒以上) がありません",
        "合格基準「PC-001」のエラー率「低い」に百分率の数値 (例: 0.1% 未満) がありません",
        "ボトルネック観測方法に層「データベース」の行がありません",
        "章「実施手順と終了条件」に「正常終了:」の行がありません",
    ]
    for message in expected:
        assert message in messages, output


@pytest.mark.parametrize("name", [
    "目的と対象範囲", "負荷モデル", "試験シナリオ", "合格基準",
    "ボトルネック観測方法", "実施環境", "実施手順と終了条件", "リスクと未確認事項",
])
def test_missing_required_section_fails(tmp_path, name):
    code, messages, output = run_text(tmp_path, drop_section(sample_text(), name))
    assert code == 1, output
    assert f"必須の章「{name}」がありません" in messages, output


@pytest.mark.parametrize("item", [
    "負荷モデルの種類", "想定同時利用者数", "1人あたりの操作間隔",
    "負荷の立ち上げ時間", "定常負荷時間", "想定データ量",
])
def test_missing_load_model_item_fails(tmp_path, item):
    code, messages, output = run_text(tmp_path, drop_row(sample_text(), f"| {item} |"))
    assert code == 1, output
    assert f"負荷モデルの表に「{item}」がありません" in messages, output


@pytest.mark.parametrize("item", ["環境の種類", "構成", "データ", "負荷発生装置", "監視"])
def test_missing_environment_item_fails(tmp_path, item):
    code, messages, output = run_text(tmp_path, drop_row(sample_text(), f"| {item} |"))
    assert code == 1, output
    assert f"実施環境の表に「{item}」がありません" in messages, output


@pytest.mark.parametrize("old, new, expected", [
    pytest.param("| SC-004 | カートの内容を確認し、注文を確定する | 10% |", "| SC-004 | カートの内容を確認し、注文を確定する | 5% |",
                 "シナリオ比率の合計が 95% です。100% になるように各シナリオの比率を見直す", id="ratio-sum-not-100"),
    pytest.param("| SC-001 | 商品一覧を開き、検索語で商品検索を行う | 45% |", "| SC-001 | 商品一覧を開き、検索語で商品検索を行う | 45 |",
                 "シナリオ「SC-001」の比率「45」に百分率 (例: 45%) がありません", id="ratio-without-percent"),
    pytest.param("| 想定同時利用者数 | 600 人 |", "| 想定同時利用者数 | 多め |",
                 "負荷モデル「想定同時利用者数」の値「多め」に人数の数値と単位 (例: 600 人) がありません", id="users-not-numeric"),
    pytest.param("| 1人あたりの操作間隔 | 平均 12 秒 |", "| 1人あたりの操作間隔 | 少し空ける |",
                 "負荷モデル「1人あたりの操作間隔」の値「少し空ける」に数値と時間の単位 (例: 平均 12 秒) がありません", id="think-time-not-numeric"),
    pytest.param("| PC-001 | 全体 | 95 パーセンタイルで 2 秒以内 |", "| PC-001 | 全体 | 2 秒以内 |",
                 "合格基準「PC-001」の応答時間「2 秒以内」に集計方法 (例: 平均、95 パーセンタイル) がありません", id="response-without-statistic"),
    pytest.param("| PC-001 | 全体 | 95 パーセンタイルで 2 秒以内 |", "| PC-001 | 全体 | 速い |",
                 "合格基準「PC-001」の応答時間「速い」に数値と時間の単位 (例: 95 パーセンタイルで 2 秒以内) がありません", id="response-not-numeric"),
    pytest.param("| 50 リクエスト/秒以上 | 0.1% 未満 | 定常負荷時間の中央 50 分 |", "| 十分な件数 | 0.1% 未満 | 定常負荷時間の中央 50 分 |",
                 "合格基準「PC-001」のスループット「十分な件数」に数値と単位 (例: 50 リクエスト/秒以上) がありません", id="throughput-not-numeric"),
    pytest.param("| 50 リクエスト/秒以上 | 0.1% 未満 | 定常負荷時間の中央 50 分 |", "| 50 リクエスト/秒以上 | 低い | 定常負荷時間の中央 50 分 |",
                 "合格基準「PC-001」のエラー率「低い」に百分率の数値 (例: 0.1% 未満) がありません", id="error-rate-not-numeric"),
    pytest.param("| PC-001 | 全体 | 95 パーセンタイルで 2 秒以内 | 50 リクエスト/秒以上 | 0.1% 未満 | 定常負荷時間の中央 50 分 |",
                 "| PC-001 | 全体 | 95 パーセンタイルで 2 秒以内 | 50 リクエスト/秒以上 | 0.1% 未満 | ピーク時 |",
                 "合格基準「PC-001」の測定区間「ピーク時」に数値と時間の単位 (例: 中央 50 分) がありません", id="window-not-numeric"),
    pytest.param("| OB-003 | データベース |", "| OB-003 | DB |",
                 "ボトルネック観測方法に層「データベース」の行がありません", id="missing-database-layer"),
    pytest.param("| データベース監視の性能画面 | 10 秒 |", "| データベース監視の性能画面 | 随時 |",
                 "観測「OB-003」の収集間隔「随時」に数値と時間の単位 (例: 10 秒) がありません", id="interval-not-numeric"),
    pytest.param("CPU 使用率 85% 以上、接続数が上限の 90% 以上、またはロック待ち 20 件以上が 3 分続くときはデータベース層",
                 "高ければデータベース層",
                 "観測「OB-003」のボトルネック判定の見方に数値と単位 (例: CPU 85% 以上が 3 分続く) がありません", id="judgement-not-numeric"),
    pytest.param("| 構成 | アプリケーション 3 台、データベース 1 台、ロードバランサー 1 式、キャッシュ 1 台。本番と同じインスタンスサイズ |",
                 "| 構成 | 本番相当 |",
                 "実施環境「構成」の内容「本番相当」に数値と構成の単位 (例: アプリケーション 3 台) がありません", id="environment-not-specific"),
    pytest.param("正常終了: 定常負荷時間 60 分を完了し、全シナリオの生データと OB-001 から OB-005 の観測データを保存できた場合。",
                 "正常終了: 予定した試験を終えた場合。",
                 "「正常終了」に数値と時間の単位 (例: 60 分) がありません", id="normal-end-without-duration"),
    pytest.param("| SC-001 | 商品一覧を開き、検索語で商品検索を行う |", "| SC-1 | 商品一覧を開き、検索語で商品検索を行う |",
                 "シナリオID「SC-1」が SC-001 の形式ではありません", id="malformed-scenario-id"),
    pytest.param("| PC-001 | 全体 |", "| PC-001 | 全体 |\n| PC-001 | 全体 |",
                 "基準ID「PC-001」が重複しています", id="duplicate-criteria-id"),
    pytest.param("セール開始後のピーク時に", "セール開始後のピーク時に TODO",
                 "未記入の印「TODO」が残っています", id="todo"),
    pytest.param("## 目的と対象範囲\n", "## 目的と対象範囲\n\n> 書き方の説明。\n",
                 "テンプレートの書き方の説明 (行頭が「>」の引用) が残っています", id="leftover-quote"),
])
def test_broken_documents(tmp_path, old, new, expected):
    code, messages, output = run_text(tmp_path, sample_with(old, new))
    assert code == 1, output
    assert any(expected in m for m in messages), output


def test_missing_end_label_fails(tmp_path):
    text = sample_with("中断: 対象環境外へ影響が出た場合、エラー率が 5% を超える状態が 5 分続いた場合、または負荷発生装置 3 台のうち 2 台以上が停止した場合。\n\n", "")
    code, messages, output = run_text(tmp_path, text)
    assert code == 1, output
    assert "章「実施手順と終了条件」に「中断:」の行がありません" in messages, output


def test_empty_section_fails(tmp_path):
    code, messages, output = run_text(tmp_path, drop_section_body(sample_text(), "合格基準"))
    assert code == 1, output
    assert "章「合格基準」の中身がありません" in messages, output


def test_section_order_fails(tmp_path):
    text = move_section_before(sample_text(), "試験シナリオ", "負荷モデル")
    code, messages, output = run_text(tmp_path, text)
    assert code == 1, output
    assert any(m.startswith("必須の章の順が違います。目的と対象範囲、負荷モデル") for m in messages), output


@pytest.mark.parametrize("old, new", [
    pytest.param("## 目的と対象範囲\n", "## 1. 目的と対象範囲\n", id="numbered-heading"),
    pytest.param("| 想定データ量 | 商品 200000 件、会員 80000 件、過去注文 1200000 件 |",
                 "| 想定データ量 | 商品 200,000 件、会員 80,000 件、過去注文 1,200,000 件 |", id="comma-separated-data-volume"),
    pytest.param("| PC-001 | 全体 | 95 パーセンタイルで 2 秒以内 | 50 リクエスト/秒以上 |",
                 "| PC-001 | 全体 | p95 で 2000 ms 以内 | 50 rps 以上 |", id="p95-ms-rps"),
    pytest.param("| SC-001 | 商品一覧を開き、検索語で商品検索を行う | 45% |",
                 "| SC-001 | 商品一覧を開き、検索語で商品検索を行う | 45.0% |", id="decimal-ratio"),
    pytest.param("## 目的と対象範囲\n", "## 目的と対象範囲\n\n補足: エラー率 < 1% で、応答時間 > 3 秒の要求は異常として記録する。\n",
                 id="inequality-signs"),
])
def test_allowed_variations(tmp_path, old, new):
    code, messages, output = run_text(tmp_path, sample_with(old, new))
    assert (code, messages) == (0, []), output


def test_missing_file_returns_2(tmp_path):
    result = subprocess.run(
        [sys.executable, str(CHECK), str(tmp_path / "missing.md")],
        capture_output=True, text=True, encoding="utf-8", timeout=60,
    )
    assert result.returncode == 2
    assert "計画書を読めません" in result.stderr


def test_readme_bad_example_output_is_exact():
    """README の不良例の出力は、行番号と件数を含めて実際の出力の全文と同じ。"""
    result = subprocess.run(
        [
            sys.executable,
            "plugins/docs-tools/skills/performance-test-plan/scripts/performance-test-check.py",
            "plugins/docs-tools/tests/fixtures/performance-test-bad.md",
        ],
        cwd=ROOT, capture_output=True, text=True, encoding="utf-8", timeout=60,
        env={**os.environ, "PYTHONIOENCODING": "utf-8"},
    )
    assert result.returncode == 1, result.stdout + result.stderr
    assert not result.stderr, result.stderr
    command = (
        "python3 plugins/docs-tools/skills/performance-test-plan/scripts/performance-test-check.py " + "\\" + "\n"
        "  plugins/docs-tools/tests/fixtures/performance-test-bad.md\n"
    )
    readme = PLUGIN_README.read_text(encoding="utf-8")
    match = re.search(re.escape(command) + r"((?:# .*\n)+)```", readme)
    assert match, "README に performance-test-bad.md の実行例と出力がない"
    documented = "".join(f"# {line}\n" for line in result.stdout.splitlines())
    assert match.group(1) == documented


def test_skill_is_listed_in_readme_and_manifests():
    """新しい Skill が、プラグインの README の収録物と使い方、リポジトリの README、マニフェストに載っている。"""
    readme = PLUGIN_README.read_text(encoding="utf-8")
    for path in (
        "`skills/performance-test-plan/SKILL.md`",
        "`skills/performance-test-plan/templates/performance-test-plan.md`",
        "`skills/performance-test-plan/samples/ec-site-sample.md`",
        "`skills/performance-test-plan/scripts/performance-test-check.py`",
        "`tests/test_performance_test_check.py`",
    ):
        assert f"| {path} |" in readme, f"README の収録物に {path} がない"
    assert "## 性能・負荷試験計画書の作成と検査 (performance-test-plan)" in readme
    assert "cp -r mamezou-agent-kit/plugins/docs-tools/skills/performance-test-plan .github/skills/" in readme
    assert "/docs-tools:performance-test-plan" in readme
    assert "performance-test-plan" in ROOT_README.read_text(encoding="utf-8")
    manifest = json.loads((PLUGIN / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))
    assert "performance-test-plan" in manifest["description"]
    assert {"performance-test", "load-test"}.issubset(set(manifest["keywords"]))
    marketplace = json.loads((ROOT / ".claude-plugin" / "marketplace.json").read_text(encoding="utf-8"))
    entry = next(p for p in marketplace["plugins"] if p["name"] == "docs-tools")
    assert "performance-test-plan" in entry["description"]
