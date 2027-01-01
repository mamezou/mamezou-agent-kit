# docs-tools

日本語で業務文書・設計書・運用資料を作成・検査するためのエージェント 2 本と Skill 20 本。
調査とレビューを読み取り専用のサブエージェントへ分担し、送付文面や設計資料はテンプレートとオフライン動作の機械検査スクリプト（Bash および Python 3 標準ライブラリ）で品質をそろえる。

## 使い方

### Claude Code (marketplace)

```
/plugin marketplace add mamezou/mamezou-agent-kit
/plugin install docs-tools@mamezou-agent-kit
```

Skill は `/docs-tools:send-draft` のように名前空間つきで呼び、サブエージェントは `docs-tools:doc-review` / `docs-tools:repo-survey` で呼ぶ。

### SKILL.md 対応エージェント (Codex / Antigravity / GitHub Copilot など)

リポジトリを clone し、`plugins/docs-tools/skills/` 配下の必要な Skill フォルダを各エージェントの skills ディレクトリへコピーする。

| エージェント | 個別 Skill の置き場 | 呼び方 |
|---|---|---|
| Claude Code | プラグイン導入（手動配置は `.claude/skills/<skill>/`） | `/docs-tools:<skill>`（手動配置は `/<skill>`） |
| OpenAI Codex | `.agents/skills/<skill>/` または `~/.agents/skills/<skill>/` | 依頼文で Skill 名を指定 |
| Google Antigravity | `.agents/skills/<skill>/` または `~/.gemini/config/skills/<skill>/` | 依頼文で Skill 名を指定（または `agy plugin install mamezou-agent-kit/plugins/docs-tools`） |
| GitHub Copilot | `.github/skills/<skill>/` または `~/.copilot/skills/<skill>/` | 依頼文で Skill 名を指定 |

```sh
git clone https://github.com/mamezou/mamezou-agent-kit

mkdir -p .github/skills
cp -r mamezou-agent-kit/plugins/docs-tools/skills/doc-structure .github/skills/
cp -r mamezou-agent-kit/plugins/docs-tools/skills/draft-precheck .github/skills/
cp -r mamezou-agent-kit/plugins/docs-tools/skills/plan-visual-page .github/skills/
cp -r mamezou-agent-kit/plugins/docs-tools/skills/adr-writer .github/skills/
cp -r mamezou-agent-kit/plugins/docs-tools/skills/write-postmortem .github/skills/
cp -r mamezou-agent-kit/plugins/docs-tools/skills/incident-report-writer .github/skills/
cp -r mamezou-agent-kit/plugins/docs-tools/skills/runbook-writer .github/skills/
cp -r mamezou-agent-kit/plugins/docs-tools/skills/threat-model-writer .github/skills/
cp -r mamezou-agent-kit/plugins/docs-tools/skills/nfr-writer .github/skills/
cp -r mamezou-agent-kit/plugins/docs-tools/skills/cutover-plan .github/skills/
cp -r mamezou-agent-kit/plugins/docs-tools/skills/observability-design .github/skills/
cp -r mamezou-agent-kit/plugins/docs-tools/skills/performance-test-plan .github/skills/
cp -r mamezou-agent-kit/plugins/docs-tools/skills/api-design-writer .github/skills/
cp -r mamezou-agent-kit/plugins/docs-tools/skills/system-test-plan .github/skills/
```

### 動作前提と併用プラグイン

