"""performance-test-check.py の回帰検査。実行: python3 -m pytest plugins/docs-tools/tests

記入済みサンプルを1か所ずつ書き換えた文書を一時ディレクトリに作り、終了コードと [NG] の文言を比べる。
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
ROOT_README = ROOT / "README.md"
SKILL = PLUGIN / "skills" / "performance-test-plan"
CHECK = SKILL / "scripts" / "performance-test-check.py"
SAMPLE = SKILL / "samples" / "ec-site-sample.md"
TEMPLATE = SKILL / "templates" / "performance-test-plan.md"
BAD = TESTS / "fixtures" / "performance-test-bad.md"
NG_LINE = re.compile(r"\[NG\] (?:[0-9]+行目: )?(.*)")


def load_check():
    spec = importlib.util.spec_from_file_location("performance_test_check", CHECK)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


MODULE = load_check()


def run(path):
    """(終了コード, 行番号を除いた [NG] の文言の一覧, 出力の全文) を返す。"""
    stdout, stderr = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
        code = MODULE.main([str(CHECK), str(path)])
    out_text = stdout.getvalue()
    messages = [m.group(1) for m in map(NG_LINE.fullmatch, out_text.splitlines()) if m]
    return code, messages, out_text + stderr.getvalue()


def run_text(tmp_path, text):
    path = tmp_path / "performance-test-plan.md"
    path.write_text(text, encoding="utf-8")
    return run(path)


def check_text(tmp_path, text):
    """同じ検査をプロセスを分けずに実行し、[NG] の文言の一覧を返す。組み合わせの多い検査で使う。"""
    path = tmp_path / "performance-test-plan.md"
    path.write_text(text, encoding="utf-8")
    return [message for _, message in MODULE.PerformanceTestPlan(path).run()]


def with_cell(key, column, value, text=None):
    """記入済みサンプルのうち、key で始まる行の column 番目 (0 から) のセルを書き換える。"""
    lines = (text or sample_text()).splitlines()
    matches = [i for i, line in enumerate(lines) if line.startswith(f"| {key} |")]
    assert len(matches) == 1, f"行「{key}」が1回だけあるはず"
    row = [cell.strip() for cell in lines[matches[0]].strip().strip("|").split("|")]
    row[column] = value
    lines[matches[0]] = "| " + " | ".join(row) + " |"
    return "\n".join(lines) + "\n"


def with_label(label, content, text=None):
    """見出し語の行の中身を書き換える。"""
    new, count = re.subn(rf"^{label}: .*$", lambda _: f"{label}: {content}", text or sample_text(), flags=re.MULTILINE)
    assert count == 1
    return new


def split_table(text, key, header_key, note="分けた表。"):
    """key で始まる行の前で表を分け、同じ見出しと区切りの行を入れる。"""
    lines = text.splitlines()
    row = next(i for i, line in enumerate(lines) if line.startswith(f"| {key} |"))
    head = next(i for i, line in enumerate(lines) if line.startswith(f"| {header_key} |"))
    lines[row:row] = ["", note, "", lines[head], lines[head + 1]]
    return "\n".join(lines) + "\n"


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
        "章「実施手順と終了条件」に「合格判定:」の行がありません",
        "「中断」に止める条件の数値と単位 (例: エラー率が 5% を超える状態が 5 分続いた場合) がありません",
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


# ---- 分けた表 ----

SPLITS = [
    ("SC-003", "シナリオID"), ("PC-003", "基準ID"), ("OB-003", "観測ID"), ("定常負荷時間", "項目 | 値 | 根拠"),
    ("負荷発生装置", "項目 | 内容 | 本番との差異"), ("4", "手順"), ("Q-001", "番号"),
]


def split_all():
    text = sample_text()
    for key, header in SPLITS:
        text = split_table(text, key, header)
    return text


def test_split_tables_are_joined(tmp_path):
    """表を分けただけの正しい文書は、比率の合計、項目、観測の層、ID の参照の違反にならない。"""
    text = split_all()
    assert text.count("分けた表。") == len(SPLITS)
    assert check_text(tmp_path, text) == []


@pytest.mark.parametrize("key, column, value, expected", [
    ("SC-004", 4, "", "試験シナリオの表の2行目で「測定対象」が空です"),
    ("SC-004", 0, "SC-001", "シナリオID「SC-001」が重複しています"),
    ("SC-004", 0, "SC-4", "シナリオID「SC-4」が SC-001 の形式ではありません"),
    ("SC-004", 2, "5%", "シナリオ比率の合計が 95% です"),
    ("PC-004", 2, "速い", "合格基準「PC-004」の応答時間「速い」に数値と時間の単位"),
    ("PC-005", 0, "PC-001", "基準ID「PC-001」が重複しています"),
    ("OB-004", 3, "未定", "ボトルネック観測方法の表の2行目で「収集方法」が未設定です"),
    ("OB-005", 4, "随時", "観測「OB-005」の収集間隔「随時」に数値と時間の単位"),
    ("想定データ量", 1, "多い", "負荷モデル「想定データ量」の値「多い」に数値とデータ量の単位"),
    ("監視", 1, "", "実施環境の表の2行目で「内容」が空です"),
    ("5", 3, "", "実施手順と終了条件の表の2行目で「担当」が空です"),
    ("Q-001", 4, "2026-02-30", "リスクと未確認事項「Q-001」の期限「2026-02-30」が 2026-07-17 の形式"),
])
def test_later_split_tables_are_checked(tmp_path, key, column, value, expected):
    messages = check_text(tmp_path, with_cell(key, column, value, split_all()))
    assert any(expected in m for m in messages), messages


def test_empty_split_table_fails(tmp_path):
    header = "| 基準ID | 対象 | 応答時間 | スループット | エラー率 | 測定区間 |\n|---|---|---|---|---|---|\n"
    text = sample_text().replace("合格基準は、非機能要件", header + "\n合格基準は、非機能要件")
    assert check_text(tmp_path, text) == ["合格基準の表に行がありません"]


def test_rows_after_blank_line_without_header_fail(tmp_path):
    text = sample_text().replace("| PC-004 |", "\n| PC-004 |")
    messages = check_text(tmp_path, text)
    assert any("合格基準」の表に、見出しの行と区切りの行 (|---|) がありません" in m for m in messages), messages


def test_auxiliary_table_is_allowed_before_and_after_main_table(tmp_path):
    """必須の列がそろわない表は補助の表とみなす。空欄は見ないが、担当の未定と ID の参照切れは見る。"""
    before = "\n| 基準ID | 根拠 |\n|---|---|\n| PC-001 | NFR-PRF-001 |\n| PC-002 |  |\n"
    text = sample_text().replace("## 合格基準\n", "## 合格基準\n" + before)
    assert check_text(tmp_path, text) == []
    assert "合格基準の表に存在しない ID「PC-009」を参照しています" in check_text(
        tmp_path, text.replace("| PC-002 |  |", "| PC-009 |  |"))
    contact = "\n| 役割 | 担当 |\n|---|---|\n| 基盤 | 調整中 |\n"
    text = sample_text().replace("## 実施手順と終了条件\n", "## 実施手順と終了条件\n" + contact)
    assert check_text(tmp_path, text) == ["実施手順と終了条件の補助の表の「担当」が未設定です (「調整中」)"]


def test_revision_history_before_metadata_is_allowed(tmp_path):
    history = "| 版 | 日付 | 変更 |\n|---|---|---|\n| 1.0 | 2026-07-10 | 初版 |\n\n"
    assert check_text(tmp_path, sample_text().replace("| 項目 | 内容 |\n", history + "| 項目 | 内容 |\n", 1)) == []


# ---- 未定の値 ----

UNDECIDED = [
    "未定", "-", "—", "ー", "--", "―", "－", "ｰ", "TBD", "ＴＢＤ", "TODO", "要検討", "調整中", "検討中", "**未定**", "`未定`",
    "未定（後日決定）", "未定です", "未定。後日決める", "（未定）", "N/A", "n/a", "?", "？", "???", "...", "…", "後日決定", "今後検討",
    "調整中（7 月に確定）", "保留", "未確認", "TBC", "___",
]
UNDECIDED_CELLS = [
    ("対象環境", 1, "試験の前提の表の「対象環境」が未設定です"),
    ("試験責任者", 1, "試験の前提の表の「試験責任者」が未設定です"),
    ("想定同時利用者数", 2, "負荷モデルの表の2行目で「根拠」が未設定です"),
    ("SC-002", 3, "試験シナリオの表の2行目で「前提データ」が未設定です"),
    ("SC-003", 4, "試験シナリオの表の3行目で「測定対象」が未設定です"),
    ("OB-002", 3, "ボトルネック観測方法の表の2行目で「収集方法」が未設定です"),
    ("環境の種類", 1, "実施環境の表の1行目で「内容」が未設定です"),
    ("構成", 2, "実施環境の表の2行目で「本番との差異」が未設定です"),
    ("監視", 1, "実施環境の表の5行目で「内容」が未設定です"),
    ("2", 3, "実施手順と終了条件の表の2行目で「担当」が未設定です"),
    ("3", 4, "実施手順と終了条件の表の3行目で「完了の確認」が未設定です"),
]


@pytest.mark.parametrize("value", UNDECIDED)
def test_undecided_cells_fail(tmp_path, value):
    """1つの表記をすべての欄に入れ、欄ごとに1件ずつ出ることを確かめる。"""
    text = sample_text()
    for key, column, _ in UNDECIDED_CELLS:
        text = with_cell(key, column, value, text)
    messages = [m for m in check_text(tmp_path, text) if "未設定です" in m]
    assert messages == [f"{expected} (「{value}」)" for _, _, expected in UNDECIDED_CELLS]


@pytest.mark.parametrize("value", [v for v in UNDECIDED if v != "調整中（7 月に確定）"])
def test_undecided_risk_action_fails(tmp_path, value):
    messages = check_text(tmp_path, with_cell("R-002", 3, value))
    assert any("「対応または確認先」が未設定です" in m for m in messages), messages


@pytest.mark.parametrize("value", UNDECIDED)
def test_undecided_labels_fail(tmp_path, value):
    labels = ["目的", "正常終了", "中断", "再実施", "合格判定"]
    text = sample_text()
    for label in labels:
        text = with_label(label, value, text)
    messages = [m for m in check_text(tmp_path, text) if "未設定です" in m]
    assert messages == [f"「{label}」が未設定です (「{value}」)" for label in labels]


@pytest.mark.parametrize("key, column, value", [
    ("試験責任者", 1, "なし (後日決める)"), ("試験責任者", 1, "運用チーム（担当者未定）"), ("2", 3, "担当者は未定"),
    ("2", 3, "不明 (確認する)"), ("構成", 2, "なし"), ("構成", 2, "なし (未定)"), ("想定同時利用者数", 1, "未定 (仮に 600 人)"),
    ("想定同時利用者数", 1, "600 人 (未定)"), ("PC-001", 2, "未定"), ("R-001", 2, "未定"), ("R-001", 3, "未定（7 月に決定）"),
    ("R-001", 4, "-"),
])
def test_other_undecided_values_fail(tmp_path, key, column, value):
    messages = check_text(tmp_path, with_cell(key, column, value))
    assert len(messages) == 1 and "未設定です" in messages[0], messages


@pytest.mark.parametrize("key, column, value", [
    ("構成", 2, "なし (台数もサイズも本番と同じ)"),
    ("SC-002", 3, "なし"),
    ("SC-002", 4, "未確定の注文の件数、不明なエラーの率"),
    ("OB-002", 3, "未定義の値を除いて集計する監視画面"),
    ("R-002", 2, "担当者が未定で、当日の体制が決まっていない"),
    ("R-002", 3, "確認中。事業責任者へ 2026-07-15 までに確認する"),
    ("R-002", 3, "要確認: 事業責任者"),
    ("R-002", 3, "なし"),
    ("R-002", 4, "なし"),
    ("2", 3, "確認者 (役割)"),
])
def test_decided_values_pass(tmp_path, key, column, value):
    assert check_text(tmp_path, with_cell(key, column, value)) == []


def test_no_out_of_scope_item_passes(tmp_path):
    text = drop_row(drop_row(sample_text(), "| 対象外 | 管理画面"), "| 対象外 | 商品画像")
    assert check_text(tmp_path, with_cell("対象外", 1, "なし", text)) == []


# ---- 中断と合格判定 ----

@pytest.mark.parametrize("value", [
    "何か問題があれば止める。", "重大なエラーが発生した場合。", "対象環境外へ影響が出た場合。", "エラー率が高い場合。",
    "問題があれば 5 分後に止める。", "問題が起きたら 10 分以内に中断する。", "5 分ほど様子を見て、問題があれば止める。",
    "担当 2 名で判断する。", "2026-07-18 に問題があれば止める。", "SC-001 で問題があれば止める。",
])
def test_vague_abort_condition_fails(tmp_path, value):
    messages = check_text(tmp_path, with_label("中断", value))
    assert any(m.startswith("「中断」に止める条件の数値と単位") for m in messages), messages


@pytest.mark.parametrize("value", [
    "エラー率が 5% を超えた場合。", "エラー率 > 5% が 5 min 続いた場合。", "p95 が 10s を超えた場合。", "応答なしが 3 分続いた場合。",
    "負荷発生装置が 1 台でも停止した場合。", "負荷発生装置の半数以上が停止した場合。", "5xx が 100 件に達した場合。",
    "スループットが 20 req/s を下回った場合。", "OB-003 の閾値を超えた場合。", "疎通確認に連続 3 回失敗した場合。",
    "\n\n- 対象環境外へ影響が出た場合\n- エラー率が 5% を超える状態が 5 分続いた場合",
    "次のどれかに当たる場合。\n- 対象環境外へ影響が出た\n- CPU 使用率 95% 以上が 5 分続いた",
])
def test_quantified_abort_condition_passes(tmp_path, value):
    assert check_text(tmp_path, with_label("中断", value)) == []


@pytest.mark.parametrize("label", ["正常終了", "中断", "再実施", "合格判定"])
def test_missing_or_empty_labels_fail(tmp_path, label):
    text = re.sub(rf"^{label}: .*\n", "", sample_text(), flags=re.MULTILINE)
    assert check_text(tmp_path, text) == [f"章「実施手順と終了条件」に「{label}:」の行がありません"]
    assert check_text(tmp_path, with_label(label, "")) == [f"「{label}」の中身がありません。同じ行か、次の箇条書きに書く"]


def test_decorated_labels_pass(tmp_path):
    text = re.sub(r"^(正常終了|中断|再実施|合格判定): ", r"- **\1**: ", sample_text(), flags=re.MULTILINE)
    assert check_text(tmp_path, text) == []


# ---- ID の参照 ----

@pytest.mark.parametrize("key, column, value, expected", [
    ("1", 4, "SC-001 から SC-009 が成功する", "試験シナリオの表に存在しない ID「SC-009」を参照しています"),
    ("1", 4, "SC-001〜009 が成功する", "試験シナリオの表に存在しない ID「SC-009」を参照しています"),
    ("1", 4, "SC-001-SC-009 が成功する", "試験シナリオの表に存在しない ID「SC-009」を参照しています"),
    ("2", 4, "OB-099 の画面で値が見える", "ボトルネック観測方法の表に存在しない ID「OB-099」を参照しています"),
    ("6", 4, "PC-006 の合否を記録する", "合格基準の表に存在しない ID「PC-006」を参照しています"),
    ("PC-002", 1, "商品検索 (SC-011)", "試験シナリオの表に存在しない ID「SC-011」を参照しています"),
    ("R-001", 2, "PC-010 を判定できない", "合格基準の表に存在しない ID「PC-010」を参照しています"),
    ("6", 4, "PC-1 の合否を記録する", "ID「PC-1」が PC-001 の形式ではありません"),
    ("6", 4, "PC-0001 の合否を記録する", "ID「PC-0001」が PC-001 の形式ではありません"),
])
def test_broken_references_fail(tmp_path, key, column, value, expected):
    assert check_text(tmp_path, with_cell(key, column, value)) == [expected]


@pytest.mark.parametrize("label, content, ref", [
    ("合格判定", "PC-001 から PC-010 をすべて満たすこと。", "PC-010"),
    ("正常終了", "60 分を完了し、OB-008 の記録を保存できた場合。", "OB-008"),
    ("中断", "SC-007 のエラー率が 5% を超えた場合。", "SC-007"),
])
def test_broken_references_in_labels_fail(tmp_path, label, content, ref):
    messages = check_text(tmp_path, with_label(label, content))
    assert len(messages) == 1 and f"存在しない ID「{ref}」" in messages[0], messages


def test_removed_definition_breaks_reference(tmp_path):
    messages = check_text(tmp_path, drop_row(sample_text(), "| PC-005 |"))
    assert "合格基準の表に存在しない ID「PC-005」を参照しています" in messages


@pytest.mark.parametrize("value", [
    "SC-001〜SC-004 が成功する", "SC-001～004 が成功する", "SC-001-SC-004 が成功する", "SC-001 から 100 件が成功する",
    "NFR-PC-999 の要件を満たす", "SC-001/002 が成功する",
])
def test_valid_references_pass(tmp_path, value):
    assert check_text(tmp_path, with_cell("1", 4, value)) == []


# ---- 実務の表記 ----

@pytest.mark.parametrize("value", [
    "p99 1s 以内", "p95 < 0.5s", "p95<0.5s", "P95 ≦ 500ms", "95%ile 1.5 sec 以下", "95 %ile で 2 秒以内", "９５パーセンタイルで２秒以内",
    "p99.9 2 seconds 未満", "95th percentile <= 800 ms", "平均 300 ミリ秒以下", "中央値 1 秒未満、95 パーセンタイルで 2 秒以内",
    "95% の要求が 2 秒以内", "p(95) < 500 ms", "p95 &lt; 2s", "**p95 2 秒以内**", "95 パーセンタイルで 2 秒を超えない",
    "95 パーセンタイルで 2 秒以内 (3 秒以上なら再調査)", "95 パーセンタイルで 1 分以内", "最大 3 秒を下回る", "95 パーセンタイル (2 秒以内)",
    "p95 2 秒以内。5 秒以上の要求は個別に調べる", "90 パーセンタイルが 1 秒より短い",
])
def test_response_notations_pass(tmp_path, value):
    assert check_text(tmp_path, with_cell("PC-001", 2, value)) == []


@pytest.mark.parametrize("value", [
    "500 msg/s 以上", "50 requests/s 以上", "50 req/sec 以上", "50 QPS 以上", "毎秒 22 件以上", "3000 リクエスト/分以上", "3,000 rpm 以上",
    "50 リクエスト／秒以上", "５０件／秒以上", "50 rps以上", ">= 50 rps", "≧50 tps", "50 件/秒を下回らない", "1 秒あたり 50 件以上",
    "50 件以上/秒", "50 requests per second 以上", "1.5k req/s 以上", "1 万件/時以上", "1 時間あたり 10,000 件以上", "50 リクエスト毎秒以上",
    "1 日 100 万件以上", "50/秒以上", "50 リクエスト / 秒 以上", "最低 50 TPS", "50 リクエスト/秒以上、60 リクエスト/秒以下", "10 MB/s 以上", "50 注文/分を超える",
    "50 リクエスト/秒以上 (40 リクエスト/秒以下なら再実施)",
])
def test_throughput_notations_pass(tmp_path, value):
    assert check_text(tmp_path, with_cell("PC-001", 3, value)) == []


@pytest.mark.parametrize("value", [
    "0%", "0 件", "０％", "0 件であること", "0.1 % 以下", "< 0.1%", "<0.1%", "0.1％未満", "5 件以下", "0.1% を超えない", "0.5 パーセント未満",
    "0.1% 未満 (1% 以上なら中断)", "成功率 99.9% 以上", "1% 以下", "0 errors",
])
def test_error_rate_notations_pass(tmp_path, value):
    assert check_text(tmp_path, with_cell("PC-001", 4, value)) == []


@pytest.mark.parametrize("value", [
    "600 VU", "600 VUs", "同時接続 600", "600 セッション", "1 万人", "1,000 users", "６００人", "600 仮想ユーザー", "600 同時接続",
    "同時接続数: 600", "600 名", "1.2 万ユーザー", "10k users", "600 concurrent users", "VU 600", "約600人", "600 スレッド", "600 active users",
])
def test_user_notations_pass(tmp_path, value):
    assert check_text(tmp_path, with_cell("想定同時利用者数", 1, value)) == []


@pytest.mark.parametrize("item", ["1人あたりの操作間隔", "負荷の立ち上げ時間", "定常負荷時間"])
@pytest.mark.parametrize("value", ["60 min", "3600 s", "1h", "5,400,000 ms", "1 時間 30 分", "1h30m", "６０分", "60 分間", "2 hours", "3600 sec"])
def test_duration_notations_pass(tmp_path, item, value):
    assert check_text(tmp_path, with_cell(item, 1, value)) == []


def test_short_think_time_and_intervals_pass(tmp_path):
    assert check_text(tmp_path, with_cell("1人あたりの操作間隔", 1, "500 ms")) == []
    assert check_text(tmp_path, with_cell("1人あたりの操作間隔", 1, "0 秒")) == []
    for value in ("10s", "1 min", "毎分", "500 ms"):
        assert check_text(tmp_path, with_cell("OB-002", 4, value)) == []


@pytest.mark.parametrize("value", [
    "20 万件", "1.2 億件", "500 MB", "500MB", "1.5 TB", "3M rows", "商品 200,000 件", "20 万レコード", "10 万ファイル", "5000 SKU",
])
def test_data_volume_notations_pass(tmp_path, value):
    assert check_text(tmp_path, with_cell("想定データ量", 1, value)) == []
    assert check_text(tmp_path, with_cell("データ", 1, value)) == []


@pytest.mark.parametrize("value", [
    "3 タスク", "3 コンテナ", "c6i.xlarge × 3", "c6i.xlarge x3", "c6i.xlarge×3 台", "3 × c6i.xlarge", "3 Pod", "3 pods", "4 vCPU、8 GB を 3 ノード", "３台",
])
def test_configuration_notations_pass(tmp_path, value):
    assert check_text(tmp_path, with_cell("構成", 1, value)) == []
    assert check_text(tmp_path, with_cell("負荷発生装置", 1, value)) == []


@pytest.mark.parametrize("value, passes", [
    ("応答時間 1 min 超が続く", True), ("CPU 85% 以上が 3 分続く", True), ("キュー滞留が 1 万件以上", True), ("500 msg/s を下回る", True),
    ("応答時間 500 ms 超が 3 分続く", True), ("高い状態が 3 分続く", False), ("高い状態が 30 秒以上続く", False), ("p95 が悪い", False),
])
def test_bottleneck_threshold(tmp_path, value, passes):
    messages = check_text(tmp_path, with_cell("OB-002", 5, value))
    assert (messages == []) is passes, messages


@pytest.mark.parametrize("key, column, value", [
    ("PC-001", 2, "p95 良好"), ("PC-001", 2, "95%ile 以内"), ("PC-001", 3, "50 件以上"), ("PC-001", 4, "95%ile 以下"),
    ("想定同時利用者数", 1, "600"), ("想定同時利用者数", 1, "同時 60 秒"), ("想定同時利用者数", 1, "600 人/時"),
    ("定常負荷時間", 1, "60"), ("定常負荷時間", 1, "500 MB"), ("想定データ量", 1, "本番と同じ"), ("構成", 1, "c6i.2xlarge"),
    ("負荷発生装置", 1, "t3.xlarge"),
])
def test_values_without_number_or_unit_still_fail(tmp_path, key, column, value):
    assert any("がありません" in m for m in check_text(tmp_path, with_cell(key, column, value)))


# ---- 開放型 ----

def open_model(users, think, kind="開放型 (一定の到着率で要求を送る)"):
    text = with_cell("負荷モデルの種類", 1, kind)
    return with_cell("1人あたりの操作間隔", 1, think, with_cell("想定同時利用者数", 1, users, text))


@pytest.mark.parametrize("users, think", [
    ("なし (到着率 50 リクエスト/秒で制御)", "なし (到着率で制御)"),
    ("到着率 50 リクエスト/秒", "該当なし (到着率で制御)"),
    ("到着率 50 req/s", "なし"),
    ("最大 600 VU (到着率 50 rps を保つための上限)", "平均 12 秒"),
])
def test_open_model_passes(tmp_path, users, think):
    assert check_text(tmp_path, open_model(users, think)) == []


def test_open_model_with_rate_row_passes(tmp_path):
    text = open_model("なし", "なし").replace(
        "| 負荷の立ち上げ時間 |", "| 到着率 | 毎秒 50 件 | 販売計画 |\n| 負荷の立ち上げ時間 |")
    assert check_text(tmp_path, text) == []


@pytest.mark.parametrize("users, think, expected", [
    ("なし (到着率で制御)", "なし (到着率で制御)", "開放型の負荷モデルに到着率の数値と単位"),
    ("到着率 0 リクエスト/秒", "なし", "開放型の負荷モデルに到着率の数値と単位"),
    ("未定", "到着率 50 リクエスト/秒で制御", "「値」が未設定です (「未定」)"),
    ("到着率 50 リクエスト/秒", "-", "「値」が未設定です (「-」)"),
    ("到着率 50 リクエスト/秒", "少し空ける", "「少し空ける」に数値と時間の単位"),
])
def test_open_model_requires_arrival_rate(tmp_path, users, think, expected):
    messages = check_text(tmp_path, open_model(users, think))
    assert len(messages) == 1 and expected in messages[0], messages


@pytest.mark.parametrize("kind", ["閉鎖型", "混合 (閉鎖型と開放型)"])
def test_closed_and_mixed_models_require_users(tmp_path, kind):
    messages = check_text(tmp_path, open_model("なし (到着率 50 リクエスト/秒で制御)", "なし (到着率で制御)", kind))
    assert len(messages) == 2, messages


# ---- リスクなし ----

RISK_HEADER = "| 番号 | 種別 | 内容 | 対応または確認先 | 期限 | 状態 |\n|---|---|---|---|---|---|\n"


@pytest.mark.parametrize("body, passes", [
    ("なし\n", True), ("なし。\n", True), ("- 該当なし\n", True), ("リスクと未確認事項はなし。関係者で確認した。\n", True),
    ("該当する事項はありません。\n", True), (RISK_HEADER + "\nなし\n", True), (RISK_HEADER + "| なし | - | - | - | - | - |\n", True),
    (RISK_HEADER + "| R-001 | リスク | なし | なし | - | なし |\n", True), (RISK_HEADER + "| - | - | なし | - | - | - |\n", True),
    (RISK_HEADER, False), (RISK_HEADER + "| - | - | - | - | - | - |\n", False), ("未定\n", False), ("-\n", False),
    ("販売計画が決まっていない。\n", False), ("問題ない\n", False),
])
def test_no_risk(tmp_path, body, passes):
    text = drop_section_body(sample_text(), "リスクと未確認事項") + body
    messages = check_text(tmp_path, text)
    assert (messages == []) is passes, messages


# ---- 向きと範囲 ----

@pytest.mark.parametrize("column, value", [
    (2, "95 パーセンタイルで 2 秒以上"), (2, "p95 > 2s"), (2, "p95 ≧ 2s"), (2, "95 パーセンタイルで 2 秒を超える"), (2, "p95 2 秒以上であること"),
    (2, "平均 1 秒以内、95 パーセンタイルで 2 秒以上"), (2, "95 パーセンタイルで 2 秒を下回らない"),
    (3, "50 リクエスト/秒以下"), (3, "50 rps 未満"), (3, "< 50 rps"), (3, "毎秒 22 件以内"), (3, "50 件/秒を超えない"),
    (4, "0.1% 以上"), (4, "0.1% 超"), (4, "> 0.1%"), (4, "0% 以上"), (4, "5 件以上"), (4, "成功率 99.9% 以下"),
])
def test_reversed_direction_fails(tmp_path, column, value):
    messages = check_text(tmp_path, with_cell("PC-001", column, value))
    assert len(messages) == 1 and "の合格の向きが逆です" in messages[0], messages


@pytest.mark.parametrize("key, column, value, expected", [
    ("想定同時利用者数", 1, "0 人", "が 0 です"), ("想定同時利用者数", 1, "0 VU", "が 0 です"), ("想定同時利用者数", 1, "同時接続 0", "が 0 です"),
    ("定常負荷時間", 1, "0 分", "が 0 です"), ("定常負荷時間", 1, "0h", "が 0 です"), ("構成", 1, "アプリケーション 0 台", "が 0 です"),
    ("PC-001", 2, "p95 0 秒以内", "が 0 です"), ("PC-001", 3, "0 リクエスト/秒以上", "が 0 です"),
    ("PC-001", 4, "150% 未満", "が 0% から 100% の範囲"), ("PC-001", 4, "１００.１％以下", "が 0% から 100% の範囲"),
    ("PC-001", 4, "0% 未満", "が 0% から 100% の範囲"), ("PC-001", 5, "0 分", "が 0 です"),
])
def test_out_of_range_values_fail(tmp_path, key, column, value, expected):
    messages = check_text(tmp_path, with_cell(key, column, value))
    assert any(expected in m for m in messages), messages


# ---- 矛盾 ----

@pytest.mark.parametrize("window, passes", [
    ("定常負荷時間の中央 50 分", True), ("中央 50 min", True), ("定常負荷時間の 60 分", True), ("定常負荷時間の全体 1 時間", True), ("開始 10 分後から 70 分後まで", True),
    ("T+10 分〜T+70 分", True), ("立ち上げ 10 分を除く定常負荷時間", True), ("中央 50 分を 5 分ごとに集計", True), ("開始後 70 分まで", True),
    ("定常負荷時間の 90 分", False), ("2 時間", False), ("61 min", False), ("開始 10 分後から 80 分後まで", False),
])
def test_window_must_fit_in_steady_time(tmp_path, window, passes):
    messages = check_text(tmp_path, with_cell("PC-001", 5, window))
    assert messages == ([] if passes else [
        f"合格基準「PC-001」の測定区間「{window}」が、負荷モデルの定常負荷時間より長くなっています"])


def test_english_unit_criteria_row_passes(tmp_path):
    text = re.sub(
        r"^\| PC-001 \|.*$",
        "| PC-001 | 全体 | p95 < 0.5s | 500 msg/s 以上 | 0% | 中央 50 min |",
        sample_text(),
        flags=re.MULTILINE,
    )
    assert check_text(tmp_path, text) == []


def test_window_is_not_compared_with_staged_steady_time(tmp_path):
    assert check_text(tmp_path, with_cell("定常負荷時間", 1, "段階ごとに 20 分 × 3 回")) == []


def test_updated_date_must_not_be_after_test_date(tmp_path):
    assert check_text(tmp_path, with_cell("最終更新日", 1, "2026-07-18")) == []
    messages = check_text(tmp_path, with_cell("最終更新日", 1, "2026-07-19"))
    assert len(messages) == 1 and "より後です" in messages[0], messages


def test_sample_is_consistent():
    """確認日が期限より後のリスクと、根拠と違う操作間隔を、見本に残さない。"""
    text = sample_text()
    for line in re.findall(r"^\| [RQ]-[0-9]{3} \|.*$", text, flags=re.MULTILINE):
        row = [cell.strip() for cell in line.strip("|").split("|")]
        assert all(day <= row[4] for day in re.findall(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", row[3])), line
    think = re.search(r"^\| 1人あたりの操作間隔 \| (平均 [0-9]+ 秒) \| (.*) \|$", text, flags=re.MULTILINE)
    assert think.group(1) in think.group(2)


@pytest.mark.parametrize("value", [
    "1," * 3000, "1" * 3000, "1 " + "あ" * 3000, "1 分 " * 1000, "未定 " * 1000, "(" * 3000, "x" + " " * 3000 + "x",
])
def test_long_values_finish_quickly(tmp_path, value):
    """長い値や同じ文字の繰り返しでも、正規表現の後戻りで検査が止まったように遅くならない。"""
    path = tmp_path / "performance-test-plan.md"
    text = with_label("中断", value, with_cell("PC-001", 3, value, with_cell("R-001", 3, value)))
    path.write_text(text, encoding="utf-8")
    result = subprocess.run([sys.executable, str(CHECK), str(path)], capture_output=True, timeout=30)
    assert result.returncode in (0, 1)


def test_missing_file_returns_2(tmp_path):
    result = subprocess.run(
        [sys.executable, str(CHECK), str(tmp_path / "missing.md")],
        capture_output=True, text=True, encoding="utf-8", timeout=60,
    )
    assert result.returncode == 2
    assert "計画書を読めません" in result.stderr


def test_bad_example_output_and_readme_commands():
    """不良例の標準出力全文 (行番号と件数を含む) と、README に実行コマンド例が掲載されていることを確かめる。"""
    script = "plugins/docs-tools/skills/performance-test-plan/scripts/performance-test-check.py"
    sample = "plugins/docs-tools/skills/performance-test-plan/samples/ec-site-sample.md"
    target = "plugins/docs-tools/tests/fixtures/performance-test-bad.md"
    result = subprocess.run(
        [sys.executable, script, target],
        cwd=ROOT, capture_output=True, text=True, encoding="utf-8", timeout=60,
        env={**os.environ, "PYTHONIOENCODING": "utf-8"},
    )
    assert result.returncode == 1, result.stdout + result.stderr
    assert not result.stderr, result.stderr
    assert result.stdout.splitlines() == [
        f"検査: {target}",
        "[NG] 必須の章「実施環境」がありません",
        "[NG] 3行目: 試験の前提の表に「試験責任者」がありません",
        "[NG] 8行目: 実施予定日「2026年8月20日」が 2026-07-10 の形式 (YYYY-MM-DD) の実在する日付ではありません",
        "[NG] 11行目: 目的と対象範囲の表に区分「対象外」の行がありません",
        "[NG] 23行目: 負荷モデルの表に「想定同時利用者数」がありません",
        "[NG] 23行目: 負荷モデルの表に「想定データ量」がありません",
        "[NG] 23行目: 負荷モデル「負荷モデルの種類」の値「高負荷」が「閉鎖型」、「開放型」、「混合」のどれでもありません",
        "[NG] 24行目: 負荷モデル「1人あたりの操作間隔」の値「少し空ける」に数値と時間の単位 (例: 平均 12 秒) がありません",
        "[NG] 32行目: シナリオ比率の合計が 80% です。100% になるように各シナリオの比率を見直す",
        "[NG] 33行目: 試験シナリオの表の2行目で「測定対象」が空です",
        "[NG] 39行目: 合格基準「PC-001」の応答時間「速い」に数値と時間の単位 (例: 95 パーセンタイルで 2 秒以内) がありません",
        "[NG] 39行目: 合格基準「PC-001」の応答時間「速い」に集計方法 (例: 平均、95 パーセンタイル) がありません",
        "[NG] 39行目: 合格基準「PC-001」の応答時間「速い」に合格の向き (以上、以下、以内、未満など) がありません",
        "[NG] 39行目: 合格基準「PC-001」のスループット「十分な件数」に数値と単位 (例: 50 リクエスト/秒以上) がありません",
        "[NG] 39行目: 合格基準「PC-001」のスループット「十分な件数」に合格の向き (以上、以下、以内、未満など) がありません",
        "[NG] 39行目: 合格基準「PC-001」のエラー率「低い」に百分率の数値 (例: 0.1% 未満) がありません",
        "[NG] 39行目: 合格基準「PC-001」のエラー率「低い」に合格の向き (以上、以下、以内、未満など) がありません",
        "[NG] 39行目: 合格基準「PC-001」の測定区間「ピーク時」に数値と時間の単位 (例: 中央 50 分) がありません",
        "[NG] 45行目: ボトルネック観測方法に層「データベース」の行がありません",
        "[NG] 45行目: ボトルネック観測方法に層「インフラ」の行がありません",
        "[NG] 45行目: 観測「OB-001」の収集間隔「随時」に数値と時間の単位 (例: 10 秒) がありません",
        "[NG] 45行目: 観測「OB-001」のボトルネック判定の見方に数値と単位 (例: CPU 85% 以上が 3 分続く) がありません",
        "[NG] 47行目: 章「実施手順と終了条件」に「正常終了:」の行がありません",
        "[NG] 47行目: 章「実施手順と終了条件」に「再実施:」の行がありません",
        "[NG] 47行目: 章「実施手順と終了条件」に「合格判定:」の行がありません",
        "[NG] 53行目: 「中断」に止める条件の数値と単位 (例: エラー率が 5% を超える状態が 5 分続いた場合) がありません",
        "[NG] 59行目: リスクと未確認事項「Q-001」の状態「未確認」が「未対応」、「対応中」、「確認中」、「解決済み」、「受容」、「なし」のどれでもありません",
        "[NG] 59行目: リスクと未確認事項「Q-001」の期限「2026-08-32」が 2026-07-17 の形式 (YYYY-MM-DD) の実在する日付ではありません",
        "NG: 28件",
    ]
    readme = PLUGIN_README.read_text(encoding="utf-8")
    assert f"python3 {script} \\\n  {sample}\n" in readme
    assert f"python3 {script} \\\n  {target}\n" in readme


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
