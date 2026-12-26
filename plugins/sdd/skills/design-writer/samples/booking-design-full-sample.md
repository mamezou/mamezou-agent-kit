# 技術設計書: 備品予約サービス 技術設計書 (詳細ハブ版)

| 項目 | 内容 |
|---|---|
| 設計書名 | 備品予約サービス 技術設計書 (詳細ハブ版) |
| 対象システム | 備品予約サービス (架空) |
| 設計モード | 詳細 |
| 設計責任者 | 備品予約サービス開発リーダー |
| 最終更新日 | 2026-12-26 |
| 版 | 1.0 |

社員がプロジェクターや検証用端末などの社内備品を検索し、期間を指定して予約・期間変更・取消を行う「備品予約サービス (架空)」の全体アーキテクチャと横断設計方針を定めるハブ設計書である。データモデル詳細 (`TBL-001`〜`TBL-004`)、REST API 詳細仕様 (`API-001`〜`API-008`)、および承認済み設計判断 (`ADR-0002`、`ADR-0003`) を束ね、機能要件 (`REQ-001`〜`REQ-006`) から実装タスクへの追跡性を保証する。備品の購買・廃棄手続きと物理的な貸出返却の受け渡し記録は対象外とする。

## アーキテクチャ概要と方針

本システムは、社内ポータルおよびスマートフォン用アプリから呼び出されるステートレスな REST API バックエンドと、単一のマネージド PostgreSQL データベースで構成する。`ADR-0002` に基づき利用者認証を社内認証基盤 (IdP) との OIDC 連携に委譲してパスワード管理を廃止し、`ADR-0003` に基づき実行環境をマネージドコンテナー 2 台構成とすることで 1 台障害への耐性と OS 更新運用の廃止を両立する。

バックエンド内部はモジュラモノリス構成を採り、認証・認可ミドルウェア (`CMP-001`)、備品管理モジュール (`CMP-002`)、予約管理モジュール (`CMP-003`)、冪等性制御ストア (`CMP-004`) の 4 コンポーネントに責務を分離する。永続化スキーマ (`TBL-001`、`TBL-002`、`TBL-003`、`TBL-004`) は同一データベース内に配置し、予約期間の排他制御と冪等キー記録を単一トランザクション境界で扱えるようにする。

```mermaid
flowchart LR
    subgraph Clients["クライアント層"]
        Portal["社内ポータル / スマホアプリ"]
    end

    subgraph External["社内共通基盤"]
        IdP["社内認証基盤 (OIDC IdP)"]
    end

    subgraph Runtime["マネージドコンテナー実行環境 (2台冗長 / ADR-0003)"]
        CMP001["CMP-001: 認証・認可ミドルウェア"]
        CMP002["CMP-002: 備品管理モジュール"]
        CMP003["CMP-003: 予約管理モジュール"]
        CMP004["CMP-004: 冪等性制御ストア"]
    end

    subgraph Storage["マネージドDB層"]
        DB[("マネージド PostgreSQL<br/>TBL-001〜TBL-004")]
    end

    Portal -->|"OIDC トークン取得 (ADR-0002)"| IdP
    Portal -->|"HTTPS REST (API-001〜API-008)"| CMP001
    CMP001 -->|"JWKS 公開鍵検証"| IdP
    CMP001 -->|"API-001〜API-003"| CMP002
    CMP001 -->|"API-004〜API-008"| CMP003
    CMP002 -->|"POST 冪等制御 (API-003)"| CMP004
    CMP003 -->|"POST 冪等制御 (API-005)"| CMP004
    CMP002 -->|"SQL 読み書き"| DB
    CMP003 -->|"SQL・GiST 排他制約"| DB
    CMP004 -->|"冪等キー永続化"| DB
```

## コンポーネントと責務境界