- **個別コピー時の注意**: `agents/*.md` は Claude Code 専用のため、個別コピー時はメインエージェント自身が調査・レビューを行う。また Claude Code の会話記録 (`~/.claude/projects/` 配下の JSONL) と `lib/transcript.py` を使う `session-recall` と `code-origin.sh` は Claude Code 前提で、他の同梱スクリプトは単体で動作する。
- **検査スクリプト共通仕様**: 各 Skill の `*-check.py`（常に `0` で終了する `outline-check.py` を除く）は Python 3 標準ライブラリのみで動き、**違反なしは終了コード `0`、違反ありは `1`、読込不可・引数誤りは `2`** で終わるため CI や hook の合否判定に使える（`adr-check.py` は ADR 違反・個別ファイル読込失敗が `1`、対象フォルダ不在・一覧書込失敗・引数誤りが `2`）。検出範囲と限界の詳細は各 `SKILL.md` を参照。
- **外部送信・追加依存**: `codex-review`（`codex` CLI）、`gemini-review`（`agy` CLI）、`doc-structure` の外部クロスレビューは対象資料を外部サービスへ送るため、利用者の明示指示があり機密を含まない場合のみ使う。`plan-visual-page` は既定のスタンドアロン HTML なら追加依存なし、共有 PDF 書き出し時のみ Python の `playwright` と Chromium / Chrome を使う。
- **他プラグインとの連携（任意）**: `harness-ja` と併用すると編集時 hook で禁止語・内部表現を自動検査できる。`sdd` と併用すると要件・設計・タスクと本プラグインの非機能要件・ADR・API・脅威モデル・監視/SLO・各種テスト計画・カットオーバー・Runbook を ID で連結し、`sdd-check.py` で横断検査できる。

## 収録物

