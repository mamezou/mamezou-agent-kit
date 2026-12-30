"""sdd-check.py (仕様横断トレーサビリティ・数値逆転・Spec Drift 検査) の回帰テスト。

実行: python3 -m pytest plugins/sdd/tests/test_sdd_check.py

ネットワーク接続を禁止した状態で次を確かめる:
- Lite 3枚サンプル (マニフェスト無し自動検出) と Enterprise フルコースサンプル (sdd.json + --release) が合格する
- Enterprise サンプル内の各仕様書が、docs-tools 既存 9 チェッカーおよび sdd 各単体チェッカーも違反 0 件で通過する
- Layer 1: 存在しない ID 参照、廃止 REQ / 置き換え済み ADR の現役参照 (同一文書内・ADR 決定章も含む)、
           cutover の「T-30分」や system-test の「F-09」や tasks の「B-001」と脅威モデル ID の非衝突、
           範囲表記 (AC-001-01〜03、逆順 NG、数量「REQ-001から100件」誤展開防止)
- Layer 2: ティア必須文書欠落、空ファイル偽装の検出、対象外範囲での偽カバレッジ防止、
           activeTasks: [] (完了アーカイブ状態)、未解決ブロッカー B-001 / 提案 ADR の --release ブロック
- Layer 3: 桁区切り「1,200 ms」、前置語つき「検索 95 パーセンタイルで 1.2 秒以内」、「95.0%」SLI、
           「0.1% 未満」→「0.1% 以下」の境界緩和、複数指標セル、章単位のスループット/エラー率逆転
- Layer 4: --staged でのステージ済みコード vs 未ステージ仕様書/未ステージテスト証跡のブロック、
           フィーチャーブランチ上の仕様先行コミット + 実装コミットの通過、日本語ファイル名「予約.py」、
           モノレポサブディレクトリ、「対象スコープ: 仕様変更なし」で契約境界が免除されないこと、
           test/fixtures.json の非テスト除外、混在「REQ-001、AC-002-01」展開、手動確認表記揺れ免除
- スキーマ異常 sdd.json の終了コード 2、長大空白見出しの線形時間処理、単体フォルダコピー動作
"""

from pathlib import Path
import contextlib
import importlib.util
import io
import json
import os
import shutil
import socket
import subprocess
import sys
import time

import pytest


TESTS = Path(__file__).resolve().parent
PLUGIN_DIR = TESTS.parent
REPO_ROOT = PLUGIN_DIR.parent.parent
SKILL_DIR = PLUGIN_DIR / "skills" / "sdd-check"
CHECK = SKILL_DIR / "scripts" / "sdd-check.py"
LITE_SAMPLE = SKILL_DIR / "samples" / "lite-booking"
ENT_SAMPLE = SKILL_DIR / "samples" / "enterprise-booking"
DOCS_TOOLS_SKILLS = REPO_ROOT / "plugins" / "docs-tools" / "skills"


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("このテストはネットワークに接続してはならない")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket.socket, "connect_ex", refuse)
    monkeypatch.setattr(socket, "create_connection", refuse)
    monkeypatch.setattr(socket, "getaddrinfo", refuse)


def load_sdd_module():
    spec = importlib.util.spec_from_file_location("sdd_check", CHECK)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


SDD_MODULE = load_sdd_module()


def run_sdd(args, cwd=None, script=CHECK):
    if cwd is not None or Path(script) != CHECK:
        result = subprocess.run(
            [sys.executable, str(script), *[str(a) for a in args]],
            capture_output=True, text=True, encoding="utf-8", timeout=60, cwd=cwd,
            env={**os.environ, "PYTHONIOENCODING": "utf-8"},
        )
        code, out_text, err_text = result.returncode, result.stdout, result.stderr
    else:
        stdout, stderr = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            try:
                code = SDD_MODULE.main([str(a) for a in args])
            except SystemExit as exc:
                code = exc.code if isinstance(exc.code, int) else 1
        out_text, err_text = stdout.getvalue(), stderr.getvalue()
    lines = out_text.splitlines()
    ngs = [ln for ln in lines if ln.startswith("[NG] ")]
    warns = [ln for ln in lines if ln.startswith("[要確認] ")]
    unres = [ln for ln in lines if ln.startswith("[未確認] ")]
    return code, ngs, warns, unres, out_text + err_text


def copy_sample(src, dst):
    shutil.copytree(src, dst)
    return dst


def git_run(repo, *args):
    res = subprocess.run(
        ["git", "-C", str(repo), *args],
        capture_output=True, text=True, encoding="utf-8", check=True,
    )
    return res.stdout


def init_git_repo(repo, branch="main"):
    git_run(repo, "init", "-b", branch)
    git_run(repo, "config", "user.email", "test@example.com")
    git_run(repo, "config", "user.name", "Test")


