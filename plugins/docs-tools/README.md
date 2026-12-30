# docs-tools

日本語で業務文書・設計書・運用資料を作成・検査するためのエージェント 2 本と Skill 19 本。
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
# 検査: plugins/docs-tools/skills/nfr-writer/samples/nfr-sample.md
# 要件: 26件、未確認の欄: 0件
# NG: 0件

python3 plugins/docs-tools/skills/nfr-writer/scripts/nfr-check.py \
  plugins/docs-tools/tests/fixtures/nfr-bad.md
# 検査: plugins/docs-tools/tests/fixtures/nfr-bad.md
# [NG] 必須の分類「移行性」がありません
# [NG] 15行目: 要件ID「NFR-AVL-001」が重複しています (最初は14行目)
# [NG] 15行目: 要件「NFR-AVL-001」の「目標値」が未記入です
# [NG] 21行目: 要件「NFR-PRF-001」の「目標値」に数値を伴わない曖昧な表現「高速に」があります
# [NG] 22行目: 要件「NFR-PRF-002」の「検証方法」が未記入です
# [NG] 24行目: 数値を伴わない曖昧な表現「十分に」があります
# [NG] 30行目: 未記入の印「TODO」が残っています
# [NG] 36行目: 要件「NFR-SEC-001」の「目標値」に確認番号がありません。「未確認 (Q-001)」の形で書き、未確認事項の表に載せる
# [NG] 42行目: 要件「NFR-ENV-001」の優先度「最優先」が「必須」、「推奨」、「任意」のどれでもありません
# 要件: 6件、未確認の欄: 0件
# NG: 9件
```

## カットオーバー計画書の作成と検査 (cutover-plan)

システム移行やリリース切り替えの計画書を必須8章と `T-n` / `T0` / `T+n` の相対時点で整備する（Claude Code: `/docs-tools:cutover-plan`、障害初動・復旧は `runbook-writer` を使用）。所要時間見積もりの妥当性や計画停止枠への収まりは人が確認する。

```sh
python3 plugins/docs-tools/skills/cutover-plan/scripts/cutover-check.py \
  plugins/docs-tools/skills/cutover-plan/samples/cutover-plan-sample.md
# 検査: plugins/docs-tools/skills/cutover-plan/samples/cutover-plan-sample.md
# NG: 0件

python3 plugins/docs-tools/skills/cutover-plan/scripts/cutover-check.py \
  plugins/docs-tools/tests/fixtures/cutover-bad.md
# 検査: plugins/docs-tools/tests/fixtures/cutover-bad.md
# [NG] 必須の章「連絡体制」がありません
# [NG] 14行目: 未記入の印「TODO」が残っています
# [NG] 48行目: 章「切り戻し手順」に「手順」、「作業」、「担当」、「完了の確認」の列を持つ表がありません
# [NG] 48行目: 章「切り戻し手順」に「切り戻しを判断する条件:」の行がありません
# [NG] 48行目: 章「切り戻し手順」に「切り戻しの判断者:」の行がありません
# [NG] 48行目: 章「切り戻し手順」に「切り戻しの判断期限:」の行がありません
# [NG] 56行目: 未記入の印「<合格の基準>」が残っています
# NG: 7件
```

## 監視・SLO設計書の作成と検査 (observability-design)

メトリクス・ログ・トレース、アラート条件、重大度・通知先、SLO/エラーバジェット、ダッシュボードを必須7章で定義する（Claude Code: `/docs-tools:observability-design`）。閾値や SLO の業務妥当性、エラーバジェット計算、通知先の実在は人が確認する。

```sh
python3 plugins/docs-tools/skills/observability-design/scripts/observability-check.py \
  plugins/docs-tools/skills/observability-design/samples/web-service-sample.md
# 検査: plugins/docs-tools/skills/observability-design/samples/web-service-sample.md
# NG: 0件

python3 plugins/docs-tools/skills/observability-design/scripts/observability-check.py \
  plugins/docs-tools/tests/fixtures/observability-bad.md