| パス | 内容 |
|---|---|
| `agents/doc-review.md` | 文書・差分の読み取り専用レビューエージェント（通し読み・原資料照合・依頼との照合） |
| `agents/repo-survey.md` | リポジトリ内の横断調査・資料要約を行い、根拠をパスと行番号で返す読み取り専用エージェント |
| `skills/send-draft/SKILL.md` | 先方向け・内部向けの送付文面ドラフト（Teams・Slack・メール）の作成と送付前チェック手順 |
| `skills/send-draft/templates/*.txt` | 依頼・相談・返信・共有案内・報告・内部連絡・メール（新規・返信）のひな形 8 本 |
| `skills/send-draft/templates/brief.md` | 複雑な送付文面で必要に応じて使う設計メモの型 |
| `skills/doc-draft/SKILL.md` | 設計書・手順書・共有ページなど長文資料の新規執筆・全面改稿の手順 |
| `skills/doc-draft/templates/brief.md` | 大規模な正式資料で書き手へ渡す指示書の型（任意利用） |
| `skills/doc-structure/SKILL.md` | 資料の種類（判断・記録・手順書・説明）とスライドに応じた骨子・章立て設計とレビュー手順 |
| `skills/doc-structure/assets/outline-*.md` | 資料の種類別骨子テンプレート 4 本とスライド構成表 `outline-slides.md` |
| `skills/doc-structure/references/*-checklist.md` | 種類別チェックリスト 4 本とスライド用 `slides-checklist.md` |
| `skills/doc-structure/references/principles.md` | 構成設計 12 観点の詳細、スライドの追加規則、出典 |
| `skills/doc-structure/references/cross-review.md` | 別モデルの CLI（Codex / Antigravity / Devin）へ構成レビューを依頼する手順 |
| `skills/doc-structure/samples/decision-*.md` | 判断を求める資料の改善前・改善後の見本 |
| `skills/doc-structure/scripts/outline-check.py` | 構成・見出し階層・結論一覧との対応・字数偏り・重複数値の機械検査（終了コードは常に 0） |
| `skills/adr-writer/SKILL.md` | 技術選定や構成変更の判断を ADR（設計判断の記録）に残す・置き換える手順 |
| `skills/adr-writer/templates/adr-*.md` | ADR テンプレート 2 本（軽量版 `adr-light.md`・詳細版 `adr-full.md`） |
| `skills/adr-writer/samples/*.md` | 架空の備品予約システムを題材にした記入済み ADR サンプル 3 本 |
| `skills/adr-writer/scripts/adr-check.py` | ADR フォルダの必須項目・ステータス・番号重複・置き換え整合の検査と一覧 Markdown 生成 |
| `skills/draft-precheck/SKILL.md` | 送付前・公開前の機械検査、情報保護確認、コード出どころ確認、用途別プロファイル判定の手順 |
| `skills/draft-precheck/references/*.md` | 用途別確認プロファイル 4 本（`internal` / `external-message` / `deliverable` / `article`） |
| `skills/draft-precheck/scripts/precheck.sh` | 長文・読点過多・括弧や識別子の反復・予告文・内部パス断片などの機械検査（`--slides` 対応） |
| `skills/draft-precheck/scripts/code-origin.sh` | 文面内のコードブロック各行を Claude Code 会話記録と照合し出どころを表示（終了コードは常に 0） |
| `skills/session-recall/SKILL.md` | 過去セッションの会話記録を語句検索し、原資料を探す手がかりにする手順 |
| `skills/session-recall/scripts/session-recall.sh` | 対象案件配下の JSONL 会話記録を検索し、秘匿値らしい値を伏せ字にして新しい順に表示するスクリプト |
| `lib/transcript.py` | `session-recall.sh` と `code-origin.sh` が共有する会話記録 JSONL 読み取り処理 |
| `skills/work-log/SKILL.md` | 当日の作業ログ `work-log-YYYYMMDD.md` の作成・追記と実行根拠の記録手順 |
| `skills/codex-review/SKILL.md` | Codex CLI へ成果物の単発クロスレビューを依頼する手順 |
| `skills/gemini-review/SKILL.md` | Antigravity CLI（Gemini）へ成果物の単発クロスレビューを依頼する手順 |
| `skills/plan-visual-page/SKILL.md` | 計画書や方針説明を外部通信なしのスタンドアロン HTML 図解ページ（および共有 PDF）にする手順 |
| `skills/plan-visual-page/reference/*` | 完成見本 (`example.html`)、印刷用 CSS、共有欄部品、PDF 出力 (`export_pdf.py`)、公開アダプター |
| `skills/write-postmortem/SKILL.md` | 障害の事実メモから個人を責めない（blameless）障害報告書（必須6章）を作る手順 |
| `skills/write-postmortem/templates/postmortem.md` | 障害報告書テンプレート（必須6章と記入指針） |
| `skills/write-postmortem/samples/postmortem-sample.md` | 架空の予約サイト障害を題材にした完成サンプル |
| `skills/write-postmortem/scripts/postmortem-check.py` | 必須6章・時刻形式と順序・担当と期限・個人攻撃表現・未記入印・説明引用残りの機械検査 |
| `skills/incident-report-writer/SKILL.md` | 障害対応メモから社内向けポストモーテムと顧客向け障害報告書を作り分ける手順 |
| `skills/incident-report-writer/templates/*.md` | 記入テンプレート 2 本（社内向け `internal-postmortem.md`・顧客向け `customer-report.md`、必須7章） |
| `skills/incident-report-writer/samples/*.md` | 架空の勤怠管理サービス障害の入力メモ `incident-memo.md` と、そこから作った社内向け・顧客向けの完成サンプル |
| `skills/incident-report-writer/references/*.md` | 聞き取り項目と書き分け例 `writing-guide.md`、検査仕様と配置 `checker-and-details.md` |
| `skills/incident-report-writer/scripts/incident-report-check.py` | 必須項目の欠落・時系列の逆転・復旧時間の不一致・未確定原因の断定・2文書間の食い違いの機械検査 |
| `skills/runbook-writer/SKILL.md` | 障害対応・オンコール・エスカレーション用の運用 Runbook（必須9章）を統一形式で整備する手順 |
| `skills/runbook-writer/templates/runbook.md` | 運用 Runbook テンプレート（運用の前提表と必須9章） |
| `skills/runbook-writer/samples/runbook-sample.md` | 架空の予約サイト本番運用を題材にした完成サンプル |
| `skills/runbook-writer/scripts/runbook-check.py` | 必須9章・前提表・必須列と空欄・未記入印・テンプレート引用残りの機械検査 |
| `skills/threat-model-writer/SKILL.md` | 構成図や設計書から STRIDE に基づく脅威モデリング報告書（必須7章）を作る手順 |
| `skills/threat-model-writer/templates/threat-model.md` | 脅威モデリング報告書テンプレート（Mermaid DFD・判定基準表・必須7章） |
| `skills/threat-model-writer/references/stride-catalog.md` | STRIDE 6分類ごとの脅威例・対策・確認方法のカタログ（防御・設計レビュー専用） |
| `skills/threat-model-writer/samples/*.md` | 記入済みサンプル 2 本（`web-api-sample.md` / `llm-agent-sample.md`） |
| `skills/threat-model-writer/scripts/threat-model-check.py` | 章と表・ID 重複と参照切れ・未対処脅威・リスク判定矛盾・DFD と表の不一致の機械検査 |
| `skills/nfr-writer/SKILL.md` | 6分類のヒアリングと目標値・検証方法の定義から非機能要件定義書を作る手順 |
| `skills/nfr-writer/references/hearing-questions.md` | 非機能要件 6 分類×各 6 問のヒアリング質問集と未確認事項の残し方 |
| `skills/nfr-writer/templates/nfr.md` | 非機能要件定義書テンプレート（6分類の要件表・数値整合・未確認事項表） |
| `skills/nfr-writer/samples/nfr-sample.md` | 架空の受発注システムを題材にした記入済みサンプル（26 要件と稼働率・RTO/RPO 整合計算） |
| `skills/nfr-writer/scripts/nfr-check.py` | 6分類・要件ID・未記入欄・優先度・`未確認 (Q-xxx)` 対応・数値なき曖昧表現の機械検査 |
| `skills/cutover-plan/SKILL.md` | システム移行・切り替えのカットオーバー計画書（必須8章・`T-n`/`T0`/`T+n` 時点管理）を作る手順 |
| `skills/cutover-plan/templates/cutover-plan.md` | カットオーバー計画書テンプレート（前提表・タイムライン・Go/No-Go・切り戻し定義） |
| `skills/cutover-plan/samples/cutover-plan-sample.md` | 架空の会員 DB クラウド移行を題材にした記入済みサンプル |
| `skills/cutover-plan/scripts/cutover-check.py` | 必須8章・時点形式と順序・Go/No-Go 定義・切り戻し判断期限とタイムライン整合の機械検査 |
| `skills/observability-design/SKILL.md` | メトリクス・ログ・トレース・アラート・SLO/エラーバジェットを統合した監視・SLO設計書（必須7章）を作る手順 |
| `skills/observability-design/templates/observability-design.md` | 監視・SLO設計書テンプレート（シグナル・重大度・アラート・SLO・ダッシュボード表） |
| `skills/observability-design/samples/web-service-sample.md` | 架空の宿泊予約 Web サービスを題材にした記入済みサンプル |
| `skills/observability-design/scripts/observability-check.py` | 必須7章・3種シグナル網羅・ID 参照・単位付き閾値と評価期間・通知先未設定の機械検査 |
| `skills/performance-test-plan/SKILL.md` | 負荷モデル・シナリオ比率・合格基準・観測方法を定義する性能・負荷試験計画書（必須8章）を作る手順 |
| `skills/performance-test-plan/templates/performance-test-plan.md` | 性能・負荷試験計画書テンプレート（必須8章と終了・中断・合格判定定義） |
| `skills/performance-test-plan/samples/ec-site-sample.md` | 架空の EC サイト夏期セール前負荷試験を題材にした記入済みサンプル |
| `skills/performance-test-plan/scripts/performance-test-check.py` | 必須8章・負荷モデル数値・比率合計 100%・合格基準の単位と向き・観測層・ID 参照の機械検査 |
| `skills/api-design-writer/SKILL.md` | 要件メモや既存一覧から REST API 設計書（必須9章）を作る手順 |
| `skills/api-design-writer/templates/api-design.md` | REST API 設計書テンプレート（一覧・詳細定義・エラー体系・認証認可・ページング・冪等性） |
| `skills/api-design-writer/samples/equipment-booking-sample.md` | 架空の備品予約サービスを題材にした完成サンプル（8 操作・14 エラーコード） |
| `skills/api-design-writer/scripts/api-design-check.py` | 必須9章・一覧と詳細の対応・パス変数・エラー定義とステータス・ロール・冪等性方針の機械検査 |
| `skills/system-test-plan/SKILL.md` | システム開発案件の全体テスト計画書（必須10章）を作る手順 |
| `skills/system-test-plan/templates/system-test-plan.md` | システムテスト計画書テンプレート（範囲・種別・環境・データ・体制・日程・入退場・障害管理・リスク） |
| `skills/system-test-plan/samples/order-system-sample.md` | 架空の受発注システム刷新を題材にした記入済みサンプル |
| `skills/system-test-plan/scripts/system-test-check.py` | 必須10章・ID 参照と範囲網羅・定量入退場基準・件数整合・期間と依存工程日程・障害期限の機械検査 |
| `tests/run.sh` | シェルスクリプト群（`precheck.sh` / `session-recall.sh` / `code-origin.sh`）・`outline-check.py` の検査と全 Python チェッカーのスモーク検査（`bash plugins/docs-tools/tests/run.sh`） |
| `tests/test_outline_check.py` | `outline-check.py` の pytest 回帰テスト（`python3 -m pytest plugins/docs-tools/tests`、以下同様） |
| `tests/test_adr_check.py` | `adr-check.py` と ADR サンプル・テンプレートの pytest 回帰テスト |
| `tests/test_postmortem_check.py` | `postmortem-check.py` の pytest 回帰テスト |
| `tests/test_incident_report_check.py` | `incident-report-check.py` の pytest 回帰テスト |
| `tests/test_runbook_check.py` | `runbook-check.py` の pytest 回帰テスト |
| `tests/test_threat_model_check.py` | `threat-model-check.py` の pytest 回帰テスト |
| `tests/test_nfr_check.py` | `nfr-check.py` の pytest 回帰テスト |
| `tests/test_cutover_check.py` | `cutover-check.py` の pytest 回帰テスト |
| `tests/test_observability_check.py` | `observability-check.py` の pytest 回帰テスト |
| `tests/test_performance_test_check.py` | `performance-test-check.py` の pytest 回帰テスト |
| `tests/test_api_design_check.py` | `api-design-check.py` の pytest 回帰テスト |
| `tests/test_system_test_check.py` | `system-test-check.py` の pytest 回帰テスト |

