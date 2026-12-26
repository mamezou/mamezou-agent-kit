# データ設計書: 備品予約サービス

| 項目 | 内容 |
|---|---|
| 対象システム | 備品予約サービス (架空) |
| データストア種別 | PostgreSQL 16 (単一プライマリ + 非同期リードレプリカ) |
| 設計責任者 | 備品予約サービスの開発リーダー |
| 最終更新日 | 2026-12-25 |
| 版 | 1.0 |
| 想定する読み手 | バックエンド開発者、DB 管理者、API 設計担当者 |

社員がプロジェクターや検証用端末などの備品を検索し、期間を指定して予約するための永続化データモデルと DB スキーマを定める。備品の購買・資産償却台帳、実物の貸し出し受け渡し記録、社内認証基盤そのものの資格情報ストアは対象外とする。題材のサービスと数値はすべて架空のもの。

## データ設計方針

命名規則: テーブル名は英小文字のスネークケースかつ複数形（`users`、`items`、`reservations`、`idempotency_keys`）、カラム名は英小文字のスネークケースとする。単一主キーは `{単数形}_id`、外部キーは参照先主キーと同名にする。インデックス名は非一意を `idx_{テーブル名}_{カラム略称}`、一意を `uq_{テーブル名}_{カラム略称}` とする。

日時とタイムゾーン: すべての日時カラムはタイムゾーン付き日時型（`TIMESTAMPTZ`）とし、DB 内部では UTC に正規化して保存する。アプリケーションおよび API 入出力では RFC 3339 形式（例: `2027-01-12T10:00:00+09:00`）で扱う。

識別子方針: URL パスや API レスポンスに含めるエンティティ（`items.item_id`、`reservations.reservation_id`）は推測困難な UUID v4（`UUID` 型）をアプリケーション層で生成する。`users.user_id` は社内認証基盤の Subject 識別子（`VARCHAR(64)`）をそのまま主キーに採用する。

削除方針: 汎用的な論理削除フラグ（`is_deleted` 等）は設けない。予約の取り消しは履歴と冪等応答を保つため `reservations.status` を `cancelled` に遷移させて記録を残し、保持期間を経過したレコードおよび退職後 30 日を経過した利用者データは日次バッチで物理削除する。

## エンティティ・テーブル一覧

| テーブルID | 物理名 | 論理名 | 概要 | 対応要件ID | 個人情報 | 状態 |
|---|---|---|---|---|---|---|
| TBL-001 | `users` | 利用者 | 社内認証基盤と同期する社員の識別子、氏名、メールアドレス、ロール、退職日時を保持する | REQ-001, REQ-002, REQ-003, REQ-004 | あり | 有効 |
| TBL-002 | `items` | 備品 | 予約対象となるプロジェクターや検証用端末などの資産番号、名称、分類を保持する | REQ-001, REQ-002 | なし | 有効 |
| TBL-003 | `reservations` | 予約 | 備品ごとの利用期間、予約者、予約状態、楽観ロック用の版番号を保持する | REQ-003, REQ-004, REQ-005, REQ-006 | なし | 有効 |
| TBL-004 | `idempotency_keys` | 冪等キー記録 | 更新系 API 再送時に初回と同一の結果を返すための冪等キーと応答内容を保持する | REQ-002, REQ-003 | なし | 有効 |

## ER図

1人の利用者（`users`）は複数の予約（`reservations`）および複数の冪等キー記録（`idempotency_keys`）を持ち、1台の備品（`items`）は期間が重ならない複数の予約を持つ。

```mermaid
erDiagram
    users ||--o{ reservations : "予約する"
    items ||--o{ reservations : "予約対象となる"
    users ||--o{ idempotency_keys : "要求を送信する"

    users {
        varchar user_id PK "利用者ID"
        varchar email UK "メールアドレス"
        varchar display_name "氏名"
        varchar role "ロール"
        timestamptz retired_at "退職日時"
        timestamptz created_at "作成日時"
        timestamptz updated_at "更新日時"
    }

    items {
        uuid item_id PK "備品ID"
        varchar asset_code UK "資産番号"
        varchar name "備品名称"
        varchar category "分類"
        timestamptz created_at "作成日時"
        timestamptz updated_at "更新日時"
    }

    reservations {
        uuid reservation_id PK "予約ID"
        uuid item_id FK "備品ID"
        varchar user_id FK "予約者ID"
        timestamptz starts_at "利用開始日時"
        timestamptz ends_at "利用終了日時"
        varchar status "予約状態"
        integer version "楽観ロック版番号"
        timestamptz created_at "作成日時"
        timestamptz updated_at "更新日時"
    }

    idempotency_keys {
        varchar idempotency_key PK "冪等キー"
        varchar operation_id PK "操作識別子"
        varchar user_id PK "利用者ID"
        char request_hash "要求ハッシュ"
        smallint response_status "応答ステータス"
        jsonb response_body "応答本文"
        timestamptz expires_at "有効期限日時"
        timestamptz created_at "作成日時"
    }
```

