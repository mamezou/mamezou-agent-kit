---
name: sdd-init
description: "仕様駆動開発 (SDD) を始める、既存リポジトリへ段階導入する、またはフェーズ進行とゲート合否を案内するときに使う。「SDD を始めたい」「仕様駆動開発を導入」「sdd.json を作って」「ティアを選びたい」「既存コードに仕様を入れたい」「次のフェーズに進んでよいか確認して」で発動する。新規開発 (0→1) と既存コード改修 (Brownfield 部分導入) の両方に対応し、案件規模から Lite・Standard・Enterprise の3段階ティアを選んで docs/sdd.json を配置し、単体検査から横断トレーサビリティ検査、テストコードへの AC-* タグ付け実装、Spec Drift 検査、verify スキル実行までの進行をオーケストレーションする。"
---

# 仕様駆動開発 (SDD) の初期化と進行ガイド

仕様を正本 (Single Source of Truth) とし、要件定義・設計・タスク分解・実装・自動テスト・運用資料を ID で双方向に結び付けて進める仕様駆動開発 (Spec-Driven Development: SDD) の開始と進行を案内する。
新規開発 (0→1) だけでなく、仕様書が存在しない既存リポジトリへの段階導入 (Brownfield 部分導入) や、外部仕様を変えない内部リファクタリングにも対応する。

この文書の「Skill のフォルダ」は、この SKILL.md があるディレクトリを指す。手順は Claude Code、Codex、Antigravity、GitHub Copilot のどれでも同じで、違うのは置き場と呼び方だけである。置き場と呼び方は末尾の「対応エージェント別の使い方」に書く。

## 収録物

| パス (Skill のフォルダから) | 内容 |
|---|---|
| `templates/sdd.json` | リポジトリの `docs/sdd.json` に配置する SDD マニフェストの整形済み JSON 雛形 (`tier: "standard"` 既定) |
| `references/harness-sdd-snippet.json` | `harness-ja` を使う案件で `.claude/harness.json` に追加する `requireReading.rules` (`src/*` 編集前の仕様・タスク Read 強制) と `sddGate` の設定例 |
| `references/github-actions-sdd.yml` | GitHub Actions で Python 標準ライブラリだけで各単体 `*-check.py` と `sdd-check.py docs/sdd.json --code --diff origin/main` を実行する CI 設定例 |

## 3段階ティアの選び方

案件の規模・データ永続化の有無・運用リスクを聞き取り、過剰な文書作成を避けて最適なティアを選ぶ。迷ったときは小さく始め、後から上位ティアへ引き上げてよい。`sdd-check.py` のティア別必須文書定義とも完全一致している。

| ティア | 向いている案件 | 必須文書 (`sdd-check.py` 必須) と条件付き文書 | 必要なプラグイン |
|---|---|---|---|
| **Lite** (`"lite"` / 3枚コース) | 社内ツール、CLI、PoC、単機能マイクロサービス、Brownfield 改修の初回導入 | **必須 (`req, design, tasks`)**:<br>1. 機能要件・受け入れ条件 (`req-writer`)<br>2. 軽量技術設計 `design-light` (`design-writer`)<br>3. 実装タスク計画 (`task-planner` / 全タスク完了アーカイブ時は `activeTasks: []` 可) | `sdd` 単体で完結 |
| **Standard** (`"standard"` / 標準コース) | RDB と REST API を持つ一般的な Web サービス・業務アプリケーション開発 (既定) | **必須 (`req, nfr, design, tasks`)**:<br>1. 機能要件 (`req-writer`)<br>2. 非機能要件 (`nfr-writer`)<br>3. 詳細技術設計 `design-full` (`design-writer`)<br>4. 実装タスク計画 (`task-planner` / 完了アーカイブ時は `activeTasks: []` 可)<br>**条件付き**:<br>- `data`: 永続化データがある場合 (`data-design-writer`)<br>- `api`: 外部・内部 API がある場合 (`api-design-writer`)<br>- `adr`: 技術選定・方式判断がある場合 (`adr-writer`) | `sdd` + `docs-tools` |
| **Enterprise** (`"enterprise"` / フルコース) | 基幹システム刷新、個人情報や決済を扱う本番サービス、データ移行・複数チーム体制を伴う大規模案件 | **必須 (`req, nfr, design, data, adr, threatModel, observability, systemTest, runbook, tasks`)**:<br>1. 機能要件 (`req-writer`) / 2. 非機能要件 (`nfr-writer`)<br>3. 詳細技術設計 (`design-writer`) / 4. データ設計 (`data-design-writer`)<br>5. 設計判断記録 (`adr-writer`) / 6. 脅威モデル (`threat-model-writer`)<br>7. 可観測性・SLO 設計 (`observability-design`)<br>8. システムテスト計画 (`system-test-plan`)<br>9. 障害対応 Runbook (`runbook-writer`)<br>10. 実装タスク計画 (`task-planner` / 完了アーカイブ時は `activeTasks: []` 可)<br>**条件付き**:<br>- `api`: API がある場合 (`api-design-writer`)<br>- `performanceTest`: 性能目標の負荷検証を伴う場合 (`performance-test-plan`)<br>- `cutover`: データ移行・本番切り替えを伴う場合 (`cutover-plan`)<br>*(補助: 全体構成図の作成には `architecture-diagram` を併用可)* | `sdd` + `docs-tools` (+ `architecture-diagram` / `harness-ja`) |