## ADR の検査と一覧

`adr-check.py` は指定フォルダ内の ADR を検査し、合格時に一覧 Markdown を標準出力へ出す（`--output docs/adr/README.md` で合格時のみファイル出力）。

```sh
python3 plugins/docs-tools/skills/adr-writer/scripts/adr-check.py plugins/docs-tools/skills/adr-writer/samples
```

## 記事構成の検査

`outline-check.py` は終了コードを常に `0` にし、`[当たり]` 行と件数で構成上の確認箇所を示す（コードブロック内の `#` 行は見出し扱いしない）。

```sh
python3 plugins/docs-tools/skills/doc-structure/scripts/outline-check.py article.md --type explanation \
  | grep -E '^(\[当たり\]|当たり:)'
```

合格例:

```markdown
# 監視の説明

監視の仕組みを、収集と通知に分けて説明する。

- 収集の方法
- 通知の経路

## 収集の方法

エージェントが値を集める。

### 集める間隔

60秒ごとに集める。

## 通知の経路

担当者へメールを送る。
```

```text
当たり: 0件
```

違反例（章冒頭が箇条書き・見出し階層飛び・見出しの括弧注記）:

```markdown
# 監視の説明

監視の仕組みを、収集と通知に分けて説明する。

- 収集の方法
- 通知の経路

## 収集の方法

- エージェントが値を集める

#### 集める間隔

60秒ごとに集める。

## 通知の経路（メール）

担当者へメールを送る。
```