## テーブル詳細定義

### TBL-001 users

社内認証基盤（IdP）の SCIM 連携および初回ログイン時プロビジョニングで同期される利用者マスタ。

#### カラム定義

| カラム名 | 型 | NULL | 既定値 | 制約 | 説明 |
|---|---|---|---|---|---|
| `user_id` | VARCHAR(64) | 不可 | なし | PK | 社内認証基盤が発行する不変の利用者識別子 |
| `email` | VARCHAR(254) | 不可 | なし | UNIQUE | 社員のメールアドレス（個人情報） |
| `display_name` | VARCHAR(100) | 不可 | なし | なし | 画面表示用の氏名（個人情報） |
| `role` | VARCHAR(32) | 不可 | `'member'` | CHECK (role IN ('member', 'admin')) | 権限ロール。`member`（一般利用者）または `admin`（備品管理者） |
| `retired_at` | TIMESTAMPTZ | 可 | なし | なし | 退職日時。在籍中は NULL、退職連携時に日時を記録する |
| `created_at` | TIMESTAMPTZ | 不可 | CURRENT_TIMESTAMP | なし | レコード作成日時 |
| `updated_at` | TIMESTAMPTZ | 不可 | CURRENT_TIMESTAMP | なし | レコード最終更新日時 |

#### インデックス

| インデックス名 | 対象カラム | 一意性 | 目的 |
|---|---|---|---|
| `uq_users_email` | `email` | 一意 | メールアドレスの重複防止および IdP 同期時の照合 |
| `idx_users_retired_at` | `retired_at` | 非一意 | 退職後 30 日を経過した削除対象利用者の日次バッチ抽出 |

### TBL-002 items

予約可能な備品 1 台につき 1 レコードを持つマスタテーブル。

#### カラム定義

| カラム名 | 型 | NULL | 既定値 | 制約 | 説明 |
|---|---|---|---|---|---|
| `item_id` | UUID | 不可 | なし | PK | 備品の識別子（UUID v4） |
| `asset_code` | VARCHAR(20) | 不可 | なし | UNIQUE | 総務が採番する資産番号。英数字とハイフンで 20 文字以内 |
| `name` | VARCHAR(100) | 不可 | なし | なし | 備品の名称（1 文字以上 100 文字以内） |
| `category` | VARCHAR(32) | 不可 | なし | CHECK (category IN ('projector', 'device', 'other')) | 備品分類（`projector`、`device`、`other`） |
| `created_at` | TIMESTAMPTZ | 不可 | CURRENT_TIMESTAMP | なし | レコード作成日時 |
| `updated_at` | TIMESTAMPTZ | 不可 | CURRENT_TIMESTAMP | なし | レコード最終更新日時 |

#### インデックス

| インデックス名 | 対象カラム | 一意性 | 目的 |
|---|---|---|---|
| `uq_items_asset_code` | `asset_code` | 一意 | 資産番号の重複防止および備品一覧 API の既定ソート順（`asset_code` 昇順）走査 |
| `idx_items_category_asset_code` | `category, asset_code` | 非一意 | 分類指定での備品一覧検索とカーソルページングの高速化 |

### TBL-003 reservations

備品の利用予約。PostgreSQL の `btree_gist` 拡張を用い、`status = 'confirmed'` の行に対して同一 `item_id` かつ半開区間 `[starts_at, ends_at)` が重なる予約を DB レベルの排他制約（`ex_reservations_no_overlap`）でも防止する。終了時刻と次の開始時刻が一致する予約は重複とみなさない。

#### カラム定義