## 導入パターン別の進め方

### パターン A: 新規開発 (0→1 / Greenfield)

1. 案件の性質からティア (`lite` / `standard` / `enterprise`) を決め、`templates/sdd.json` を `docs/sdd.json` にコピーする。
2. `docs/sdd.json` の `system` と `specs` の各パス（雛形の `docs/requirements/req-<system>.md` 等）および `contractBoundaries[].requiredSpecs` を**必ず案件の実ファイルパスに書き換え**、選択ティアで使わない `specs` の項目は `null` に設定する (Lite なら `requirements` と `design` だけを実パスにし、他は `null` にする)。
3. `codeSync` の `sourceGlobs`、`testGlobs`、`contractBoundaries` (API ルーティング、スキーマ定義、マイグレーションなど仕様契約の境界パス) を予定ディレクトリに合わせる。
4. 上流フェーズから順に Skill を呼び出し、この文書後半の「フェーズ進行とゲート条件」を1段ずつ通過しながら実装へ進む。`tasks.md` の `対象スコープ` は `全体` にする。

### パターン B: 既存コード改修 (Brownfield 部分導入 / Day-2 機能追加)

既存コード全体を一度に仕様書へ起こす必要はない。**今回変更する機能・契約境界だけ**を対象に、まずは `tier: "lite"` から段階的に引き上げる。

1. まずは **`tier: "lite"`** で `docs/sdd.json` を配置し、`specs` のパスを実ファイル名に書き換え、未整備の文書キーは `null` にする (`"standard"` は `nfr` が必須となるため、途中導入時はまず `"lite"` で始め、`data` や `api`、`nfr` が揃った段階で `"standard"` → `"enterprise"` へ引き上げる)。
2. 今回追加・変更する機能要件だけを `req-writer` で `REQ-xxx` / `AC-xxx-xx` として定義 (または追記) し、影響する設計箇所だけを更新する。
3. `task-planner` で作成するタスク計画書の `対象スコープ` には、`全体` ではなく `REQ-005, REQ-012`（または `AC-005-01`）のように**今回扱う ID だけ**を省略せず列挙する。これにより、未整備の既存機能に引きずられず今回のスコープだけで厳密なトレーサビリティ検査を通せる。
4. 外部仕様・API 契約・データ制約を一切変えない内部リファクタリングの場合は、`tasks.md` の `対象スコープ` を `仕様変更なし` にし、`仕様変更なし理由` に具体的な根拠を書く。なお **`対象スコープ: 仕様変更なし` が免除するのは一般ソースコード (`sourceGlobs`) 変更時の警告のみであり、`contractBoundaries`（DB マイグレーションや API 境界パス）の変更は引き続きブロックする**。契約境界ファイル自体の内部整理（ルーター分割やコメント整形など外部契約を変えない変更）を行う場合のみ、`sdd-check.py` に `--allow-spec-unchanged` を明示して実行する。

## `docs/sdd.json` の構成

`templates/sdd.json` を複製し、`docs/requirements/req-<system>.md` などの雛形パスや `requiredSpecs` を**必ずプロジェクトの実パスに書き換える**。主な設定項目は次のとおり。

- `version`: スキーマ版 (`1` 固定)
- `system`: 対象システム名。各仕様書先頭の前提表にある `対象システム` / `システム名` と表記をそろえる
- `tier`: `"lite"`、`"standard"`、`"enterprise"` のどれか
- `specs`: 各正本文書の相対パス（単一文字列または複数ファイル配列。`adrDir` は ADR ディレクトリ）。ティアで使わない文書や未整備の文書は `null` にする
- `activeTasks`: 現在進行中の実装タスク計画書のパス配列 (例: `["docs/tasks/tasks.md"]`)。全タスクが完了し `docs/tasks/archive/` へ移した待機期間は明示的な空配列 `[]` にできる
- `codeSync`:
  - `sourceGlobs`: 実装ソースコードの glob 配列
  - `testGlobs`: 自動テストコード (`AC-xxx-xx` タグ走査対象) の glob 配列
  - `contractBoundaries`: API エンドポイント定義や DB マイグレーションなど、変更時に対応する正本仕様書の同時更新を必須とする契約境界ルールの配列。各要素に `codeGlob` (対象コードの glob)、`requiredSpecs` (更新を求める仕様書の実パス配列)、`severity` (`"error"` または `"warn"`) を書く。`対象スコープ: 仕様変更なし` でも免除されず、境界自体の内部整理には `--allow-spec-unchanged` を要する
  - `generalCodeSeverity`: 契約境界以外の一般ソース変更時に仕様更新がない場合の扱い (`"warn"` または `"error"`)