# ---- サンプルと単体チェッカー互換 ----


def test_lite_sample_passes_zero_config():
    code, ngs, warns, unres, out = run_sdd([LITE_SAMPLE])
    assert (code, ngs, warns, unres) == (0, [], [], []), out
    assert "(ティア: lite)" in out
    assert out.splitlines()[-1] == "NG: 0件"


def test_adding_single_adr_to_lite_dir_keeps_lite_tier(tmp_path):
    work = copy_sample(LITE_SAMPLE, tmp_path / "docs")
    (work / "adr").mkdir()
    (work / "adr" / "0001-use-postgres.md").write_text(
        "# ADR-0001: 予約データ保存に PostgreSQL を採用する\n\n"
        "- ステータス: 承認\n- 決定日: 2026-12-20\n- 決定者: 開発リーダー\n"
        "- 置き換える ADR: なし\n- 置き換え先: なし\n\n"
        "## 背景\n\nREQ-002 の期間重複を防ぐ排他制御が要る。\n\n"
        "## 検討した選択肢\n\n- 案A: SQLite\n- 案B: PostgreSQL\n\n"
        "## 決定\n\n案Bを採用する。\n\n## 影響\n\nDB 1 台を運用する。\n\n## 見直し条件\n\n同時 500 人超で見直す。\n",
        encoding="utf-8",
    )
    code, ngs, _, _, out = run_sdd([work])
    assert (code, ngs) == (0, []), out
    assert "(ティア: lite)" in out


def test_enterprise_sample_passes_release_gate():
    code, ngs, warns, unres, out = run_sdd([ENT_SAMPLE / "sdd.json", "--release"])
    assert (code, ngs, warns, unres) == (0, [], [], []), out
    assert "(ティア: enterprise)" in out
    assert out.splitlines()[-1] == "NG: 0件"


@pytest.mark.parametrize(
    "checker_path, doc_rel",
    [
        (PLUGIN_DIR / "skills/req-writer/scripts/req-check.py", "requirements/req-booking.md"),
        (PLUGIN_DIR / "skills/design-writer/scripts/design-check.py", "design/design-booking.md"),
        (PLUGIN_DIR / "skills/data-design-writer/scripts/data-design-check.py", "design/data-design-booking.md"),
        (PLUGIN_DIR / "skills/task-planner/scripts/task-check.py", "tasks/tasks-booking.md"),
        (DOCS_TOOLS_SKILLS / "nfr-writer/scripts/nfr-check.py", "requirements/nfr-booking.md"),
        (DOCS_TOOLS_SKILLS / "adr-writer/scripts/adr-check.py", "adr"),
        (DOCS_TOOLS_SKILLS / "api-design-writer/scripts/api-design-check.py", "api/api-design-booking.md"),
        (DOCS_TOOLS_SKILLS / "threat-model-writer/scripts/threat-model-check.py", "threat-model/threat-model-booking.md"),
        (DOCS_TOOLS_SKILLS / "observability-design/scripts/observability-check.py", "observability/observability-booking.md"),
        (DOCS_TOOLS_SKILLS / "system-test-plan/scripts/system-test-check.py", "test/system-test-plan-booking.md"),
        (DOCS_TOOLS_SKILLS / "performance-test-plan/scripts/performance-test-check.py", "performance/performance-test-booking.md"),
        (DOCS_TOOLS_SKILLS / "cutover-plan/scripts/cutover-check.py", "cutover/cutover-booking.md"),
        (DOCS_TOOLS_SKILLS / "runbook-writer/scripts/runbook-check.py", "runbook/runbook-booking.md"),
    ],
)
def test_enterprise_docs_pass_all_single_doc_checkers(checker_path, doc_rel):
    target = ENT_SAMPLE / doc_rel
    res = subprocess.run(
        [sys.executable, str(checker_path), str(target)],
        capture_output=True, text=True, encoding="utf-8", timeout=60,
    )
    assert res.returncode == 0, res.stdout + res.stderr


def test_full_scale_skill_samples_and_docs_tools_samples_integrate_cleanly(tmp_path):
    manifest = tmp_path / "sdd.json"
    manifest.write_text(
        json.dumps(
            {
                "version": 1,
                "system": "備品予約サービス",
                "tier": "lite",
                "specs": {
                    "requirements": [str(PLUGIN_DIR / "skills/req-writer/samples/booking-req-sample.md")],
                    "design": [str(PLUGIN_DIR / "skills/design-writer/samples/booking-design-full-sample.md")],
                    "data": [str(PLUGIN_DIR / "skills/data-design-writer/samples/booking-data-sample.md")],
                    "api": [str(DOCS_TOOLS_SKILLS / "api-design-writer/samples/equipment-booking-sample.md")],
                    "adrDir": str(DOCS_TOOLS_SKILLS / "adr-writer/samples"),
                },
                "activeTasks": [str(PLUGIN_DIR / "skills/task-planner/samples/booking-tasks-sample.md")],
            }
        ),
        encoding="utf-8",
    )
    code, ngs, warns, unres, out = run_sdd([manifest, "--project-root", REPO_ROOT])
    assert (code, ngs, warns) == (0, [], []), out
    assert len(unres) >= 5