| カラム名 | 型 | NULL | 既定値 | 制約 | 説明 |
|---|---|---|---|---|---|
| `reservation_id` | UUID | 不可 | なし | PK | 予約の識別子（UUID v4） |
| `item_id` | UUID | 不可 | なし | FK -> items.item_id | 予約対象の備品識別子 |
| `user_id` | VARCHAR(64) | 不可 | なし | FK -> users.user_id | 予約した利用者の識別子 |
| `starts_at` | TIMESTAMPTZ | 不可 | なし | CHECK (starts_at < ends_at) | 利用開始日時 |
| `ends_at` | TIMESTAMPTZ | 不可 | なし | CHECK (ends_at <= starts_at + INTERVAL '14 days') | 利用終了日時。開始から 14 日以内 |
| `status` | VARCHAR(16) | 不可 | `'confirmed'` | CHECK (status IN ('confirmed', 'cancelled')) | 予約の状態（`confirmed` または `cancelled`） |
| `version` | INTEGER | 不可 | `1` | CHECK (version >= 1) | 期間変更 API の `ETag` / `If-Match` に使う楽観ロック版番号。更新ごとに 1 加算する |
| `created_at` | TIMESTAMPTZ | 不可 | CURRENT_TIMESTAMP | なし | レコード作成日時 |
| `updated_at` | TIMESTAMPTZ | 不可 | CURRENT_TIMESTAMP | なし | レコード最終更新日時 |

#### インデックス

| インデックス名 | 対象カラム | 一意性 | 目的 |
|---|---|---|---|
| `idx_reservations_item_starts_ends` | `item_id, starts_at, ends_at` | 非一意 | 備品別の予約絞り込みと期間重複の確認 |
| `idx_reservations_user_starts_id` | `user_id, starts_at, reservation_id` | 非一意 | 一般利用者の本人予約一覧における `starts_at` 降順・`reservation_id` 昇順カーソルページング |
| `idx_reservations_starts_id` | `starts_at, reservation_id` | 非一意 | 備品管理者の全件予約一覧ページングおよび保持期間経過レコードのバッチ抽出 |

### TBL-004 idempotency_keys

備品登録（`POST /v1/items`）および予約作成（`POST /v1/reservations`）における `Idempotency-Key` ヘッダーの制御テーブル。処理開始時に `response_status` と `response_body` を NULL で挿入し、処理完了時に確定レスポンスを書き込む。400、401、403、429、500 番台の失敗時はレコードを削除して同じキーでの再送を許可する。

#### カラム定義

| カラム名 | 型 | NULL | 既定値 | 制約 | 説明 |
|---|---|---|---|---|---|
| `idempotency_key` | VARCHAR(64) | 不可 | なし | PK | クライアントが要求ごとに生成する冪等キー（UUID 文字列） |
| `operation_id` | VARCHAR(32) | 不可 | なし | PK | API 操作識別子（`API-003`、`API-005` など）。複合主キーの一部 |
| `user_id` | VARCHAR(64) | 不可 | なし | PK, FK -> users.user_id | 要求した利用者の識別子。複合主キーの一部 |
| `request_hash` | CHAR(64) | 不可 | なし | なし | 正規化したリクエスト本文の SHA-256 ハッシュ値（別内容でのキー使い回し検出用） |
| `response_status` | SMALLINT | 可 | なし | なし | 確定した HTTP ステータスコード。処理中は NULL |
| `response_body` | JSONB | 可 | なし | なし | 確定したレスポンス JSON 本文。処理中は NULL |
| `expires_at` | TIMESTAMPTZ | 不可 | なし | なし | キーの有効期限日時（`created_at` から 24 時間後） |
| `created_at` | TIMESTAMPTZ | 不可 | CURRENT_TIMESTAMP | なし | レコード作成日時 |

#### インデックス

| インデックス名 | 対象カラム | 一意性 | 目的 |
|---|---|---|---|
| `idx_idempotency_keys_expires_at` | `expires_at` | 非一意 | 有効期限（24 時間）を経過した冪等キー記録の定期削除バッチ走査 |

## 状態遷移設計

永続化状態を持つカラムは `reservations.status` のみである。期間変更（`PATCH /v1/reservations/{reservation_id}`）は `confirmed` のまま `starts_at`・`ends_at`・`version` を更新する操作であり、状態値は変化しない。

