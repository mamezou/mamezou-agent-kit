# Runbook 入力資料・検査スクリプト検出項目・エージェント別配置

このファイルは `runbook-writer/SKILL.md` の補足リファレンスである。入力資料の対応表、`scripts/runbook-check.py` の検出項目詳細、および対応エージェント別の配置パスをまとめる。

## 入力資料と対応章

| 資料・事実 | 使う章 | 例 |
|---|---|---|
| サービスの目的、対象環境、運用の責任境界 | 目的、適用範囲 | 予約サイトの本番環境。ネットワーク機器の物理操作は対象外 |
| 監視項目、正常値、異常条件、警報宛先 | 監視ポイント | API エラー率が 5% を 5 分間超えたら警報 |
| 障害宣言条件、最初の確認、影響調査 | 初動対応 | 警報から 10 分以内に影響範囲を確認 |
| 役割ごとの連絡順と応答目安 | エスカレーション、関係者連絡 | 一次当番へ 5 分、無応答なら二次当番へ |
| 復旧操作、実行権限、期待結果、停止条件 | 復旧手順 | 前版へ戻した後エラー率 1% 未満を確認 |
| ロールバック条件、手順、戻せない変更 | ロールバック | データ移行を伴う版は復旧責任者承認なしで戻さない |
| 運用画面、ログ、既存手順書、設計資料 | 参照先 | 監視画面、デプロイ記録、構成図、障害報告書 |

コマンドと期待結果は実際の定義か実行結果で確かめ、確かめられないものは「未確認」と確認手段を添える。

## 検査スクリプトの検出項目詳細 (`scripts/runbook-check.py`)

- 必須9章（目的、適用範囲、監視ポイント、初動対応、エスカレーション、復旧手順、ロールバック、関係者連絡、参照先）の欠落・重複・順序違い・中身欠落
- 先頭の運用前提表の `サービス名`、`対象環境`、`運用責任者`、`最終更新日` の欠落、最終更新日の `YYYY-MM-DD` 実在日付違反
- 監視ポイント、初動対応、エスカレーション、関係者連絡の表の必須列欠落・行なし・必須列空欄
- `TODO`/`TBD`/`FIXME`/`XXX`/`未記入`/`要記入`/`○○`/`{{...}}`/`<サービス名>`/`<service-name>`/`<変更後の値>` 等の未記入印（コードブロック・インラインコード内も含む）
  - 正当なコマンドと記号は除外: ヒアドキュメント/リダイレクト (`cat <<EOF > ...`、`cmd <in >out`)、比較式 (`<=`、`>=`、`<->`、`<100 件`)、型引数 (`List<String>`)、主な HTML 要素 (`<kbd>`、`<details>` 等)
- テンプレート説明文 (行頭 `>` の引用) の消し忘れ

## 対応エージェント別の使い方

`runbook-writer/` フォルダごと各エージェントの skills ディレクトリへ置く（python3 3.8 以上が必要）。

| エージェント | 置き場 (プロジェクト共有) | 置き場 (個人) | 呼び方 | 検査スクリプトのパスの例 |
|---|---|---|---|---|
| Claude Code (プラグイン) | `/plugin install docs-tools@mamezou-agent-kit` で導入 | 同左 | `/docs-tools:runbook-writer` | `${CLAUDE_SKILL_DIR}/scripts/runbook-check.py` |
| Claude Code (手動配置) | `.claude/skills/runbook-writer/` | `~/.claude/skills/runbook-writer/` | `/runbook-writer` | `${CLAUDE_SKILL_DIR}/scripts/runbook-check.py` |
| OpenAI Codex | `.agents/skills/runbook-writer/` | `~/.agents/skills/runbook-writer/` | 依頼文で Skill の名前を挙げる | `.agents/skills/runbook-writer/scripts/runbook-check.py` |
| Google Antigravity | `.agents/skills/runbook-writer/` | `~/.gemini/config/skills/runbook-writer/` (または `~/.agents/skills/runbook-writer/`) | 依頼文で Skill の名前を挙げる | `.agents/skills/runbook-writer/scripts/runbook-check.py` |
| GitHub Copilot | `.github/skills/runbook-writer/` (または `.agents/skills/runbook-writer/`) | `~/.copilot/skills/runbook-writer/` | 依頼文で Skill の名前を挙げる | `.github/skills/runbook-writer/scripts/runbook-check.py` |

Claude Code 以外では `${CLAUDE_SKILL_DIR}` が使えないため配置パスをそのまま書く。仕上げに `/docs-tools:draft-precheck` や `/docs-tools:doc-structure` を併用してよい。
