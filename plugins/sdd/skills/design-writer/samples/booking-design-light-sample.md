# 技術設計書: 備品予約サービス 技術設計書 (軽量版)

| 項目 | 内容 |
|---|---|
| 設計書名 | 備品予約サービス 技術設計書 (軽量版) |
| 対象システム | 備品予約サービス (架空) |
| 設計モード | 軽量 |
| 設計責任者 | 備品予約サービス開発リーダー |
| 最終更新日 | 2026-12-26 |
| 版 | 1.0 |

社員がプロジェクターや検証用端末などの社内備品を検索し、利用期間を指定して予約・変更・取消するためのバックエンドサービスの設計を定める。備品の購買・廃棄管理および物理的な貸出返却の受け渡し記録は対象外とする。題材のサービスと数値はすべて架空のもの。

## 設計方針と制約

- 技術スタック: Python 3.12 / FastAPI による REST API サーバーをマネージドコンテナー 2 台構成で稼働させ、永続化層にはマネージド PostgreSQL 16 を採用する
- 認証・認可方針: 社内認証基盤 (IdP) が発行する OIDC / OAuth 2.0 の JWT アクセストークン (有効期間 60 分) を検証し、システム独自のパスワードは保持しない。ロールは `一般利用者` と `備品管理者` の 2 種類とし、一般利用者が他者の予約を指定した場合は存在有無を伏せて `404` を返す
- 整合性・再送制御方針: 同一備品の確定済み予約 (`confirmed`) が半開区間 `[starts_at, ends_at)` で重ならないことを PostgreSQL の排他制約 (`EXCLUDE USING gist`) とトランザクションで保証する。登録・予約作成 (`POST`) は `Idempotency-Key` (24 時間保持)、期間変更 (`PATCH`) は `ETag` / `If-Match` の楽観ロックで二重更新を防ぐ
- 運用・予算上の制約: 兼務担当者 2 名で運用できるよう OS 更新が不要なマネージド環境とし、インフラ費用は月額 6 万円の上限に対して月額 4.9 万円以内に収める

## コンポーネント構成

| コンポーネントID | 名称 | 責務 | 対応要件ID |
|---|---|---|---|
| CMP-001 | 認証・認可ミドルウェア | `Authorization` ヘッダーの Bearer JWT の署名・発行者・有効期限を検証し、`roles` クレームから利用者識別子とロール (`一般利用者` / `備品管理者`) を抽出してリクエスト文脈へ付与する | REQ-001, REQ-002, REQ-003, REQ-004, REQ-005, REQ-006 |
| CMP-002 | 備品管理モジュール | 備品の一覧検索 (分類絞り込み・カーソルページング)、単件取得、備品管理者による新規備品登録と資産番号 (`asset_code`) の重複検査を行う | REQ-001, REQ-002 |
| CMP-003 | 予約管理モジュール | 予約の作成 (最大 14 日制限・期間重複検査)、一覧・詳細取得 (一般利用者は本人分のみ、備品管理者は全件)、`If-Match` 版照合つきの期間変更、論理取消 (`cancelled` 遷移) を担う | REQ-003, REQ-004, REQ-005, REQ-006 |
| CMP-004 | 冪等性制御ストア | 利用者ID・操作種別・`Idempotency-Key` の組ごとに要求ハッシュと確定レスポンスを 24 時間保持し、処理中競合 (`409`)・別内容でのキー再利用 (`422`)・同一要求の再送応答を制御する | REQ-002, REQ-003 |

## 主要フロー