```text
[当たり] 章の結論の1文が無い章: 収集の方法
[当たり] 見出し「通知の経路（メール）」に括弧の注記があります
[当たり] 見出しの階層が1つ飛んでいます: 「収集の方法」→「集める間隔」
当たり: 3件
```

## 非機能要件定義書の作成と検査 (nfr-writer)

6分類（可用性・性能/拡張性・運用/保守性・移行性・セキュリティ・システム環境）の非機能要件を測れる目標値と検証方法つきで定義する（Claude Code: `/docs-tools:nfr-writer`）。未確定の欄は `未確認 (Q-001)` として未確認事項表へ紐づける。目標値の妥当性や要件間の数値矛盾は人が確認する。

```sh
python3 plugins/docs-tools/skills/nfr-writer/scripts/nfr-check.py \
  plugins/docs-tools/skills/nfr-writer/samples/nfr-sample.md
python3 plugins/docs-tools/skills/nfr-writer/scripts/nfr-check.py \
  plugins/docs-tools/tests/fixtures/nfr-bad.md
```

## カットオーバー計画書の作成と検査 (cutover-plan)

システム移行やリリース切り替えの計画書を必須8章と `T-n` / `T0` / `T+n` の相対時点で整備する（Claude Code: `/docs-tools:cutover-plan`、障害初動・復旧は `runbook-writer` を使用）。所要時間見積もりの妥当性や計画停止枠への収まりは人が確認する。

