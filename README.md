# mamezou-agent-kit

mamezou が公開している AI エージェント向けの Skill・エージェント・hook 集です。SKILL.md 形式に対応する各種エージェントで利用でき、Claude Code ではこのリポジトリを marketplace として登録して必要なプラグインだけをインストールできます。

| プラグイン | 種類 | 働き |
|---|---|---|
| [harness-ja](plugins/harness-ja/) | hook + Skill | クラウド変更コマンド(az / aws / cdk)は、手順書の Read と `[change-go: <案件>]` だけの行がなければ実行させない。`.claude/` 配下の書き換えは、`[harness-go]` だけの行がなければ実行させない。人に届く送信・投稿のツールは既定で止め、送付文面の内部パスやローカル拡張子も止める。正式資料向けの語彙・日付検査は任意。hook の変更案を、過去の会話の記録で試してから入れる道具を含む。変更後の自己検証 Skill と脅威モデル・安全境界文書の導入 Skill を含む |
| [architecture-diagram](plugins/architecture-diagram/) | Skill | 構成図を draw.io で描くときの手順・原則・チェックリスト・テンプレート(AWS / Azure / ハイブリッド / オンプレミス。AWS 3 層、Azure ハブ&スポーク、オンプレミスと Azure の連携構成の編集用テンプレートを含む)と、図の検査スクリプト |
| [pptx-design](plugins/pptx-design/) | Skill | PowerPoint(.pptx)の視覚設計・ネイティブ図表・変形(Morph)と微小距離アニメーション制御・見せる資料から配る資料への変換・Copilot in PowerPoint 用カスタムスキル出力 |
| [ui-design](plugins/ui-design/) | Skill | 画面モード(Operate / Persuade / Read)と用途別骨格プリセット・`DESIGN.md` トークン定義で間隔・文字・配色の土台を固め、徹底的な引き算で迷わず使える画面 UI を設計・実装・レビューする Skill。過剰装飾・曖昧なボタン文言・根拠のない数字・レイアウトシフトに加え、`DESIGN.md` のスペーシング混在や WCAG コントラスト不足を検出する静的検査スクリプト (`ui_check.py`) 付き |
| [docs-tools](plugins/docs-tools/) | エージェント + Skill | 文書作業の分担。差分レビュー・リポジトリ調査の読み取り専用エージェント、長い資料の構成の骨子と点検、設計判断の記録(ADR)の作成と検査 (`adr-writer`)、個人を責めない (blameless) 形式の障害報告書 (ポストモーテム) の作成と構成検査 (`write-postmortem`)、障害対応メモからの社内向けポストモーテムと顧客向け障害報告書の作り分けと検査 (`incident-report-writer`)、障害対応・オンコール・エスカレーション用の運用 Runbook の作成と構成検査 (`runbook-writer`)、構成図や設計書からの脅威モデリング報告書の作成と検査 (`threat-model-writer`)、非機能要件定義書の作成と記入漏れ・曖昧表現の検査 (`nfr-writer`)、監視・SLO設計書の作成と構成検査 (`observability-design`)、システム移行・リリース切り替えのカットオーバー計画書の作成と構成検査 (`cutover-plan`)、性能・負荷試験計画書の作成と必須項目・数値基準の検査 (`performance-test-plan`)、REST API 設計書の作成と対応漏れ・矛盾の検査 (`api-design-writer`)、システムテスト全体計画書の作成と入退場基準・必須項目の検査 (`system-test-plan`)、計画の図解ページ作成、送付文面の実例利用と型と送付前チェック、作業ログ、前のセッションの会話の記録の検索、Codex CLI / Antigravity CLI (Gemini) へのクロスレビュー依頼 |
| [sdd](plugins/sdd/) | Skill | 実務フルスタックの仕様駆動開発(SDD)。案件規模に応じた3段階ティア(Lite / Standard / Enterprise)の初期化と進行ガイド (`sdd-init`)、機能要件・受け入れ条件定義書の作成と検査 (`req-writer`)、軽量1枚版と詳細ハブ版を備えた技術設計書の作成と検査 (`design-writer`)、データモデル・ER図・状態遷移設計書の作成と検査 (`data-design-writer`)、スコープ宣言と依存DAG検査を備えた実装タスク分解 (`task-planner`)、文書間トレーサビリティ・数値逆転・テストAC証跡・契約境界Git差分の横断検査 (`sdd-check`) |
| [agent-audit](plugins/agent-audit/) | Skill | 全 AI コーディングエージェント横断の棚卸し・監査。設定と履歴保持期間(最低6ヶ月)・過去ログ監査 (`agent-env-audit`、Linux / macOS / Windows 対応の読み取り専用収集スクリプトとレポート検査スクリプト付き)、コードベースの Slop 全件監査と別エージェント反証 (`slop-audit`)、遅い・不安定・無意味なテストの棚卸し (`test-purge-audit`)、放置 PR・Open Issue の承認ゲート付き棚卸し (`backlog-triage`)、クラウド課金と待ち時間の無駄棚卸し (`cost-latency-audit`) |
| [t3-team](plugins/t3-team/) | Skill | T3 Code 上の複数スレッド・スレッドグループ・定期タスクを、窓口スレッド(`👑 Maestro`)と案件別担当スレッドの2階層を基本に編成・点検する T3 Code 専用 Skill。共通安全境界・役割シート・引き継ぎメモ・定期タスク手順のテンプレートと、秘密情報混入や参照切れを検出するオフライン検査スクリプト (`t3-team-check.py`) 付き |

