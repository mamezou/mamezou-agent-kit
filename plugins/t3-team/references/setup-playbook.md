# `t3-team` 実行プレイブック（モード A / B 詳細手順と T3 ツール注意点）

このファイルは `t3-team/SKILL.md` の詳細実行手順である。モード A（新規編成）またはモード B（差分点検・更新）を実行するときは、該当ステップの前に必ず本ファイルを読む。

## ステップ 1: 環境とツールスキーマの確認（読み取りのみ）

1. **必須ツールの確認**: 利用可能なツール一覧（遅延ロード環境では `tool_search`）から `t3_project_list`、`t3_project_create`、`t3_project_update`、`t3_thread_list`、`t3_thread_launch`、`t3_thread_configure`、`t3_thread_send`、`t3_thread_organize`、`t3_thread_wait`、`t3_thread_read`、`schedule_task`、`list_scheduled_tasks`、`run_scheduled_task_now`、`orchestrator_capabilities` のスキーマを確認する。T3 Code 環境でない場合はその旨を伝えて停止する。
2. **Thread groups の確認**: `t3_thread_group` が見つからない場合は `Settings → Labs → Thread groups` 未有効化の可能性があるため、次の2択を案内する。
   - `Settings → Labs → Thread groups` を有効化し、コマンドパレットから `Restart agent session` で再開する
   - グループ機能を使わず、スレッドタイトル先頭に `[案件名]` を付けて2階層で編成する
3. **全件棚卸し（ページング・プロジェクト横断）**:
   - `t3_project_list` と `t3_thread_list({ allProjects: true })` を `cursor` / 次ページが無くなるまで全件取得する。
   - `list_scheduled_tasks` は `projectId` 省略時に現在プロジェクトしか返さないため、取得した全 `projectId` ごとに呼び出して既存定期タスクを漏れなく把握する。
   - `orchestrator_capabilities` で利用可能なプロバイダ・モデル・思考オプション（`thought_level` / `reasoningEffort` / `effort` 等）を取得し、あわせて T3 Code 稼働マシンのシステムタイムゾーン（`Etc/UTC` 等）を確認する（`schedule_task` の `timeOfDay` 換算に使う）。

## ステップ 2: 現状要約と最小ヒアリング

見つかったプロジェクト・主な稼働スレッド・定期タスクを数行で要約し、既存情報から自明な項目は飛ばして未確定点だけ聞く。

1. **対象案件**: いま稼働中で担当スレッドを置きたいプロジェクト・事業
2. **定例作業・自動レポート**: 毎日・毎週決まった時刻に受け取りたい集計やチェック（希望時刻・曜日・データ取得元。エージェントから読めないデータ源はその場で不可と伝え定期タスクにしない）
3. **承認必須の境界**: 課金・公開・外部送信・削除以外に人間の承認無しで実行禁止としたい操作
4. **既存スレッドの編入と保存先**: 編入する既存スレッドの有無と、管理ディレクトリ（既定 `~/t3-team`）の可否

## ステップ 3: 編成プランの提示と承認ゲート

次のような短いツリー図と要承認リストを提示し、**依頼者の明示的な承認を得るまでステップ 4 以降へ進まない**。

```text
管理ディレクトリ: ~/t3-team

👑 Maestro（全体窓口・ピン留め）          [モデル: 上位モデル (medium)]
├── [ECサイト] ショップ担当               [モデル: 標準モデル (medium)]
│   └── （既存スレッド「EC改修メモ」を改名して編入）
└── [社内基盤] インフラ・運用担当         [モデル: 標準モデル (medium)]

定期タスク（routines/）
└── 毎朝 08:30（平日） ECサイト日次サマリー → 👑 Maestro へ報告（読み取り専用）

人間の承認が必須な操作
- 本番デプロイ、クラウドリソース変更、外部送信、課金操作、スレッド/データ削除
```