# 検査: plugins/docs-tools/tests/fixtures/observability-bad.md
# [NG] 必須の章「SLOとエラーバジェット」がありません
# [NG] 監視シグナルに種別「ログ」、「トレース」がありません。メトリクス、ログ、トレースをそれぞれ1行以上書く
# [NG] 3行目: 設計の前提の表に「サービス責任者」がありません
# [NG] 8行目: 最終更新日「2026年12月14日」が 2026-12-14 の形式 (YYYY-MM-DD) の実在する日付ではありません
# [NG] 12行目: テンプレートの書き方の説明 (行頭が「>」の引用) が残っています。消す。人の発言などを引用するときは、コードブロックに入れる
# [NG] 14行目: 対象サービスの表に「利用者への影響」がありません
# [NG] 24行目: 監視シグナル「SIG-001」の保持期間「400」に数値と単位 (例: 400 日、3 か月) がありません
# [NG] 25行目: 監視シグナル「SIG-002」の種別「metric」が「メトリクス」、「ログ」、「トレース」、「合成監視」のどれでもありません
# [NG] 31行目: 重大度「緊急」の「通知先」が未設定です (「未設定」)。重大度と通知先の表に実際に届く役割、チーム、チャット、呼び出しの名前を書く
# [NG] 38行目: アラート「AL-001」の条件に単位付きの数値 (例: 5%、800 ミリ秒、10 件) がありません
# [NG] 38行目: アラート「AL-001」の条件に評価期間 (例: 5 分間) または連続回数 (例: 連続 3 回) がありません
# [NG] 38行目: アラート「AL-001」の「通知先」が未設定です (「-」)。アラート設計の表に実際に届く役割、チーム、チャット、呼び出しの名前を書く
# [NG] 38行目: アラート「AL-001」の対応時間「すぐ」に数値と単位 (例: 5 分以内、1 営業日以内) がありません
# [NG] 39行目: アラート「AL-002」が監視シグナルの表に存在しない ID「SIG-999」を参照しています
# [NG] 39行目: アラート「AL-002」の重大度「最優先」が重大度と通知先の表にありません
# [NG] 45行目: ダッシュボード「`booking-oncall`」の更新間隔「5」に数値と単位 (例: 1 分、1 時間) がありません
# [NG] 45行目: ダッシュボード「`booking-oncall`」が存在しない ID「AL-003」を参照しています
# [NG] 47行目: 章「運用と見直し」に「変更時の確認:」の行がありません
# [NG] 49行目: 「設計の責任者」の中身がありません。同じ行か、次の箇条書きに書く
# [NG] 51行目: 「見直し頻度」に数値と単位 (例: 3 か月ごと) がありません
# [NG] 51行目: 未記入の印「TODO」が残っています
# [NG] 53行目: 未記入の印「<試験の方法>」が残っています
# NG: 22件
```

## 性能・負荷試験計画書の作成と検査 (performance-test-plan)

負荷モデル、シナリオ比率、応答時間・スループット・エラー率の合格基準、ボトルネック観測方法、終了条件を必須8章で整備する（Claude Code: `/docs-tools:performance-test-plan`）。負荷水準の業務妥当性や本番環境との差異による影響は人が確認する。

```sh
python3 plugins/docs-tools/skills/performance-test-plan/scripts/performance-test-check.py \
  plugins/docs-tools/skills/performance-test-plan/samples/ec-site-sample.md
# 検査: plugins/docs-tools/skills/performance-test-plan/samples/ec-site-sample.md
# NG: 0件

python3 plugins/docs-tools/skills/performance-test-plan/scripts/performance-test-check.py \
  plugins/docs-tools/tests/fixtures/performance-test-bad.md