```sh
python3 plugins/docs-tools/skills/cutover-plan/scripts/cutover-check.py \
  plugins/docs-tools/skills/cutover-plan/samples/cutover-plan-sample.md
python3 plugins/docs-tools/skills/cutover-plan/scripts/cutover-check.py \
  plugins/docs-tools/tests/fixtures/cutover-bad.md
```

## 監視・SLO設計書の作成と検査 (observability-design)

メトリクス・ログ・トレース、アラート条件、重大度・通知先、SLO/エラーバジェット、ダッシュボードを必須7章で定義する（Claude Code: `/docs-tools:observability-design`）。閾値や SLO の業務妥当性、エラーバジェット計算、通知先の実在は人が確認する。

```sh
python3 plugins/docs-tools/skills/observability-design/scripts/observability-check.py \
  plugins/docs-tools/skills/observability-design/samples/web-service-sample.md
python3 plugins/docs-tools/skills/observability-design/scripts/observability-check.py \
  plugins/docs-tools/tests/fixtures/observability-bad.md
```

## 性能・負荷試験計画書の作成と検査 (performance-test-plan)

負荷モデル、シナリオ比率、応答時間・スループット・エラー率の合格基準、ボトルネック観測方法、終了条件を必須8章で整備する（Claude Code: `/docs-tools:performance-test-plan`）。負荷水準の業務妥当性や本番環境との差異による影響は人が確認する。

```sh
python3 plugins/docs-tools/skills/performance-test-plan/scripts/performance-test-check.py \
  plugins/docs-tools/skills/performance-test-plan/samples/ec-site-sample.md
python3 plugins/docs-tools/skills/performance-test-plan/scripts/performance-test-check.py \
  plugins/docs-tools/tests/fixtures/performance-test-bad.md
```

## REST API 設計書の作成と検査 (api-design-writer)

リソース設計、エンドポイント一覧、詳細定義、エラー体系、認証認可、ページング、冪等性、互換性方針を必須9章で整備する（Claude Code: `/docs-tools:api-design-writer`）。リソース分割や認可条件の業務妥当性、要件に対する操作漏れは人が確認する。

```sh
python3 plugins/docs-tools/skills/api-design-writer/scripts/api-design-check.py \
  plugins/docs-tools/skills/api-design-writer/samples/equipment-booking-sample.md
python3 plugins/docs-tools/skills/api-design-writer/scripts/api-design-check.py \
  plugins/docs-tools/tests/fixtures/api-design-bad.md
```

