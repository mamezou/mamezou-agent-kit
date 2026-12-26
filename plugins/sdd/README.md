# sdd

仕様を正本 (Single Source of Truth) として、要件定義・設計・タスク分解・実装・テスト・横断整合検査を一気通貫で回す **仕様駆動開発 (Spec-Driven Development: SDD)** 用の Skill 6 本です。

- **推測で埋めさせないヒアリングと機械検査**: 要件定義 (`req-writer` / `nfr-writer`) では未確定の値を `未確認 (Q-001)` として退避し、設計書 (`design-writer` / `data-design-writer` / `api-design-writer`) では仮の値と「未確認事項」の表で確認先・期限を管理します。各文書に必須章・未記入欄・ID 参照切れ・図表不一致を行番号付きで弾く Python 標準ライブラリ製チェッカーを備えています。
- **3段階ティア (Lite / Standard / Enterprise)**: 小規模開発は `req → design (軽量版) → tasks` の **3枚だけ** で軽快に回せ、中〜大規模開発では `docs-tools`（非機能要件・ADR・REST API・脅威モデル・監視/SLO・全体テスト・負荷試験・カットオーバー・Runbook）、`architecture-diagram`、`harness-ja` と段階的に連結できます。
- **寿命別 3 層モデルと Day-2 改修対応**: システムの現在姿を表す正本 (`docs/`) はブランチ上で直接更新して `git diff` で差分レビューし、`ADR` は追記型履歴、`tasks.md` は変更・マイルストーン単位（`対象スコープ: 全体` または変更対象の `REQ-xxx` 指定）で運用します。既存コードへの途中導入 (Brownfield) にも対応します。
- **マルチエージェント & 単体コピー対応**: すべての検査スクリプトは Python 3.9 以上の標準ライブラリだけでオフライン動作し、他のスキルを `import` しません。Claude Code のプラグイン導入のほか、OpenAI Codex・Google Antigravity・GitHub Copilot へ必要な Skill フォルダだけをコピーして使えます。

## 使い方

### Claude Code (marketplace)

```
/plugin marketplace add mamezou/mamezou-agent-kit
/plugin install sdd@mamezou-agent-kit
```

Standard / Enterprise ティアを使う場合は、あわせて `docs-tools`（必要に応じて `architecture-diagram`・`harness-ja`）も導入します。

```
/plugin install docs-tools@mamezou-agent-kit
/plugin install harness-ja@mamezou-agent-kit
```

### SKILL.md 対応エージェント (Codex / Antigravity / GitHub Copilot など)

`plugins/sdd/skills/` 配下の Skill フォルダを、各エージェントの skills ディレクトリ（`.agents/skills/`、`.github/skills/`、`~/.agents/skills/` 等）へコピーします。Antigravity CLI では `agy plugin install mamezou-agent-kit/plugins/sdd` でも導入できます。

```sh
mkdir -p .agents/skills
cp -r mamezou-agent-kit/plugins/sdd/skills/sdd-init .agents/skills/
cp -r mamezou-agent-kit/plugins/sdd/skills/req-writer .agents/skills/
cp -r mamezou-agent-kit/plugins/sdd/skills/design-writer .agents/skills/
cp -r mamezou-agent-kit/plugins/sdd/skills/data-design-writer .agents/skills/
cp -r mamezou-agent-kit/plugins/sdd/skills/task-planner .agents/skills/
cp -r mamezou-agent-kit/plugins/sdd/skills/sdd-check .agents/skills/
```

## 3段階ティアの構成

