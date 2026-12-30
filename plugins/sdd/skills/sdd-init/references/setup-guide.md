# SDD 構成詳細・ガードレール・CI・対応エージェント別設定ガイド

このファイルは `sdd-init/SKILL.md` の補足リファレンスである。`docs/sdd.json` の詳細スキーマ、`harness-ja` / GitHub Actions 連携設定、および各エージェント別の導入パスをまとめる。

## `docs/sdd.json` の詳細項目

`templates/sdd.json` を複製し、`docs/requirements/req-<system>.md` などの雛形パスや `requiredSpecs` を**必ずプロジェクトの実パスに書き換える**。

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

## ガードレールと CI 自動化の設定

### 1. `harness-ja` による編集前 Read 強制とコミット前 SDD ゲート (Claude Code)

Claude Code で `harness-ja` プラグインを併用する場合は、まず `sdd-check` スキルをリポジトリ内の `.agents/skills/sdd-check/` へコピー（または `sddGate.checkScript` を実配置パスに変更）したうえで、`references/harness-sdd-snippet.json` の設定をプロジェクトの `.claude/harness.json` に組み込む。

- `requireReading.rules`: `*/src/*` 編集前に `docs/requirements/*.md` と `docs/tasks/*.md` の Read を強制し、仕様とタスク計画を読まずにコードを書き始める動作を hook で物理的に防止する
- `sddGate`: `enabled: true` にすると、`git commit` や `gh pr create` の実行直前に `sdd-check.py` を自動実行し、不整合があればコミットを止める (緊急時のみ依頼者が `[hook-bypass: sdd-check]` だけの行を入力して1回だけ回避可能)
  - `args` の `"--diff"` は比較元ブランチ省略時に `origin/HEAD` や `origin/main` 等のベースブランチ自動検出＋ステージ済み・未ステージ差分を検査する。明示的な比較元を指定したい場合は `["docs/sdd.json", "--code", "--diff", "origin/main"]` のように引数要素を追加し、`docs/sdd.json` のパスも実配置パスに合わせる

あわせて `/harness-ja:verify-init` を実行して `.agents/skills/verify/SKILL.md` を配置しておくと、Phase 5 の自己検証を定型化できる。

### 2. GitHub Actions による CI ゲート

CI ランナー上にはプラグインキャッシュが存在しないため、リポジトリの `.agents/skills/` 配下に `sdd-check` および案件で使う各単体検査スキル（`req-writer`、`design-writer`、`data-design-writer`、`task-planner` など）をフォルダごとコピーしてコミットしたうえで、`references/github-actions-sdd.yml` を `.github/workflows/sdd-check.yml` として配置する。外部パッケージなしで Python 標準ライブラリだけで各 `*-check.py`（`specs` が単一文字列でも配列でも全ファイルを走査）と `sdd-check.py docs/sdd.json --code --diff origin/main` を PR ごとに自動検査できる (`git diff` 比較のため `actions/checkout@v4` には `fetch-depth: 0` を指定する)。

## 対応エージェント別の使い方

Lite コースは `sdd` の6つの Skill フォルダ (`sdd-init`、`req-writer`、`design-writer`、`data-design-writer`、`task-planner`、`sdd-check`) だけで動作する。Standard / Enterprise では `docs-tools` や `architecture-diagram` の対象 Skill も同じ skills ディレクトリへ配置する。

| エージェント | 導入・置き場 (プロジェクト共有) | 置き場 (個人) | 呼び方 | スクリプト参照パスの例 |
|---|---|---|---|---|
| Claude Code (プラグイン) | `/plugin install sdd@mamezou-agent-kit` (Standard 以上は `docs-tools`、Enterprise は `architecture-diagram`・`harness-ja` も導入) | 同左 | `/sdd:sdd-init` | `${CLAUDE_SKILL_DIR}/templates/sdd.json` |
| Claude Code (手動配置) | `.claude/skills/sdd-init/` ほか各 Skill | `~/.claude/skills/<skill-name>/` | `/sdd-init` | `${CLAUDE_SKILL_DIR}/templates/sdd.json` |
| OpenAI Codex | `.agents/skills/sdd-init/` ほか各 Skill | `~/.agents/skills/<skill-name>/` | 依頼文で `sdd-init` を指定 | `.agents/skills/sdd-init/templates/sdd.json` |
| Google Antigravity | `.agents/skills/sdd-init/` ほか各 Skill | `~/.gemini/config/skills/<skill-name>/` (または `~/.agents/skills/<skill-name>/`) | 依頼文で `sdd-init` を指定 | `.agents/skills/sdd-init/templates/sdd.json` |
| GitHub Copilot | `.github/skills/sdd-init/` (または `.agents/skills/sdd-init/`) | `~/.copilot/skills/<skill-name>/` | 依頼文で `sdd-init` を指定 | `.github/skills/sdd-init/templates/sdd.json` |

Claude Code 以外のエージェントや GitHub Actions CI から検査スクリプトを呼ぶ場合は、リポジトリ内の `.agents/skills/<skill-name>/scripts/*-check.py` に配置しておくとエージェント横断で同じパスを共有できる。