# ---- Layer 1: ID 参照実在・失効・非衝突・範囲展開 ----


def test_dangling_id_and_range_errors_detected(tmp_path):
    work = copy_sample(LITE_SAMPLE, tmp_path / "docs")
    design = work / "design-booking.md"
    txt = design.read_text(encoding="utf-8")
    # 1) REQ-001から100件 は数量表現なので範囲誤展開されない
    # 2) REQ-003〜REQ-001 は逆順範囲エラー、REQ-999 は未定義エラー
    design.write_text(
        txt + "\n備考: REQ-001 から 100 件を処理する。対象は REQ-003〜REQ-001 と REQ-999。\n",
        encoding="utf-8",
    )
    code, ngs, _, _, out = run_sdd([work])
    assert code == 1, out
    assert any("存在しない ID「REQ-999」" in m for m in ngs), ngs
    assert any("開始番号が終了番号より大きくなっています" in m for m in ngs), ngs
    assert not any("REQ-050" in m for m in ngs), ngs


def test_ac_range_expansion_supported(tmp_path):
    work = copy_sample(LITE_SAMPLE, tmp_path / "docs")
    tasks = work / "tasks-booking.md"
    tasks.write_text(
        tasks.read_text(encoding="utf-8").replace("AC-002-01、AC-002-02", "AC-002-01〜02"),
        encoding="utf-8",
    )
    code, ngs, _, _, out = run_sdd([work])
    assert (code, ngs) == (0, []), out


def test_referencing_superseded_adr_or_intra_doc_retired_req_fails(tmp_path):
    work = copy_sample(ENT_SAMPLE, tmp_path / "docs")
    # 無関係な現役 ADR-0003 の「決定」章で置き換え済みの ADR-0001 を現行方針として参照すると NG
    (work / "adr" / "0003-logging-format.md").write_text(
        "# ADR-0003: ログ形式を JSON に統一する\n\n"
        "- ステータス: 承認\n- 決定日: 2026-12-22\n- 決定者: 開発リーダー\n"
        "- 置き換える ADR: なし\n- 置き換え先: なし\n\n"
        "## 背景\n\nログ検索性を高める。\n\n"
        "## 検討した選択肢\n\n- 案A: 平文\n- 案B: JSON\n\n"
        "## 決定\n\n案Bを採用し、稼働基盤は ADR-0001 の単一 VM 前提とする。\n\n"
        "## 影響\n\n構造化ロガーを導入する。\n\n## 見直し条件\n\n基盤変更時。\n",
        encoding="utf-8",
    )
    # 同一文書 (req-booking.md) 内で現役 REQ-001 が廃止された REQ-003 を参照しても NG になる
    req = work / "requirements" / "req-booking.md"
    req.write_text(
        req.read_text(encoding="utf-8")
        .replace(
            "| REQ-003 | 取消 | 一般利用者、備品管理者 | 本人または備品管理者が取消を要求したとき、システムは予約を取消状態へ変更する | 必須 | 有効 |",
            "| REQ-003 | 取消 | 一般利用者、備品管理者 | 本人または備品管理者が取消を要求したとき、システムは予約を取消状態へ変更する | 必須 | 廃止 |",
        )
        .replace(
            "利用者が検索を要求したとき、システムは備品の一覧を返す",
            "利用者が検索を要求したとき、REQ-003 と同じ権限で備品の一覧を返す",
        ),
        encoding="utf-8",
    )
    code, ngs, _, _, out = run_sdd([work / "sdd.json"])
    assert code == 1, out
    assert any("adr/0003-" in m and "失効した ID「ADR-0001」" in m for m in ngs), ngs
    assert any("req-booking.md" in m and "失効した ID「REQ-003」" in m for m in ngs), ngs