| 文書・工程 | 使う Skill | Lite (軽量3枚) | Standard (標準Web/API) | Enterprise (フルコース) |
|---|---|:---:|:---:|:---:|
| ティア選定・初期化 (`docs/sdd.json`) | `sdd:sdd-init` | 任意 | ○ | ○ |
| 機能要件・受け入れ条件 (`REQ` / `AC`) | `sdd:req-writer` | **必須 (1枚目)** | **必須** | **必須** |
| 非機能要件 (`NFR`) | `docs-tools:nfr-writer` | - | **必須** | **必須** |
| 技術設計・フロー (`CMP` / `FLW`) | `sdd:design-writer` | **必須 (`軽量` 2枚目)** | **必須 (`詳細`)** | **必須 (`詳細`)** |
| 設計判断記録 (`ADR`) | `docs-tools:adr-writer` | - | 条件付き | **必須** |
| データモデル・状態遷移 (`TBL` / `STM`) | `sdd:data-design-writer` | *(軽量設計に内包)* | 条件付き | **必須** |
| REST API 設計 (`API`) | `docs-tools:api-design-writer` | *(軽量設計に内包)* | 条件付き | 条件付き |
| 構成図 (draw.io) | `architecture-diagram` | - | 任意 | 推奨 |
| 脅威モデリング / 監視・SLO | `docs-tools:threat-model-writer`<br>`docs-tools:observability-design` | - | 任意 | **必須** |
| 実装・検証タスク分解 (`TASK`) | `sdd:task-planner` | **必須 (3枚目)** | **必須** | **必須** |
| 全体テスト計画 / 運用 Runbook | `docs-tools:system-test-plan`<br>`docs-tools:runbook-writer` | - | 任意 | **必須** |
| 性能・負荷試験計画 / カットオーバー計画 | `docs-tools:performance-test-plan`<br>`docs-tools:cutover-plan` | - | 任意 | 条件付き |
| 横断トレーサビリティ・Spec Drift 検査 | `sdd:sdd-check` | **必須** | **必須** | **必須 (`--release` 含む)** |

## 収録物

| パス | 内容 |
|---|---|
| `skills/sdd-init/SKILL.md` | 新規開発 (0→1) と既存改修 (Brownfield) のティア判定、`docs/sdd.json` 配置、フェーズ進行・ゲート運用の手順 |
| `skills/sdd-init/templates/sdd.json` | ティア、正本パス、アクティブな `tasks.md`、契約境界パス (`contractBoundaries`) を定義する JSON マニフェスト雛形 |
| `skills/sdd-init/references/*` | `harness-ja` 連携設定例 (`harness-sdd-snippet.json`) と GitHub Actions CI 設定例 (`github-actions-sdd.yml`) |
| `skills/req-writer/SKILL.md` | 機能要件・受け入れ条件定義書を作る手順。EARS 指針、Given/When/Then 受け入れ条件、`未確認 (Q-001)` の扱い |
| `skills/req-writer/references/hearing-questions.md` | スコープ・アクター・業務ルール・異常系・受け入れ条件のヒアリング質問集 |
| `skills/req-writer/templates/req.md` | 必須7章 (目的とスコープ、アクターと用語定義、機能要件一覧、受け入れ条件、画面・業務ルール補足、非機能・外部制約への参照、未確認事項) のテンプレート |
| `skills/req-writer/samples/booking-req-sample.md` | 架空の備品予約サービスを題材にした完成サンプル (`REQ-001`〜`REQ-006`、受け入れ条件 14 件) |
| `skills/req-writer/scripts/req-check.py` | 機能要件定義書の機械検査。必須章、未定義アクター、有効 `REQ` の `AC` 欠落、曖昧語、未確認事項の不整合、未記入印を検査する |
| `skills/design-writer/SKILL.md` | 技術設計書を作る手順。Lite 1枚版 (`軽量`) と Standard/Enterprise ハブ版 (`詳細`) の 2 テンプレート制 |
| `skills/design-writer/templates/design-*.md` | `design-light.md` (必須6章) と `design-full.md` (必須7章・Mermaid 図・関連設計書マップ) |
| `skills/design-writer/samples/booking-design-*.md` | 備品予約サービスの軽量版・詳細版の完成サンプル (`CMP-001`〜`CMP-004`, `FLW-001`〜`FLW-003`) |
| `skills/design-writer/scripts/design-check.py` | 技術設計書の機械検査 (`--mode auto\|light\|full`)。必須章、`CMP`/`FLW` ID と `REQ` 対応付け、Mermaid 図種別、横断方針の見出し語を検査する |
| `skills/data-design-writer/SKILL.md` | データモデル・DB スキーマ・状態遷移設計書を作る手順 |
| `skills/data-design-writer/templates/data-design.md` | 必須7章 (データ設計方針、エンティティ・テーブル一覧、ER図、テーブル詳細定義、状態遷移設計、保持期間・個人情報・移行方針、未確認事項) のテンプレート |
| `skills/data-design-writer/samples/booking-data-sample.md` | 備品予約サービスの完成サンプル (`TBL-001`〜`TBL-004`、`STM-001`〜`STM-002`、個人情報削除方針) |
| `skills/data-design-writer/scripts/data-design-check.py` | データ設計書の機械検査。一覧と詳細の 1:1 対応、Mermaid `erDiagram` と一覧の整合、主キー・外部キー・インデックス対象カラムの実在、個人情報ありテーブルの保護言及を検査する |
| `skills/task-planner/SKILL.md` | 確定した仕様から実装・検証タスク計画書 (`tasks.md`) を作る手順。`全体` / 個別 `REQ` / `仕様変更なし` のスコープ宣言とテスト内 `AC-*` タグ規約 |
| `skills/task-planner/templates/tasks.md` | 必須5章 (実装順序と方針、タスク一覧、タスク詳細と完了条件、統合検証チェック、ブロッカー・未確認事項) のテンプレート |
| `skills/task-planner/samples/booking-tasks-sample.md` | 備品予約サービスの完成サンプル (`TASK-001`〜`TASK-006`) |
| `skills/task-planner/scripts/task-check.py` | タスク計画書の機械検査。一覧と詳細の 1:1 対応、依存 `TASK` の DAG 循環検出、未完了タスクに依存する完了タスクの順序矛盾、スコープ内 `REQ` の割当漏れを検査する |
| `skills/sdd-check/SKILL.md` | 複数仕様書の横断トレーサビリティ・数値逆転・テスト `AC` 証跡・契約境界 Git 差分ドリフトを検査する手順 |
| `skills/sdd-check/scripts/sdd-check.py` | 4層横断チェッカー (`--tier`, `--code`, `--code-all`, `--diff`, `--staged`, `--release`, `--allow-spec-unchanged`) |
| `skills/sdd-check/samples/*` | マニフェスト不要の 3 枚一貫サンプル (`lite-booking/`) と、`docs-tools` 形式を含む 14 文書フルコース一貫サンプル (`enterprise-booking/`) |
| `tests/*` | 各チェッカーの `pytest` 回帰テストと `tests/run.sh` |