hook は操作と応答を検査して止める道具、Skill は作業のときに読み込まれる知識、エージェントは調査やレビューを引き受ける読み取り専用の分担先です。
エージェントごとの対応範囲は次のとおりです。

- `architecture-diagram`・`pptx-design`・`ui-design`・`sdd`・`agent-audit`: `SKILL.md` 形式(Agent Skills)に対応する各種エージェントで利用できます
- `docs-tools`: 収録 Skill は各種エージェントで利用できます。サブエージェント定義(`agents/`)と、Claude Code の会話の記録を読む機能(`session-recall`、`draft-precheck` の `code-origin.sh`)は Claude Code 前提です
- `harness-ja`: hook（クラウド変更・送付検査・SDD コミット前ゲート等）と `harness-init`・`harness-review`・`project-rules` は Claude Code 専用です。自己検証スキルを配置する `verify-init` と、指示ファイルを削ぎ落としつつ安全境界を整理する `security-model` は各種エージェントで利用できます
- `t3-team`: T3 Code 専用です。T3 Code 上で動く各種エージェント(Claude Code / Codex / Antigravity 等)から利用でき、`t3_project_*`・`t3_thread_*`・`schedule_task` などの T3 Code MCP ツールを前提とします

## インストール

### Claude Code(marketplace)

Claude Code を起動し、次のコマンドを実行します。install は必要なプラグインの分だけ実行します。

```
/plugin marketplace add mamezou/mamezou-agent-kit
/plugin install harness-ja@mamezou-agent-kit
/plugin install architecture-diagram@mamezou-agent-kit
/plugin install pptx-design@mamezou-agent-kit
/plugin install ui-design@mamezou-agent-kit
/plugin install docs-tools@mamezou-agent-kit
/plugin install sdd@mamezou-agent-kit
/plugin install agent-audit@mamezou-agent-kit
/plugin install t3-team@mamezou-agent-kit
```

harness-ja の導入後、利用者は利用側プロジェクトで `/harness-ja:harness-init` を実行します。
`/harness-ja:harness-init` はサンプル設定を複製するので、利用者はプロジェクト固有の設定
(手順書の場所、必読資料、送付文面の置き場)に書き換えて使います。設定ファイルがなければ hook は何もしません。

### SKILL.md 対応エージェント(GitHub Copilot / Codex / Antigravity など)

リポジトリを clone し、使うエージェントの skills ディレクトリへ Skill フォルダ(`SKILL.md` を直下に持つディレクトリ)を配置します。

| エージェント | プロジェクト共有(リポジトリ内) | 個人(全プロジェクト共通) |
|---|---|---|
| GitHub Copilot(VS Code / Copilot CLI 等) | `.github/skills/<スキル名>/`(または `.agents/skills/<スキル名>/`) | `~/.copilot/skills/<スキル名>/`(または `~/.agents/skills/<スキル名>/`) |
| OpenAI Codex | `.agents/skills/<スキル名>/` | `~/.agents/skills/<スキル名>/` |
| Google Antigravity | `.agents/skills/<スキル名>/` | `~/.gemini/config/skills/<スキル名>/`(または `~/.agents/skills/<スキル名>/`) |
| Claude Code(手動配置) | `.claude/skills/<スキル名>/` | `~/.claude/skills/<スキル名>/` |

`architecture-diagram`・`pptx-design`・`ui-design`・`t3-team`（T3 Code 利用時）はプラグイン直下に `SKILL.md` があるためフォルダごとコピーし、`docs-tools`（`plugins/docs-tools/skills/` 配下）や `harness-ja` の `verify-init`・`security-model`（`plugins/harness-ja/skills/` 配下）は必要な Skill フォルダをコピーします。