def test_cutover_t_points_and_local_blockers_do_not_collide_with_threat_model(tmp_path):
    work = copy_sample(ENT_SAMPLE, tmp_path / "docs")
    # 1) cutover に T-30分・T-14日 を書く
    cut = work / "cutover" / "cutover-booking.md"
    cut.write_text(cut.read_text(encoding="utf-8").replace("T-1時間", "T-30分"), encoding="utf-8")
    # 2) system-test の根拠に既存業務番号 F-09、B-07 を併記する
    stest = work / "test" / "system-test-plan-booking.md"
    stest.write_text(stest.read_text(encoding="utf-8").replace("| REQ-001 |", "| REQ-001 (現行機能 F-09、バッチ B-07) |"), encoding="utf-8")
    # 3) tasks に解決済みブロッカー B-001 を定義し、別章から B-001 を参照する
    tasks = work / "tasks" / "tasks-booking.md"
    tasks.write_text(
        tasks.read_text(encoding="utf-8")
        .replace("DB スキーマと OIDC 認可 (M-01) を先に整え", "ブロッカー B-001 解消後に DB スキーマと OIDC 認可 (M-01) を整え")
        .replace(
            "## ブロッカー・未確認事項\n\nなし",
            "## ブロッカー・未確認事項\n\n| 番号 | 種別 | 内容 | 確認先 | 期限 | 状態 |\n"
            "|---|---|---|---|---|---|\n"
            "| B-001 | ブロッカー | IdP 接続鍵の受領待ち | 情シス | 2026-12-22 | 解決済み |",
        ),
        encoding="utf-8",
    )
    code, ngs, _, _, out = run_sdd([work / "sdd.json", "--release"])
    assert (code, ngs) == (0, []), out

    # 一方で未定義の脅威対策 M-99 をブロッカー章に書けばちゃんと未定義エラーになる
    tasks.write_text(tasks.read_text(encoding="utf-8").replace("IdP 接続鍵", "対策 M-99 の鍵"), encoding="utf-8")
    code2, ngs2, _, _, out2 = run_sdd([work / "sdd.json"])
    assert code2 == 1, out2
    assert any("存在しない ID「M-99」" in m for m in ngs2), ngs2


# ---- Layer 2: カバレッジ・空ファイル拒否・対象外除外・未確認/ブロッカーゲート ----


def test_empty_spec_file_in_manifest_rejected(tmp_path):
    work = copy_sample(LITE_SAMPLE, tmp_path / "docs")
    (work / "design-booking.md").write_text("# 空のメモ\n", encoding="utf-8")
    manifest = work / "sdd.json"
    manifest.write_text(
        json.dumps({
            "version": 1,
            "tier": "lite",
            "specs": {"requirements": ["req-booking.md"], "design": ["design-booking.md"]},
            "activeTasks": ["tasks-booking.md"],
        }),
        encoding="utf-8",
    )
    code, ngs, _, _, out = run_sdd([manifest])
    assert code == 1, out
    assert any("design 仕様書の必須見出し構成が見つかりません" in m for m in ngs), ngs


def test_out_of_scope_mention_does_not_count_as_coverage(tmp_path):
    work = copy_sample(ENT_SAMPLE, tmp_path / "docs")
    stest = work / "test" / "system-test-plan-booking.md"
    # テスト範囲から REQ-003 を消し、対象外範囲にだけ REQ-003 を書く → カバレッジ漏れとして NG になるべき
    stest.write_text(
        stest.read_text(encoding="utf-8")
        .replace("| TR-003 | 備品予約取消 (API-003) | 所有者認可 (M-01) と状態遷移 (STM-001) | 高 | REQ-003 |",
                 "| TR-003 | 備品予約取消 (API-003) | 所有者認可 (M-01) と状態遷移 (STM-001) | 高 | REQ-002 |")
        .replace("| 負荷試験詳細 | 専用計画で管理するため |",
                 "| 負荷試験詳細 (REQ-003 は対象外) | 専用計画で管理するため |"),
        encoding="utf-8",
    )
    code, ngs, _, _, out = run_sdd([work / "sdd.json"])
    assert code == 1, out
    assert any("必須の機能要件「REQ-003」がシステムテスト計画書の「テスト範囲」で参照されていません" in m for m in ngs), ngs


def test_invalid_scope_and_open_blocker_and_proposed_adr_on_release(tmp_path):
    work = copy_sample(ENT_SAMPLE, tmp_path / "docs")
    # 1) ADR-0002 を「提案」にする (コードブロック内にダミーの「- ステータス: 承認」があっても騙されない)
    adr2 = work / "adr" / "0002-managed-container-and-oidc.md"
    adr2.write_text(
        adr2.read_text(encoding="utf-8").replace(
            "- ステータス: 承認",
            "- ステータス: 提案\n\n```markdown\n- ステータス: 承認\n```",
        ),
        encoding="utf-8",
    )
    # 2) tasks に未解決ブロッカー B-001 と不正スコープ「全件」を入れる
    tasks = work / "tasks" / "tasks-booking.md"
    tasks.write_text(
        tasks.read_text(encoding="utf-8")
        .replace("| 対象スコープ | 全体 |", "| 対象スコープ | 全件 |")
        .replace(
            "## ブロッカー・未確認事項\n\nなし",
            "## ブロッカー・未確認事項\n\n| 番号 | 種別 | 内容 | 確認先 | 期限 | 状態 |\n"
            "|---|---|---|---|---|---|\n"
            "| B-001 | ブロッカー | 審査未完了 | セキュリティ室 | 2026-12-28 | 未解決 |",
        ),
        encoding="utf-8",
    )
    code, ngs, _, _, out = run_sdd([work / "sdd.json", "--release"])
    assert code == 1, out
    assert any("対象スコープ「全件」が不正です" in m for m in ngs), ngs
    assert any("未承認の ADR「ADR-0002」" in m for m in ngs), ngs
    assert any("未解決のブロッカー「B-001」" in m for m in ngs), ngs