## システムテスト計画書の作成と検査 (system-test-plan)

テスト範囲・対象外・種別・環境・データ・体制・スケジュール・定量入退場基準・障害管理・リスクを必須10章で整備する（Claude Code: `/docs-tools:system-test-plan`、負荷試験の詳細は `performance-test-plan` を正本にする）。要件網羅性や工数・基準値の妥当性は人が確認する。

```sh
python3 plugins/docs-tools/skills/system-test-plan/scripts/system-test-check.py \
  plugins/docs-tools/skills/system-test-plan/samples/order-system-sample.md
python3 plugins/docs-tools/skills/system-test-plan/scripts/system-test-check.py \
  plugins/docs-tools/tests/fixtures/system-test-bad.md
```

## Runbook の作成と検査 (runbook-writer)

障害対応・オンコール・エスカレーション用の運用 Runbook を必須9章で整備する（Claude Code: `/docs-tools:runbook-writer`、計画メンテナンスや定常作業の手順書には `doc-structure` の手順書テンプレートを使用）。コマンドの実機動作や監視閾値・連絡先の有効性は人が確認する。

```sh
python3 plugins/docs-tools/skills/runbook-writer/scripts/runbook-check.py \
  plugins/docs-tools/skills/runbook-writer/samples/runbook-sample.md
python3 plugins/docs-tools/skills/runbook-writer/scripts/runbook-check.py \
  plugins/docs-tools/tests/fixtures/runbook-bad.md
```

## 脅威モデリング報告書の作成と検査 (threat-model-writer)

構成図や設計書から保護資産・信頼境界・データフロー・STRIDE 脅威・リスク評価・対策と受容判断を必須7章で整備する（Claude Code: `/docs-tools:threat-model-writer`、エージェント安全境界の定義には `harness-ja` の `security-model` を使用）。脅威の見落としや対策の実効性は設計レビューで人が確認する。

```sh
python3 plugins/docs-tools/skills/threat-model-writer/scripts/threat-model-check.py \
  plugins/docs-tools/skills/threat-model-writer/samples/llm-agent-sample.md
python3 plugins/docs-tools/skills/threat-model-writer/scripts/threat-model-check.py \
  plugins/docs-tools/tests/fixtures/threat-model-bad.md
```

## 障害報告書の作成と検査 (write-postmortem)

障害の事実メモから個人を責めない（blameless）形式の障害報告書を必須6章で作成する（Claude Code: `/docs-tools:write-postmortem`）。敬称なしの個人名や定型語を使わない責任追及表現は人が確認する。

```sh
python3 plugins/docs-tools/skills/write-postmortem/scripts/postmortem-check.py \
  plugins/docs-tools/skills/write-postmortem/samples/postmortem-sample.md
python3 plugins/docs-tools/skills/write-postmortem/scripts/postmortem-check.py \
  plugins/docs-tools/tests/fixtures/postmortem-bad.md
```

## 社内向け・顧客向け障害報告書の作成と検査 (incident-report-writer)

障害対応のメモや時系列ログから、社内向けポストモーテムと顧客向け障害報告書を作り分ける（Claude Code: `/docs-tools:incident-report-writer`、社内の振り返りだけなら `write-postmortem` を使用）。原因が調査中の段階の報告書も扱う。2 つの文書を一緒に渡すと、日時・復旧時間・原因の状況の食い違いも検査する。事実の正しさと、顧客向けに社内の情報が残っていないかは人が確認する。

```sh
python3 plugins/docs-tools/skills/incident-report-writer/scripts/incident-report-check.py \
  plugins/docs-tools/skills/incident-report-writer/samples/internal-postmortem-sample.md \
  plugins/docs-tools/skills/incident-report-writer/samples/customer-report-sample.md
python3 plugins/docs-tools/skills/incident-report-writer/scripts/incident-report-check.py \
  plugins/docs-tools/tests/fixtures/incident-report-bad.md
```

## ライセンス

Apache License 2.0。`LICENSE` を参照。