| フローID | 名称 | 対応要件ID | 処理の要点 |
|---|---|---|---|
| FLW-001 | 備品予約作成・重複検査フロー | REQ-003 | `CMP-001` で認証後、`CMP-004` で `Idempotency-Key` を照合し、`CMP-003` が期間制約 (現在より後・14 日以内) と同一備品の確定予約との重複を検査して登録、`201` と `ETag` を返す |
| FLW-002 | 予約期間変更・版照合フロー | REQ-005 | `CMP-001` で認証後、`CMP-003` が対象予約の権限・状態 (`confirmed` かつ開始前) と `If-Match` の版を照合し、変更後期間の重複を再検査して版を更新、`200` と新 `ETag` を返す |
| FLW-003 | 予約取消フロー | REQ-006 | `CMP-001` で認証後、`CMP-003` が対象予約の権限と開始時刻を検査して状態を `cancelled` に更新し `204` を返す。すでに `cancelled` の予約への再送も冪等に `204` を返す |

### FLW-001〜FLW-003 の処理ステップ

```mermaid
sequenceDiagram
    participant Client as クライアント
    participant CMP001 as CMP-001 認証・認可
    participant CMP004 as CMP-004 冪等性制御
    participant CMP003 as CMP-003 予約管理
    participant DB as PostgreSQL

    Client->>CMP001: POST /v1/reservations (Bearer JWT, Idempotency-Key)
    CMP001->>CMP004: トークン検証済み要求を委譲
    CMP004->>DB: 冪等キー登録・既存結果照合
    CMP004->>CMP003: 新規要求として予約作成を実行
    CMP003->>DB: 備品存在確認・期間重複検査・予約INSERT
    DB-->>CMP003: 登録結果と版 (version)
    CMP003-->>CMP004: 201 Created + ETag
    CMP004->>DB: 確定レスポンスを保存 (24時間保持)
    CMP004-->>Client: 201 Created (Location, ETag)
```

1. `FLW-001` (作成): 同一備品の `confirmed` 予約と `[starts_at, ends_at)` が重なる場合は `409` (`RESERVATION_CONFLICT`)、同一冪等キーが処理中なら `409` (`IDEMPOTENCY_IN_PROGRESS`)、別本文での再利用なら `422` (`IDEMPOTENCY_KEY_REUSED`) を返す。終了時刻と次の開始時刻が一致する隣接予約は重複とみなさない
2. `FLW-002` (変更): `If-Match` 未指定は `428` (`PRECONDITION_REQUIRED`)、版不一致は `412` (`VERSION_MISMATCH`)、開始時刻経過後または `cancelled` 状態は `409` (`RESERVATION_NOT_CHANGEABLE`) を返す
3. `FLW-003` (取消): 物理削除は行わず履歴として保持する。開始時刻を過ぎた `confirmed` 予約の取消は `409` (`RESERVATION_NOT_CHANGEABLE`) とし、取消済み予約への再実行は状態を変えず `204` を返す

## データ構造と状態

| データ名 | 主な項目と型 | 制約・状態ルール |
|---|---|---|
| 備品 (`items`) | `item_id` (UUID, PK)、`asset_code` (文字列, 20文字以内)、`name` (文字列, 1〜100文字)、`category` (`projector` / `device` / `other`)、`created_at` (日時) | `asset_code` に一意制約を設け、`CMP-002` が管理する。一覧は `asset_code` 昇順で並べる |
| 予約 (`reservations`) | `reservation_id` (UUID, PK)、`item_id` (UUID, FK)、`user_id` (文字列)、`starts_at` (日時)、`ends_at` (日時)、`status` (`confirmed` / `cancelled`)、`version` (整数) | `starts_at < ends_at` かつ期間は最大 14 日。`status = 'confirmed'` の行に対し `item_id` と `[starts_at, ends_at)` の GiST 排他制約を課す。`cancelled` から `confirmed` への逆遷移は禁止 |
| 冪等キー (`idempotency_keys`) | `user_id` (文字列)、`operation` (文字列)、`idempotency_key` (UUID)、`request_hash` (文字列)、`response_status` (整数, nullable)、`response_body` (JSONB, nullable)、`expires_at` (日時) | `(user_id, operation, idempotency_key)` を複合主キーとし、作成から 24 時間後に失効させる。`400` / `401` / `403` / `429` / `500` 番台の失敗は保存せず再送を許す |

