# 実装タスク計画書: 備品予約サービス初期リリース実装計画

| 項目 | 内容 |
|---|---|
| 計画名 | 備品予約サービス初期リリース実装計画 |
| 対象システム | 備品予約サービス (架空) |
| 対象スコープ | 全体 |
| 仕様変更なし理由 | 該当なし |
| 計画責任者 | 備品予約サービス開発チームリーダー |
| 最終更新日 | 2026-12-26 |
| 版 | 1.0 |

社内ポータルおよびスマートフォン用アプリから備品の検索・登録・予約・期間変更・取消を行う「備品予約サービス (架空)」の新規開発において、全 6 件の機能要件 (`REQ-001`, `REQ-002`, `REQ-003`, `REQ-004`, `REQ-005`, `REQ-006`) と配下の全 14 件の受け入れ条件 (`AC-001-01`, `AC-001-02`, `AC-002-01`, `AC-002-02`, `AC-002-03`, `AC-003-01`, `AC-003-02`, `AC-003-03`, `AC-004-01`, `AC-004-02`, `AC-005-01`, `AC-005-02`, `AC-006-01`, `AC-006-02`) を実装・検証するためのタスク分解と進行順序を定める。

## 実装順序と方針

- 基盤先行と縦割りスライス: 最初に `TASK-001` でスキーマ定義 (`TBL-001`、`TBL-002`)、`ADR-0002` に基づく社内 OIDC 認証・認可ミドルウェア (`CMP-001`)、および備品参照 (`CMP-002`) を垂直に通す。続けて `TASK-002` でマネージドコンテナー 2 台冗長構成 (`ADR-0003`) に対応する DB 永続型の冪等キー制御 (`CMP-004`、`TBL-004`) と備品登録を固め、`TASK-003` で予約作成・期間重複排他制御 (`CMP-003`、`FLW-001`、`TBL-003`、`STM-001`、`ADR-0003`) を構築する。
- 並行開発の分岐: `TASK-003` 完了後は、予約参照系 (`TASK-004`) と予約期間変更系 (`TASK-005`、`FLW-002`) が互いに独立しているため並行着手できる。両方の完了後に予約取消と状態遷移の統合検証 (`TASK-006`、`FLW-003`) で全体を締める。
- テスト証跡と `AC-*` タグ規約: 各タスクで追加・更新するテストコード (`tests/test_*.py`) には、テスト関数の docstring または直前コメントに各タスクへ割り当てた検証対象の受け入れ条件 ID (`AC-001-01`、`AC-001-02` など全 14 件) を省略せず明記し、`sdd-check.py --code` で要件からテストコードまでの双方向証跡を自動検証できるようにする。

## タスク一覧

| タスクID | タスク名 | 対応要件・条件ID | 関連設計ID | 依存タスク | 状態 |
|---|---|---|---|---|---|
| TASK-001 | スキーマ基盤・OIDC認証認可と備品検索・詳細参照の実装 | REQ-001, AC-001-01, AC-001-02 | CMP-001, CMP-002, TBL-001, TBL-002, API-001, API-002, ADR-0002 | なし | 完了 |
| TASK-002 | 冪等キー制御基盤と備品管理者向け備品登録の実装 | REQ-002, AC-002-01, AC-002-02, AC-002-03 | CMP-001, CMP-002, CMP-004, TBL-002, TBL-004, API-003, ADR-0002, ADR-0003 | TASK-001 | 完了 |
| TASK-003 | 備品予約登録と期間重複排他制御の実装 | REQ-003, AC-003-01, AC-003-02, AC-003-03 | CMP-003, CMP-004, FLW-001, TBL-003, TBL-004, STM-001, API-005, ADR-0003 | TASK-001, TASK-002 | 完了 |
| TASK-004 | 予約一覧・詳細参照とロール別スコープ制御の実装 | REQ-004, AC-004-01, AC-004-02 | CMP-001, CMP-003, TBL-001, TBL-003, API-004, API-006, ADR-0002 | TASK-003 | 進行中 |
| TASK-005 | 予約期間変更と版照合による楽観排他の実装 | REQ-005, AC-005-01, AC-005-02 | CMP-003, FLW-002, TBL-003, API-007 | TASK-003 | 未着手 |
| TASK-006 | 予約取消と状態遷移の冪等保証・統合検証の実装 | REQ-006, AC-006-01, AC-006-02 | CMP-003, FLW-003, TBL-003, STM-001, API-008 | TASK-004, TASK-005 | 未着手 |

## タスク詳細と完了条件

### TASK-001 スキーマ基盤・OIDC認証認可と備品検索・詳細参照の実装

変更対象: `migrations/0001_users_and_items.sql`, `src/auth/middleware.py`, `src/items/repository.py`, `src/api/items.py`, `tests/test_items_query.py`