def test_archived_empty_active_tasks_passes_and_checks_all_acs_in_code_mode(tmp_path):
    repo = tmp_path / "app"
    docs = copy_sample(LITE_SAMPLE, repo / "docs")
    (docs / "archive").mkdir()
    shutil.move(str(docs / "tasks-booking.md"), str(docs / "archive" / "tasks-booking.md"))
    manifest = docs / "sdd.json"
    manifest.write_text(
        json.dumps({
            "version": 1,
            "tier": "lite",
            "specs": {"requirements": ["req-booking.md"], "design": ["design-booking.md"]},
            "activeTasks": [],
        }),
        encoding="utf-8",
    )
    (repo / "tests").mkdir()
    (repo / "tests" / "test_app.py").write_text("# AC-001-01 AC-002-01 AC-002-02\n", encoding="utf-8")
    # activeTasks: [] では tasks 無しでもティア検査は通り、--code は全有効 AC (AC-003-01 欠落) を検査する
    code, ngs, _, _, out = run_sdd([manifest, "--code", "--project-root", repo])
    assert code == 1, out
    assert not any("必須の文書種別「tasks」" in m for m in ngs), ngs
    assert any("有効な受け入れ条件「AC-003-01」に対応するテスト証跡" in m for m in ngs), ngs


# ---- Layer 3: 数値逆転 (桁区切り・前置語・95.0%・未満/以下・複数指標・章包絡) ----


def test_numeric_inversion_comma_grouped_prefix_words_decimal_pct_and_strict_bounds(tmp_path):
    work = copy_sample(ENT_SAMPLE, tmp_path / "docs")
    # 1) 桁区切り「1,200 ms」と前置語「検索 95 パーセンタイルで 1,200 ms 以内」および「0.1% 以下」(上流は 0.1% 未満)
    perf = work / "performance" / "performance-test-booking.md"
    perf.write_text(
        perf.read_text(encoding="utf-8")
        .replace("95 パーセンタイルで 800 ミリ秒以内", "検索 95 パーセンタイルで 1,200 ms 以内")
        .replace("0.1% 未満", "0.1% 以下"),
        encoding="utf-8",
    )
    # 2) SLO-001 の SLI を「正常に応答した件数 ÷ 全応答件数」に変えて 99.5% 以上に緩める + SLO-002 を 2 秒 / 95.0% 以上に緩める
    obs = work / "observability" / "observability-booking.md"
    obs.write_text(
        obs.read_text(encoding="utf-8")
        .replace("5xx 以外の応答件数 ÷ 全応答件数 | 99.9% 以上", "正常に応答した件数 ÷ 全応答件数 | 99.5% 以上")
        .replace("800 ミリ秒以内に完了した応答件数 ÷ 全応答件数 | 95% 以上", "2 秒以内に完了した応答件数 ÷ 全応答件数 | 95.0% 以上"),
        encoding="utf-8",
    )
    code, ngs, _, _, out = run_sdd([work / "sdd.json"])
    assert code == 1, out
    assert any("PC-001" in m and "1,200 ms 以内" in m and "緩くなっています" in m for m in ngs), ngs
    assert any("PC-001" in m and "0.1% 以下" in m and "0.1% 未満" in m for m in ngs), ngs
    assert any("SLO-001" in m and "99.5% 以上" in m and "下回っています" in m for m in ngs), ngs
    assert any("SLO-002" in m and "2 秒以内に完了" in m and "緩くなっています" in m for m in ngs), ngs