モデル選定・思考レベル・クォータ分散ルール:
- `orchestrator_capabilities` で確認したモデルと `options` から選ぶ。上位モデルはオプション省略時に推論レベル既定が `high`（例: `thought_level: "high"`）となり、窓口振り分けや定例確認だけでトークンと待ち時間を大量消費するため、**常駐スレッドには必ず `medium`（または `low`）を明示指定する**。
- **推奨配分**: `👑 Maestro` は上位モデルの `medium`、案件担当は標準モデルの `medium`（複数プロバイダが使える環境では Gemini / Codex 等へ得意分野別に分散して単一枠枯渇を防ぐ）、定型定期タスクおよび管理プロジェクト既定は上位枠を消費しない最軽量モデル（Flash / Helium 等）。重い設計・難バグ・単発クロスレビューのみ都度 `delegate_task` で上位設定へ切り出す（UI 骨格を別モデルに委譲する場合は自然な日本語へ書き直すルールを添える）。
- 既存スレッドのモデルや思考オプション変更は再作成せず `t3_thread_configure` を使う。既存スレッドの改名・グループ移動は「現在のタイトル → 新しいタイトル」をプランに明記する。

## ステップ 4: 管理ファイルの作成

承認後、管理ディレクトリ（例: `~/t3-team`）に、スキル配下 `templates/` の4テンプレートを複製して実値で埋める（既存ファイルは無断上書きせず差分確認。シンボリックリンク禁止）。

```text
~/t3-team/
  RULES.md                 全スレッド共通の承認境界・信頼境界・秘密情報ルール
  agents/<agent-id>.md     役割シート（1画面以内。誰が・何を・誰に報告するか）
  handoffs/<agent-id>.md   引き継ぎメモ（現在地・決定事項・次のアクション）
  routines/<routine-id>.md 定期タスクの手順書（取得元・権限・報告条件・書式）
```

- `<agent-id>` / `<routine-id>` は `maestro`、`shop-ops`、`daily-shop-summary` のような短い英小文字ケバブケース。
- `{{...}}` プレースホルダーはすべて実値へ置換（新規スレッドの `{{THREAD_ID}}` はステップ 5 の発番直後に埋める）。該当なしはプレースホルダーを残さず `なし` と明記。
- `routines/*.md` の `実行権限` は `読み取り専用（書き込み・外部送信禁止）` または `承認済み操作のみ: <ステップ3で承認された具体的な操作範囲>` の形式。
- `agents/*.md` は1画面以内に収め、`RULES.md` 本文を重複転記せず相対パス（`../RULES.md`、`../handoffs/<agent-id>.md`、`./<peer>.md`）で参照させる。

## ステップ 5: プロジェクト登録と待機スレッド作成・ID記録

1. **プロジェクト登録**: 未登録案件は `t3_project_create`（`workspaceRoot` に絶対パス、必要なら `createWorkspaceRootIfMissing: true`）。`👑 Maestro` 用に管理ディレクトリをプロジェクト登録し、登録後に `t3_project_update` で `defaultModelSelection` を定期タスク用の軽量モデルへ設定する（`t3_project_create` 時点では設定不可のため）。
2. **待機スレッド作成**: `t3_thread_launch` で `title`・`projectId`・`modelSelection`（`options` の `medium` 等を明示）を指定し、**`message` と `attachments` を省略して `idle` で起動**する。既存編入スレッドは新規作成せず、非稼働を確認し承認時のみ `t3_thread_update({ threadId, action: "rename", title })` で改名する。
3. **ID 記録**: 発番された `threadId` を各 `agents/<agent-id>.md`、窓口/親スレッド連携先、および `routines/<routine-id>.md` 報告先へ書き込む。
4. **グループ整理とピン留め**:
   - `t3_thread_group` 利用可能時は案件ごとに新規 UUID と識別しやすい色を割り当てる。`t3_thread_launch` 時に作成元スレッド名の一時グループへ自動編入された場合は `t3_thread_list` で確認し、新規スレッド（および巻き込まれた作成元スレッド自身）を `ungroup` してから計画どおり配置する（計画外の既存スレッドは動かさない）。
   - `👑 Maestro` は案件グループに入れず `t3_thread_organize({ threadId, action: "pin" })` でピン留めする。