実装内容: 利用者テーブル (`TBL-001`) と備品テーブル (`TBL-002`) の初期マイグレーション、`ADR-0002` に従い社内 OIDC 基盤の JWT を検証してロール判定を行う認証認可ミドルウェア (`CMP-001`)、および備品管理モジュール (`CMP-002`) の検索・詳細取得エンドポイント (`API-001` `GET /v1/items`, `API-002` `GET /v1/items/{item_id}`) を実装する。`tests/test_items_query.py` の各テスト関数 docstring に `AC-001-01` (分類絞り込みと資産番号昇順・既定 20 件ページング取得) と `AC-001-02` (未存在備品IDでの 404 `ITEM_NOT_FOUND` 応答) のタグを明記する。

検証コマンド: `python3 -m pytest tests/test_items_query.py -v`

完了条件: `AC-001-01` と `AC-001-02` を付与した自動テスト (正常系・分類フィルタ・存在しない `item_id` での 404 応答・未認証時の 401 応答) が全件 PASS していること。

### TASK-002 冪等キー制御基盤と備品管理者向け備品登録の実装

変更対象: `migrations/0002_idempotency_keys.sql`, `src/idempotency/store.py`, `src/items/service.py`, `src/api/items.py`, `tests/test_items_create.py`

実装内容: `ADR-0003` のマネージドコンテナー 2 台冗長構成で一貫性を保つため DB 上に冪等キー記録テーブル (`TBL-004`) と 24 時間保持の冪等性制御ストア (`CMP-004`) を構築し、`ADR-0002` に基づく `CMP-001` のロール認可と `CMP-002` を連携させて備品管理者専用の登録 API (`API-003` `POST /v1/items`) を実装する。`tests/test_items_create.py` に `AC-002-01` (備品管理者による新規登録成功と 201 応答)、`AC-002-02` (登録済み資産番号での 409 `ASSET_CODE_DUPLICATED` 拒否)、`AC-002-03` (一般利用者ロールからの登録要求に対する 403 `FORBIDDEN` 拒否) のタグ付きテストを作成する。

検証コマンド: `python3 -m pytest tests/test_items_create.py -v`

完了条件: `AC-002-01`、`AC-002-02`、`AC-002-03` のタグ付きテストが全件 PASS し、冪等キー再送時の同一応答返却と別本文再利用 (`IDEMPOTENCY_KEY_REUSED`) の異常系が確認済みであること。

### TASK-003 備品予約登録と期間重複排他制御の実装

変更対象: `migrations/0003_reservations.sql`, `src/reservations/model.py`, `src/reservations/service.py`, `src/api/reservations.py`, `tests/test_reservations_create.py`

実装内容: 予約テーブル (`TBL-003`) と予約作成時の状態遷移 (`STM-001`: 初期状態 `confirmed`) を定義し、予約管理モジュール (`CMP-003`) と冪等性制御ストア (`CMP-004`) を連携させた備品予約作成・重複検査フロー (`FLW-001`, `API-005` `POST /v1/reservations`) を実装する。半開区間 `[starts_at, ends_at)` の排他制約により、終了時刻と次の開始時刻が一致する連続予約は許可し、重なる期間だけを排他する。`tests/test_reservations_create.py` に `AC-003-01` (空き期間での予約確定と 201・`ETag` 返却および 14 日上限検証)、`AC-003-02` (同一備品の期間重複時の 409 `RESERVATION_CONFLICT` 拒否)、`AC-003-03` (終了時刻と開始時刻が一致する連続予約の 201 許可) のタグを付与する。

検証コマンド: `python3 -m pytest tests/test_reservations_create.py -v`

完了条件: `AC-003-01`、`AC-003-02`、`AC-003-03` のタグ付きテストが全件 PASS し、境界時刻 (終了 == 次の開始) と期間上限超過の異常系が検証されていること。

### TASK-004 予約一覧・詳細参照とロール別スコープ制御の実装

変更対象: `src/reservations/query.py`, `src/api/reservations.py`, `tests/test_reservations_query.py`

実装内容: `ADR-0002` に基づく認証認可ミドルウェア (`CMP-001`) の利用者ロール (`TBL-001`) と予約テーブル (`TBL-003`, `CMP-003`) を組み合わせ、予約一覧取得 (`API-004` `GET /v1/reservations`) と予約単件取得 (`API-006` `GET /v1/reservations/{reservation_id}`) を実装する。`tests/test_reservations_query.py` に `AC-004-01` (一般利用者は本人予約のみ一覧取得でき、他者予約の詳細指定には存在漏洩を防ぐ 404 を返すこと) と `AC-004-02` (備品管理者は全利用者の予約を開始日時降順で取得できること) のタグを付与する。