```sh
git clone https://github.com/mamezou/mamezou-agent-kit

# 例: GitHub Copilot(プロジェクト共有 .github/skills/)へ置く場合
mkdir -p .github/skills
cp -r mamezou-agent-kit/plugins/architecture-diagram .github/skills/architecture-diagram
cp -r mamezou-agent-kit/plugins/pptx-design .github/skills/pptx-design
cp -r mamezou-agent-kit/plugins/ui-design .github/skills/ui-design
cp -r mamezou-agent-kit/plugins/docs-tools/skills/doc-structure .github/skills/doc-structure
cp -r mamezou-agent-kit/plugins/docs-tools/skills/adr-writer .github/skills/adr-writer
cp -r mamezou-agent-kit/plugins/docs-tools/skills/write-postmortem .github/skills/write-postmortem
cp -r mamezou-agent-kit/plugins/docs-tools/skills/incident-report-writer .github/skills/incident-report-writer
cp -r mamezou-agent-kit/plugins/docs-tools/skills/runbook-writer .github/skills/runbook-writer
cp -r mamezou-agent-kit/plugins/docs-tools/skills/threat-model-writer .github/skills/threat-model-writer
cp -r mamezou-agent-kit/plugins/docs-tools/skills/nfr-writer .github/skills/nfr-writer
cp -r mamezou-agent-kit/plugins/docs-tools/skills/cutover-plan .github/skills/cutover-plan
cp -r mamezou-agent-kit/plugins/docs-tools/skills/observability-design .github/skills/observability-design
cp -r mamezou-agent-kit/plugins/docs-tools/skills/performance-test-plan .github/skills/performance-test-plan
cp -r mamezou-agent-kit/plugins/docs-tools/skills/api-design-writer .github/skills/api-design-writer

# 例: Codex / Antigravity / Copilot 共通の個人ディレクトリ(~/.agents/skills/)へ置く場合
mkdir -p ~/.agents/skills
cp -r mamezou-agent-kit/plugins/architecture-diagram ~/.agents/skills/architecture-diagram
```

Antigravity CLI(`agy`)では、`agy plugin install mamezou-agent-kit/plugins/docs-tools` や `agy plugin install mamezou-agent-kit/plugins/sdd` のようにプラグインディレクトリ単位での導入もできます。
詳細は各プラグインの README を参照してください。

### 仕様駆動開発(SDD)の進行と仕様・コード横断検査(sdd)

`sdd` プラグインは、要件定義から設計・タスク分解・実装・テストまでの流れを、機械検査つきの仕様書で駆動するための Skill 集です。
小規模開発では `req-writer`（機能要件・受け入れ条件 `REQ-001` / `AC-001-01`）→ `design-writer`（軽量版 1枚設計書）→ `task-planner`（実装タスク計画 `TASK-001`）の **3枚コース (Lite)** で完結し、中〜大規模開発 (Standard / Enterprise) では `data-design-writer`（データモデル・ER図・状態遷移）および `docs-tools` の非機能要件・ADR・REST API・脅威モデル・監視/SLO・全体テスト・負荷試験・カットオーバー・Runbook を組み合わせて一気通貫のトレーサビリティを構築します。

横断検査スクリプト `sdd-check.py` は python3(標準ライブラリだけ)でオフライン動作し、文書間の ID 参照切れ・失効 ID の現役参照・ティア別のカバレッジ漏れ・上流 `NFR` と下流 `SLO`/負荷試験の単位正規化つき数値逆転・完了タスクのテスト内 `AC-*` タグ証跡・契約境界パス(`db/migrations/**` 等)の Git 差分ドリフトを検査します。`harness-ja` と併用すると、`git commit` / `gh pr create` 前に自動検査する物理ゲート(`sddGate`)も有効化できます。

```sh
# 例: Codex / Antigravity 向けにプロジェクトへ配置し、仕様横断 + コード・Git差分検査を実行する
mkdir -p .agents/skills
cp -r mamezou-agent-kit/plugins/sdd/skills/sdd-init .agents/skills/
cp -r mamezou-agent-kit/plugins/sdd/skills/req-writer .agents/skills/
cp -r mamezou-agent-kit/plugins/sdd/skills/design-writer .agents/skills/
cp -r mamezou-agent-kit/plugins/sdd/skills/data-design-writer .agents/skills/
cp -r mamezou-agent-kit/plugins/sdd/skills/task-planner .agents/skills/
cp -r mamezou-agent-kit/plugins/sdd/skills/sdd-check .agents/skills/

python3 .agents/skills/sdd-check/scripts/sdd-check.py docs/sdd.json --code --diff origin/main
```

詳細は `plugins/sdd/README.md` を参照してください。

### 非機能要件定義書の作成(docs-tools の nfr-writer)

