---
name: sdd-init
description: "仕様駆動開発 (SDD) の開始、既存リポジトリへの段階導入、フェーズ進行とゲート合否の案内に使う。「SDD を始めたい」「sdd.json を作って」「ティアを選びたい」「既存コードに仕様を入れたい」「次のフェーズに進んでよいか確認して」で発動する。新規と Brownfield で3段階ティアを選び、横断検査・verify 実行まで案内する。"
---

# 仕様駆動開発 (SDD) の初期化と進行ガイド

仕様を正本 (Single Source of Truth) とし、要件定義・設計・タスク分解・実装・自動テスト・運用資料を ID で双方向に結び付けて進める仕様駆動開発 (SDD) の開始と進行を案内する。新規開発 (0→1) と既存リポジトリへの段階導入 (Brownfield 部分導入)・内部リファクタリングの両方に対応する。

## 収録物

| パス (Skill のフォルダから) | 内容 |
|---|---|
| `templates/sdd.json` | `docs/sdd.json` の雛形 (`tier: "standard"` 既定) |
| `references/setup-guide.md` | `docs/sdd.json` 詳細項目、`harness-ja` / GitHub Actions 設定手順、エージェント別導入パス |
| `references/harness-sdd-snippet.json` | `.claude/harness.json` 用の `requireReading.rules` と `sddGate` 設定例 |
| `references/github-actions-sdd.yml` | Python 標準ライブラリのみで単体検査＋`sdd-check.py` を回す CI 設定例 |

## 3段階ティアの選び方

案件規模・永続化・運用リスクを聞き取り、過剰な文書を避けて選ぶ（後から上位ティアへ引き上げ可）。`sdd-check.py` の必須定義と一致する。

| ティア | 向いている案件 | 必須文書 (`sdd-check.py` 必須) と条件付き文書 | 必要プラグイン |
|---|---|---|---|
| **Lite** (`"lite"` / 3枚) | 社内ツール、CLI、PoC、単機能サービス、Brownfield 初回導入 | **必須**: `req` (`req-writer`), `design` (`design-writer` 軽量版), `tasks` (`task-planner` / 完了待機時は `activeTasks: []` 可) | `sdd` 単体 |
| **Standard** (`"standard"` / 既定) | RDB と REST API を持つ一般的な Web / 業務アプリ | **必須**: `req`, `nfr` (`nfr-writer`), `design` (詳細版), `tasks` (`activeTasks: []` 可)<br>**条件付き**: `data` (`data-design-writer`), `api` (`api-design-writer`), `adr` (`adr-writer`) | `sdd` + `docs-tools` |
| **Enterprise** (`"enterprise"`) | 基幹刷新、個人情報・決済、データ移行・複数チーム大規模案件 | **必須**: `req`, `nfr`, `design`, `data`, `adr`, `threatModel` (`threat-model-writer`), `observability` (`observability-design`), `systemTest` (`system-test-plan`), `runbook` (`runbook-writer`), `tasks`<br>**条件付き**: `api`, `performanceTest`, `cutover` *(補助: `architecture-diagram`)* | `sdd` + `docs-tools` (+ `architecture-diagram` / `harness-ja`) |

## 導入パターン別の進め方

### パターン A: 新規開発 (0→1 / Greenfield)
1. ティアを決め、`templates/sdd.json` を `docs/sdd.json` へコピーする。
2. `system`、`specs` の各パス、および `contractBoundaries[].requiredSpecs` を**必ず案件の実ファイルパスに書き換え**、未使用の `specs` キーは `null` にする。
3. `codeSync`（`sourceGlobs` / `testGlobs` / `contractBoundaries`）を予定ディレクトリに合わせる。
4. 下の「フェーズ進行とゲート条件」を順に通過して実装へ進む（`tasks.md` の `対象スコープ` は `全体`）。

### パターン B: 既存コード改修 (Brownfield 部分導入 / Day-2)
既存コード全体を一気に文書化せず、**今回変更する機能・契約境界だけ**を対象に `tier: "lite"` から始める。
1. **`tier: "lite"`** で `docs/sdd.json` を配置し、未整備の文書キーを `null` にする（`nfr` 等が揃ったら上位ティアへ昇格）。
2. 今回追加・変更する機能要件だけを `req-writer` で定義・追記し、影響設計のみ更新する。
3. `task-planner` の `対象スコープ` には `REQ-005, REQ-012` のように**今回扱う ID だけ**を省略せず列挙する。
4. 外部仕様を変えない内部リファクタリングは `対象スコープ: 仕様変更なし`＋理由を明記する。なお **`仕様変更なし` が免除するのは一般ソース (`sourceGlobs`) 警告のみで、`contractBoundaries` 変更は引き続きブロックされる**。契約境界ファイル自体の内部整理のみ `sdd-check.py` に `--allow-spec-unchanged` を明示する。

## フェーズ進行とゲート条件

未確定事項は推測で埋めず、各文書の「未確認事項」に確認先と期限を残して合意を取る。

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
| **1. 要件定義** | `req-writer` で EARS 指針の `REQ-*` と Given/When/Then 形式の `AC-*` を定義（Standard 以上は `nfr-writer` も） | `req-check.py`（および `nfr-check.py`）が `NG: 0件`、スコープ・優先度に依頼者合意 |
| **2. 設計** | ティアに応じた設計書（`design-writer` / `data-design-writer` / `api-design-writer` / `adr-writer` / Enterprise 運用設計群）を作成 | 全設計書の同梱 `*-check.py` が `NG: 0件` |
| **3. タスク分解** | `task-planner` で `docs/tasks/tasks.md` を作成し `activeTasks` に登録。要件・設計 ID を DAG 付き `TASK-*` へ割当 | `task-check.py` と `sdd-check.py docs/sdd.json` が両方 `NG: 0件` |
| **4. 実装・テスト** | `TASK-*` 依存順に実装。**テストの関数名・docstring・コメントに `AC-xxx-xx` タグを記載**し、検証コマンド通過後に `完了` へ更新 | 依存先がすべて `完了`、追加・変更テストがローカルで PASS |
| **5. 横断検査・自己検証** | 全体テスト、全単体検査、Spec Drift 検査、および `verify` スキル実行 | 全 `*-check.py` が `NG: 0件`、`sdd-check.py docs/sdd.json --code --diff <base>` が `NG: 0件`、`verify`（`verify-init` で配置、無ければ同等のローカル検査＋異常系試行）完了し証跡を報告できる |

## `docs/sdd.json`・ガードレール・CI・対応エージェント

`docs/sdd.json` の各フィールド仕様、`harness-ja` 連携（`references/harness-sdd-snippet.json` による編集前 Read 強制・`sddGate`）、GitHub Actions CI（`references/github-actions-sdd.yml`）、および対応エージェント別の配置パスは、セットアップ実行前に **`references/setup-guide.md`** を読む。
CI やエージェント横断で使う場合は、リポジトリ内の `.agents/skills/` 配下に `sdd-check` 等の必要スキルをコピーして共有する。

## 確認

- [ ] 案件に合うティア (`lite` / `standard` / `enterprise`) と導入パターン (0→1 / Brownfield) を依頼者と合意した
- [ ] `docs/sdd.json` の実パス・未使用 `null`・`activeTasks`・`codeSync` を実態に合わせた
- [ ] 各仕様書の単体 `*-check.py`、着工前の `task-check.py` と `sdd-check.py docs/sdd.json` が `NG: 0件`
- [ ] テストコードに `AC-xxx-xx` タグがあり、PR 前に `sdd-check.py docs/sdd.json --code --diff <base>` と `verify` が通っている