## ステップ 6: オフライン機械検査（稼働前ゲート）

初回メッセージ送信・`schedule_task` 登録の前に `scripts/t3-team-check.py` を実行し、終了コード `0`（違反 0 件）を確認する。後から手順ファイルを編集する場合も対象スケジュールを `enabled: false` で一時停止→編集→再検査通過後に有効化する。

## ステップ 7: 初期ブリーフィング・定期タスク登録・疎通確認

1. **初期ブリーフィング**: 各スレッドへ `t3_thread_send`（既存編入は `mode: "queue"`）で以下を送り、`t3_thread_wait` → `t3_thread_read` で担当範囲と報告先が正しいか確認する。
   > `{管理ディレクトリの絶対パス}/RULES.md` と `{管理ディレクトリの絶対パス}/agents/{agent-id}.md`、`{管理ディレクトリの絶対パス}/handoffs/{agent-id}.md` を読んでください。あなたは `{agent-title}` です。今は新しい作業を始めず、「自分の担当範囲」と「誰に報告するか」だけを2行で返答してください。
2. **定期タスク登録（承認済み対象がある場合のみ）**: 承認された定期タスクがある場合に限り `schedule_task` で登録する。
   - `prompt` はファイル参照のみ: `"{管理ディレクトリの絶対パス}/RULES.md と {管理ディレクトリの絶対パス}/routines/{routine-id}.md を読み、手順どおりに実行してください。"`
   - `schedule` は `inputSchema` に合わせる（例: `{ type: "fixed_time", timeOfDay: "08:30", weekdays: [1, 2, 3, 4, 5] }`、`{ type: "interval", everyMs: 3600000 }`）。
   - **スレッド紐付け注意**: `schedule_task` には別 `threadId` 指定引数がなく、`bindToCurrentThread: true` は呼び出し元スレッド自身に紐づく。編成スレッドから各案件の定期タスクを登録する場合は **`bindToCurrentThread: false`**（毎回独立スレッドで起動し、`👑 Maestro` へ報告後に自スレッドを `t3_thread_organize({ action: "settle" })`）を基本とする。1本の定例専用スレッドを `freshSession: true` で共有したい場合は、その定例用スレッド自身から `bindToCurrentThread: true` で登録し、`list_scheduled_tasks` で確認する（整理時は Archive ではなく Settle を使う）。
3. **往復連携と実走テスト**:
   - `👑 Maestro` へ読み取り専用の小さな確認を1回送り、担当スレッドとの往復を確認する。
   - 承認された定期タスクを登録した場合は `run_scheduled_task_now({ taskId: "<scheduledTaskId>" })`（※引数名は `taskId`）を起動し、返却された実行スレッドに対して `t3_thread_wait` と `t3_thread_read` で完了確認後、報告条件どおりの結果（毎回報告なら `👑 Maestro` への実データ到着、異常時のみ報告なら正常時無通知終了）を検証する。

## ステップ 8: 完了報告

スレッド言及は裸の ID やプレーン名ではなく各スレッドの `link` をそのまま記載し、以下4点を簡潔に報告する。
1. 構成ツリー（スレッド `link`、管理ディレクトリ、定期タスクと次回実行予定）
2. `t3-team-check.py` 検査結果と疎通テスト結果（未確認項目は「未確認」と明記）
3. 運用注意点: ① 普段の相談はピン留めした `👑 Maestro` へ（並列コード編集は `delegate_task` の `worktree`）、② 定期タスクは PC 起動中かつ T3 Code 起動中のみ動作、③ 定期タスク紐付きスレッドは Archive せず **Settle**、④ 外出先・スマホ操作は `Settings → Sharing & access` の **T3 Connect**
4. 実案件に即した最初の声かけ例（1つ）