`nfr-writer` は、要件定義で漏れや曖昧さが出やすい非機能要件を、測れる目標値と検証方法まで決めて文書にする Skill です。
可用性、性能・拡張性、運用・保守性、移行性、セキュリティ、システム環境の6分類を扱います。
質問集(`references/hearing-questions.md`)で聞き取り、テンプレート(`templates/nfr.md`)に目標値、測定条件、検証方法、優先度、根拠、合意状況を書きます。答えの無い項目は推測で埋めず、未確認事項として残します。
架空の部品商社の受発注システムを題材にした記入済みサンプル(`samples/nfr-sample.md`)には、26 件の要件と、稼働率・RTO/RPO・バックアップの数値を突き合わせた計算があります。

作成手順はどのエージェントでも同じで、置き場と呼び方だけが違います。

| エージェント | 配置先 | 呼び方 |
|---|---|---|
| Claude Code | docs-tools プラグインを導入する(手動なら `.claude/skills/nfr-writer/`) | `/docs-tools:nfr-writer`(手動配置では `/nfr-writer`) |
| OpenAI Codex | `.agents/skills/nfr-writer/` または `~/.agents/skills/nfr-writer/` | 「nfr-writer の Skill で、このシステムの非機能要件定義書を作って」のように依頼する |
| Google Antigravity | `.agents/skills/nfr-writer/` または `~/.gemini/config/skills/nfr-writer/` | 同上 |
| GitHub Copilot | `.github/skills/nfr-writer/` または `~/.copilot/skills/nfr-writer/` | 同上 |

検査スクリプトは、分類の欠落、要件ID の重複、目標値や検証方法の未記入、「十分に」「高速に」など数値を伴わない表現を、行番号付きで報告します。
python3(標準ライブラリだけ)で動き、ネットワークへは接続しません。違反がなければ終了コード 0、違反があれば 1 を返します。

```sh
# 例: Codex / Antigravity 向けにプロジェクトへ置き、書いた定義書を検査する
mkdir -p .agents/skills
cp -r mamezou-agent-kit/plugins/docs-tools/skills/nfr-writer .agents/skills/nfr-writer
python3 .agents/skills/nfr-writer/scripts/nfr-check.py docs/requirements/nfr-order.md
```

検出できることとできないことは、`plugins/docs-tools/skills/nfr-writer/SKILL.md` の「検査スクリプト」の節にあります。

### 監視・SLO設計書の作成(docs-tools の observability-design)

`observability-design` は、サービスのメトリクス・ログ・トレース、監視項目、アラート条件、重大度、通知先、SLO/エラーバジェット、ダッシュボード要件を1本の監視・SLO設計書にまとめる Skill です。
テンプレート(`templates/observability-design.md`)を複製して、対象サービス・監視シグナル・重大度と通知先・アラート設計・SLOとエラーバジェット・ダッシュボード・運用と見直しの7章を埋めます。
架空の宿泊予約 Web サービスを題材にした記入済みサンプル(`samples/web-service-sample.md`)が、書き方の見本になります。
書き終えたら、同梱の検査スクリプトで、必須の章と表の欠落、メトリクス/ログ/トレースの不足、数値や単位の不備、通知先の未設定、ID の参照違反、未記入の印を確かめます。

作成手順はどのエージェントでも同じで、置き場と呼び方だけが違います。

| エージェント | 配置先 | 呼び方 |
|---|---|---|
| Claude Code | docs-tools プラグインを導入する(手動なら `.claude/skills/observability-design/`) | `/docs-tools:observability-design`(手動配置では `/observability-design`) |
| OpenAI Codex | `.agents/skills/observability-design/` または `~/.agents/skills/observability-design/` | 「observability-design の Skill で、このサービスの監視・SLO設計書を作って」のように依頼する |
| Google Antigravity | `.agents/skills/observability-design/` または `~/.gemini/config/skills/observability-design/` | 同上 |
| GitHub Copilot | `.github/skills/observability-design/` または `~/.copilot/skills/observability-design/` | 同上 |

```sh
# 例: Codex / Antigravity 向けにプロジェクトへ置き、書いた設計書を検査する
mkdir -p .agents/skills
cp -r mamezou-agent-kit/plugins/docs-tools/skills/observability-design .agents/skills/observability-design
python3 .agents/skills/observability-design/scripts/observability-check.py docs/observability/observability-booking.md
```

検出できることとできないことは、`plugins/docs-tools/skills/observability-design/SKILL.md` の「検査スクリプト」の節にあります。

### カットオーバー計画書の作成(docs-tools の cutover-plan)