## フェーズ進行とゲート条件

前のフェーズのゲートを通過してから次のフェーズへ進む。未確定事項がある場合は推測で仕様を捏造せず、各文書の「未確認事項」に確認先と期限を付けて記録し、依頼者の合意を取る。

```
[Phase 1: 要件定義] ──(単体 *-check.py 合格 & 合意)──▶ [Phase 2: 設計]
       │
       ▼ (単体 *-check.py 全件合格)
[Phase 3: タスク分解] ──(task-check.py + sdd-check.py 合格)──▶ [Phase 4: 実装 + AC タグ付きテスト]
       │
       ▼ (sdd-check.py --code --diff 合格 + verify 実行)
[Phase 5: PR / リリース判定]
```

| フェーズ | 行う作業 | 次へ進むゲート条件 |
|---|---|---|
| **1. 要件定義** | `req-writer` で EARS 指針の `REQ-*` と Given/When/Then 形式の `AC-*` を定義する。Standard 以上は `nfr-writer` で定量的な `NFR-*` も定義する | `req-check.py` (および `nfr-check.py`) が `NG: 0件` で合格し、スコープと優先度に依頼者が合意している |
| **2. 設計** | Lite は `design-writer` の軽量版 (`design-light`)、Standard 以上は詳細版 (`design-full`) + `data-design-writer` + `api-design-writer` + `adr-writer`、Enterprise はさらに構成図・脅威モデル・可観測性・テスト計画・移行・Runbook を作成する | 作成した全設計書の同梱 `*-check.py` がすべて `NG: 0件` で合格している |
| **3. タスク分解** | `task-planner` で `docs/tasks/tasks.md` を作成し、`docs/sdd.json` の `activeTasks` に設定する。対象スコープの `REQ-*` / `AC-*` と設計 ID を依存 DAG 付きの `TASK-*` へ割り当てる | 1. `task-check.py` が `NG: 0件` (循環依存なし・スコープ漏れなし)<br>2. `sdd-check.py docs/sdd.json` が `NG: 0件` (文書間 ID 参照切れ・未割り当て REQ/AC・数値逆転なし) |
| **4. 実装・テスト** | `TASK-*` の依存順に従って実装する。**自動テストの関数名・docstring・コメントに必ず対象の `AC-xxx-xx` タグを記載**し、タスクごとの `検証コマンド:` を通してから `tasks.md` の状態を `完了` に更新する | 依存先タスクがすべて `完了` であり、追加・変更した全テストがローカルで PASS している |
| **5. 横断検査・自己検証** | 全体テスト、Spec Drift 検査、およびリポジトリの自己検証スキルを実行する | 1. 全文書の単体 `*-check.py` が `NG: 0件`<br>2. `sdd-check.py docs/sdd.json --code --diff <比較元ブランチ>` が `NG: 0件` (全有効 `AC-*` のテスト証跡あり、契約境界の無断変更なし)<br>3. `verify` スキル (`verify-init` で配置、無ければ同等のローカル検査＋異常系試行) が完了し証跡を報告できる |

## ガードレールと CI 自動化の設定

### 1. `harness-ja` による編集前 Read 強制とコミット前 SDD ゲート (Claude Code)

Claude Code で `harness-ja` プラグインを併用する場合は、まず `sdd-check` スキルをリポジトリ内の `.agents/skills/sdd-check/` へコピー（または `sddGate.checkScript` を実配置パスに変更）したうえで、`references/harness-sdd-snippet.json` の設定をプロジェクトの `.claude/harness.json` に組み込む。