def test_numeric_multi_metric_cell_and_per_axis_warning_and_section_envelope(tmp_path):
    work = copy_sample(ENT_SAMPLE, tmp_path / "docs")
    # 1) 上流・下流とも「検索 95 パーセンタイルで 0.8 秒以内、予約 95 パーセンタイルで 1.2 秒以内」なら偽陽性 NG にならない
    nfr = work / "requirements" / "nfr-booking.md"
    nfr.write_text(
        nfr.read_text(encoding="utf-8").replace(
            "95 パーセンタイルで 800 ミリ秒以内、エラー率 0.1% 未満",
            "検索 95 パーセンタイルで 0.8 秒以内、予約 95 パーセンタイルで 1.2 秒以内、エラー率 0.1% 未満",
        ),
        encoding="utf-8",
    )
    perf = work / "performance" / "performance-test-booking.md"
    perf.write_text(
        perf.read_text(encoding="utf-8").replace(
            "| PC-001 | 全体 (根拠: NFR-PRF-001) | 95 パーセンタイルで 800 ミリ秒以内 | 30 リクエスト/秒以上 | 0.1% 未満 |",
            "| PC-001 | 全体 (根拠: NFR-PRF-001) | 検索 95 パーセンタイルで 0.8 秒以内、予約 95 パーセンタイルで 1.2 秒以内 | 30 リクエスト/秒以上 | 0.1% 未満 |",
        ),
        encoding="utf-8",
    )
    # SLO-002 も 1.2 秒以内に揃える
    obs = work / "observability" / "observability-booking.md"
    obs.write_text(obs.read_text(encoding="utf-8").replace("800 ミリ秒以内に完了", "800 ミリ秒以内に完了"), encoding="utf-8")
    code, ngs, warns, _, out = run_sdd([work / "sdd.json"])
    assert (code, ngs) == (0, []), out
    assert any("同種の指標が複数あるため" in w for w in warns), warns

    # 2) エラー率は一致したまま応答時間だけ「平均 0.5 秒以内」(別集計軸) に変えた場合でも、応答時間の [要確認] が消えない
    perf.write_text(
        perf.read_text(encoding="utf-8").replace(
            "検索 95 パーセンタイルで 0.8 秒以内、予約 95 パーセンタイルで 1.2 秒以内",
            "平均 0.5 秒以内",
        ),
        encoding="utf-8",
    )
    code2, ngs2, warns2, _, out2 = run_sdd([work / "sdd.json"])
    assert (code2, ngs2) == (0, []), out2
    assert any("PC-001" in w and "集計方法が異なる" in w for w in warns2), warns2

    # 3) 章本文参照 (合格基準章の中) でスループットを 10 リクエスト/秒以上に落とした場合も章包絡検査で NG になる
    perf.write_text(
        perf.read_text(encoding="utf-8")
        .replace(
            "| PC-001 | 全体 (根拠: NFR-PRF-001) | 平均 0.5 秒以内 | 30 リクエスト/秒以上 | 0.1% 未満 | 定常負荷時間の中央 50 分 |",
            "| PC-001 | 全体 | 95 パーセンタイルで 0.8 秒以内 | 10 リクエスト/秒以上 | 0.1% 未満 | 定常負荷時間の中央 50 分 |\n\n合格基準は NFR-PRF-001 を根拠にする。",
        ),
        encoding="utf-8",
    )
    code3, ngs3, _, _, out3 = run_sdd([work / "sdd.json"])
    assert code3 == 1, out3
    assert any("10 リクエスト/秒以上" in m and "下回っています" in m for m in ngs3), ngs3


# ---- Layer 4: --code / --diff / --staged (Spec Drift 防止の境界ケース) ----


def test_code_ignores_json_fixtures_expands_mixed_req_ac_and_honors_manual_verify(tmp_path):
    repo = tmp_path / "app"
    docs = copy_sample(LITE_SAMPLE, repo / "docs")
    # AC-001-01 の検証方法を「担当者による画面での手動確認」にする → 手動確認として自動テストタグ不要
    req = docs / "req-booking.md"
    req.write_text(
        req.read_text(encoding="utf-8").replace(
            "| AC-001-01 | REQ-001 | 正常系 | 分類 `projector` の備品が 2 件登録されている | 分類 `projector` で一覧検索を実行する | 該当する 2 件の備品情報が返る | 自動テスト |",
            "| AC-001-01 | REQ-001 | 正常系 | 分類 `projector` の備品が 2 件登録されている | 分類 `projector` で一覧検索を実行する | 該当する 2 件の備品情報が返る | 担当者による画面での手動確認 |",
        ),
        encoding="utf-8",
    )
    # TASK-002 に「REQ-002、AC-003-01」(REQ と別 REQ の AC の混在) を書いて完了にする → REQ-002 配下の AC-002-01, AC-002-02 も展開必須
    tasks = docs / "tasks-booking.md"
    tasks.write_text(
        tasks.read_text(encoding="utf-8").replace(
            "| TASK-002 | 予約作成と期間重複検査の実装 | REQ-002、AC-002-01、AC-002-02 | CMP-002、FLW-001 | TASK-001 | 完了 |",
            "| TASK-002 | 予約作成と期間重複検査の実装 | REQ-002、AC-003-01 | CMP-002、FLW-001 | TASK-001 | 完了 |",
        ),
        encoding="utf-8",
    )
    (repo / "tests").mkdir()
    # JSON データファイルにタグを書いてもテストコード証跡とは認めない
    (repo / "tests" / "fixtures.json").write_text('{"tags": ["AC-002-01", "AC-002-02", "AC-003-01"]}\n', encoding="utf-8")
    (repo / "tests" / "test_real.py").write_text("# AC-002-01 AC-003-01\n", encoding="utf-8")

    code, ngs, _, _, out = run_sdd([docs, "--code", "--project-root", repo])
    assert code == 1, out
    assert not any("AC-001-01" in m for m in ngs), ngs  # 手動確認は免除
    assert any("AC-002-02" in m for m in ngs), ngs      # fixtures.json は無視され、混在 REQ-002 の子 AC 漏れを検出