# 検査: plugins/docs-tools/tests/fixtures/performance-test-bad.md
# [NG] 必須の章「実施環境」がありません
# [NG] 3行目: 試験の前提の表に「試験責任者」がありません
# [NG] 8行目: 実施予定日「2026年8月20日」が 2026-07-10 の形式 (YYYY-MM-DD) の実在する日付ではありません
# [NG] 11行目: 目的と対象範囲の表に区分「対象外」の行がありません
# [NG] 23行目: 負荷モデルの表に「想定同時利用者数」がありません
# [NG] 23行目: 負荷モデルの表に「想定データ量」がありません
# [NG] 23行目: 負荷モデル「負荷モデルの種類」の値「高負荷」が「閉鎖型」、「開放型」、「混合」のどれでもありません
# [NG] 24行目: 負荷モデル「1人あたりの操作間隔」の値「少し空ける」に数値と時間の単位 (例: 平均 12 秒) がありません
# [NG] 32行目: シナリオ比率の合計が 80% です。100% になるように各シナリオの比率を見直す
# [NG] 33行目: 試験シナリオの表の2行目で「測定対象」が空です
# [NG] 39行目: 合格基準「PC-001」の応答時間「速い」に数値と時間の単位 (例: 95 パーセンタイルで 2 秒以内) がありません
# [NG] 39行目: 合格基準「PC-001」の応答時間「速い」に集計方法 (例: 平均、95 パーセンタイル) がありません
# [NG] 39行目: 合格基準「PC-001」の応答時間「速い」に合格の向き (以上、以下、以内、未満など) がありません
# [NG] 39行目: 合格基準「PC-001」のスループット「十分な件数」に数値と単位 (例: 50 リクエスト/秒以上) がありません
# [NG] 39行目: 合格基準「PC-001」のスループット「十分な件数」に合格の向き (以上、以下、以内、未満など) がありません
# [NG] 39行目: 合格基準「PC-001」のエラー率「低い」に百分率の数値 (例: 0.1% 未満) がありません
# [NG] 39行目: 合格基準「PC-001」のエラー率「低い」に合格の向き (以上、以下、以内、未満など) がありません
# [NG] 39行目: 合格基準「PC-001」の測定区間「ピーク時」に数値と時間の単位 (例: 中央 50 分) がありません
# [NG] 45行目: ボトルネック観測方法に層「データベース」の行がありません
# [NG] 45行目: ボトルネック観測方法に層「インフラ」の行がありません
# [NG] 45行目: 観測「OB-001」の収集間隔「随時」に数値と時間の単位 (例: 10 秒) がありません
# [NG] 45行目: 観測「OB-001」のボトルネック判定の見方に数値と単位 (例: CPU 85% 以上が 3 分続く) がありません
# [NG] 47行目: 章「実施手順と終了条件」に「正常終了:」の行がありません
# [NG] 47行目: 章「実施手順と終了条件」に「再実施:」の行がありません
# [NG] 47行目: 章「実施手順と終了条件」に「合格判定:」の行がありません
# [NG] 53行目: 「中断」に止める条件の数値と単位 (例: エラー率が 5% を超える状態が 5 分続いた場合) がありません
# [NG] 59行目: リスクと未確認事項「Q-001」の状態「未確認」が「未対応」、「対応中」、「確認中」、「解決済み」、「受容」、「なし」のどれでもありません
# [NG] 59行目: リスクと未確認事項「Q-001」の期限「2026-08-32」が 2026-07-17 の形式 (YYYY-MM-DD) の実在する日付ではありません
# NG: 28件
```

## REST API 設計書の作成と検査 (api-design-writer)

リソース設計、エンドポイント一覧、詳細定義、エラー体系、認証認可、ページング、冪等性、互換性方針を必須9章で整備する（Claude Code: `/docs-tools:api-design-writer`）。リソース分割や認可条件の業務妥当性、要件に対する操作漏れは人が確認する。

```sh
python3 plugins/docs-tools/skills/api-design-writer/scripts/api-design-check.py \
  plugins/docs-tools/skills/api-design-writer/samples/equipment-booking-sample.md
# 検査: plugins/docs-tools/skills/api-design-writer/samples/equipment-booking-sample.md
# NG: 0件

python3 plugins/docs-tools/skills/api-design-writer/scripts/api-design-check.py \
  plugins/docs-tools/tests/fixtures/api-design-bad.md