- `requireReading.rules`: `*/src/*` 編集前に `docs/requirements/*.md` と `docs/tasks/*.md` の Read を強制し、仕様とタスク計画を読まずにいきなりコードを書き始める動作を hook で物理的に防止する
- `sddGate`: `enabled: true` にすると、`git commit` や `gh pr create` の実行直前に `sdd-check.py` を自動実行し、不整合があればコミットを止める (緊急時のみ依頼者が `[hook-bypass: sdd-check]` だけの行を入力して1回だけ回避可能)
  - `args` の `"--diff"` は比較元ブランチ省略時に `origin/HEAD` や `origin/main` 等のベースブランチ自動検出＋ステージ済み・未ステージ差分を検査する。明示的な比較元を指定したい場合は `["docs/sdd.json", "--code", "--diff", "origin/main"]` のように引数要素を追加し、`docs/sdd.json` のパスもリポジトリの実配置パスに合わせる

あわせて `/harness-ja:verify-init` を実行して `.agents/skills/verify/SKILL.md` を配置しておくと、Phase 5 の自己検証を定型化できる。

### 2. GitHub Actions による CI ゲート

CI ランナー上にはプラグインキャッシュが存在しないため、リポジトリの `.agents/skills/` 配下に `sdd-check` および案件で使う各単体検査スキル（`req-writer`、`design-writer`、`data-design-writer`、`task-planner` など）をフォルダごとコピーしてコミットしたうえで、`references/github-actions-sdd.yml` を `.github/workflows/sdd-check.yml` として配置する。外部パッケージのインストールなしで Python 標準ライブラリだけで各 `*-check.py`（`specs` が単一文字列でも配列でも全ファイルを走査）と `sdd-check.py docs/sdd.json --code --diff origin/main` をプルリクエストごとに自動検査できる (`git diff` 比較のため `actions/checkout@v4` には `fetch-depth: 0` を指定する)。

## 対応エージェント別の使い方

どのエージェントでも、ティア構成・`docs/sdd.json`・検査スクリプトの使い方は同じである。
Lite コースは `sdd` の6つの Skill フォルダ (`sdd-init`、`req-writer`、`design-writer`、`data-design-writer`、`task-planner`、`sdd-check`) だけで動作する。Standard / Enterprise を使う場合は、`docs-tools` や `architecture-diagram` の対象 Skill も同じ skills ディレクトリへ配置する。

| エージェント | 導入・置き場 (プロジェクト共有) | 置き場 (個人) | 呼び方 | スクリプト参照パスの例 |
|---|---|---|---|---|
| Claude Code (プラグイン) | `/plugin install sdd@mamezou-agent-kit`<br>(Standard 以上は `docs-tools`、Enterprise は `architecture-diagram`・`harness-ja` も導入) | 同左 | `/sdd:sdd-init` | `${CLAUDE_SKILL_DIR}/templates/sdd.json` |
| Claude Code (手動配置) | `.claude/skills/sdd-init/` ほか各 Skill を `.claude/skills/` に配置 | `~/.claude/skills/<skill-name>/` | `/sdd-init` | `${CLAUDE_SKILL_DIR}/templates/sdd.json` |
| OpenAI Codex | `.agents/skills/sdd-init/` ほか各 Skill を `.agents/skills/` に配置 | `~/.agents/skills/<skill-name>/` | 依頼文で `sdd-init` を指定する | `.agents/skills/sdd-init/templates/sdd.json` |
| Google Antigravity | `.agents/skills/sdd-init/` ほか各 Skill を `.agents/skills/` に配置 | `~/.gemini/config/skills/<skill-name>/` (または `~/.agents/skills/<skill-name>/`) | 依頼文で `sdd-init` を指定する | `.agents/skills/sdd-init/templates/sdd.json` |
| GitHub Copilot | `.github/skills/sdd-init/` (または `.agents/skills/sdd-init/`) に各 Skill を配置 | `~/.copilot/skills/<skill-name>/` | 依頼文で `sdd-init` を指定する | `.github/skills/sdd-init/templates/sdd.json` |

Claude Code 以外のエージェントや GitHub Actions CI から検査スクリプトを呼ぶ場合は、リポジトリ内の `.agents/skills/<skill-name>/scripts/*-check.py` に配置しておくとエージェント横断で同じパスを共有できる。

## 確認

- [ ] 案件の規模・性質に合ったティア (`lite` / `standard` / `enterprise`) と導入パターン (0→1 / Brownfield) を選び、依頼者と合意した
- [ ] `docs/sdd.json` を配置し、有効な仕様書パスと未使用項目の `null`、`activeTasks`、`codeSync` (`sourceGlobs`・`testGlobs`・`contractBoundaries`・`generalCodeSeverity`) を実態に合わせた
- [ ] 各仕様書の単体 `*-check.py` が `NG: 0件` で通っている
- [ ] 実装着手前に `task-check.py` と `sdd-check.py docs/sdd.json` が `NG: 0件` で通っている
- [ ] テストコードに `AC-xxx-xx` タグが付与され、PR 前に `sdd-check.py docs/sdd.json --code --diff <base>` と `verify` スキルが通っている