`cutover-plan` は、システム移行やリリース切り替えのカットオーバー計画書を作る Skill です。
テンプレート(`templates/cutover-plan.md`)を複製して、移行範囲・前提条件・タイムライン(T-n から T+n)・作業手順と担当・Go/No-Go 判定基準・切り戻し手順(判断期限を含む)・切り替え後の確認項目・連絡体制の8章を埋めます。
架空の会員ポータルの会員データベースを、オンプレミスの DB サーバーからクラウドのマネージド DB へ移す計画を題材にした記入済みサンプル(`samples/cutover-plan-sample.md`)が、書き方の見本になります。
書き終えたら、同梱の検査スクリプトで、必須の章と表の欠落、時点の形と並び、切り戻しの判断条件・判断者・判断期限の定義漏れ、未記入の印、テンプレートの説明文の消し忘れを確かめます。
置き場と呼び方は他の Skill と同じで、Claude Code では `/docs-tools:cutover-plan` で呼びます。

```sh
# 例: Codex / Antigravity 向けにプロジェクトへ置き、書いた計画書を検査する
mkdir -p .agents/skills
cp -r mamezou-agent-kit/plugins/docs-tools/skills/cutover-plan .agents/skills/cutover-plan
python3 .agents/skills/cutover-plan/scripts/cutover-check.py docs/cutover/cutover-member-db-20261114.md
```

検出できることとできないことは、`plugins/docs-tools/skills/cutover-plan/SKILL.md` の「検査スクリプト」の節にあります。

### 性能・負荷試験計画書の作成(docs-tools の performance-test-plan)

`performance-test-plan` は、性能・負荷試験の目的、対象範囲、負荷モデル、利用者操作のシナリオ比率、応答時間・スループット・エラー率の合格基準、ボトルネック観測方法、実施環境、終了条件を漏れなく定義する Skill です。
テンプレート(`templates/performance-test-plan.md`)を複製して、目的と対象範囲・負荷モデル・試験シナリオ・合格基準・ボトルネック観測方法・実施環境・実施手順と終了条件・リスクと未確認事項の8章を埋めます。
架空の EC サイトの夏期セール前の負荷試験を題材にした記入済みサンプル(`samples/ec-site-sample.md`)には、想定同時利用者数 600 人、4つのシナリオ比率、合格基準、監視指標、本番との差異、正常終了・中断・再実施の条件があります。
書き終えたら、同梱の検査スクリプトで、必須の章と表の欠落、想定同時利用者数や時間の数値と単位、シナリオ比率の合計 100%、応答時間・スループット・エラー率の基準、観測指標、実施環境、終了条件、ID の参照切れ、未定の値、未記入の印を確かめます。

作成手順はどのエージェントでも同じで、置き場と呼び方だけが違います。

| エージェント | 配置先 | 呼び方 |
|---|---|---|
| Claude Code | docs-tools プラグインを導入する(手動なら `.claude/skills/performance-test-plan/`) | `/docs-tools:performance-test-plan`(手動配置では `/performance-test-plan`) |
| OpenAI Codex | `.agents/skills/performance-test-plan/` または `~/.agents/skills/performance-test-plan/` | 「performance-test-plan の Skill で、このサービスの負荷試験計画書を作って」のように依頼する |
| Google Antigravity | `.agents/skills/performance-test-plan/` または `~/.gemini/config/skills/performance-test-plan/` | 同上 |
| GitHub Copilot | `.github/skills/performance-test-plan/` または `~/.copilot/skills/performance-test-plan/` | 同上 |

検査スクリプトは python3(標準ライブラリだけ)で動き、ネットワークへは接続しません。違反がなければ終了コード 0、違反があれば 1 を返します。

```sh
# 例: Codex / Antigravity 向けにプロジェクトへ置き、書いた計画書を検査する
mkdir -p .agents/skills
cp -r mamezou-agent-kit/plugins/docs-tools/skills/performance-test-plan .agents/skills/performance-test-plan
python3 .agents/skills/performance-test-plan/scripts/performance-test-check.py docs/performance/performance-test-shop.md
```

検出できることとできないことは、`plugins/docs-tools/skills/performance-test-plan/SKILL.md` の「検査スクリプト」の節にあります。

### REST API 設計書の作成(docs-tools の api-design-writer)

`api-design-writer` は、要件メモや既存のエンドポイント一覧から、REST API の設計書を作る Skill です。
テンプレート(`templates/api-design.md`)を複製して、リソース設計・エンドポイント一覧・リクエスト/レスポンス定義・エラー体系・認証認可・ページング・冪等性・バージョニングと互換性方針・未確認事項の9章を埋めます。
架空の備品予約サービスを題材にした完成サンプル(`samples/equipment-booking-sample.md`)が、8つの操作の書き方の見本になります。
書き終えたら、同梱の検査スクリプトで、一覧と詳細定義の対応漏れ、パスの変数とパスパラメーターの食い違い、未定義のエラーコードの参照とステータスの食い違い、認可の欄の未記入と未定義のロール、ページングの方式と操作の食い違い、更新系の操作の冪等性の方針の欠落、未定の値、未記入の印を確かめます。
置き場と呼び方は他の Skill と同じで、Claude Code では `/docs-tools:api-design-writer` で呼びます。