# 検査: plugins/docs-tools/tests/fixtures/api-design-bad.md
# [NG] 必須の章「未確認事項」がありません
# [NG] 7行目: 設計の前提の表の「設計責任者」が未設定です (「未定」)
# [NG] 9行目: 最終更新日「2026年12月25日」が 2026-12-25 の形式 (YYYY-MM-DD) の実在する日付ではありません
# [NG] 22行目: エンドポイント一覧「API-002」の「認可」が空です
# [NG] 28行目: エンドポイント一覧「API-003」の「認可」が未設定です (「未定(後日決定)」)
# [NG] 28行目: エンドポイント「API-003」の詳細定義が、章「リクエスト/レスポンス定義」にありません
# [NG] 28行目: 更新系の操作「API-003」(DELETE) の方針が、章「冪等性」の表にありません
# [NG] 34行目: 詳細定義「API-001」のリクエストに、オフセット方式のページングのパラメーター (例: offset、page) がありません
# [NG] 34行目: 詳細定義「API-001」のリクエストに、1ページの件数のパラメーター (例: limit) がありません
# [NG] 50行目: 詳細定義「API-002」の「PUT /v1/reservations」が、エンドポイント一覧の「POST /v1/reservations」 (22行目) と違います
# [NG] 67行目: エラーコード「RESERVATION_CONFLICT」がエラー体系の表に定義されていません
# [NG] 69行目: 詳細定義「API-009」がエンドポイント一覧にありません
# [NG] 69行目: 詳細定義「API-009」に「エラー」の見出しがありません
# [NG] 77行目: 詳細定義「API-009」の「レスポンス」が未設定です (「TODO」)
# [NG] 77行目: 未記入の印「TODO」が残っています
# [NG] 79行目: 章「エラー体系」に、エラーの本文の形がありません。JSON の例か、項目の表 (項目、型、説明) を書く
# [NG] 91行目: 「認可の判定」が未設定です (「調整中」)
# [NG] 97行目: 章「ページング」に「終端の判定:」の行がありません
# [NG] 101行目: 既定の件数 200 件が、上限の件数 100 件より多くなっています
# [NG] 111行目: 冪等性「API-002」の「方式」が未設定です (「未定」)
# [NG] 121行目: 「廃止の予告期間」に期間の数値と単位 (例: 6 か月) がありません
# NG: 21件
```

## システムテスト計画書の作成と検査 (system-test-plan)

テスト範囲・対象外・種別・環境・データ・体制・スケジュール・定量入退場基準・障害管理・リスクを必須10章で整備する（Claude Code: `/docs-tools:system-test-plan`、負荷試験の詳細は `performance-test-plan` を正本にする）。要件網羅性や工数・基準値の妥当性は人が確認する。

```sh
python3 plugins/docs-tools/skills/system-test-plan/scripts/system-test-check.py \
  plugins/docs-tools/skills/system-test-plan/samples/order-system-sample.md
# 検査: plugins/docs-tools/skills/system-test-plan/samples/order-system-sample.md
# NG: 0件

python3 plugins/docs-tools/skills/system-test-plan/scripts/system-test-check.py \
  plugins/docs-tools/tests/fixtures/system-test-bad.md
# 検査: plugins/docs-tools/tests/fixtures/system-test-bad.md
# [NG] 必須の章「リスク」がありません
# [NG] 7行目: 計画の前提の表の「テスト責任者」が「未定」です。役割かチーム名を書く
# [NG] 8行目: テスト期間「2026-08-28 から 2026-08-03」は開始日が終了日より後です
# [NG] 9行目: 最終更新日「2026年7月10日」が 2026-07-10 の形式 (YYYY-MM-DD) の実在する日付ではありません
# [NG] 11行目: 未記入の印「TODO」が残っています
# [NG] 15行目: 章「テスト範囲」の表に必須の列「根拠」がありません
# [NG] 17行目: 範囲ID「TR-001」を、どのテスト種別も参照していません。テスト種別の表の実施内容に書く
# [NG] 35行目: 環境の表の1行目で「本番との差異」が空です
# [NG] 35行目: 環境の表の「管理者」が「-」です。役割かチーム名を書く
# [NG] 47行目: 未記入の印「<連絡先>」が残っています
# [NG] 53行目: スケジュールの表の1行目は開始日「2026-08-14」が終了日「2026-08-03」より後です
# [NG] 59行目: 入退場基準「CR-001」の基準「環境が十分に整っていること」に数値と単位または件数がありません。完了率、件数、未解決障害数などで書く
# [NG] 60行目: 基準ID「CR-001」が重複しています (最初は59行目)
# [NG] 60行目: 入退場基準「CR-001」の基準「品質上問題ないこと」に数値と単位または件数がありません。完了率、件数、未解決障害数などで書く
# [NG] 62行目: 章「障害管理」に「障害票の置き場:」の行がありません
# [NG] 62行目: 章「障害管理」に「重大度の判定者:」の行がありません
# [NG] 66行目: 障害管理の重大度「1」の「初動連絡」「速やかに連絡」に時間または営業日の数値がありません
# [NG] 66行目: 障害管理の重大度「1」の「対応期限」「早めに直す」に時間または営業日の数値がありません
# NG: 18件
```

## Runbook の作成と検査 (runbook-writer)

障害対応・オンコール・エスカレーション用の運用 Runbook を必須9章で整備する（Claude Code: `/docs-tools:runbook-writer`、計画メンテナンスや定常作業の手順書には `doc-structure` の手順書テンプレートを使用）。コマンドの実機動作や監視閾値・連絡先の有効性は人が確認する。

```sh
python3 plugins/docs-tools/skills/runbook-writer/scripts/runbook-check.py \
  plugins/docs-tools/skills/runbook-writer/samples/runbook-sample.md
