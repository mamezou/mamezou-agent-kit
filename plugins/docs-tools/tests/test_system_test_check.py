"""system-test-check.py の回帰検査。実行: python3 -m pytest plugins/docs-tools/tests

記入済みサンプルを1か所ずつ書き換えた文書を一時ディレクトリに作り、終了コードと [NG] の文言を比べる。
あわせて、テンプレート・サンプル・SKILL.md・README・マニフェストが検査スクリプトの必須の章や列とずれないことを確かめる。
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
ROOT = PLUGIN.parent.parent
SKILL = PLUGIN / "skills" / "system-test-plan"
CHECK = SKILL / "scripts" / "system-test-check.py"
SAMPLE = SKILL / "samples" / "order-system-sample.md"
TEMPLATE = SKILL / "templates" / "system-test-plan.md"
BAD = TESTS / "fixtures" / "system-test-bad.md"
NG_LINE = re.compile(r"\[NG\] (?:[0-9]+行目: )?(.*)")

REQUIRED_SECTIONS = (
    "テスト範囲", "対象外範囲", "テスト種別", "環境", "テストデータ",
    "体制", "スケジュール", "入退場基準", "障害管理", "リスク",
)


def load_module():
    spec = importlib.util.spec_from_file_location("system_test_check", CHECK)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


MODULE = load_module()


def run(path):
    """(終了コード, 行番号を除いた [NG] の文言の一覧, 出力の全文) を返す。"""
    stdout, stderr = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
        code = MODULE.main([str(CHECK), str(path)])
    out_text = stdout.getvalue()
    messages = [m.group(1) for m in map(NG_LINE.fullmatch, out_text.splitlines()) if m]
    return code, messages, out_text + stderr.getvalue()


def run_text(tmp_path, text):
    path = tmp_path / "system-test-plan.md"
    path.write_text(text, encoding="utf-8")
    return run(path)


def sample_text():
    return SAMPLE.read_text(encoding="utf-8")


def sample_with(old, new):
    text = sample_text()
    assert text.count(old) == 1, f"記入済みサンプルに「{old}」が1回だけあるはず"
    return text.replace(old, new, 1)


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


def test_sample_defines_overall_system_test_plan():
    """記入済みサンプルは、全体テストの範囲・環境・データ・体制・日程・入退場・障害管理を具体値で示す。"""
    text = sample_text()
    assert "| TR-001 | 見積・受注登録 |" in text
    assert "| ENV-001 | システムテスト |" in text
    assert "| DAT-003 | 受注履歴 | 18 か月分 250,000 件 |" in text
    assert "| DAT-004 | 境界値・障害再現データ | 45 件 | テスト設計で定義した条件を手動で作成する | 個人情報を含まない | 2026-07-31 |" in text
    assert "| テスト責任者 | 計画の承認、入退場判定、日次進捗の確認 |" in text
    assert "| 外部連携テスト | 2026-08-17 | 2026-08-26 |" in text
    assert "| 運用・性能関連テスト | 2026-08-27 | 2026-09-02 |" in text
    assert "| 退場判定と残課題整理 | 2026-09-03 | 2026-09-09 |" in text
    assert "| CR-004 | 退場 | 計画したテストケース 240 件の実行率が 100% | テスト管理表の集計。内訳は TT-001 180 件 + TT-002 36 件 + TT-003 18 件 + TT-004 6 件 = 240 件 |" in text
    assert "全体計画のテストケース総数には含めない" in text
    assert "| CR-005 | 退場 | 重大度1・2 の未解決障害が 0 件 |" in text
    assert "障害票の置き場:" in text
    assert "重大度の判定者:" in text


def test_sample_separates_detailed_performance_test_plan():
    """性能・負荷試験の詳細は全体計画へ写さず、専用計画を正本にする。"""
    text = sample_text()
    assert "性能・負荷試験の負荷モデルとシナリオ比率" in text
    assert "`performance-test-plan` で作成する性能・負荷試験計画書" in text
    assert "負荷モデルと詳細基準は専用計画に従う" in text
    performance_section = section_of(text, "テスト種別").group(0)
    assert "想定同時利用者数" not in performance_section
    assert "シナリオ比率" not in performance_section


def test_template_has_sections_and_detects_unfilled_content():
    """テンプレートは章・表・見出し語がそろう。未記入の印と説明文の引用だけを出す。"""
    code, messages, output = run(TEMPLATE)
    assert code == 1, output
    assert not any(m.startswith("必須の章") for m in messages), output
    assert not any(m.startswith("章「") for m in messages), output
    assert not any(m.startswith("入退場基準「") for m in messages), output
    assert any(m.startswith("未記入の印「<計画名>」") for m in messages), output
    assert any(m.startswith("未記入の印「<15 分以内の連絡先>」") for m in messages), output
    assert any(m.startswith("テンプレートの書き方の説明 (行頭が「>」の引用) が残っています") for m in messages), output
    assert all(
        m.startswith("未記入の印") or m.startswith("テンプレートの書き方の説明") for m in messages
    ), output


def test_bad_example_fails():
    code, messages, output = run(BAD)
    assert code == 1, output
    expected = [
        "必須の章「リスク」がありません",
        "計画の前提の表の「テスト責任者」が「未定」です。役割かチーム名を書く",
        "テスト期間「2026-08-28 から 2026-08-03」は開始日が終了日より後です",
        "最終更新日「2026年7月10日」が 2026-07-10 の形式 (YYYY-MM-DD) の実在する日付ではありません",
        "未記入の印「TODO」が残っています",
        "章「テスト範囲」の表に必須の列「根拠」がありません",
        "範囲ID「TR-001」を、どのテスト種別も参照していません。テスト種別の表の実施内容に書く",
        "環境の表の1行目で「本番との差異」が空です",
        "環境の表の「管理者」が「-」です。役割かチーム名を書く",
        "未記入の印「<連絡先>」が残っています",
        "スケジュールの表の1行目は開始日「2026-08-14」が終了日「2026-08-03」より後です",
        "入退場基準「CR-001」の基準「環境が十分に整っていること」に数値と単位または件数がありません。完了率、件数、未解決障害数などで書く",
        "基準ID「CR-001」が重複しています (最初は59行目)",
        "入退場基準「CR-001」の基準「品質上問題ないこと」に数値と単位または件数がありません。完了率、件数、未解決障害数などで書く",
        "章「障害管理」に「障害票の置き場:」の行がありません",
        "章「障害管理」に「重大度の判定者:」の行がありません",
        "障害管理の重大度「1」の「初動連絡」「速やかに連絡」に時間または営業日の数値がありません",
        "障害管理の重大度「1」の「対応期限」「早めに直す」に時間または営業日の数値がありません",
    ]
    assert sorted(messages) == sorted(expected), output


@pytest.mark.parametrize("name", REQUIRED_SECTIONS)
def test_missing_required_section_fails(tmp_path, name):
    code, messages, output = run_text(tmp_path, drop_section(sample_text(), name))
    assert code == 1, output
    assert f"必須の章「{name}」がありません" in messages, output


def test_empty_entry_exit_section_fails(tmp_path):
    """入退場基準の見出しだけを残すと、中身と表の欠落を全部出す。"""
    code, messages, output = run_text(tmp_path, drop_section_body(sample_text(), "入退場基準"))
    assert code == 1, output
    assert "章「入退場基準」の中身がありません" in messages, output
    assert "章「入退場基準」に「基準ID」、「区分」、「基準」、「測定方法」、「判定者」の列を持つ表がありません" in messages, output


@pytest.mark.parametrize("old, new, expected", [
    pytest.param("| 範囲ID | 機能・対象 | テスト観点 | 優先度 | 根拠 |", "| 範囲ID | 機能・対象 | テスト観点 | 優先度 |",
                 "章「テスト範囲」の表に必須の列「根拠」がありません", id="missing-scope-column"),
    pytest.param("| ENV-001 | システムテスト | Web 2 台、AP 2 台、DB 1 台、バッチ基盤 1 台 | 本番は DB 2 台構成だが試験環境は 1 台。データ量は本番の 80% | 2026-07-31 | 基盤チーム |",
                 "| ENV-001 | システムテスト | Web 2 台、AP 2 台、DB 1 台、バッチ基盤 1 台 |  | 2026-07-31 | 基盤チーム |",
                 "環境の表の1行目で「本番との差異」が空です", id="empty-environment-cell"),
    pytest.param("| テスト責任者 | 品質保証チームのテスト責任者 (役割) |", "| テスト責任者 | 未定です。 |",
                 "計画の前提の表の「テスト責任者」が「未定です。」です。役割かチーム名を書く", id="undecided-owner"),
    pytest.param("| TR-001 | 見積・受注登録 | 入力制御、必須項目、重複登録、承認状態の遷移 | 高 | 要件定義書 R2.1 の業務機能 F-01 |",
                 "| TR-001 | 見積・受注登録 | 入力制御、必須項目、重複登録、承認状態の遷移 | 高 | 後日決定する |",
                 "テスト範囲の表の「根拠」が「後日決定する」です。確認先と期限を決めて記入する", id="undecided-value"),
    pytest.param("| TR-001 | 見積・受注登録 | 入力制御、必須項目、重複登録、承認状態の遷移 | 高 | 要件定義書 R2.1 の業務機能 F-01 |",
                 "| TR-001 | 見積・受注登録 | 入力制御、必須項目、重複登録、承認状態の遷移 | 高 | - |",
                 "テスト範囲の表の「根拠」が「-」です。確認先と期限を決めて記入する", id="dash-value"),
])
def test_table_and_owner_violations(tmp_path, old, new, expected):
    code, messages, output = run_text(tmp_path, sample_with(old, new))
    assert code == 1, output
    assert expected in messages, output


@pytest.mark.parametrize("old, new, expected", [
    pytest.param("| テスト期間 | 2026-07-27 から 2026-09-09 |", "| テスト期間 | 2026-08-28 から 2026-08-03 |",
                 "テスト期間「2026-08-28 から 2026-08-03」は開始日が終了日より後です", id="reversed-period"),
    pytest.param("| 最終更新日 | 2026-07-10 |", "| 最終更新日 | 2026年7月10日 |",
                 "最終更新日「2026年7月10日」が 2026-07-10 の形式 (YYYY-MM-DD) の実在する日付ではありません", id="bad-update-date"),
    pytest.param("| 機能・画面・権限テスト | 2026-08-03 | 2026-08-14 |", "| 機能・画面・権限テスト | 2026-08-15 | 2026-08-14 |",
                 "スケジュールの表の2行目は開始日「2026-08-15」が終了日「2026-08-14」より後です", id="reversed-schedule"),
    pytest.param("| ENV-001 | システムテスト | Web 2 台、AP 2 台、DB 1 台、バッチ基盤 1 台 | 本番は DB 2 台構成だが試験環境は 1 台。データ量は本番の 80% | 2026-07-31 | 基盤チーム |",
                 "| ENV-001 | システムテスト | Web 2 台、AP 2 台、DB 1 台、バッチ基盤 1 台 | 本番は DB 2 台構成だが試験環境は 1 台。データ量は本番の 80% | 2026年7月31日 | 基盤チーム |",
                 "環境の表の1行目の「準備完了日」の値「2026年7月31日」が 2026-07-31 の形式 (YYYY-MM-DD) の実在する日付ではありません", id="bad-environment-date"),
    pytest.param("| DAT-001 | 商品マスタ | 20,000 件 | 本番相当データをコピーし、価格の境界値を追加する | 個人情報を含まない | 2026-07-30 |",
                 "| DAT-001 | 商品マスタ | 20,000 件 | 本番相当データをコピーし、価格の境界値を追加する | 個人情報を含まない | 2026-07-32 |",
                 "テストデータの表の1行目の「利用開始日」の値「2026-07-32」が 2026-07-30 の形式 (YYYY-MM-DD) の実在する日付ではありません", id="impossible-data-date"),
    pytest.param("| RSK-002 | テストデータの匿名化で実在の取引先情報が残る | テスト環境で個人情報を扱うおそれがある | 投入前に匿名化検査を行い、残存が 0 件であることを記録する | 2026-07-30 | 未対応 |",
                 "| RSK-002 | テストデータの匿名化で実在の取引先情報が残る | テスト環境で個人情報を扱うおそれがある | 投入前に匿名化検査を行い、残存が 0 件であることを記録する | 2026/07/30 | 未対応 |",
                 "リスクの表の2行目の「期限」の値「2026/07/30」が 2026-07-29 の形式 (YYYY-MM-DD) の実在する日付ではありません", id="bad-risk-date"),
    pytest.param("| RSK-002 | テストデータの匿名化で実在の取引先情報が残る | テスト環境で個人情報を扱うおそれがある | 投入前に匿名化検査を行い、残存が 0 件であることを記録する | 2026-07-30 | 未対応 |",
                 "| RSK-002 | テストデータの匿名化で実在の取引先情報が残る | テスト環境で個人情報を扱うおそれがある | 投入前に匿名化検査を行い、残存が 0 件であることを記録する | 2026-07-30 | 保留 |",
                 "リスク「RSK-002」の状態「保留」は「未対応」、「対応中」、「解決済み」、「受容」のどれかで書く", id="bad-risk-state"),
])
def test_date_and_state_violations(tmp_path, old, new, expected):
    code, messages, output = run_text(tmp_path, sample_with(old, new))
    assert code == 1, output
    assert expected in messages, output


@pytest.mark.parametrize("old, new, expected", [
    pytest.param("| 環境とデータ準備 | 2026-07-27 | 2026-07-31 |", "| 環境とデータ準備 | 2026-07-28 | 2026-07-31 |",
                 "スケジュールの最初の開始日「2026-07-28」がテスト期間の開始日「2026-07-27」と一致しません。テスト期間は、準備工程を含む最初の工程の開始日から最後の工程の終了日までを書く", id="schedule-start-outside-test-period"),
    pytest.param("| 退場判定と残課題整理 | 2026-09-03 | 2026-09-09 |", "| 退場判定と残課題整理 | 2026-09-03 | 2026-09-08 |",
                 "スケジュールの最後の終了日「2026-09-08」がテスト期間の終了日「2026-09-09」と一致しません。テスト期間は、準備工程を含む最初の工程の開始日から最後の工程の終了日までを書く", id="schedule-end-inside-test-period"),
])
def test_schedule_period_matches_metadata_period(tmp_path, old, new, expected):
    """テスト期間は準備工程を含む全体期間なので、表の両端と一致しなければ違反にする。"""
    code, messages, output = run_text(tmp_path, sample_with(old, new))
    assert code == 1, output
    assert expected in messages, output


@pytest.mark.parametrize("old, new, expected", [
    pytest.param("| 外部連携テスト | 2026-08-17 |", "| 外部連携テスト | 2026-08-14 |",
                 "スケジュールの表の3行目「外部連携テスト」の開始日「2026-08-14」が、依存する工程「機能・画面・権限テスト」の終了日「2026-08-14」より後ではありません。依存関係か日程を修正する", id="process-dependency-overlap"),
    pytest.param("| DAT-004 | 境界値・障害再現データ | 45 件 | テスト設計で定義した条件を手動で作成する | 個人情報を含まない | 2026-07-31 |",
                 "| DAT-004 | 境界値・障害再現データ | 45 件 | テスト設計で定義した条件を手動で作成する | 個人情報を含まない | 2026-08-04 |",
                 "スケジュールの表の2行目「機能・画面・権限テスト」の開始日「2026-08-03」が、依存するテストデータ「DAT-004」の利用開始日「2026-08-04」以降ではありません。依存関係か日程を修正する", id="data-not-ready"),
    pytest.param("| ENV-003 | 運用確認 | 監視エージェント付きバッチ基盤 1 台、ログ保管領域 | 本番と同じ監視設定だが通知先は試験用チャット | 2026-08-10 | 運用チーム |",
                 "| ENV-003 | 運用確認 | 監視エージェント付きバッチ基盤 1 台、ログ保管領域 | 本番と同じ監視設定だが通知先は試験用チャット | 2026-08-28 | 運用チーム |",
                 "スケジュールの表の4行目「運用・性能関連テスト」の開始日「2026-08-27」が、依存する環境「ENV-003」の準備完了日「2026-08-28」以降ではありません。依存関係か日程を修正する", id="environment-not-ready"),
    pytest.param("| ENV-002 | 外部連携スタブ |", "| ENV-009 | 外部連携スタブ |",
                 "スケジュールの表の2行目の依存関係「ENV-002」に対応する環境の行がありません", id="unknown-environment-dependency"),
])
def test_schedule_dependency_date_violations(tmp_path, old, new, expected):
    """工程名と ENV/DAT の ID で書いた依存関係は、日程と準備日へ照合する。"""
    code, messages, output = run_text(tmp_path, sample_with(old, new))
    assert code == 1, output
    assert expected in messages, output


def test_free_form_partial_dependency_is_not_rejected(tmp_path):
    """工程全体の終了を待たない説明文は、厳密な工程名として扱わず誤検出しない。"""
    text = sample_with(
        "| 外部連携テスト | 2026-08-17 | 2026-08-26 | テストケース実行結果と連携確認記録 18 件 | 連携担当 | 機能・画面・権限テスト、ENV-002 |",
        "| 外部連携テスト | 2026-08-10 | 2026-08-19 | テストケース実行結果と連携確認記録 18 件 | 連携担当 | 機能・画面・権限テストのAPI関連ケース完了後、ENV-002 |",
    )
    code, messages, output = run_text(tmp_path, text)
    assert (code, messages) == (0, []), output


@pytest.mark.parametrize("old, new, expected", [
    pytest.param("| CR-001 | 入場 | 環境 ENV-001 と ENV-002 の準備完了率が 100% |", "| CR-001 | 入場 | 環境が十分に整っていること |",
                 "入退場基準「CR-001」の基準「環境が十分に整っていること」に数値と単位または件数がありません。完了率、件数、未解決障害数などで書く", id="vague-entry"),
    pytest.param("| CR-005 | 退場 | 重大度1・2 の未解決障害が 0 件 |", "| CR-005 | 退場 | 品質上問題ないこと |",
                 "入退場基準「CR-005」の基準「品質上問題ないこと」に数値と単位または件数がありません。完了率、件数、未解決障害数などで書く", id="vague-exit"),
    pytest.param("| CR-001 | 入場 |", "| CR-001 | 開始可能 |",
                 "入退場基準「CR-001」の区分「開始可能」は「入場」または「退場」と書く", id="bad-kind"),
])
def test_entry_exit_violations(tmp_path, old, new, expected):
    code, messages, output = run_text(tmp_path, sample_with(old, new))
    assert code == 1, output
    assert expected in messages, output


def test_test_case_total_mismatch_fails(tmp_path):
    """入退場基準のテストケース総数と、テスト種別表の件数の合計を照合する。"""
    text = sample_with("計画したテストケース 18 件の実行結果", "計画したテストケース 17 件の実行結果")
    code, messages, output = run_text(tmp_path, text)
    assert code == 1, output
    assert "入退場基準「CR-004」の計画したテストケース 240 件と、テスト種別表の合計 239 件が一致しません。内訳または総数を修正する" in messages, output


def test_test_case_type_without_count_or_exclusion_fails(tmp_path):
    """総数を使うなら、各種別で総数へ含めるか除外するかを明示させる。"""
    text = sample_with("負荷モデルと詳細基準は専用計画に従う。全体計画のテストケース総数には含めない", "負荷モデルと詳細基準は専用計画に従う")
    code, messages, output = run_text(tmp_path, text)
    assert code == 1, output
    assert "テスト種別「TT-005」の完了の確認にテストケース件数がなく、全体計画の総数へ含めるかどうかも分かりません。入退場基準で総数を使うため、件数または総数に含めないことを明記する" in messages, output


def test_duplicate_criterion_id_fails(tmp_path):
    text = sample_with("| CR-002 | 入場 |", "| CR-001 | 入場 |")
    code, messages, output = run_text(tmp_path, text)
    assert code == 1, output
    assert any(m.startswith("基準ID「CR-001」が重複しています") for m in messages), output


def test_bad_id_format_fails(tmp_path):
    text = sample_with("| TR-001 |", "| T-001 |")
    code, messages, output = run_text(tmp_path, text)
    assert code == 1, output
    assert "範囲ID「T-001」が TR-001 の形式ではありません" in messages, output


def test_missing_entry_or_exit_kind_fails(tmp_path):
    for kind in ("入場", "退場"):
        text = sample_text()
        match = section_of(text, "入退場基準")
        kept = [line for line in match.group(0).split("\n") if not line.startswith(f"| CR-") or f"| {kind} |" not in line]
        text = text[:match.start()] + "\n".join(kept) + text[match.end():]
        path = tmp_path / f"plan-{kind}.md"
        path.write_text(text, encoding="utf-8")
        code, messages, output = run(path)
        assert code == 1, output
        assert f"入退場基準に区分「{kind}」の行がありません" in messages, output


@pytest.mark.parametrize("old, new, expected", [
    pytest.param("障害票の置き場: テスト管理表の「障害票」シート。1 障害 1 票とし、再現手順、期待結果、実際の結果、証跡、影響範囲、修正版、再テスト結果を記録する。",
                 "障害票の置き場:", "「障害票の置き場」の中身がありません。同じ行か、次の箇条書きに書く", id="empty-location"),
    pytest.param("重大度の判定者: テスト責任者。判定に迷う場合は開発責任者と事業確認者へ同日中に相談する。",
                 "重大度の判定者: 未定", "「重大度の判定者」が「未定」です。役割かチーム名を書く", id="undecided-severity-owner"),
    pytest.param("検出から 15 分以内にテスト責任者と開発責任者へ連絡", "速やかに連絡",
                 "障害管理の重大度「1」の「初動連絡」「速やかに連絡」に時間または営業日の数値がありません", id="vague-first-contact"),
    pytest.param("24 時間以内に修正または回避策を適用", "早めに直す",
                 "障害管理の重大度「1」の「対応期限」「早めに直す」に時間または営業日の数値がありません", id="vague-deadline"),
])
def test_incident_management_violations(tmp_path, old, new, expected):
    code, messages, output = run_text(tmp_path, sample_with(old, new))
    assert code == 1, output
    assert expected in messages, output


@pytest.mark.parametrize("old, new", [
    pytest.param("第1リリースとする。", "第1リリースとする。 TODO", id="todo"),
    pytest.param("| DAT-001 | 商品マスタ |", "| DAT-001 | <データ名> |", id="japanese-placeholder"),
    pytest.param("## テスト範囲\n", "## テスト範囲\n\n> 書き方の説明。\n", id="leftover-quote"),
])
def test_placeholders_and_leftover_quote(tmp_path, old, new):
    text = sample_with(old, new)
    code, messages, output = run_text(tmp_path, text)
    assert code == 1, output
    if "TODO" in new:
        assert "未記入の印「TODO」が残っています" in messages, output
    elif "<データ名>" in new:
        assert "未記入の印「<データ名>」が残っています" in messages, output
    else:
        assert any(m.startswith("テンプレートの書き方の説明 (行頭が「>」の引用) が残っています") for m in messages), output


def test_placeholders_in_code_blocks_are_detected(tmp_path):
    text = sample_text() + "\n```sh\nrun-test --data <data-name> # TODO\n```\n"
    code, messages, output = run_text(tmp_path, text)
    assert code == 1, output
    assert "未記入の印「<data-name>」が残っています" in messages, output
    assert "未記入の印「TODO」が残っています" in messages, output


def split_table(text, first_row_after):
    """記入済みサンプルの表を、指定した行の前で2つに分ける。後ろの表にも同じ見出しの行を付ける。"""
    lines = text.split("\n")
    at = next(i for i, line in enumerate(lines) if line.startswith(first_row_after))
    top = at
    while lines[top - 1].startswith("|"):
        top -= 1
    return "\n".join([*lines[:at], "", "### 続き", "", *lines[top:top + 2], *lines[at:]])


def test_split_tables_pass(tmp_path):
    """必須の列を持つ表を2つに分けても、1つの表と同じに扱う。"""
    text = sample_text()
    for row in ("| TR-004 |", "| ENV-002 |", "| CR-004 |"):
        text = split_table(text, row)
    code, messages, output = run_text(tmp_path, text)
    assert (code, messages) == (0, []), output


def test_split_table_violations_are_checked(tmp_path):
    text = split_table(sample_text(), "| CR-004 |")
    text = text.replace("| CR-004 | 退場 | 計画したテストケース 240 件の実行率が 100% |",
                        "| CR-004 | 退場 | ほぼ終わっていること |", 1)
    code, messages, output = run_text(tmp_path, text)
    assert code == 1, output
    assert "入退場基準「CR-004」の基準「ほぼ終わっていること」に数値と単位または件数がありません。完了率、件数、未解決障害数などで書く" in messages, output


@pytest.mark.parametrize("old, new", [
    pytest.param("## テスト範囲\n", "## 1. テスト範囲\n", id="numbered-heading"),
    pytest.param("重大度の判定者: テスト責任者。", "重大度の判定者：テスト責任者。", id="fullwidth-colon"),
    pytest.param("## リスク\n", "## 参照先\n\n- 要件定義書: `docs/requirements/order-r2.md`\n\n## リスク\n", id="extra-section"),
    pytest.param("## テスト範囲\n", "## テスト範囲\n\n異常値の境界は、エラー率 < 1% で、応答時間が >2 秒の場合とする。\n", id="inequality-signs"),
    pytest.param("環境 ENV-001 と ENV-002 の準備完了率が 100%", "環境 ENV-001 と ENV-002 の準備完了率が 100 パーセント", id="japanese-percent"),
])
def test_allowed_variations(tmp_path, old, new):
    code, messages, output = run_text(tmp_path, sample_with(old, new))
    assert (code, messages) == (0, []), output


def test_risk_none_passes(tmp_path):
    match = section_of(sample_text(), "リスク")
    text = sample_text()[:match.start()] + "## リスク\n\nなし\n"
    code, messages, output = run_text(tmp_path, text)
    assert (code, messages) == (0, []), output


def test_section_order_fails(tmp_path):
    text = sample_text()
    match = section_of(text, "リスク")
    body = match.group(0)
    rest = text[:match.start()] + text[match.end():]
    rest = rest.replace("## テスト範囲\n", body + "## テスト範囲\n", 1)
    code, messages, output = run_text(tmp_path, rest)
    assert code == 1, output
    assert any(m.startswith("必須の章の順が違います。テスト範囲、対象外範囲") for m in messages), output


# ---- ここから、書き方の違いによる見逃しと誤検出の検査。数が多いため、同じプロセスで検査する ----

MODULE = load_module()


def check(tmp_path, text):
    path = tmp_path / "system-test-plan.md"
    path.write_text(text, encoding="utf-8")
    return [message for _, message in MODULE.SystemTestPlan(path).run()]


def with_cell(start, column, value, text=None):
    """start で始まる、ただ1つの行の column 番目 (0 から) のセルを書き換える。"""
    lines = (text or sample_text()).split("\n")
    found = [i for i, line in enumerate(lines) if line.startswith(start)]
    assert len(found) == 1, f"「{start}」で始まる行が1つだけあるはず: {found}"
    row = [cell.strip() for cell in lines[found[0]].strip().strip("|").split("|")]
    row[column] = value
    lines[found[0]] = "| " + " | ".join(row) + " |"
    return "\n".join(lines)


def with_line(line):
    return sample_with("## 対象外範囲\n", f"{line}\n\n## 対象外範囲\n")


def with_label(line):
    return re.sub(r"^障害票の置き場:.*$", lambda _: line, sample_text(), flags=re.MULTILINE)


def with_risks(body):
    return sample_text().split("## リスク\n")[0] + f"## リスク\n\n{body}\n"


# 表の形

def test_table_broken_by_blank_line_fails(tmp_path):
    messages = check(tmp_path, sample_with("| TR-005 |", "\n| TR-005 |"))
    assert messages == ["表に、見出しの行と区切りの行 (|---|) がありません。表の途中の空行を消すか、分けた表にも見出しを書く"]


def test_table_without_separator_fails(tmp_path):
    messages = check(tmp_path, sample_with("| 環境ID | 用途 | 構成 | 本番との差異 | 準備完了日 | 管理者 |\n|---|---|---|---|---|---|\n",
                                           "| 環境ID | 用途 | 構成 | 本番との差異 | 準備完了日 | 管理者 |\n"))
    assert any(m.startswith("表に、見出しの行と区切りの行 (|---|) がありません") for m in messages), messages


@pytest.mark.parametrize("name, table, missing", [
    ("テスト範囲", "| 範囲ID | 機能・対象 |\n|---|---|\n| TR-001 | 追加の機能 |", "「テスト観点」、「優先度」、「根拠」"),
    ("環境", "| 環境ID | 用途 | 構成 | 本番との差異 | 管理者 |\n|---|---|---|---|---|\n| ENV-004 | 予備 | 1 台 | なし | 基盤チーム |", "「準備完了日」"),
    ("入退場基準", "| 区分 | 基準 |\n|---|---|\n| 退場 | 合格率が 95% 以上 |", "「基準ID」、「測定方法」、「判定者」"),
    ("リスク", "| 内容 | 影響 |\n|---|---|\n| 遅れ | 延期 |", "「番号」、「対応」、「期限」、「状態」"),
])
def test_split_table_with_missing_columns_fails(tmp_path, name, table, missing):
    text = sample_text()
    match = section_of(text, name)
    text = text[:match.end()].rstrip("\n") + f"\n\n{table}\n\n" + text[match.end():]
    messages = check(tmp_path, text)
    assert any(m.startswith(f"章「{name}」の表に必須の列{missing}がありません") for m in messages), messages


def test_table_without_required_columns_is_auxiliary(tmp_path):
    assert check(tmp_path, with_line("| 記号 | 読み方 |\n|---|---|\n| R2 |  |")) == []


def test_row_with_too_many_cells_fails(tmp_path):
    text = sample_with("| 中 | セキュリティ要件 SEC-002、SEC-004 |", "| 中 | セキュリティ要件 | SEC-002 |")
    assert check(tmp_path, text) == ["表の行のセルが見出しの列より多くあります。セルの中の | は \\| と書く"]


# 未定の値

UNDECIDED = [
    "未定", "**未定**", "`未定`", "【未定】", "「未定」", "（未定）", "未定（後日決定）", "未定です", "tbd", "Todo", "Ｎ/Ａ", "N/A", "n/a",
    "協議中", "調整中", "要確認", "該当なし", "なし", "-", "—", "ー", "- (後で決める)", "— 後で決める", "後日決定", "後で決める",
]


@pytest.mark.parametrize("value", UNDECIDED)
def test_undecided_values_fail_in_required_fields(tmp_path, value):
    for start, column in (
        ("| 計画名 |", 1), ("| 対象システム |", 1), ("| テスト責任者 | 品質", 1), ("| TR-001 |", 4), ("| TT-001 |", 2), ("| ENV-001 |", 5),
        ("| CR-001 |", 3), ("| 運用担当 |", 3), ("| RSK-001 |", 1), ("| RSK-001 |", 3),
    ):
        messages = check(tmp_path, with_cell(start, column, value))
        assert len(messages) == 1 and "」が「" in messages[0], (start, column, messages)


@pytest.mark.parametrize("start, column, value", [
    ("| TT-001 |", 3, "TR-001、TR-002、TR-005 を実行する。詳細は後日決定する"), ("| ENV-001 |", 3, "データ量は未定"),
    ("| ENV-001 |", 5, "基盤チーム（担当者未定）"), ("| ENV-002 |", 3, "-"),
])
def test_undecided_part_of_value_fails(tmp_path, start, column, value):
    assert len(check(tmp_path, with_cell(start, column, value))) == 1


@pytest.mark.parametrize("start, column, value", [
    ("| RSK-001 |", 1, "連携先のリリース日が未定"), ("| RSK-001 |", 2, "結合の開始日が未定になる"), ("| RSK-001 |", 3, "確認中。連携先へ確認する"),
    ("| 販売分析レポート |", 1, "要件が未定"), ("| TR-001 |", 2, "注文状態 (確認中、出荷済み) の遷移"), ("| TR-001 |", 2, "(確認中、出荷済み) の遷移"),
    ("| TR-001 |", 2, "確認中、出荷済み、取消の表示"), ("| TR-001 |", 2, "未定義の値の入力"), ("| TR-001 |", 2, "-1 と 0 の境界値"),
    ("| ENV-002 |", 3, "なし"), ("| ENV-002 |", 3, "なし (構成もデータ量も同じ)"), ("| DAT-001 |", 4, "なし"),
])
def test_values_that_only_look_undecided_pass(tmp_path, start, column, value):
    assert check(tmp_path, with_cell(start, column, value)) == []


# ID の参照

@pytest.mark.parametrize("line, missing", [
    ("ENV-001 と ENV-099 を使う。", ["ENV-099"]), ("`CR-099` を見る。", ["CR-099"]), ("**RSK-009** を見る。", ["RSK-009"]),
    ("ENV-99 を使う。", ["ENV-99"]), ("ENV-1 を使う。", ["ENV-1"]), ("TR-005〜TR-008 の結果。", ["TR-007", "TR-008"]),
    ("TR-005～008 の結果。", ["TR-007", "TR-008"]), ("TR-005-TR-007 の結果。", ["TR-007"]), ("DAT-003 から DAT-005 まで。", ["DAT-005"]),
    ("TT-001・TT-009", ["TT-009"]), ("CR-007/CR-008", ["CR-008"]), ("TR-001・009 の結果。", ["TR-009"]),
])
def test_unknown_id_anywhere_fails(tmp_path, line, missing):
    messages = check(tmp_path, with_line(line))
    assert [re.match(r"参照した ID「([^」]+)」が、章「", m).group(1) for m in messages] == missing


def test_unknown_id_in_definition_row_fails(tmp_path):
    assert check(tmp_path, with_cell("| CR-001 |", 2, "環境 ENV-001 と ENV-009 の準備完了率が 100%")) == [
        "参照した ID「ENV-009」が、章「環境」の表にありません"]


def test_reversed_id_range_fails(tmp_path):
    assert check(tmp_path, with_line("DAT-004 から DAT-001 まで。")) == ["ID の範囲「DAT-004 から DAT-001」の始まりが、終わりより後の番号です"]


@pytest.mark.parametrize("line", [
    "NFR-TR-099 は別の体系。", "変更要求 CR-2026-001 を反映する。", "TR-001〜006 の結果。", "ENV-001 から 200 件を取り込む。", "TT-001 180 件",
    "TR-001、TR-002/TR-003", "```text\nENV-099\n```",
])
def test_known_ids_and_other_systems_pass(tmp_path, line):
    assert check(tmp_path, with_line(line)) == []


def test_scope_without_test_type_fails(tmp_path):
    text = with_cell("| TT-002 |", 3, "TR-001 から TR-003 を営業、事務、管理者の 3 役割で確認する")
    assert check(tmp_path, text) == ["範囲ID「TR-006」を、どのテスト種別も参照していません。テスト種別の表の実施内容に書く"]
    assert check(tmp_path, with_cell("| TT-002 |", 3, "すべての範囲を 3 役割で確認する")) == []


def test_reference_to_risk_fails_when_risks_are_none(tmp_path):
    text = with_risks("なし").replace("## 対象外範囲\n", "RSK-001 を参照する。\n\n## 対象外範囲\n", 1)
    assert check(tmp_path, text) == ["参照した ID「RSK-001」が、章「リスク」の表にありません"]


# 入退場基準

@pytest.mark.parametrize("value", [
    "合格率が 95% 以下", "合格率 95% 未満", "合格率が 150% 以上", "実行率が 0% 以上", "準備完了率が 0%", "合格率が 95%", "完了率が 100% 以下", "失敗率が 5% 以上",
    "未解決障害が 5 件以上", "重大度1の未解決障害が 0 件以上", "未解決障害が 0 件未満", "重大度1・2 の未解決障害が 3 件", "重大度1の障害が 2 件を超える",
    "未解決障害数が 5 以上", "5 件以上", "100%", "なし（0 件）", "なし", "担当者 2 名が問題ないと判断", "担当者２名が十分と判断", "1 週間問題がないこと",
    "重大度 1 の確認", "テストが完了していること", "ENV-001 の準備",
])
def test_loose_or_reversed_criteria_fail(tmp_path, value):
    messages = check(tmp_path, with_cell("| CR-005 |", 2, value))
    assert len(messages) == 1 and messages[0].startswith("入退場基準"), messages


def test_reversed_unresolved_defect_criterion_reports_direction(tmp_path):
    messages = check(tmp_path, with_cell("| CR-005 |", 2, "重大度1・2 の未解決障害が 5 件以上"))
    assert len(messages) == 1 and "「5 件以上」の向きが逆か、ありません" in messages[0], messages


@pytest.mark.parametrize("value", [
    "重大度1・2 の未解決障害がゼロ", "重大度1の障害数が 0", "重大度1の未解決障害が ０ 件", "重大度1の未解決障害がない", "重大度3の未解決障害が 5 件以下",
    "重大度3の未解決障害が３件以内", "未解決障害 ≦ 3 件", "未解決障害が 5 件を超えない", "重大度1の未解決障害が 0 件、重大度2が 3 件以下",
    "未解決障害が 0 件で、合格率が 98% 以上", "重大度1の未解決障害が 5 件以上の場合は退場できない", "合格率が 95% 以上", "合格率 ≧ 95%",
    "合格率 95 パーセント以上", "合格率が 95% を下回らない", "エラー率が 1% 以下", "全 12 画面の確認が終わっている", "2 週間続けて重大度1の障害が発生しない",
    "レビュー指摘の残りが 3 項目以内", "障害票 20 件の確認完了率が 100%", "障害 20 件がすべて解決している", "テスト要員 4 名の確保が終わっている",
    "事業部門の承認者 2 名が承認している",
])
def test_quantified_criteria_pass(tmp_path, value):
    assert check(tmp_path, with_cell("| CR-005 |", 2, value)) == []


@pytest.mark.parametrize("value", [
    "合格率が -5% 以上", "合格率が －5% 以上", "合格率が −5% 以上", "合格率がー5% 以上", "合格率が ー5% 以上", "合格率-5% 以上", "合格率が - 5% 以上", "-5% 以上",
    "合格率がマイナス 5% 以上", "失敗率が -5% 以下", "未解決障害が -1 件以下", "未解決障害が −1 件以下", "未解決障害がー1 件以下", "重大度1 の未解決障害 -1 件以下",
    "未解決障害が 0 件、残件が -1 件以下", "-1,000 件のデータの確認が終わっている",
])
def test_negative_numbers_in_criteria_fail(tmp_path, value):
    messages = check(tmp_path, with_cell("| CR-005 |", 2, value))
    assert len(messages) == 1 and "が負の数です" in messages[0], messages


@pytest.mark.parametrize("value", [
    "準備完了率が 100% を超える", "準備完了率が 100% 超", "準備完了率が 100% より大きい", "準備完了率が１００％を超える", "準備完了率が 100% を上回る",
    "準備完了率が 100% を越える", "準備完了率 > 100%", "準備完了率が 100.0% 超",
])
def test_rate_over_100_percent_fails(tmp_path, value):
    messages = check(tmp_path, with_cell("| CR-005 |", 2, value))
    assert len(messages) == 1 and "100% を超える値を求めていて満たせません" in messages[0], messages


@pytest.mark.parametrize("value", [
    "準備完了率が 100% 以上", "準備完了率が 100%", "準備完了率 >= 100%", "準備完了率 ≧ 100%", "合格率が 95% を超える", "合格率が 99.9% 超", "合格率が 95% より大きい",
    "合格率 > 95%", "サーバー2 台の準備が終わっている", "未解決エラー0 件", "未解決障害が 1-3 件以下", "1 画面-3 画面の確認が終わっている", "合格率 - 95% 以上",
])
def test_rate_limits_and_hyphens_pass(tmp_path, value):
    assert check(tmp_path, with_cell("| CR-005 |", 2, value)) == []


def test_negative_test_case_count_is_not_read_as_positive():
    assert MODULE.test_case_count("-180 件のテストケース") is None
    assert MODULE.test_case_count("180 件のテストケース") == 180


@pytest.mark.parametrize("old, new", [
    ("計画したテストケース 180 件の実行結果", "正常系テストケース 100 件、異常系テストケース 80 件の実行結果"),
    ("計画したテストケース 180 件の実行結果", "テストケース 180 件 (正常系 100 件、異常系 80 件) の実行結果"),
    ("計画したテストケース 180 件の実行結果", "180 件のテストケースの実行結果"),
    ("計画したテストケース 240 件の実行率", "全 240 件のテストケースの実行率"),
])
def test_test_case_count_notations_pass(tmp_path, old, new):
    assert check(tmp_path, sample_with(old, new)) == []


@pytest.mark.parametrize("old, new, expected", [
    ("計画したテストケース 180 件の実行結果", "正常系テストケース 100 件、異常系テストケース 70 件の実行結果", "テスト種別表の合計 230 件が一致しません"),
    ("計画したテストケース 240 件の実行率", "テストケース総数 250 件の実行率", "テスト種別表の合計 240 件が一致しません"),
    ("計画したテストケース 240 件の実行率", "全 250 件のテストケースの実行率", "測定方法の内訳の合計 240 件が一致しません"),
    ("TT-002 36 件 +", "TT-002 30 件 +", "測定方法の内訳「TT-002 30 件」が、テスト種別表の 36 件と一致しません"),
])
def test_test_case_count_mismatches_fail(tmp_path, old, new, expected):
    messages = check(tmp_path, sample_with(old, new))
    assert any(expected in m for m in messages), messages


def test_criterion_for_one_test_type_is_compared_with_that_type(tmp_path):
    assert check(tmp_path, with_cell("| CR-006 |", 2, "TT-001 のテストケース 180 件の合格率が 95% 以上")) == []
    messages = check(tmp_path, with_cell("| CR-006 |", 2, "TT-001 のテストケース 170 件の合格率が 95% 以上"))
    assert len(messages) == 1 and "テスト種別表の「TT-001」の 180 件が一致しません" in messages[0]


# 障害管理

@pytest.mark.parametrize("value", ["0 分以内に連絡", "０ 分以内", "検出から 0 分以内に連絡", "24 時間以降", "24 時間以上", "2 日後に連絡", "できるだけ早く"])
def test_loose_incident_deadlines_fail(tmp_path, value):
    for column in (2, 3):
        messages = check(tmp_path, with_cell("| 1 | 業務が停止", column, value))
        assert len(messages) == 1 and messages[0].startswith("障害管理の重大度「1」の「"), messages
        if "0" in value or "０" in value:
            assert "の時間が 0 です" in messages[0], messages


@pytest.mark.parametrize("value", [
    "１５ 分以内", "当日中", "翌営業日中に連絡", "2 週間以内", "検出後 30 分以内", "15 分以内に連絡し、1 時間後に再報告", "0.5 時間以内", "翌営業日 10 時まで",
])
def test_incident_deadline_notations_pass(tmp_path, value):
    for column in (2, 3):
        assert check(tmp_path, with_cell("| 1 | 業務が停止", column, value)) == []


@pytest.mark.parametrize("value", [
    "-1 時間以内に修正", "－1 時間以内に修正", "−1 時間以内に修正", "ー1 時間以内に修正", "検出からー1 時間以内に修正", "検出から -1 時間以内", "当日中、-1 時間以内",
])
def test_negative_incident_deadlines_fail(tmp_path, value):
    for column in (2, 3):
        messages = check(tmp_path, with_cell("| 1 | 業務が停止", column, value))
        assert len(messages) == 1 and "の時間が負の数です" in messages[0], messages


@pytest.mark.parametrize("value", [
    "24 時間超で修正に着手", "24 時間以上", "24 時間を超えて", "24 時間を超えて修正", "24 時間を越えて修正", "２４時間超", "24 時間より後", "24 時間経過後", "24 時間",
    "翌営業日以降に修正", "当日 24 時間超で着手", "最大 24 時間超", "翌営業日から着手",
])
def test_incident_deadlines_without_upper_limit_fail(tmp_path, value):
    for column in (2, 3):
        messages = check(tmp_path, with_cell("| 1 | 業務が停止", column, value))
        assert len(messages) == 1 and "いつまでに行うか分かりません" in messages[0], messages


@pytest.mark.parametrize("value", [
    "24 時間以下", "24 時間まで", "24 時間までに修正", "24 時間を超えない", "1-2 時間以内", "1 時間-2 時間以内", "1 時間 30 分以内", "1 時間半以内", "最大 24 時間",
    "2 日後の 17:00 まで", "3 営業日後まで", "当日中に連絡", "翌営業日中", "24 時間以内に着手し、24 時間を超える場合は責任者へ報告",
])
def test_incident_deadline_upper_limits_pass(tmp_path, value):
    for column in (2, 3):
        assert check(tmp_path, with_cell("| 1 | 業務が停止", column, value)) == []


def test_duplicate_severity_fails(tmp_path):
    for value in ("1", "重大度 1"):
        messages = check(tmp_path, with_cell("| 2 | 主要機能", 0, value))
        assert len(messages) == 1 and f"重大度「{value}」が重複しています (最初は" in messages[0]


@pytest.mark.parametrize("line", [
    "- **障害票の置き場**: 管理表", "**障害票の置き場**：管理表", "**障害票の置き場:** 管理表", "* 障害票の置き場: 管理表", "障害票の置き場:\n\n- 管理表",
])
def test_label_notations_pass(tmp_path, line):
    assert check(tmp_path, with_label(line)) == []


def test_empty_or_undecided_bullet_label_fails(tmp_path):
    text = with_label("- **障害票の置き場**:").replace("\n重大度の判定者:", "\n- 重大度の判定者:", 1)
    assert check(tmp_path, text) == ["「障害票の置き場」の中身がありません。同じ行か、次の箇条書きに書く"]
    assert check(tmp_path, with_label("- **障害票の置き場**: 協議中")) == ["「障害票の置き場」が「協議中」です。確認先と期限を決めて記入する"]


# スケジュールとリスク

EXIT_ROW = "| 退場判定と残課題整理 |"


@pytest.mark.parametrize("value", [
    "すべてのテスト工程", "全テスト工程の完了後", "すべての工程", "運用・性能関連テスト完了後", "外部連携テストと運用・性能関連テスト", "結合テスト完了報告書",
    "外部連携テスト (確認中、出荷済み)", "ENV-001 と ENV-003", "なし",
])
def test_dependency_notations_pass(tmp_path, value):
    assert check(tmp_path, with_cell(EXIT_ROW, 5, value)) == []


@pytest.mark.parametrize("value", ["すべてのテスト工程", "すべての工程", "外部連携テスト", "なし", "進捗会で確認する"])
def test_exit_judgement_before_tests_always_fails(tmp_path, value):
    text = with_cell(EXIT_ROW, 1, "2026-08-01", with_cell(EXIT_ROW, 5, value))
    messages = check(tmp_path, text)
    for name in ("機能・画面・権限テスト", "外部連携テスト", "運用・性能関連テスト"):
        assert len([m for m in messages if f"「{name}」の終了日" in m]) == 1, messages


@pytest.mark.parametrize("value, unknown", [("運用テスト", "運用テスト"), ("外部連携テスト、負荷テスト完了後", "負荷テスト")])
def test_unknown_process_fails(tmp_path, value, unknown):
    messages = check(tmp_path, with_cell(EXIT_ROW, 5, value))
    assert len(messages) == 1 and f"の依存関係「{unknown}」が、表の工程名にありません" in messages[0], messages


def test_joined_ids_in_dependency_are_compared_with_ready_dates(tmp_path):
    text = with_cell("| 運用・性能関連テスト |", 5, "外部連携テスト、ENV-002 と ENV-003", with_cell("| ENV-003 |", 4, "2026-08-28"))
    messages = check(tmp_path, text)
    assert len(messages) == 1 and "依存する環境「ENV-003」の準備完了日「2026-08-28」以降ではありません" in messages[0]


def test_wave_dash_in_test_period_passes(tmp_path):
    for mark in ("～", " ～ ", "〜"):
        assert check(tmp_path, with_cell("| テスト期間 |", 1, f"2026-07-27{mark}2026-09-09")) == []


@pytest.mark.parametrize("body", [
    "なし", "特になし（既存システムと同じ構成のため）", "特になし。既存システムと同じ構成のため。", "該当なし (範囲が小さいため)", "- なし", "リスクはありません。",
])
def test_no_risk_notations_pass(tmp_path, body):
    assert check(tmp_path, with_risks(body)) == []


def test_undecided_risk_section_fails(tmp_path):
    for body in ("特になし（未定）", "未定"):
        assert len(check(tmp_path, with_risks(body))) == 1, body


@pytest.mark.parametrize("value", ["未定 " * 1000, "(" * 3000, "TR-001-" * 1000, "テストケース 1 件" * 300, "未解決障害 5 件" * 300, "x" + " " * 3000])
def test_long_values_finish_quickly(tmp_path, value):
    """長い値や同じ文字の繰り返しでも、正規表現の後戻りで遅くならない。"""
    path = tmp_path / "system-test-plan.md"
    path.write_text(with_cell("| CR-005 |", 2, value, with_cell(EXIT_ROW, 5, value)), encoding="utf-8")
    assert subprocess.run([sys.executable, str(CHECK), str(path)], capture_output=True, timeout=30).returncode == 1


def test_bad_example_output_and_readme_commands():
    """不良例の標準出力全文 (行番号と件数を含む) と、README に実行コマンド例が掲載されていることを確かめる。"""
    script = "plugins/docs-tools/skills/system-test-plan/scripts/system-test-check.py"
    sample = "plugins/docs-tools/skills/system-test-plan/samples/order-system-sample.md"
    target = "plugins/docs-tools/tests/fixtures/system-test-bad.md"
    result = subprocess.run(
        [sys.executable, script, target], cwd=ROOT, capture_output=True, text=True, encoding="utf-8", timeout=60,
        env={**os.environ, "PYTHONIOENCODING": "utf-8"},
    )
    assert (result.returncode, result.stderr) == (1, ""), result.stdout
    assert result.stdout.splitlines() == [
        f"検査: {target}",
        "[NG] 必須の章「リスク」がありません",
        "[NG] 7行目: 計画の前提の表の「テスト責任者」が「未定」です。役割かチーム名を書く",
        "[NG] 8行目: テスト期間「2026-08-28 から 2026-08-03」は開始日が終了日より後です",
        "[NG] 9行目: 最終更新日「2026年7月10日」が 2026-07-10 の形式 (YYYY-MM-DD) の実在する日付ではありません",
        "[NG] 11行目: 未記入の印「TODO」が残っています",
        "[NG] 15行目: 章「テスト範囲」の表に必須の列「根拠」がありません",
        "[NG] 17行目: 範囲ID「TR-001」を、どのテスト種別も参照していません。テスト種別の表の実施内容に書く",
        "[NG] 35行目: 環境の表の1行目で「本番との差異」が空です",
        "[NG] 35行目: 環境の表の「管理者」が「-」です。役割かチーム名を書く",
        "[NG] 47行目: 未記入の印「<連絡先>」が残っています",
        "[NG] 53行目: スケジュールの表の1行目は開始日「2026-08-14」が終了日「2026-08-03」より後です",
        "[NG] 59行目: 入退場基準「CR-001」の基準「環境が十分に整っていること」に数値と単位または件数がありません。完了率、件数、未解決障害数などで書く",
        "[NG] 60行目: 基準ID「CR-001」が重複しています (最初は59行目)",
        "[NG] 60行目: 入退場基準「CR-001」の基準「品質上問題ないこと」に数値と単位または件数がありません。完了率、件数、未解決障害数などで書く",
        "[NG] 62行目: 章「障害管理」に「障害票の置き場:」の行がありません",
        "[NG] 62行目: 章「障害管理」に「重大度の判定者:」の行がありません",
        "[NG] 66行目: 障害管理の重大度「1」の「初動連絡」「速やかに連絡」に時間または営業日の数値がありません",
        "[NG] 66行目: 障害管理の重大度「1」の「対応期限」「早めに直す」に時間または営業日の数値がありません",
        "NG: 18件",
    ]
    readme = (PLUGIN / "README.md").read_text(encoding="utf-8")
    assert f"python3 {script} \\\n  {sample}\n" in readme
    assert f"python3 {script} \\\n  {target}\n" in readme


def test_missing_file_returns_2(tmp_path):
    code, _, output = run(tmp_path / "no-such-system-test-plan.md")
    assert code == 2, output
    assert "計画書を読めません" in output


def test_checker_module_constants_match_skill_and_template():
    module = load_module()
    skill = (SKILL / "SKILL.md").read_text(encoding="utf-8")
    template = TEMPLATE.read_text(encoding="utf-8")
    assert module.REQUIRED == REQUIRED_SECTIONS
    for name in REQUIRED_SECTIONS:
        assert f"## {name}" in template
        assert f"### {name}" in skill
        for column in module.REQUIRED_TABLES[name]:
            assert column in template, f"テンプレートに {name} の列 {column} がない"
            assert column in skill, f"SKILL.md に {name} の列 {column} がない"
    for label in module.REQUIRED_LABELS["障害管理"]:
        assert f"{label}:" in template
    assert "performance-test-plan" in skill
    assert "負荷モデル、シナリオ比率" in skill


def test_documentation_makes_skill_discoverable():
    plugin_readme = (PLUGIN / "README.md").read_text(encoding="utf-8")
    root_readme = (ROOT / "README.md").read_text(encoding="utf-8")
    manifest = json.loads((PLUGIN / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))
    marketplace = json.loads((ROOT / ".claude-plugin" / "marketplace.json").read_text(encoding="utf-8"))
    marketplace_docs = next(plugin for plugin in marketplace["plugins"] if plugin["name"] == "docs-tools")
    for needle in (
        "`skills/system-test-plan/SKILL.md`",
        "`skills/system-test-plan/templates/system-test-plan.md`",
        "`skills/system-test-plan/samples/order-system-sample.md`",
        "`skills/system-test-plan/scripts/system-test-check.py`",
        "`tests/test_system_test_check.py`",
    ):
        assert needle in plugin_readme
    assert "## システムテスト計画書の作成と検査 (system-test-plan)" in plugin_readme
    assert "cp -r mamezou-agent-kit/plugins/docs-tools/skills/system-test-plan .github/skills/" in plugin_readme
    assert "/docs-tools:system-test-plan" in plugin_readme
    assert "system-test-plan" in root_readme
    assert "system-test-plan" in manifest["description"]
    assert "system-test-plan" in marketplace_docs["description"]
    assert "system-test" in manifest["keywords"]
    count = len([p for p in (PLUGIN / "skills").iterdir() if (p / "SKILL.md").is_file()])
    assert f"Skill {count} 本" in plugin_readme