## 実行例

リポジトリの直下で次を実行すると、各単体サンプルと横断サンプルを検査できます。

```sh
# 個別仕様書の単体検査
python3 plugins/sdd/skills/req-writer/scripts/req-check.py \
  plugins/sdd/skills/req-writer/samples/booking-req-sample.md
python3 plugins/sdd/skills/design-writer/scripts/design-check.py \
  plugins/sdd/skills/design-writer/samples/booking-design-full-sample.md
python3 plugins/sdd/skills/data-design-writer/scripts/data-design-check.py \
  plugins/sdd/skills/data-design-writer/samples/booking-data-sample.md
python3 plugins/sdd/skills/task-planner/scripts/task-check.py \
  plugins/sdd/skills/task-planner/samples/booking-tasks-sample.md

# Lite 3枚コースのゼロ設定横断検査
python3 plugins/sdd/skills/sdd-check/scripts/sdd-check.py \
  plugins/sdd/skills/sdd-check/samples/lite-booking

# Enterprise フルコースの横断・リリース判定ゲート検査
python3 plugins/sdd/skills/sdd-check/scripts/sdd-check.py \
  plugins/sdd/skills/sdd-check/samples/enterprise-booking/sdd.json --release
```

実装リポジトリでテスト内の `AC-*` タグ証跡と契約境界の仕様更新漏れを検査するときは `--code --diff` を付けます。

```sh
python3 .agents/skills/sdd-check/scripts/sdd-check.py docs/sdd.json --code --diff origin/main
```

Claude Code で `harness-ja` プラグインを併用する場合は、`sdd-check` スキルを対象リポジトリの `.agents/skills/sdd-check/` へコピー（または `sddGate.checkScript` にパスを指定）したうえで、`.claude/harness.json` の `requireReading.rules` でコード編集前の仕様書 `Read` を強制し、`sddGate.enabled: true` にすることで `git commit` / `gh pr create` 実行前に `sdd-check.py` を物理ゲートとして自動実行できます（設定例は `skills/sdd-init/references/harness-sdd-snippet.json`）。CI で各単体チェッカーも実行する場合は、使う各スキルも `.agents/skills/` へコピーしてコミットします。

## テスト

リポジトリの直下から実行します。ネットワークへは接続しません。

```sh
python3 -m pytest plugins/sdd/tests
bash plugins/sdd/tests/run.sh
```

## ライセンス

Apache License 2.0。`LICENSE` を参照。