```mermaid
stateDiagram-v2
    [*] --> confirmed : STM-001 予約作成
    confirmed --> cancelled : STM-002 予約取消 (開始時刻前)
    cancelled --> [*]
```

| 遷移ID | 対象 | 遷移元 | 遷移先 | 契機 | ガード条件 |
|---|---|---|---|---|---|
| STM-001 | `reservations.status` | なし (初期作成) | `confirmed` | 予約作成 API（`POST /v1/reservations`）の実行 | 対象備品が存在し、`starts_at < ends_at` かつ期間が 14 日以内であり、同一備品の `confirmed` 予約と期間 `[starts_at, ends_at)` が重ならないこと |
| STM-002 | `reservations.status` | `confirmed` | `cancelled` | 予約取消 API（`DELETE /v1/reservations/{reservation_id}`）の実行 | 実行者が予約本人または備品管理者であり、現在時刻が `starts_at` より前であること |

初期状態: レコード作成直後に `confirmed`（確定）で初期化する。承認待ちなどの仮予約状態は設けない。

終端状態: `cancelled`（取消）、または `confirmed` のまま利用終了日時 `ends_at` を過ぎた状態を終端状態とする。すでに `cancelled` の予約に対する取消再送は、状態を変更せず冪等に成功（204）を返す。

禁止遷移: `cancelled` から `confirmed` への逆遷移は禁止する（再度予約したい場合は新規予約を作成する）。また、現在時刻が `starts_at` を過ぎた後の `confirmed` から `cancelled` への遷移も禁止する。

## 保持期間・個人情報・移行方針

各テーブルの保持期間、個人情報の保護措置、期間経過後の削除方針を次の表に定める。

| 対象テーブル | 個人情報・保護方針 | 保持期間 | 削除・匿名化方針 |
|---|---|---|---|
| TBL-001 (`users`) | 氏名（`display_name`）とメールアドレス（`email`）の個人情報を保持する。ストレージの保存時暗号化と TLS 通信暗号化を適用し、一般利用者が他者のメールアドレスや利用者一覧を取得できないよう API 認可でアクセス制限する | 在籍中および退職日時（`retired_at`）から 30 日以内 | 退職後 30 日以内に日次バッチで物理削除する。外部キー整合を保つため、同一トランザクション内で対象利用者の `idempotency_keys` と `reservations` を先に物理削除してから `users` を削除する |
| TBL-002 (`items`) | なし | 備品の運用中および除却後 1 年 | 除却から 1 年経過し、紐づく `reservations` がすべて消えた備品を月次バッチで物理削除する |
| TBL-003 (`reservations`) | なし（`user_id` のみ保持） | 利用終了日時（`ends_at`）から 1 年（ただし予約者が退職した場合は退職後 30 日以内） | 保持期間経過後に日次バッチで物理削除する |
| TBL-004 (`idempotency_keys`) | なし（レスポンス本文にも個人情報を含めない） | 作成から 24 時間（`expires_at` まで） | `expires_at` を過ぎたレコードを 1 時間ごとのクリーンアップバッチで物理削除する |

移行方針: 新規構築サービスのため旧 DB からの履歴データ移行は発生しない。スキーマ定義は SQL マイグレーションファイルで版管理し、本番適用時は無停止リリースを維持するため Expand-Contract（互換カラム追加 → アプリ切り替え → 旧カラム削除）の手順を採る。初期データとして、サービス公開前に総務の備品台帳 CSV から `items` を一括投入し、社内認証基盤の SCIM 初期同期で在籍社員の `users` を登録する。

## 未確認事項

| 確認番号 | 内容 | 確認先 | 期限 | 状態 |
|---|---|---|---|---|
| Q-001 | 退職後 30 日以内に `users` を物理削除する際、紐づく `reservations` も同時に物理削除する仮方針とした。備品稼働率の年次集計のために予約期間だけ匿名化して 1 年残す必要があるか | 総務の備品担当・法務担当 | 2027-01-15 | 確認中 |
| Q-002 | `idempotency_keys` の期限切れ削除バッチの実行間隔を、仮に 1 時間ごととした。ピーク時の書き込み量に対してテーブル肥大化が起きないか | インフラ・SRE チーム | 2027-01-20 | 確認中 |
