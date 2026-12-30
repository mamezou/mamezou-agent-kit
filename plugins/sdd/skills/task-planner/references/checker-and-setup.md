# タスク計画書 検査スクリプト仕様・詳細規則・エージェント別配置

このファイルは `task-planner/SKILL.md` の補足リファレンスである。テストコードへの `AC-*` タグ例、`scripts/task-check.py` の全検査項目、および対応エージェント別の配置パスをまとめる。

## テストコードへの `AC-*` タグ付与例

受け入れ条件 (`AC-*`) を検証するタスクでは、テスト関数コメント・docstring・テスト名に `AC-001-01` 形式の ID をそのまま記載する規約を `実装内容:` と `完了条件:` に明記する。これにより `sdd-check.py --code` が要件から自動テストまでの証跡を機械検査できる。

```python
def test_list_items_filters_by_category():
    """AC-001-01: 分類を指定して備品一覧をカーソルページングで取得できる。"""
    ...
```

## 検査スクリプト詳細仕様 (`<skill>/scripts/task-check.py`)

### 検出できること
- 必須5章 (`実装順序と方針`、`タスク一覧`、`タスク詳細と完了条件`、`統合検証チェック`、`ブロッカー・未確認事項`) の欠落、重複、順序違い、中身欠落
- 先頭前提表の `計画名`、`対象システム`、`対象スコープ`、`仕様変更なし理由`、`計画責任者`、`最終更新日` の欠落・空欄・未定、`最終更新日` の `YYYY-MM-DD` 実在日付違反
- `対象スコープ` の値違反（`全体` / `仕様変更なし` / `REQ-xxx`・`AC-xxx-xx` 列挙以外、または `REQ-001〜REQ-003` 等の範囲省略記法）。`仕様変更なし` と `仕様変更なし理由` の矛盾
- `対象スコープ` に列挙した個別 `REQ-xxx` / `AC-xxx-xx` がどのタスクの `対応要件・条件ID`（`REQ-xxx` の子条件 `AC-xxx-xx` を含む）にも割り当てられていない漏れ
- `タスク一覧`（小見出し等で分割された全テーブルを含む）の必須列欠落、`TASK-xxx` 形式違反・重複、`対応要件・条件ID`・`関連設計ID`・`依存タスク` の範囲省略記法や形式違反（理由なしの `なし` を含む）、`状態` 値違反
- `依存タスク` の自己参照、存在しない `TASK-xxx` 参照、および **DAG の循環依存** (`TASK-001 → TASK-002 → TASK-001` 等)
- **完了状態と依存順序の矛盾**: `完了` タスクの依存先に未完了（`未着手` / `進行中` / `保留`）タスクがある状態
- `タスク一覧` と `タスク詳細と完了条件` の `### TASK-xxx <タスク名>` 見出しの 1:1 不一致（欠落・余剰・重複・名前不一致）と、必須4項目 (`変更対象:`、`実装内容:`、`検証コマンド:`、`完了条件:`) の欠落・空欄・未定
- `ブロッカー・未確認事項` に必須表も `なし` も無い状態、番号 (`B-001` / `Q-001`)・種別 (`ブロッカー` / `未確認`)・確認先・期限 (`YYYY-MM-DD`)・状態の違反
- `TODO`、`TBD`、`FIXME`、`XXX`、`未記入`、`要記入`、`○○`、`{{...}}`、`<計画名>` 等の未記入印（コードブロック内含む）と、テンプレート説明文 (行頭 `>` 引用) の消し忘れ

### 検出できないこと
- `対象スコープ: 全体` のときに別ファイルの要件定義書にある全 `REQ-*` / `AC-*` が網羅されているか、参照設計 ID が設計書に実在するか、廃止済み ADR を参照していないか → `sdd-check.py docs/sdd.json` で横断検査する
- 実テストコードに `AC-xxx-xx` タグがあるか、検証コマンドが実際に成功するか → `sdd-check.py --code` とテスト実行 (`verify` スキル) で確認する
- タスク粒度や見積もり順序の妥当性 → 計画責任者と開発担当のレビューで確認する

## 対応エージェント別の使い方

どのエージェントでも手順と検査スクリプトは同じ。`task-planner/` フォルダごと各エージェントの skills ディレクトリへ置くだけで単体動作する（Python 3.9 以上が必要）。

| エージェント | 置き場 (プロジェクト共有) | 置き場 (個人) | 呼び方 | 検査スクリプトのパスの例 |
|---|---|---|---|---|
| Claude Code (プラグイン) | `/plugin install sdd@mamezou-agent-kit` で導入 | 同左 | `/sdd:task-planner` | `${CLAUDE_SKILL_DIR}/scripts/task-check.py` |
| Claude Code (手動配置) | `.claude/skills/task-planner/` | `~/.claude/skills/task-planner/` | `/task-planner` | `${CLAUDE_SKILL_DIR}/scripts/task-check.py` |
| OpenAI Codex | `.agents/skills/task-planner/` | `~/.agents/skills/task-planner/` | 依頼文で Skill の名前を挙げる | `.agents/skills/task-planner/scripts/task-check.py` |
| Google Antigravity | `.agents/skills/task-planner/` | `~/.gemini/config/skills/task-planner/` (または `~/.agents/skills/task-planner/`) | 依頼文で Skill の名前を挙げる | `.agents/skills/task-planner/scripts/task-check.py` |
| GitHub Copilot | `.github/skills/task-planner/` (または `.agents/skills/task-planner/`) | `~/.copilot/skills/task-planner/` | 依頼文で Skill の名前を挙げる | `.github/skills/task-planner/scripts/task-check.py` |