| コンポーネントID | 名称 | 責務 | 対応要件ID | 連携先・方式 |
|---|---|---|---|---|
| CMP-001 | 認証・認可ミドルウェア | 全エンドポイント (`API-001`〜`API-008`) の前段で `Authorization` ヘッダーの JWT 署名・発行者・有効期限 (60 分) を検証し、`roles` クレームからロール (`一般利用者` / `備品管理者`) と利用者識別子を解決する | REQ-001, REQ-002, REQ-003, REQ-004, REQ-005, REQ-006 | 社内認証基盤 (OIDC JWKS エンドポイント・HTTPS キャッシュ参照)、`CMP-002`・`CMP-003` (インプロセス委譲) |
| CMP-002 | 備品管理モジュール | 備品一覧検索 (`API-001`、カーソルページング・分類絞り込み)、備品単件取得 (`API-002`)、備品管理者による新規備品登録 (`API-003`、資産番号一意検査) を提供する | REQ-001, REQ-002 | `CMP-004` (インプロセス呼び出し・`API-003` 冪等制御)、マネージド PostgreSQL (`TBL-001`〜`TBL-004` への SQL 接続) |
| CMP-003 | 予約管理モジュール | 予約一覧取得 (`API-004`)、予約作成 (`API-005`、14 日上限と期間重複検査)、予約単件取得 (`API-006`)、`If-Match` 版照合つきの予約期間変更 (`API-007`)、予約論理取消 (`API-008`) を提供する | REQ-003, REQ-004, REQ-005, REQ-006 | `CMP-004` (インプロセス呼び出し・`API-005` 冪等制御)、マネージド PostgreSQL (`TBL-001`〜`TBL-004` のトランザクション更新) |
| CMP-004 | 冪等性制御ストア | 更新系の作成操作 (`API-003`、`API-005`) に対し、利用者ID・操作・`Idempotency-Key` ごとの処理中ロック、要求本文ハッシュ照合、確定レスポンスの 24 時間保持と再送応答を担う | REQ-002, REQ-003 | マネージド PostgreSQL (冪等キー管理テーブルへの原子的 UPSERT・TTL 失効制御) |

## 業務・画面・非同期フロー

| フローID | 種別 | 名称 | 対応要件ID | 正常・異常の要点 |
|---|---|---|---|---|
| FLW-001 | API | 備品予約作成・重複検査フロー | REQ-003 | `API-005` (`POST /v1/reservations`)。正常系は `CMP-001` 認証、`CMP-004` 冪等キー確保、`CMP-003` の期間妥当性 (14 日以内)・期間重複検査を経て `confirmed` で保存し `201` と `ETag` を返す。異常系は備品未存在 `404`、期間重複 `409` (`RESERVATION_CONFLICT`)、処理中重複送出 `409` (`IDEMPOTENCY_IN_PROGRESS`)、別内容でのキー使い回し `422` (`IDEMPOTENCY_KEY_REUSED`) を返す |
| FLW-002 | API | 予約期間変更・版照合フロー | REQ-005 | `API-007` (`PATCH /v1/reservations/{reservation_id}`)。正常系は `CMP-001` 認証後、`CMP-003` が本人または備品管理者の権限、`confirmed` かつ開始時刻前の状態、`If-Match` と現在版の照合、変更後期間の重複再検査を行い版を進めて `200` と新 `ETag` を返す。異常系は他者予約・未存在 `404`、変更不可状態・期間重複 `409`、版不一致 `412` (`VERSION_MISMATCH`)、`If-Match` 欠落 `428` (`PRECONDITION_REQUIRED`) を返す |
| FLW-003 | API | 予約取消フロー | REQ-006 | `API-008` (`DELETE /v1/reservations/{reservation_id}`)。正常系は `CMP-001` 認証後、`CMP-003` が権限と開始時刻前であることを検査し、レコードを物理削除せず `cancelled` へ遷移させて `204` を返す。すでに `cancelled` の予約に対する再送は開始時刻後でも冪等に `204` を返し、開始時刻を過ぎた `confirmed` 予約の取消は `409` (`RESERVATION_NOT_CHANGEABLE`) を返す |