検証コマンド: `python3 -m pytest tests/test_reservations_query.py -v`

完了条件: `AC-004-01` と `AC-004-02` のタグ付きテストが全件 PASS し、他者の予約 ID 指定時に情報漏洩のない 404 応答が返ることを確認済みであること。

### TASK-005 予約期間変更と版照合による楽観排他の実装

変更対象: `src/reservations/service.py`, `src/api/reservations.py`, `tests/test_reservations_update.py`

実装内容: 予約期間変更・版照合フロー (`FLW-002`) に従い、`If-Match` ヘッダーでレコード版を照合して予約期間を更新するエンドポイント (`API-007` `PATCH /v1/reservations/{reservation_id}`) を `CMP-003` (`TBL-003`) に実装する。開始時刻前の `confirmed` 予約のみ変更可能とし、更新ごとに版を進めて新 `ETag` を返す。`tests/test_reservations_update.py` に `AC-005-01` (`If-Match` 一致かつ空き期間への変更成功と 200・新 `ETag` 返却) と `AC-005-02` (版不一致時の 412 `VERSION_MISMATCH` および他予約との期間重複時の 409 `RESERVATION_CONFLICT` 拒否) のタグを付与する。

検証コマンド: `python3 -m pytest tests/test_reservations_update.py -v`

完了条件: `AC-005-01` と `AC-005-02` のタグ付きテストが全件 PASS し、同時更新競合時に 412 が返ることが検証されていること。

### TASK-006 予約取消と状態遷移の冪等保証・統合検証の実装

変更対象: `src/reservations/service.py`, `src/api/reservations.py`, `tests/test_reservations_cancel.py`, `tests/test_booking_e2e.py`

実装内容: 予約取消フロー (`FLW-003`) と予約状態遷移 (`STM-001` で `confirmed` となった予約の `cancelled` への一方向遷移・再確定禁止) に基づき、予約取消 API (`API-008` `DELETE /v1/reservations/{reservation_id}`) を `CMP-003` (`TBL-003`) に実装する。取消済みの記録を保持したまま空き枠を解放し、取消済み予約の再確定や変更を拒否する。`tests/test_reservations_cancel.py` と `tests/test_booking_e2e.py` に `AC-006-01` (開始時刻前の確定予約の取消成功・204 応答と `cancelled` 記録保持) および `AC-006-02` (取消済み予約に対する再確定または期間変更要求の 409 `RESERVATION_NOT_CHANGEABLE` 拒否) のタグを付与する。

検証コマンド: `python3 -m pytest tests/test_reservations_cancel.py tests/test_booking_e2e.py -v`

完了条件: `AC-006-01` と `AC-006-02` のタグ付きテストおよび備品登録から予約・変更・取消までの通しシナリオテストが全件 PASS していること。

## 統合検証チェック

1. タスク計画書の単体検査: `python3 .agents/skills/task-planner/scripts/task-check.py docs/tasks/tasks.md` を実行し、全タスク完了状態で `NG: 0件` であることを確認する。
2. 全自動テストの実行: `python3 -m pytest tests -v` を実行し、全 6 タスクに割り当てた全 14 件の受け入れ条件 (`AC-001-01`, `AC-001-02`, `AC-002-01`, `AC-002-02`, `AC-002-03`, `AC-003-01`, `AC-003-02`, `AC-003-03`, `AC-004-01`, `AC-004-02`, `AC-005-01`, `AC-005-02`, `AC-006-01`, `AC-006-02`) のテストが全件 PASS することを確認する。
3. 仕様・コード横断整合と Spec Drift 検査: `python3 .agents/skills/sdd-check/scripts/sdd-check.py docs/sdd.json --code --diff origin/main` を実行し、要件・設計・データモデル・API・ADR・タスク・テスト内 `AC-*` 証跡・契約境界差分のすべてで `NG: 0件` であることを確認する。
4. 自己検証スキルの実行: `verify` スキルを実行し、異常系入力の確認結果と検証証跡をプルリクエストに記録する。

## ブロッカー・未確認事項

| 番号 | 種別 | 内容 | 確認先 | 期限 | 状態 |
|---|---|---|---|---|---|
| Q-001 | 未確認 | 退職後 30 日以内の利用者データ削除バッチ実行時に、集計用の予約履歴を匿名化して残すか同時削除するかを確認する | 総務部備品管理チーム | 2027-01-15 | 確認中 |
| Q-002 | 未確認 | 利用者ごとの API 呼び出し上限を毎分 60 回としているが、社内ポータル一覧画面の初期表示バーストで不足しないか確認する | 社内ポータル開発チーム | 2027-01-20 | 確認中 |