# 検査: plugins/docs-tools/skills/runbook-writer/samples/runbook-sample.md
# NG: 0件

python3 plugins/docs-tools/skills/runbook-writer/scripts/runbook-check.py \
  plugins/docs-tools/tests/fixtures/runbook-bad.md
# 検査: plugins/docs-tools/tests/fixtures/runbook-bad.md
# [NG] 必須の章「適用範囲」がありません
# [NG] 3行目: 運用の前提の表に「対象環境」がありません
# [NG] 7行目: 最終更新日「2026年3月12日」が 2026-03-12 の形式 (YYYY-MM-DD) の実在する日付ではありません
# [NG] 11行目: 未記入の印「TODO」が残っています
# [NG] 13行目: テンプレートの書き方の説明 (行頭が「>」の引用) が残っています。消す。人の発言などを引用するときは、コードブロックに入れる
# [NG] 17行目: 章「監視ポイント」の表に必須の列「正常値」、「警報の宛先」がありません
# [NG] 25行目: 未記入の印「<サービス名>」が残っています
# [NG] 27行目: エスカレーションの表に行がありません
# [NG] 44行目: 関係者連絡の表の1行目で「連絡先」が空です
# NG: 9件
```

## 脅威モデリング報告書の作成と検査 (threat-model-writer)

構成図や設計書から保護資産・信頼境界・データフロー・STRIDE 脅威・リスク評価・対策と受容判断を必須7章で整備する（Claude Code: `/docs-tools:threat-model-writer`、エージェント安全境界の定義には `harness-ja` の `security-model` を使用）。脅威の見落としや対策の実効性は設計レビューで人が確認する。

```sh
python3 plugins/docs-tools/skills/threat-model-writer/scripts/threat-model-check.py \
  plugins/docs-tools/skills/threat-model-writer/samples/llm-agent-sample.md
# 検査: plugins/docs-tools/skills/threat-model-writer/samples/llm-agent-sample.md
# NG: 0件

python3 plugins/docs-tools/skills/threat-model-writer/scripts/threat-model-check.py \
  plugins/docs-tools/tests/fixtures/threat-model-bad.md
# 検査: plugins/docs-tools/tests/fixtures/threat-model-bad.md
# [NG] 必須の章「保護資産」がありません
# [NG] 39行目: 脅威 ID「T-02」が重複しています (最初は 38行目)
# [NG] 40行目: 脅威「T-03」に対策も受容判断もありません
# [NG] 52行目: 脅威「T-01」のリスク「低」が、影響度 2 × 発生可能性 3 の判定「高」と違います
# [NG] 60行目: 未記入の印「TODO」が残っています
# [NG] 61行目: 章「対策と担当・期限」が、脅威一覧に存在しない ID「T-09」を参照しています
# NG: 6件
```

## 障害報告書の作成と検査 (write-postmortem)

障害の事実メモから個人を責めない（blameless）形式の障害報告書を必須6章で作成する（Claude Code: `/docs-tools:write-postmortem`）。敬称なしの個人名や定型語を使わない責任追及表現は人が確認する。

```sh
python3 plugins/docs-tools/skills/write-postmortem/scripts/postmortem-check.py \
  plugins/docs-tools/skills/write-postmortem/samples/postmortem-sample.md
# 検査: plugins/docs-tools/skills/write-postmortem/samples/postmortem-sample.md
# NG: 0件

python3 plugins/docs-tools/skills/write-postmortem/scripts/postmortem-check.py \
  plugins/docs-tools/tests/fixtures/postmortem-bad.md
# 検査: plugins/docs-tools/tests/fixtures/postmortem-bad.md
# [NG] 必須の章「影響範囲」がありません
# [NG] 7行目: タイムラインに時間帯 (JST、UTC など) が書いてありません。章の1文目に書く
# [NG] 11行目: タイムラインの時刻「9:52」が 2026-03-10 09:30 の形式 (YYYY-MM-DD HH:MM、24時間制) の実在する日時ではありません
# ...
```

## ライセンス

Apache License 2.0。`LICENSE` を参照。