検査スクリプトは python3(標準ライブラリだけ)で動き、ネットワークへは接続しません。違反がなければ終了コード 0、違反があれば 1 を返します。

```sh
# 例: Codex / Antigravity 向けにプロジェクトへ置き、書いた設計書を検査する
mkdir -p .agents/skills
cp -r mamezou-agent-kit/plugins/docs-tools/skills/api-design-writer .agents/skills/api-design-writer
python3 .agents/skills/api-design-writer/scripts/api-design-check.py docs/api/api-design-booking.md
```

検出できることとできないことは、`plugins/docs-tools/skills/api-design-writer/SKILL.md` の「検査スクリプト」の節にあります。

### システムテスト計画書の作成(docs-tools の system-test-plan)

`system-test-plan` は、システム開発案件のシステムテスト全体について、テスト範囲・対象外範囲・テスト種別・環境・テストデータ・体制・スケジュール・入退場基準・障害管理・リスクの10章を定義する Skill です。
テンプレート(`templates/system-test-plan.md`)を複製し、架空の部品商社の受発注システム刷新を題材にした記入済みサンプル(`samples/order-system-sample.md`)を参照して、実案件の全体計画を作ります。
性能・負荷試験を行う場合は、負荷モデルやシナリオ比率などの詳細を `performance-test-plan` の計画書へ分け、全体計画には実施範囲・成果物・依存関係・退場への影響だけを書きます。
書き終えたら、同梱の検査スクリプトで、必須の章と表の欠落、未記入欄、置き換え印 (プレースホルダー)、定量化されていないか向きが逆の入退場基準、ID の参照切れ、どのテスト種別も扱わない範囲、テストケース総数と種別件数の不整合、テスト期間とスケジュールの不整合、工程名または ENV/DAT の ID で書いた依存関係と日程・準備日の不整合などの日付の矛盾、担当や判定者の未定、障害管理の連絡・対応期限の数値不足を確かめます。

作成手順はどのエージェントでも同じで、置き場と呼び方だけが違います。

| エージェント | 配置先 | 呼び方 |
|---|---|---|
| Claude Code | docs-tools プラグインを導入する(手動なら `.claude/skills/system-test-plan/`) | `/docs-tools:system-test-plan`(手動配置では `/system-test-plan`) |
| OpenAI Codex | `.agents/skills/system-test-plan/` または `~/.agents/skills/system-test-plan/` | 「system-test-plan の Skill で、この案件のシステムテスト計画書を作って」のように依頼する |
| Google Antigravity | `.agents/skills/system-test-plan/` または `~/.gemini/config/skills/system-test-plan/` | 同上 |
| GitHub Copilot | `.github/skills/system-test-plan/` または `~/.copilot/skills/system-test-plan/` | 同上 |

検査スクリプトは python3(標準ライブラリだけ)で動き、ネットワークへは接続しません。違反がなければ終了コード 0、違反があれば 1 を返します。

```sh
# 例: Codex / Antigravity 向けにプロジェクトへ置き、書いた計画書を検査する
mkdir -p .agents/skills
cp -r mamezou-agent-kit/plugins/docs-tools/skills/system-test-plan .agents/skills/system-test-plan
python3 .agents/skills/system-test-plan/scripts/system-test-check.py docs/test/system-test-plan-order.md
```

検出できることとできないことは、`plugins/docs-tools/skills/system-test-plan/SKILL.md` の「検査スクリプト」の節にあります。

### 運用 Runbook の作成(docs-tools の runbook-writer)

`runbook-writer` は、障害対応・オンコール・エスカレーション用の運用 Runbook(運用手順書)を統一形式で整備する Skill です。
計画メンテナンスや定常作業の手順書には、`doc-structure` の手順書テンプレート(`outline-runbook.md` / `runbook-checklist.md`)を使います。
テンプレート(`templates/runbook.md`)を複製して、目的・適用範囲・監視ポイント・初動対応・エスカレーション・復旧手順・ロールバック・関係者連絡・参照先の9章を埋めます。
架空の予約サイトの本番運用を題材にした記入済みサンプル(`samples/runbook-sample.md`)に、監視の値、初動の操作、連絡順、復旧とロールバックの判断、関係者への連絡、参照先の具体例があります。
書き終えたら、同梱の検査スクリプトで、必須の章と表の欠落、必須の列の空欄、未記入の印、テンプレートの説明文の消し忘れを確かめます。

作成手順はどのエージェントでも同じで、置き場と呼び方だけが違います。