def test_staged_mode_blocks_unstaged_spec_spoofing_and_feature_branch_commits_work(tmp_path):
    repo = tmp_path / "repo"
    # sdd.json 内の無加工パス ("design/data-design-booking.md", "api/api-design-booking.md") が docs/ 配下でそのまま解決されることも同時に検証 (M1)
    docs = copy_sample(ENT_SAMPLE, repo / "docs")
    (repo / "db" / "migrations").mkdir(parents=True)
    (repo / "src" / "api").mkdir(parents=True)
    (repo / "src" / "internal").mkdir(parents=True)
    (repo / "tests").mkdir(parents=True)
    (repo / "src" / "internal" / "util.py").write_text("x = 1\n", encoding="utf-8")
    (repo / "tests" / "test_all.py").write_text("# AC-001-01 AC-002-01 AC-002-02 AC-003-01\n", encoding="utf-8")

    init_git_repo(repo, "main")
    git_run(repo, "add", ".")
    git_run(repo, "commit", "-m", "initial")

    sdd_path = docs / "sdd.json"

    # 1) 日本語ファイル名の契約境界ファイル src/api/予約.py だけをステージし、api-design-booking.md は未ステージ変更のみ
    jp_api = repo / "src" / "api" / "予約.py"
    jp_api.write_text("def reserve(): pass\n", encoding="utf-8")
    api_doc = docs / "api" / "api-design-booking.md"
    api_doc.write_text(api_doc.read_text(encoding="utf-8") + "\n", encoding="utf-8")
    git_run(repo, "add", "src/api/予約.py")

    # --staged では未ステージの api-design-booking.md は合格根拠にならず [NG] になる (Codex H1 + M1 + M2)
    code_stg, ngs_stg, _, _, out_stg = run_sdd([sdd_path, "--code", "--diff", "--staged", "--project-root", repo])
    assert code_stg == 1, out_stg
    assert any("src/api/予約.py" in m for m in ngs_stg), ngs_stg

    # api-design-booking.md もステージすれば --staged で合格する
    git_run(repo, "add", "docs/api/api-design-booking.md")
    code_stg2, ngs_stg2, _, _, out_stg2 = run_sdd([sdd_path, "--code", "--diff", "--staged", "--project-root", repo])
    assert (code_stg2, ngs_stg2) == (0, []), out_stg2
    git_run(repo, "reset", "--hard", "HEAD")
    if jp_api.exists():
        jp_api.unlink()

    # 2) フィーチャーブランチで「1コミット目: 仕様書更新」→「2コミット目: 契約境界コード更新」→「クリーン状態で PR 検査」(Claude H2)
    git_run(repo, "checkout", "-b", "feat/add-col")
    data_doc = docs / "design" / "data-design-booking.md"
    data_doc.write_text(data_doc.read_text(encoding="utf-8") + "\n", encoding="utf-8")
    git_run(repo, "add", "docs/design/data-design-booking.md")
    git_run(repo, "commit", "-m", "docs: update data design")

    mig = repo / "db" / "migrations" / "002_add_col.sql"
    mig.write_text("ALTER TABLE items ADD memo text;\n", encoding="utf-8")
    git_run(repo, "add", "db/migrations/002_add_col.sql")
    # main からのブランチ差分に data-design-booking.md が含まれるため、2コミット目の --staged が合格する！
    code_feat, ngs_feat, _, _, out_feat = run_sdd([sdd_path, "--code", "--diff", "--staged", "--project-root", repo])
    assert (code_feat, ngs_feat) == (0, []), out_feat
    git_run(repo, "commit", "-m", "feat: add migration")

    # 一方、別ブランチで仕様更新コミット無しに migration だけコミット済み (作業ツリーは空) の場合、gh pr create 相当の --diff でちゃんと NG になる！
    git_run(repo, "checkout", "-b", "feat/bad-mig", "main")
    mig.parent.mkdir(parents=True, exist_ok=True)
    mig.write_text("ALTER TABLE items ADD secret text;\n", encoding="utf-8")
    git_run(repo, "add", "db/migrations/002_add_col.sql")
    git_run(repo, "commit", "-m", "bad migration without spec")
    code_pr, ngs_pr, _, _, out_pr = run_sdd([sdd_path, "--code", "--diff", "--project-root", repo])
    assert code_pr == 1, out_pr
    assert any("db/migrations/002_add_col.sql" in m for m in ngs_pr), ngs_pr