## インターフェース要点

リクエスト・レスポンス本文は UTF-8 の JSON (`snake_case`)、日時は時差つき RFC 3339 形式 (`2027-01-12T10:00:00+09:00`) とする。一覧のカーソルページングは既定 20 件・上限 100 件とする。

| 種別 | 識別子・パス | 概要 | 主なエラー・制約 |
|---|---|---|---|
| REST API | `GET /v1/items`、`GET /v1/items/{item_id}` | `CMP-002` が備品一覧 (`category` 絞り込み・カーソルページング) と単件詳細を返す | 全ロール参照可。未存在時は `404` (`ITEM_NOT_FOUND`)、`limit > 100` は `400` (`INVALID_REQUEST`) |
| REST API | `POST /v1/items` | `CMP-002` と `CMP-004` が新規備品を冪等に登録する | `備品管理者` のみ (`403 FORBIDDEN`)。`Idempotency-Key` 必須、資産番号重複は `409` (`ASSET_CODE_DUPLICATED`) |
| REST API | `GET /v1/reservations`、`GET /v1/reservations/{reservation_id}` | `CMP-003` が予約一覧・単件詳細を返す。単件取得時は `ETag` を付与する | 一般利用者は本人分のみ、備品管理者は全件。他者予約の単件指定は `404` (`RESERVATION_NOT_FOUND`) |
| REST API | `POST /v1/reservations` | `FLW-001` により備品を予約し、`201`・`Location`・`ETag` を返す | 全ロール可 (予約者はトークン本人固定)。`Idempotency-Key` 必須、期間重複は `409` (`RESERVATION_CONFLICT`) |
| REST API | `PATCH /v1/reservations/{reservation_id}` | `FLW-002` により開始前の確定予約の期間を変更する | 本人または備品管理者。`If-Match` 必須 (`428` / `412`)、期間重複・変更不可状態は `409` |
| REST API | `DELETE /v1/reservations/{reservation_id}` | `FLW-003` により予約を論理取消 (`cancelled`) し `204` を返す | 本人または備品管理者。開始後の確定予約は `409` (`RESERVATION_NOT_CHANGEABLE`)、取消済み再送は `204` |

## 設計判断と未確認事項

| 判断テーマ | 採用案 | 比較した代替案 | 採用理由 |
|---|---|---|---|
| 利用者認証の方式 | 社内認証基盤 (IdP) との OIDC 連携による JWT 検証 (`CMP-001`) | サービス独自の ID・パスワード認証、または SAML 連携 | 退職者アカウントの即時停止を IdP 側に一元化でき、開発チームに OIDC 実装経験があるため SAML より短工数で導入できる |
| アプリケーション実行環境 | マネージドコンテナー 2 台構成 ＋ マネージド PostgreSQL | 単一仮想マシン構成、または仮想マシン 2 台の負荷分散構成 | 単一障害点を排除しつつゲスト OS 更新作業を不要にし、予算上限 (月 6 万円) 内の月 4.9 万円で運用できる |
| 予約期間の重複防止 | PostgreSQL の `tstzrange` と GiST 排他制約 ＋ アプリケーション層検査 | アプリケーション層の事前 `SELECT` 検査のみ | 同時リクエスト時の競合 (Time-of-Check to Time-of-Use) をデータベース制約で確実に防ぎ、二重予約をゼロにできる |

| 確認番号 | 内容 | 確認先 | 期限 | 状態 |
|---|---|---|---|---|
| Q-001 | 予約期間の上限を仮に 14 日とした。部門横断の長期検証で 14 日超の貸出要望があるか確認する | 総務の備品担当 | 2027-01-15 | 確認中 |
| Q-002 | レート制限を仮に利用者あたり毎分 60 回とした。社内ポータル画面の初期表示・検索頻度で不足しないか確認する | 社内ポータル開発チーム | 2027-01-20 | 確認中 |