| エージェント | 配置先 | 呼び方 |
|---|---|---|
| Claude Code | docs-tools プラグインを導入する(手動なら `.claude/skills/runbook-writer/`) | `/docs-tools:runbook-writer`(手動配置では `/runbook-writer`) |
| OpenAI Codex | `.agents/skills/runbook-writer/` または `~/.agents/skills/runbook-writer/` | 「runbook-writer の Skill で、このサービスの Runbook を作って」のように依頼する |
| Google Antigravity | `.agents/skills/runbook-writer/` または `~/.gemini/config/skills/runbook-writer/` | 同上 |
| GitHub Copilot | `.github/skills/runbook-writer/` または `~/.copilot/skills/runbook-writer/` | 同上 |

検査スクリプトは python3(標準ライブラリだけ)で動き、ネットワークへは接続しません。違反がなければ終了コード 0、違反があれば 1 を返します。

```sh
# 例: Codex / Antigravity 向けにプロジェクトへ置き、書いた Runbook を検査する
mkdir -p .agents/skills
cp -r mamezou-agent-kit/plugins/docs-tools/skills/runbook-writer .agents/skills/runbook-writer
python3 .agents/skills/runbook-writer/scripts/runbook-check.py docs/runbook/runbook-booking.md
```

検出できることとできないことは、`plugins/docs-tools/skills/runbook-writer/SKILL.md` の「検査スクリプト」の節にあります。

### 脅威モデリング報告書の作成(docs-tools の threat-model-writer)

`threat-model-writer` は、構成図や設計書から、保護資産・信頼境界・データフロー・STRIDE による脅威・リスク評価・対策・残存リスクの受容判断を1本にまとめる Skill です。
テンプレート、STRIDE 別の脅威・対策カタログ、記入済みサンプル2種(Web アプリと API、LLM エージェントと外部ツールの連携)を同梱しています。
内容は防御と設計レビューの目的に限り、攻撃手順は扱いません。

Claude Code では `/docs-tools:threat-model-writer` で呼びます。ほかのエージェントでは、依頼文で Skill の名前を挙げます。
書き終えたら、同梱の検査スクリプトで章の欠落、未記入の印、脅威 ID の重複、存在しない ID への参照、対策も受容判断もない脅威などを確かめます。
検査スクリプトは python3(標準ライブラリだけ)で動き、ネットワークへは接続しません。違反がなければ終了コード 0、違反があれば 1 を返します。

```sh
# 例: Codex / Antigravity 向けにプロジェクトへ置き、書いた報告書を検査する
mkdir -p .agents/skills
cp -r mamezou-agent-kit/plugins/docs-tools/skills/threat-model-writer .agents/skills/threat-model-writer
python3 .agents/skills/threat-model-writer/scripts/threat-model-check.py docs/threat-model/threat-model-booking.md
```

検出できることとできないことは、`plugins/docs-tools/skills/threat-model-writer/SKILL.md` の「検査スクリプト」の節にあります。

### 障害報告書の作成(docs-tools の write-postmortem)

`write-postmortem` は、障害の事実メモから、個人を責めない(blameless)形式の障害報告書(ポストモーテム)を作る Skill です。
テンプレート(`templates/postmortem.md`)を複製して、概要・影響範囲・タイムライン・根本原因・対応・再発防止策の6章を埋めます。
架空の Web サービスの障害を題材にした完成サンプル(`samples/postmortem-sample.md`)が、書き方の見本になります。
書き終えたら、同梱の検査スクリプトで、章の欠落、タイムラインの時刻の形式、担当と期限のない再発防止策、個人を責める表現(役割名を使った書き方と、改行をまたぐ文を含む)、未記入の印、テンプレートの説明文の消し忘れを確かめます。

作成手順はどのエージェントでも同じで、置き場と呼び方だけが違います。

| エージェント | 配置先 | 呼び方 |
|---|---|---|
| Claude Code | docs-tools プラグインを導入する(手動なら `.claude/skills/write-postmortem/`) | `/docs-tools:write-postmortem`(手動配置では `/write-postmortem`) |
| OpenAI Codex | `.agents/skills/write-postmortem/` または `~/.agents/skills/write-postmortem/` | 「write-postmortem の Skill で、この事実メモから障害報告書を作って」のように依頼する |
| Google Antigravity | `.agents/skills/write-postmortem/` または `~/.gemini/config/skills/write-postmortem/` | 同上 |
| GitHub Copilot | `.github/skills/write-postmortem/` または `~/.copilot/skills/write-postmortem/` | 同上 |

検査スクリプトは python3(標準ライブラリだけ)で動き、ネットワークへは接続しません。違反がなければ終了コード 0、違反があれば 1 を返します。