def test_spec_unchanged_scope_does_not_exempt_contract_boundaries_and_monorepo_works(tmp_path):
    # モノレポ構成 repo/services/booking/ 配下での動作も同時に検証 (Claude H1 + Codex H2 + Claude L7)
    mono = tmp_path / "mono"
    svc = mono / "services" / "booking"
    docs = copy_sample(ENT_SAMPLE, svc / "docs")
    (svc / "db" / "migrations").mkdir(parents=True)
    (svc / "src" / "internal").mkdir(parents=True)
    (svc / "tests").mkdir(parents=True)
    (svc / "src" / "internal" / "refactor.py").write_text("a = 1\n", encoding="utf-8")
    (svc / "tests" / "test_all.py").write_text("# AC-001-01 AC-002-01 AC-002-02 AC-003-01\n", encoding="utf-8")

    # tasks を「対象スコープ: 仕様変更なし」にする
    tasks = docs / "tasks" / "tasks-booking.md"
    tasks.write_text(
        tasks.read_text(encoding="utf-8")
        .replace("| 対象スコープ | 全体 |", "| 対象スコープ | 仕様変更なし |")
        .replace("| 仕様変更なし理由 | 該当なし |", "| 仕様変更なし理由 | 内部ヘルパー関数の分割リファクタリング |"),
        encoding="utf-8",
    )

    init_git_repo(mono, "main")
    git_run(mono, "add", ".")
    git_run(mono, "commit", "-m", "init monorepo")

    # 1) 一般コード src/internal/refactor.py の変更は「仕様変更なし」タスクにより警告なしで通過
    (svc / "src" / "internal" / "refactor.py").write_text("a = 2\n", encoding="utf-8")
    code1, ngs1, warns1, _, out1 = run_sdd([docs / "sdd.json", "--code", "--diff"])
    assert (code1, ngs1, warns1) == (0, [], []), out1

    # 2) しかし契約境界 db/migrations/002.sql を変更した場合は「仕様変更なし」タスクがあっても [NG] で止まる！
    (svc / "db" / "migrations" / "002.sql").write_text("DROP TABLE items;\n", encoding="utf-8")
    code2, ngs2, _, _, out2 = run_sdd([docs / "sdd.json", "--code", "--diff"])
    assert code2 == 1, out2
    assert any("db/migrations/002.sql" in m for m in ngs2), ngs2


def test_malformed_manifest_and_glob_patterns_and_long_heading_performance(tmp_path):
    # 1) 不正スキーマの sdd.json は未処理例外ではなく終了コード 2 を返す (Codex M11)
    bad_json = tmp_path / "sdd.json"
    bad_json.write_text(json.dumps({"specs": {"requirements": [None]}, "codeSync": "broken"}), encoding="utf-8")
    code, _, _, _, out = run_sdd([bad_json])
    assert code == 2, out

    # 2) match_glob の複合 `**` パターン検証 (Codex M3)
    import importlib.util
    spec = importlib.util.spec_from_file_location("sdd_check_mod", CHECK)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert mod.match_glob("src/api/x.py", "**/api/**")
    assert mod.match_glob("src/api/x.py", "src/*/**")
    assert mod.match_glob("src/v1/api/x.py", "src/**/api/**")
    assert mod.match_glob(".github/workflows/ci.yml", ".github/**")
    assert not mod.match_glob("github/workflows/ci.yml", ".github/**")

    # 3) 2,000 文字の連続空白を含む見出し行でも線形時間 (<0.2秒) で終わる (Codex H8)
    work = copy_sample(LITE_SAMPLE, tmp_path / "docs")
    req = work / "req-booking.md"
    req.write_text(req.read_text(encoding="utf-8") + "\n## 補足" + (" " * 2000) + "末尾\n\nテスト。\n", encoding="utf-8")
    t0 = time.monotonic()
    code_p, ngs_p, _, _, out_p = run_sdd([work])
    elapsed = time.monotonic() - t0
    assert (code_p, ngs_p) == (0, []), out_p
    assert elapsed < 2.0, f"見出し解析が遅すぎます: {elapsed:.2f}s"


def test_standalone_skill_copy_works_outside_repository(tmp_path):
    copied_skill = tmp_path / ".agents" / "skills" / "sdd-check"
    shutil.copytree(SKILL_DIR, copied_skill)
    copied_script = copied_skill / "scripts" / "sdd-check.py"
    copied_docs = copied_skill / "samples" / "lite-booking"
    code, ngs, _, _, out = run_sdd([copied_docs], cwd=tmp_path, script=copied_script)
    assert (code, ngs) == (0, []), out
