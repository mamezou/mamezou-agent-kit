"""observability-check.py の回帰検査。実行: python3 -m pytest plugins/docs-tools/tests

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
SKILL = PLUGIN / "skills" / "observability-design"
CHECK = SKILL / "scripts" / "observability-check.py"
SAMPLE = SKILL / "samples" / "web-service-sample.md"
TEMPLATE = SKILL / "templates" / "observability-design.md"
BAD = TESTS / "fixtures" / "observability-bad.md"
NG_LINE = re.compile(r"\[NG\] (?:[0-9]+行目: )?(.*)")


def load_module():
    spec = importlib.util.spec_from_file_location("observability_check", CHECK)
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
    path = tmp_path / "observability.md"
    path.write_text(text, encoding="utf-8")
    return run(path)


def sample_text():
    return SAMPLE.read_text(encoding="utf-8")


def replace_once(text, old, new):
    assert text.count(old) == 1, f"記入済みサンプルに「{old}」が1回だけあるはず"
    return text.replace(old, new, 1)


def sample_with(old, new):
    return replace_once(sample_text(), old, new)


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


def test_sample_passes():
    code, messages, output = run(SAMPLE)
    assert (code, messages) == (0, []), output
    assert output.splitlines()[-1] == "NG: 0件"


def test_sample_models_safe_operations_and_unambiguous_budget_use():
    """記入済みサンプルは、合成監視の副作用とエラーバジェット消耗の基準を誤解なく示す。"""
    text = sample_text()
    assert "販売対象外の専用在庫" in text
    assert "成功した予約は測定の記録後に自動で取消す" in text
    assert "売上と予約件数の集計から除き" in text
    assert "機能別の応答時間とエラー率の日次集計は監視基盤の長期保存領域に 400 日保持" in text
    assert "日次集計は監視基盤の長期保存領域に 400 日保持" in text
    assert "バーンレート (直近 7 日間の 5xx 応答率 ÷ 0.1%)" in text
    assert "測定期間の半分が経過するまでに、開始からの累計消耗" in text
    assert "| `booking-oncall-dashboard` |" in text
    assert "| `booking-oncall` |" not in text


def run_from_root(path):
    """README の実行例と同じ相対パスで (終了コード, 出力) を返す。"""
    result = subprocess.run(
        [sys.executable, str(CHECK.relative_to(ROOT)), str(path.relative_to(ROOT))],
        cwd=ROOT,
        capture_output=True, text=True, encoding="utf-8", timeout=60,
        env={**os.environ, "PYTHONIOENCODING": "utf-8"},
    )
    return result.returncode, result.stdout + result.stderr


def test_sample_and_bad_example_output_and_readme_commands():
    """サンプル・不良例の標準出力全文と、README に実行コマンド例が掲載されていることを確かめる。"""
    script = CHECK.relative_to(ROOT).as_posix()
    sample_rel = SAMPLE.relative_to(ROOT).as_posix()
    bad_rel = BAD.relative_to(ROOT).as_posix()
    code_ok, out_ok = run_from_root(SAMPLE)
    assert (code_ok, out_ok.splitlines()) == (0, [f"検査: {sample_rel}", "NG: 0件"])
    code_bad, out_bad = run_from_root(BAD)
    assert code_bad == 1, out_bad
    assert out_bad.splitlines() == [
        f"検査: {bad_rel}",
        "[NG] 必須の章「SLOとエラーバジェット」がありません",
        "[NG] 監視シグナルに種別「ログ」、「トレース」がありません。メトリクス、ログ、トレースをそれぞれ1行以上書く",
        "[NG] 3行目: 設計の前提の表に「サービス責任者」がありません",
        "[NG] 8行目: 最終更新日「2026年12月14日」が 2026-12-14 の形式 (YYYY-MM-DD) の実在する日付ではありません",
        "[NG] 12行目: テンプレートの書き方の説明 (行頭が「>」の引用) が残っています。消す。人の発言などを引用するときは、コードブロックに入れる",
        "[NG] 14行目: 対象サービスの表に「利用者への影響」がありません",
        "[NG] 24行目: 監視シグナル「SIG-001」の保持期間「400」に数値と単位 (例: 400 日、3 か月) がありません",
        "[NG] 25行目: 監視シグナル「SIG-002」の種別「metric」が「メトリクス」、「ログ」、「トレース」、「合成監視」のどれでもありません",
        "[NG] 31行目: 重大度「緊急」の「通知先」が未設定です (「未設定」)。重大度と通知先の表に実際に届く役割、チーム、チャット、呼び出しの名前を書く",
        "[NG] 38行目: アラート「AL-001」の条件に単位付きの数値 (例: 5%、800 ミリ秒、10 件) がありません",
        "[NG] 38行目: アラート「AL-001」の条件に評価期間 (例: 5 分間) または連続回数 (例: 連続 3 回) がありません",
        "[NG] 38行目: アラート「AL-001」の「通知先」が未設定です (「-」)。アラート設計の表に実際に届く役割、チーム、チャット、呼び出しの名前を書く",
        "[NG] 38行目: アラート「AL-001」の対応時間「すぐ」に数値と単位 (例: 5 分以内、1 営業日以内) がありません",
        "[NG] 39行目: アラート「AL-002」が監視シグナルの表に存在しない ID「SIG-999」を参照しています",
        "[NG] 39行目: アラート「AL-002」の重大度「最優先」が重大度と通知先の表にありません",
        "[NG] 45行目: ダッシュボード「`booking-oncall`」の更新間隔「5」に数値と単位 (例: 1 分、1 時間) がありません",
        "[NG] 45行目: ダッシュボード「`booking-oncall`」が存在しない ID「AL-003」を参照しています",
        "[NG] 47行目: 章「運用と見直し」に「変更時の確認:」の行がありません",
        "[NG] 49行目: 「設計の責任者」の中身がありません。同じ行か、次の箇条書きに書く",
        "[NG] 51行目: 「見直し頻度」に数値と単位 (例: 3 か月ごと) がありません",
        "[NG] 51行目: 未記入の印「TODO」が残っています",
        "[NG] 53行目: 未記入の印「<試験の方法>」が残っています",
        "NG: 22件",
    ]
    readme = PLUGIN_README.read_text(encoding="utf-8")
    assert f"python3 {script} \\\n  {sample_rel}\n" in readme
    assert f"python3 {script} \\\n  {bad_rel}\n" in readme


def test_template_has_structure_and_detects_unfilled_content():
    """テンプレートは章・表・見出し語がそろう。未記入の印と説明文の引用を出す。"""
    code, messages, output = run(TEMPLATE)
    assert code == 1, output
    assert not any(m.startswith("必須の章") for m in messages), output
    assert not any("の列を持つ表がありません" in m for m in messages), output
    assert not any("の行がありません" in m for m in messages), output
    assert not any("数値と単位" in m for m in messages), output
    assert any(m.startswith("未記入の印「<サービス名>」") for m in messages), output
    assert any(m.startswith("未記入の印「<条件。例は 5% 以上の状態が 5 分間続く>」") for m in messages), output
    assert any(m.startswith("テンプレートの書き方の説明 (行頭が「>」の引用) が残っています") for m in messages), output


def test_bad_example_fails():
    code, messages, output = run(BAD)
    assert code == 1, output
    expected = [
        "必須の章「SLOとエラーバジェット」がありません",
        "監視シグナルに種別「ログ」、「トレース」がありません。メトリクス、ログ、トレースをそれぞれ1行以上書く",
        "設計の前提の表に「サービス責任者」がありません",
        "最終更新日「2026年12月14日」が 2026-12-14 の形式 (YYYY-MM-DD) の実在する日付ではありません",
        "対象サービスの表に「利用者への影響」がありません",
        "テンプレートの書き方の説明 (行頭が「>」の引用) が残っています。消す。人の発言などを引用するときは、コードブロックに入れる",
        "監視シグナル「SIG-001」の保持期間「400」に数値と単位 (例: 400 日、3 か月) がありません",
        "監視シグナル「SIG-002」の種別「metric」が「メトリクス」、「ログ」、「トレース」、「合成監視」のどれでもありません",
        "重大度「緊急」の「通知先」が未設定です (「未設定」)。重大度と通知先の表に実際に届く役割、チーム、チャット、呼び出しの名前を書く",
        "アラート「AL-001」の条件に単位付きの数値 (例: 5%、800 ミリ秒、10 件) がありません",
        "アラート「AL-001」の条件に評価期間 (例: 5 分間) または連続回数 (例: 連続 3 回) がありません",
        "アラート「AL-001」の「通知先」が未設定です (「-」)。アラート設計の表に実際に届く役割、チーム、チャット、呼び出しの名前を書く",
        "アラート「AL-001」の対応時間「すぐ」に数値と単位 (例: 5 分以内、1 営業日以内) がありません",
        "アラート「AL-002」が監視シグナルの表に存在しない ID「SIG-999」を参照しています",
        "アラート「AL-002」の重大度「最優先」が重大度と通知先の表にありません",
        "ダッシュボード「`booking-oncall`」の更新間隔「5」に数値と単位 (例: 1 分、1 時間) がありません",
        "ダッシュボード「`booking-oncall`」が存在しない ID「AL-003」を参照しています",
        "章「運用と見直し」に「変更時の確認:」の行がありません",
        "「設計の責任者」の中身がありません。同じ行か、次の箇条書きに書く",
        "「見直し頻度」に数値と単位 (例: 3 か月ごと) がありません",
        "未記入の印「TODO」が残っています",
        "未記入の印「<試験の方法>」が残っています",
    ]
    assert sorted(messages) == sorted(expected), output


@pytest.mark.parametrize("name", [
    "対象サービス", "監視シグナル", "重大度と通知先", "アラート設計",
    "SLOとエラーバジェット", "ダッシュボード", "運用と見直し",
])
def test_missing_required_section_fails(tmp_path, name):
    code, messages, output = run_text(tmp_path, drop_section(sample_text(), name))
    assert code == 1, output
    assert f"必須の章「{name}」がありません" in messages, output


def test_empty_section_fails(tmp_path):
    code, messages, output = run_text(tmp_path, drop_section_body(sample_text(), "アラート設計"))
    assert code == 1, output
    assert "章「アラート設計」の中身がありません" in messages, output
    assert "章「アラート設計」に「アラートID」、「関連シグナル」、「監視対象」、「アラート条件」、「重大度」、「通知先」、「対応時間」の列を持つ表がありません" in messages, output


@pytest.mark.parametrize("old, new, expected", [
    pytest.param("| サービス責任者 | 宿泊予約サービスのサービス責任者 (役割) |\n", "",
                 "設計の前提の表に「サービス責任者」がありません", id="missing-service-owner"),
    pytest.param("| 最終更新日 | 2026-12-14 |", "| 最終更新日 | 2026-02-30 |",
                 "最終更新日「2026-02-30」が 2026-12-14 の形式 (YYYY-MM-DD) の実在する日付ではありません", id="impossible-date"),
    pytest.param("| 利用者への影響 | 検索や予約が使えないと利用者は宿を予約できず、宿泊施設は販売の機会を失う。応答が遅いと予約の途中で離脱し、重複した操作による取消や問い合わせが増える |",
                 "| 利用者への影響 |  |",
                 "対象サービスの表の「利用者への影響」が空です", id="empty-service-impact"),
    pytest.param("| シグナルID | 種別 | 対象 | 収集方法 | 保持期間 | 用途 |",
                 "| シグナルID | 種別 | 対象 | 収集方法 | 用途 |",
                 "章「監視シグナル」の表に必須の列「保持期間」がありません", id="missing-signal-column"),
    pytest.param("| SIG-001 | メトリクス | 公開 API の機能別 5xx 応答件数と全応答件数 | アプリケーションの監視エージェントが機能名を付けて 1 分間隔で送信 | 400 日 | SLO-001 の SLI、障害の検知 |",
                 "| SIG-001 | メトリクス | 公開 API の機能別 5xx 応答件数と全応答件数 | アプリケーションの監視エージェントが機能名を付けて 1 分間隔で送信 | 400 | SLO-001 の SLI、障害の検知 |",
                 "監視シグナル「SIG-001」の保持期間「400」に数値と単位 (例: 400 日、3 か月) がありません", id="retention-without-unit"),
    pytest.param("| SIG-001 | メトリクス |", "| SIG-001 | Metric |",
                 "監視シグナル「SIG-001」の種別「Metric」が「メトリクス」、「ログ」、「トレース」、「合成監視」のどれでもありません", id="wrong-signal-type"),
    pytest.param("| SIG-001 | メトリクス |", "| SIG-001 | メトリクス |\n| SIG-001 | メトリクス |",
                 "シグナルID「SIG-001」が重複しています", id="duplicate-signal-id"),
    pytest.param("| SIG-001 | メトリクス |", "| S-1 | メトリクス |",
                 "シグナルID「S-1」が SIG-[0-9]{3} の形式ではありません", id="malformed-signal-id"),
    pytest.param("| AL-001 | SIG-001 |", "| AL-001 | SIG-999 |",
                 "アラート「AL-001」が監視シグナルの表に存在しない ID「SIG-999」を参照しています", id="unknown-signal-ref"),
    pytest.param("5xx エラー率が 5% 以上の状態が 5 分間続く", "5xx エラー率が 5% 以上になる",
                 "アラート「AL-001」の条件に評価期間 (例: 5 分間) または連続回数 (例: 連続 3 回) がありません", id="alert-without-window"),
])
def test_broken_documents(tmp_path, old, new, expected):
    code, messages, output = run_text(tmp_path, sample_with(old, new))
    assert code == 1, output
    assert any(expected in m for m in messages), output


def test_alert_evaluation_window_alone_is_not_a_threshold(tmp_path):
    """「5 分間続く」だけでは、閾値の数値を書いたことにしない。"""
    text = sample_with("5xx エラー率が 5% 以上の状態が 5 分間続く", "エラー率が高い状態が 5 分間続く")
    code, messages, output = run_text(tmp_path, text)
    assert code == 1, output
    assert "アラート「AL-001」の条件に単位付きの数値 (例: 5%、800 ミリ秒、10 件) がありません" in messages, output


def test_sig_reference_with_extra_digit_is_rejected(tmp_path):
    old = "| AL-001 | SIG-001 |"
    new = "| AL-001 | SIG-0012、SIG-001 |"
    code, messages, output = run_text(tmp_path, sample_with(old, new))
    assert code == 1, output
    assert "アラート「AL-001」の「関連シグナル」の ID「SIG-0012」が SIG-001 の形式ではありません" in messages, output


def test_slo_signal_reference_with_extra_digit_is_rejected(tmp_path):
    old = "| SLO-001 | SIG-001 |"
    new = "| SLO-001 | SIG-0012、SIG-001 |"
    code, messages, output = run_text(tmp_path, sample_with(old, new))
    assert code == 1, output
    assert "SLO「SLO-001」の「関連シグナル」の ID「SIG-0012」が SIG-001 の形式ではありません" in messages, output


@pytest.mark.parametrize("bad_ref", ["SLO-0012", "AL-0012"])
def test_dashboard_reference_with_extra_digit_is_rejected(tmp_path, bad_ref):
    old = "| 5 分 | SLO-001、SLO-002、SLO-003 |"
    new = f"| 5 分 | {bad_ref}、SLO-002、SLO-003 |"
    code, messages, output = run_text(tmp_path, sample_with(old, new))
    assert code == 1, output
    assert f"ダッシュボード「`booking-service-overview`」の「関連SLO/アラート」の ID「{bad_ref}」が SLO-001 または AL-001 の形式ではありません" in messages, output


def test_alert_severity_must_be_defined(tmp_path):
    text = sample_with("| AL-001 | SIG-001 | 公開 API の 5xx エラー率 | 5xx エラー率が 5% 以上の状態が 5 分間続く | 緊急 |",
                       "| AL-001 | SIG-001 | 公開 API の 5xx エラー率 | 5xx エラー率が 5% 以上の状態が 5 分間続く | 最優先 |")
    code, messages, output = run_text(tmp_path, text)
    assert code == 1, output
    assert "アラート「AL-001」の重大度「最優先」が重大度と通知先の表にありません" in messages, output


@pytest.mark.parametrize("value", ["未定", "未設定", "なし", "-", "TBD", "別途検討"])
def test_alert_notification_unset_fails(tmp_path, value):
    old = "| AL-001 | SIG-001 | 公開 API の 5xx エラー率 | 5xx エラー率が 5% 以上の状態が 5 分間続く | 緊急 | 一次当番の呼び出し `booking-oncall` とチャット `booking-alert` | 5 分以内 |"
    new = f"| AL-001 | SIG-001 | 公開 API の 5xx エラー率 | 5xx エラー率が 5% 以上の状態が 5 分間続く | 緊急 | {value} | 5 分以内 |"
    code, messages, output = run_text(tmp_path, sample_with(old, new))
    assert code == 1, output
    assert any(m.startswith(f"アラート「AL-001」の「通知先」が未設定です (「{value}」)") for m in messages), output


@pytest.mark.parametrize("old, new, expected", [
    pytest.param("| 緊急 | すべてまたは大半の利用者が検索か予約を使えない。または予約データの消失のおそれがある | 5 分以内 |",
                 "| 緊急 | すべてまたは大半の利用者が検索か予約を使えない。または予約データの消失のおそれがある | すぐ |",
                 "重大度「緊急」の初動の目安「すぐ」に数値と単位 (例: 5 分以内、1 営業日以内) がありません", id="initial-response-without-unit"),
    pytest.param("| AL-001 | SIG-001 | 公開 API の 5xx エラー率 | 5xx エラー率が 5% 以上の状態が 5 分間続く | 緊急 | 一次当番の呼び出し `booking-oncall` とチャット `booking-alert` | 5 分以内 |",
                 "| AL-001 | SIG-001 | 公開 API の 5xx エラー率 | 5xx エラー率が 5% 以上の状態が 5 分間続く | 緊急 | 一次当番の呼び出し `booking-oncall` とチャット `booking-alert` | すぐ |",
                 "アラート「AL-001」の対応時間「すぐ」に数値と単位 (例: 5 分以内、1 営業日以内) がありません", id="response-without-unit"),
    pytest.param("99.9% 以上 | 30 日間 | 計画停止を除く全応答の 0.1%", "99.9% | 30 日間 | 計画停止を除く全応答の 0.1%",
                 "SLO「SLO-001」の目標値に比較の向き (以上、以内、未満など) がありません", id="slo-without-comparison"),
    pytest.param("99.9% 以上 | 30 日間 | 計画停止を除く全応答の 0.1%", "99.9% 以上 | 30 | 計画停止を除く全応答の 0.1%",
                 "SLO「SLO-001」の測定期間「30」に数値と単位 (例: 30 日間、28 日間) がありません", id="slo-period-without-unit"),
    pytest.param("計画停止を除く全応答の 0.1% (30 日間で目標 99.9% 以上に対し許容される 5xx 応答)", "43.2",
                 "SLO「SLO-001」のエラーバジェットに単位付きの数値 (例: 43.2 分、5%、10 回) がありません", id="budget-without-unit"),
    pytest.param("| SLO-001 | SIG-001 |", "| SLO-001 | SIG-999 |",
                 "SLO「SLO-001」が監視シグナルの表に存在しない ID「SIG-999」を参照しています", id="unknown-slo-signal"),
    pytest.param("| `booking-service-overview` | サービス責任者と運用責任者 | SLO の達成率、残りのエラーバジェット、測定期間ごとの消耗、件数の多いアラート | 5 分 |",
                 "| `booking-service-overview` | サービス責任者と運用責任者 | SLO の達成率、残りのエラーバジェット、測定期間ごとの消耗、件数の多いアラート | すぐ |",
                 "ダッシュボード「`booking-service-overview`」の更新間隔「すぐ」に数値と単位 (例: 1 分、1 時間) がありません", id="dashboard-interval-without-unit"),
    pytest.param("SLO-001、SLO-002、SLO-003 |\n| `booking-oncall-dashboard`", "SLO-001、SLO-002、SLO-099 |\n| `booking-oncall-dashboard`",
                 "ダッシュボード「`booking-service-overview`」が存在しない ID「SLO-099」を参照しています", id="dashboard-unknown-slo"),
])
def test_numeric_and_reference_violations(tmp_path, old, new, expected):
    code, messages, output = run_text(tmp_path, sample_with(old, new))
    assert code == 1, output
    assert expected in messages, output


def test_missing_log_signal_fails(tmp_path):
    row = "| SIG-004 | ログ | アプリケーションのエラーログとアクセスログ | 構造化ログをログ基盤へ転送し、重要度と機能名で集計 | 90 日 | 原因の切り分け、エラーの増加の検知 |\n"
    code, messages, output = run_text(tmp_path, sample_with(row, ""))
    assert code == 1, output
    assert "監視シグナルに種別「ログ」がありません。メトリクス、ログ、トレースをそれぞれ1行以上書く" in messages, output


@pytest.mark.parametrize("old, new, expected", [
    pytest.param("設計の責任者: 宿泊予約サービスの運用責任者。SLO の変更はサービス責任者と合意する。", "設計の責任者:",
                 "「設計の責任者」の中身がありません。同じ行か、次の箇条書きに書く", id="empty-design-owner"),
    pytest.param("見直し頻度: 3 か月ごと。", "見直し頻度: 定期的。",
                 "「見直し頻度」に数値と単位 (例: 3 か月ごと) がありません", id="review-frequency-without-unit"),
    pytest.param("変更時の確認: アラート、SLO、ダッシュボードを追加・停止・変更するときは、", "変更の確認: アラート、SLO、ダッシュボードを追加・停止・変更するときは、",
                 "章「運用と見直し」に「変更時の確認:」の行がありません", id="missing-change-label"),
])
def test_operations_label_violations(tmp_path, old, new, expected):
    code, messages, output = run_text(tmp_path, sample_with(old, new))
    assert code == 1, output
    assert expected in messages, output


@pytest.mark.parametrize("old, new, expected", [
    pytest.param("利用者が宿を検索し", "利用者が宿を検索し TODO",
                 "未記入の印「TODO」が残っています", id="todo"),
    pytest.param("利用者が宿を検索し", "利用者が宿を検索し <サービス名>",
                 "未記入の印「<サービス名>」が残っています", id="japanese-placeholder"),
    pytest.param("利用者が宿を検索し", "利用者が宿を検索し {{service-name}}",
                 "未記入の印「{{service-name}}」が残っています", id="brace-placeholder"),
    pytest.param("## 対象サービス\n", "## 対象サービス\n\n> 書き方の説明。\n",
                 "テンプレートの書き方の説明 (行頭が「>」の引用) が残っています", id="leftover-quote"),
])
def test_unfilled_marks_fail(tmp_path, old, new, expected):
    code, messages, output = run_text(tmp_path, sample_with(old, new))
    assert code == 1, output
    assert any(expected in m for m in messages), output


def test_placeholders_in_code_blocks_are_detected(tmp_path):
    text = sample_text() + "\n```sh\ncurl https://status.example.com/<service-name> # TODO\n```\n"
    code, messages, output = run_text(tmp_path, text)
    assert code == 1, output
    assert "未記入の印「TODO」が残っています" in messages, output
    assert "未記入の印「<service-name>」が残っています" in messages, output


@pytest.mark.parametrize("old, new", [
    pytest.param("## 対象サービス\n", "## 1. 対象サービス\n", id="numbered-heading"),
    pytest.param("設計の責任者: 宿泊予約サービスの運用責任者。", "設計の責任者：宿泊予約サービスの運用責任者。", id="fullwidth-colon"),
    pytest.param("## 対象サービス\n", "## 対象サービス\n\n復旧の判定は、エラー率 < 1% で、応答時間 > 3 秒の要求が 0 件の状態とする。\n", id="inequality-signs"),
    pytest.param("| SIG-001 | メトリクス | 公開 API の機能別 5xx 応答件数と全応答件数 |", "| SIG-001 | メトリクス | 公開 API の機能別 5xx 応答件数と全応答件数 (API \\| batch ではない) |", id="escaped-pipe"),
])
def test_allowed_variations(tmp_path, old, new):
    code, messages, output = run_text(tmp_path, sample_with(old, new))
    assert (code, messages) == (0, []), output


@pytest.mark.parametrize("condition", [
    "5xx エラー率が 5% 以上の状態が 5 分継続する",
    "5xx エラー率が 5% 以上の状態が 1 日間続く",
])
def test_alert_window_variations_allowed(tmp_path, condition):
    text = sample_with("5xx エラー率が 5% 以上の状態が 5 分間続く", condition)
    code, messages, output = run_text(tmp_path, text)
    assert (code, messages) == (0, []), output


@pytest.mark.parametrize("target, condition", [
    pytest.param("データベースのストレージ使用量", "使用容量が 500 GB 以上の状態が 10 分間続く", id="gb"),
    pytest.param("データベースのストレージ使用量", "使用容量が 500 MB 以上の状態が 10 分間続く", id="mb"),
    pytest.param("データベースの構成 VM 数", "構成 VM が 3 台以下の状態が 10 分間続く", id="host-count"),
])
def test_alert_unit_variations_allowed(tmp_path, target, condition):
    text = sample_with(
        "データベースの接続数と CPU 使用率",
        "データベースの接続数と CPU 使用率とストレージ使用量と構成 VM の台数",
    )
    old = "| AL-004 | SIG-003 | データベースの接続数 | 接続数が上限の 90% 以上の状態が 10 分間続く |"
    new = f"| AL-004 | SIG-003 | {target} | {condition} |"
    code, messages, output = run_text(tmp_path, replace_once(text, old, new))
    assert (code, messages) == (0, []), output


@pytest.mark.parametrize("spelling", ["3 ヵ月ごと", "3 カ月ごと"])
def test_month_spellings_allowed(tmp_path, spelling):
    text = sample_with("見直し頻度: 3 か月ごと。", f"見直し頻度: {spelling}。")
    code, messages, output = run_text(tmp_path, text)
    assert (code, messages) == (0, []), output


# ---- 分けた表 ----


def table_header(name):
    """記入済みサンプルの章の、表の見出しと区切りの2行を返す。"""
    section = re.search(section_pattern(name), sample_text(), flags=re.MULTILINE | re.DOTALL).group(0)
    lines = section.splitlines(keepends=True)
    start = next(i for i, line in enumerate(lines) if line.startswith("|"))
    return "".join(lines[start:start + 2])


def split_before(text, name, row_start):
    """row_start で始まる行の前で、章の表を2つに分ける。"""
    return replace_once(text, f"\n{row_start}", f"\n\n### 続き\n\n{table_header(name)}{row_start}")


SPLITS = [
    ("監視シグナル", "| SIG-004 |"),
    ("重大度と通知先", "| 中 |"),
    ("アラート設計", "| AL-004 |"),
    ("SLOとエラーバジェット", "| SLO-002 |"),
    ("ダッシュボード", "| `booking-oncall-dashboard` |"),
]


def all_split():
    text = sample_text()
    for name, row_start in SPLITS:
        text = split_before(text, name, row_start)
    return text


def test_split_tables_pass(tmp_path):
    """分けた表の行をつないで見るため、2つ目の表の ID への参照と、種別のそろいは違反にならない。"""
    code, messages, output = run_text(tmp_path, all_split())
    assert (code, messages) == (0, []), output


@pytest.mark.parametrize("old, new, expected", [
    pytest.param("| 90 日 |", "| 90 |", "監視シグナル「SIG-004」の保持期間「90」に数値と単位", id="signal"),
    pytest.param("| SIG-004 | ログ |", "| SIG-001 | ログ |", "シグナルID「SIG-001」が重複しています", id="duplicate-signal-id"),
    pytest.param("| 1 営業日以内 | チャット `booking-ops` | 翌営業日", "| 1 営業日以内 | 未定 | 翌営業日",
                 "重大度「中」の「通知先」が未設定です (「未定」)", id="severity"),
    pytest.param("接続数が上限の 90% 以上の状態が 10 分間続く", "接続数が多い", "アラート「AL-004」の条件に単位付きの数値", id="alert"),
    pytest.param("| AL-005 | SIG-004 |", "| AL-001 | SIG-004 |", "アラートID「AL-001」が重複しています", id="duplicate-alert-id"),
    pytest.param("| AL-005 | SIG-004 |", "| AL-005 | SIG-999 |", "アラート「AL-005」が監視シグナルの表に存在しない ID「SIG-999」", id="alert-ref"),
    pytest.param("| 95% 以上 |", "| 95 以上 |", "SLO「SLO-002」の目標値に単位付きの数値", id="slo"),
    pytest.param("| 1 時間 | SLO-001、", "| 1 時間 | SLO-099、", "ダッシュボード「`booking-error-budget`」が存在しない ID「SLO-099」", id="dashboard-ref"),
    pytest.param("| 運用チーム |", "|  |", "ダッシュボードの表の2行目で「利用者」が空です", id="empty-cell"),
])
def test_violations_in_second_table_are_reported(tmp_path, old, new, expected):
    code, messages, output = run_text(tmp_path, replace_once(all_split(), old, new))
    assert code == 1, output
    assert any(m.startswith(expected) for m in messages), output


def test_second_table_without_rows_fails(tmp_path):
    text = replace_once(sample_text(), "\nAL-001 と AL-006 は", f"\n{table_header('アラート設計')}\nAL-001 と AL-006 は")
    code, messages, output = run_text(tmp_path, text)
    assert (code, messages) == (1, ["アラート設計の表に行がありません"]), output


@pytest.mark.parametrize("cell, expected", [
    ("チャット `booking-ops`", []),
    ("未定", ["アラート設計の表の「通知先」が未設定です (「未定」)。アラート設計の表に実際に届く役割、チーム、チャット、呼び出しの名前を書く"]),
    ("", ["アラート設計の表の「通知先」が空です"]),
])
def test_auxiliary_table_checks_only_notification(tmp_path, cell, expected):
    """必須の列が欠けた表は補助の表とみなす。担当を見る cutover-check.py と同じく、通知先だけを見る。"""
    extra = f"\n| アラートID | 通知先 | 備考 |\n|---|---|---|\n| AL-001 | {cell} |  |\n"
    text = replace_once(sample_text(), "\nAL-001 と AL-006 は", f"{extra}\nAL-001 と AL-006 は")
    code, messages, output = run_text(tmp_path, text)
    assert (code, messages) == (1 if expected else 0, expected), output


# ---- 決まっていない値 ----


UNDECIDED = [
    "未定", "未定。", "(未定)", "（未定）", "**未定**", "未定（後日決定）", "未定 (調整中)", "未定。後日決める", "未定です",
    "現在調整中", "調整中", "検討中", "未確定", "不明", "要確認", "後日決定", "別途検討", "担当者未定", "通知先は未定",
    "担当チーム未定", "なし", "無し", "該当なし", "TBD", "ＴＢＤ", "N/A", "n/a", "-", "`-`", "－", "ー", "—", "−", "--", "…",
]


@pytest.mark.parametrize("value", UNDECIDED)
def test_undecided_values(value):
    module = load_module()
    assert module.undecided(value, module.NO_OWNER)
    assert module.undecided(value)


@pytest.mark.parametrize("value", [
    "", "一次当番。代理は未定", "- DB 担当", "未定義データの確認担当", "不明点の窓口チーム", "チャット `booking-ops`", "NAT 担当",
])
def test_assigned_owners_pass(value):
    module = load_module()
    assert not module.undecided(value, module.NO_OWNER)


@pytest.mark.parametrize("value", [
    "未定義の応答を除いた件数 ÷ すべての件数", "不明なエラーの件数 ÷ すべての件数", "未確定 (仮押さえ) の予約件数 ÷ すべての予約件数",
    "なし (週次の運用確認で扱う)", "なし。週次の運用確認で扱う", "NA リージョンの応答時間", "/healthz の応答時間",
])
def test_decided_values_pass(value):
    assert not load_module().undecided(value)


@pytest.mark.parametrize("value", ["未定。", "(未定)", "**未定**", "**未定**（後日決定）", "`-`", "未定（後日決定）", "担当者未定", "無し", "調整中", "なし。後日決める"])
@pytest.mark.parametrize("old, owner", [
    ("| 30 分以内 | チャット `booking-alert` | 30 分間応答", "重大度「高」"),
    ("| 高 | チャット `booking-alert` | 30 分以内 |\n| AL-005", "アラート「AL-004」"),
])
def test_undecided_notification_fails(tmp_path, old, owner, value):
    code, messages, output = run_text(tmp_path, sample_with(old, old.replace("チャット `booking-alert`", value)))
    assert code == 1, output
    assert len(messages) == 1 and messages[0].startswith(f"{owner}の「通知先」が未設定です (「{value}」)"), output


@pytest.mark.parametrize("value", ["未定", "未定（後日決定）", "**未定**", "調整中", "-"])
@pytest.mark.parametrize("pattern, expected", [
    pytest.param(r"(?<=^\| サービス責任者 \| )[^|]+(?= \|$)", "設計の前提の表の「サービス責任者」が未設定です", id="service-owner"),
    pytest.param(r"(?<=^\| 運用責任者 \| )[^|]+(?= \|$)", "設計の前提の表の「運用責任者」が未設定です", id="operation-owner"),
    pytest.param(r"(?<=`booking-ops` \| )翌営業日[^|]+(?= \|$)", "重大度と通知先の表の3行目で「エスカレーション」が未設定です", id="escalation"),
    pytest.param(r"(?<=予約確定、参照、取消 \| )[^|]+(?= \| 99\.9%)", "SLOとエラーバジェットの表の1行目で「SLI」が未設定です", id="sli"),
    pytest.param(r"(?<= \| )直近 7 日間のバーンレート \(直近 7 日間の 5xx[^|]+(?= \|$)",
                 "SLOとエラーバジェットの表の1行目で「消耗時の対応」が未設定です", id="budget-action"),
    pytest.param(r"(?<= \| )90 日(?= \| )", "監視シグナルの表の4行目で「保持期間」が未設定です", id="retention"),
    pytest.param(r"(?<=^設計の責任者: ).+$", "「設計の責任者」が未設定です", id="design-owner"),
    pytest.param(r"(?<=^通知経路の試験: ).+$", "「通知経路の試験」が未設定です", id="notification-test"),
])
def test_undecided_required_fields_fail(tmp_path, pattern, expected, value):
    text, count = re.subn(pattern, lambda _: value, sample_text(), flags=re.MULTILINE)
    assert count == 1
    code, messages, output = run_text(tmp_path, text)
    assert (code, messages) == (1, [f"{expected} (「{value}」)"]), output


def test_undecided_label_in_list_fails(tmp_path):
    text, count = re.subn(r"^通知経路の試験: .+$", "通知経路の試験:\n\n- 未定", sample_text(), flags=re.MULTILINE)
    assert count == 1
    code, messages, output = run_text(tmp_path, text)
    assert (code, messages) == (1, ["「通知経路の試験」が未設定です (「未定」)"]), output


# ---- アラート条件の書き方 ----


NO_THRESHOLD = "アラート「AL-001」の条件に単位付きの数値 (例: 5%、800 ミリ秒、10 件) がありません"
NO_WINDOW = "アラート「AL-001」の条件に評価期間 (例: 5 分間) または連続回数 (例: 連続 3 回) がありません"


@pytest.mark.parametrize("condition, expected", [
    # 単位
    ("直近 1 時間のバーンレートが 14.4 倍以上の状態が 5 分間続く", []),
    ("使用量が 2 TB 以上の状態が 10 分間続く", []),
    ("使用量が 500 GiB 以上の状態が 10 分間続く", []),
    ("使用量が 1.5TiB 以上の状態が 10 分間続く", []),
    ("応答時間が 3 s を超える状態が 5 分間続く", []),
    ("未処理のメッセージが 100 個以上の状態が 5 分間続く", []),
    # 式の閾値
    ("`error_rate > 0.01` が 5 分間続く", []),
    ("`sum(rate(errors[5m])) / sum(rate(requests[5m])) >= 0.05` が 5 分以上続く", []),
    ("`error_rate > (14.4 * 0.001)` が 5 分間続く", []),
    ("`up == 0` が 5 分間続く", []),
    ("`error_rate > 0.01` (for: 5m)", []),
    ("エラー率 > 0.01 の状態が 5 分間続く", []),
    ("エラー率 > 5 の状態が 5 分間続く", [NO_THRESHOLD]),
    ("`error_rate` が高い状態が 5 分間続く", [NO_THRESHOLD]),
    # 評価期間
    ("エラー率が 5% 以上の状態が 5 分以上続く", []),
    ("エラー率が 5% 以上の状態が 10 分続く", []),
    ("エラー率が 5% 以上の状態が 5 分以上継続する", []),
    ("直近 5 分のエラー率が 5% 以上", []),
    ("エラー率が高い状態が 5 分以上続く", [NO_THRESHOLD]),
    ("直近 5 分のエラー率が高い", [NO_THRESHOLD]),
    # 収集の間隔は、評価期間でも閾値でもない
    ("5 分間隔で収集したエラー率が 5% 以上", [NO_WINDOW]),
    ("1 時間間隔で収集したエラー率が 5% 以上", [NO_WINDOW]),
    ("5 分間隔で収集したエラー率が高い", [NO_THRESHOLD, NO_WINDOW]),
    ("5 分間隔で収集したエラー率が高い状態が 10 分間続く", [NO_THRESHOLD]),
    ("5 分間隔で収集したエラー率が 5% 以上の状態が 10 分間続く", []),
    # 連続回数と N 回中 M 回
    ("エラー率が 5% 以上の状態が 3 回連続", []),
    ("合成監視が 3 回連続で失敗する", []),
    ("合成監視が 3 回続けて失敗する", []),
    ("エラー率が 5% 以上の状態が 5 データポイント中 3 回", []),
    ("エラー率が 5% 以上の状態が 5 データポイント中 3 データポイント", []),
    ("エラー率が 5% 以上 (3/5 データポイント)", []),
    ("5 分内の 3 データポイントでエラー率が 5% 以上", []),
    ("合成監視が 5 回中 3 回失敗する", []),
    ("合成監視が 3 回失敗する", [NO_WINDOW]),
])
def test_alert_condition_forms(tmp_path, condition, expected):
    text = sample_with("5xx エラー率が 5% 以上の状態が 5 分間続く", condition)
    code, messages, output = run_text(tmp_path, text)
    assert (code, sorted(messages)) == (1 if expected else 0, sorted(expected)), output


def test_missing_file_returns_2(tmp_path):
    result = subprocess.run(
        [sys.executable, str(CHECK), str(tmp_path / "missing.md")],
        capture_output=True, text=True, encoding="utf-8", timeout=60,
    )
    assert result.returncode == 2
    assert "設計書を読めません" in result.stderr


def test_skill_is_discoverable_from_readmes_and_manifests():
    plugin_readme = PLUGIN_README.read_text(encoding="utf-8")
    root_readme = ROOT_README.read_text(encoding="utf-8")
    plugin_manifest = json.loads((PLUGIN / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))
    marketplace = json.loads((ROOT / ".claude-plugin" / "marketplace.json").read_text(encoding="utf-8"))
    docs_entry = next(p for p in marketplace["plugins"] if p["name"] == "docs-tools")

    assert "`skills/observability-design/SKILL.md`" in plugin_readme
    assert "observability-design" in root_readme
    assert "observability-design" in plugin_manifest["description"]
    assert "observability-design" in docs_entry["description"]
    assert {"observability", "slo", "monitoring"}.issubset(set(plugin_manifest["keywords"]))
    assert sum(1 for p in (PLUGIN / "skills").iterdir() if p.name == "observability-design") == 1