```sh
# 例: Codex / Antigravity 向けにプロジェクトへ置き、書いた報告書を検査する
mkdir -p .agents/skills
cp -r mamezou-agent-kit/plugins/docs-tools/skills/write-postmortem .agents/skills/write-postmortem
python3 .agents/skills/write-postmortem/scripts/postmortem-check.py postmortem-20260310.md
```

検出できることとできないことは、`plugins/docs-tools/skills/write-postmortem/SKILL.md` の「検査スクリプト」の節にあります。

### 社内向け・顧客向け障害報告書の作り分け(docs-tools の incident-report-writer)

`incident-report-writer` は、1つの障害対応メモから、社内向けポストモーテムと顧客向け障害報告書を作り分ける Skill です。
社内の振り返りだけを残すときは `write-postmortem` を、顧客向けの報告書が要るときや、原因が調査中の段階で報告するときは、この Skill を使います。
テンプレート2種、架空の勤怠管理サービスの障害を題材にした入力メモ、そのメモから作った完成サンプル2種を同梱しています。
書き終えたら、同梱の検査スクリプトで、必須項目の欠落、時系列の逆転、復旧時間と時系列の不一致、確定していない原因の断定、2つの文書の食い違いを、行番号付きで確かめます。

| エージェント | 配置先 | 呼び方 |
|---|---|---|
| Claude Code | docs-tools プラグインを導入する(手動なら `.claude/skills/incident-report-writer/`) | `/docs-tools:incident-report-writer`(手動配置では `/incident-report-writer`) |
| OpenAI Codex | `.agents/skills/incident-report-writer/` または `~/.agents/skills/incident-report-writer/` | 「incident-report-writer の Skill で、このメモから社内向けと顧客向けの障害報告書を作って」のように依頼する |
| Google Antigravity | `.agents/skills/incident-report-writer/` または `~/.gemini/config/skills/incident-report-writer/` | 同上 |
| GitHub Copilot | `.github/skills/incident-report-writer/` または `~/.copilot/skills/incident-report-writer/` | 同上 |

検査スクリプトは python3(標準ライブラリだけ)で動き、ネットワークへは接続しません。違反がなければ終了コード 0、違反があれば 1 を返します。

```sh
# 例: Codex / Antigravity 向けにプロジェクトへ置き、書いた2つの文書を一緒に検査する
mkdir -p .agents/skills
cp -r mamezou-agent-kit/plugins/docs-tools/skills/incident-report-writer .agents/skills/incident-report-writer
python3 .agents/skills/incident-report-writer/scripts/incident-report-check.py \
  postmortem-INC-2026-014.md customer-report-INC-2026-014.md
```

検出できることとできないことは、`plugins/docs-tools/skills/incident-report-writer/references/checker-and-details.md` にあります。

## テスト

リポジトリの直下で次を実行すると、各プラグインのマニフェストと `SKILL.md` の整合性を検査できます。
Python 3.9 以上と `pytest` が要ります。テストはリポジトリ内のファイルだけを読み、ネットワークへは接続しません。

```sh
python3 -m pytest tests
```

主な検査項目は次のとおりです。

- 各プラグインの `plugin.json` が JSON として読め、`name`・`version`(SemVer 形式)・`description` を持つ
- `plugin.json` の `license`、各プラグインの `LICENSE`、README のライセンス表記が、リポジトリ直下と同じ Apache-2.0
- 各 `SKILL.md` のフロントマターに `name` と `description` があり、`name` がディレクトリ名と同じ
- `marketplace.json` の記載と hook が参照するパスが、各プラグインの実体と一致する

たとえば `plugins/pptx-design/.claude-plugin/plugin.json` の `version` を `0.1` にすると、`test_manifest_version_is_semver[pptx-design]` が失敗します。
検査項目の詳細と検出できないことは、`tests/test_plugin_manifests.py` の冒頭に書いてあります。

`tests/test_architecture_diagram_patterns.py` は、architecture-diagram の構成テンプレートの XML、必須要素、境界の内外の配置と親子関係、障害時に残る経路を検査します。

各プラグインのスクリプトの回帰テストは、各プラグインの README を参照してください。

## 動作環境

- Linux(bash、GNU coreutils、`jq`)。macOS は未検証
- architecture-diagram の PNG 書き出しには Draw.io Desktop が必要(プラグインの README 参照)
- pptx-design の OOXML 検査・変換は python3(標準ライブラリのみ)で動作し、PNG 書き出しには LibreOffice + `pdftoppm`(Windows は PowerPoint)を使う(プラグインの README 参照)
- docs-tools の `/docs-tools:codex-review` には Codex CLI が必要。利用者が明示して呼んだときだけ使い、成果物を外部サービスへ送る点を承知のうえで使う(プラグインの README 参照)

## ライセンス

Apache-2.0
