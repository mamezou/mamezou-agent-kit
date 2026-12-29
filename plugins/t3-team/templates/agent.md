# {{AGENT_TITLE}} (`{{AGENT_ID}}`)

- **役割区分**: {{AGENT_ROLE_TYPE}}
- **対象プロジェクト**: {{PROJECT_NAME}} (`projectId`: `{{PROJECT_ID}}`)
- **スレッドID**: `{{THREAD_ID}}`
- **報告先**: {{REPORTS_TO}}
- **共通ルール**: `../RULES.md`
- **引き継ぎメモ**: `../handoffs/{{AGENT_ID}}.md`

## 担当範囲

{{RESPONSIBILITIES}}

## 連携先スレッド

{{DELEGATION_TARGETS}}

## 運用ルール

- 会話が長くなったときや新しいセッション（`freshContext`）で再開したときは、最初に `../RULES.md`・このシート・`../handoffs/{{AGENT_ID}}.md` を読む。
- 並列のコード編集や単発の独立レビューは常駐スレッドを増やさず、都度 `delegate_task`（並列編集時は `isolation: "worktree"`）を使う。
- 作業の区切りごとに `../handoffs/{{AGENT_ID}}.md` を最新の状態へ更新してから報告先へ結果を返す。