```mermaid
sequenceDiagram
    participant Client as クライアント
    participant CMP001 as CMP-001 認証・認可
    participant CMP004 as CMP-004 冪等性制御
    participant CMP003 as CMP-003 予約管理
    participant DB as マネージド PostgreSQL

    Note over Client,DB: FLW-001 備品予約作成・重複検査フロー (API-005)
    Client->>CMP001: POST /v1/reservations (Bearer JWT, Idempotency-Key)
    CMP001->>CMP004: 認証済み文脈 (user_id, roles) とともに委譲
    CMP004->>DB: 冪等キー確保 (処理中レコード登録)
    alt 同一キーで処理完了済みかつ要求ハッシュ一致
        CMP004-->>Client: 保存済みの 201 レスポンスを再返却
    else 新規キー
        CMP004->>CMP003: 予約作成を実行
        CMP003->>DB: 備品確認・半開区間 [starts_at, ends_at) 排他検査・INSERT
        alt 他の確定予約と期間が重複
            DB-->>CMP003: 排他制約違反
            CMP003-->>CMP004: 409 RESERVATION_CONFLICT
            CMP004->>DB: 409 確定レスポンスを保存
            CMP004-->>Client: 409 Conflict
        else 重複なし
            DB-->>CMP003: reservation_id, version=1
            CMP003-->>CMP004: 201 Created + ETag
            CMP004->>DB: 201 確定レスポンスを保存 (24時間保持)
            CMP004-->>Client: 201 Created (Location, ETag)
        end
    end

    Note over Client,DB: FLW-002 予約期間変更・版照合フロー (API-007)
    Client->>CMP001: PATCH /v1/reservations/{reservation_id} (If-Match)
    CMP001->>CMP003: 認証済み文脈とともに委譲
    CMP003->>DB: 予約取得・権限照合・状態と版 (If-Match) の検査・期間更新
    DB-->>CMP003: 更新後の予約 (version+1) または競合エラー
    CMP003-->>Client: 200 OK (新 ETag) / 412 VERSION_MISMATCH / 409

    Note over Client,DB: FLW-003 予約取消フロー (API-008)
    Client->>CMP001: DELETE /v1/reservations/{reservation_id}
    CMP001->>CMP003: 認証済み文脈とともに委譲
    CMP003->>DB: status を cancelled へ更新 (取消済みなら更新スキップ)
    CMP003-->>Client: 204 No Content
```

## 横断設計方針

認証・認可: `ADR-0002` に従い社内認証基盤が発行する OAuth 2.0 JWT アクセストークン (有効期間 60 分) を `Authorization: Bearer {アクセストークン}` で受け取り、`CMP-001` が署名・`iss`・`aud`・`exp` と `roles` クレームを検証する。ロール不足は `403` (`FORBIDDEN`) とし、`一般利用者` が本人以外の予約IDを指定した単件操作 (`API-006`、`API-007`、`API-008`) では存在有無の漏洩を防ぐため `404` (`RESERVATION_NOT_FOUND`) を返す。両ロールを持つ利用者は `備品管理者` として扱う。

エラー処理: すべての失敗応答を共通 JSON 形式 (`error.code`、`error.message`、`error.details`、`error.request_id`) に統一する。入力不備は `400` (`INVALID_REQUEST`)、未認証は `401` (`UNAUTHENTICATED`)、権限不足は `403` (`FORBIDDEN`)、未存在は `404`、業務状態や期間の競合は `409`、版不一致は `412` (`VERSION_MISMATCH`)、冪等キー別内容再利用は `422` (`IDEMPOTENCY_KEY_REUSED`)、`If-Match` 欠落は `428` (`PRECONDITION_REQUIRED`)、レート超過は `429` (`RATE_LIMITED`、`Retry-After` 付与)、想定外障害は `500` (`INTERNAL_ERROR`) とする。

トランザクション・冪等性: 1 リクエスト 1 DB トランザクション (`READ COMMITTED`) を基本とし、同一備品の予約期間重複は PostgreSQL の GiST 排他制約 (`item_id` と半開区間 `[starts_at, ends_at)`、`status = 'confirmed'` 条件) で原子的に防止する。`API-003` と `API-005` は `CMP-004` で `Idempotency-Key` を 24 時間保持し (`400` / `401` / `403` / `429` / `500` 番台は未保存として再送許容)、`API-007` は `If-Match` 楽観ロック、`API-008` は状態遷移の冪等性で安全に再送できる設計とする。

ログ・監視: 全リクエストに `request_id` を採番してレスポンスと構造化 JSON ログへ出力し、`user_id`・`operation_id` (`API-001`〜`API-008`)・HTTP ステータス・処理時間ミリ秒を記録する。アクセストークン生値はログに出力しない。マネージドコンテナー 2 台の死活監視、5xx エラー率、DB 接続数・ストレージ使用率を監視し、異常時は情報システム課と開発チームの通知チャンネルへ発報する。

## 関連設計書・ADRマップ

| 区分 | 参照先または方針 | 状態 |
|---|---|---|
| データ設計 | `docs/data/booking-data-design.md` (`TBL-001`、`TBL-002`、`TBL-003`、`TBL-004`: 備品・予約・冪等キー・監査/関連スキーマ、ER図、予約状態遷移) | 作成済み |
| インターフェース設計 | `docs/api/booking-api-design.md` (`API-001`、`API-002`、`API-003`、`API-004`、`API-005`、`API-006`、`API-007`、`API-008`: REST エンドポイント定義、カーソルページング既定 20 件・上限 100 件、エラー体系、冪等性) | 作成済み |
| 設計判断 (ADR) | `docs/adr/0002-use-company-idp-with-oidc.md` (`ADR-0002`: 社内認証基盤との OIDC 連携採用)、`docs/adr/0003-move-to-managed-containers.md` (`ADR-0003`: マネージドコンテナー 2 台構成への切り替え) | 作成済み |
| 監視・運用手順 | 本番切り替え前に `observability-design` および `runbook-writer` で SLO・復旧手順書 `docs/ops/booking-runbook.md` を整備する方針 | 作成予定 |
| 非同期メッセージング設計 | 対象外 (現行スコープはすべて同期 REST API で完結し、イベントブローカーや非同期ワーカーを持たないため) | 対象外 |

## トレードオフと制約

- モジュラモノリスと単一 DB の採用: マイクロサービス分割に比べてデプロイ単位は 1 つに結合されるが、兼務 2 名の運用負荷を最小化でき、`CMP-003` の予約排他制御と `CMP-004` の冪等キー更新を単一 PostgreSQL トランザクションで一貫して処理できる利点を優先した
- 社内認証基盤への可用性依存 (`ADR-0002`): 認証基盤が停止している間は新規トークン取得ができなくなるトレードオフを引き受け、退職者アカウントの消し忘れ防止とパスワード保管リスクの排除を優先した (1 年間で 3 回以上の業務停止が発生した場合は見直し条件に該当)
- インフラ費用と可用性のバランス (`ADR-0003`): マネージドコンテナー 2 台構成により月額 4.9 万円の費用が発生するが、予算上限の月額 6 万円以内に収めつつ、単一障害点の排除とゲスト OS 更新作業の廃止を達成する。月末集計などのメモリ使用量がコンテナー上限を超えた場合や 2 か月連続で月額 6 万円を超えた場合は構成を見直す

## 未確認事項

| 確認番号 | 内容 | 確認先 | 期限 | 状態 |
|---|---|---|---|---|
| Q-001 | 予約期間の上限を仮に 14 日とした (`API-005`、`API-007`)。長期貸出の業務要望があるか確認する | 総務の備品担当 | 2027-01-15 | 確認中 |
| Q-002 | 利用者あたりの呼び出し上限を仮に毎分 60 回 (`429 RATE_LIMITED`) とした。社内ポータルの利用実態で足りるか確認する | 社内ポータル開発チーム | 2027-01-20 | 確認中 |
