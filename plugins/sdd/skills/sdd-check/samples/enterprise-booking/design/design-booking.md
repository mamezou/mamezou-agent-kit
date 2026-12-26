# 技術設計書: 備品予約サービス

| 項目 | 内容 |
|---|---|
| 設計書名 | 備品予約サービス 全体技術設計書 |
| 対象システム | 備品予約サービス (架空) |
| 設計モード | 詳細 |
| 設計責任者 | 開発リーダー (役割) |
| 最終更新日 | 2026-12-25 |
| 版 | 1.0 |

## アーキテクチャ概要と方針

ADR-0002 に基づき、マネージドコンテナー上の REST API と PostgreSQL で構成する。

```mermaid
flowchart LR
  Client["社内ポータル"] --> Auth["CMP-001 OIDC認可"]
  Auth --> Core["CMP-002 備品・予約サービス"]
  Core --> DB["PostgreSQL (TBL-001, TBL-002)"]
```

## コンポーネントと責務境界

| コンポーネントID | 名称 | 責務 | 対応要件ID | 連携先・方式 |
|---|---|---|---|---|
| CMP-001 | OIDC 認可ミドルウェア | JWT 検証と本人権限検査 (M-01) を行う | REQ-001、REQ-002、REQ-003、NFR-SEC-001 | 社内 IdP (OIDC) |
| CMP-002 | 備品・予約アプリケーション | 備品一覧 (API-001)、予約作成 (API-002)、取消 (API-003) を処理する | REQ-001、REQ-002、REQ-003、NFR-PRF-001 | PostgreSQL (TBL-001、TBL-002) |

## 業務・画面・非同期フロー

| フローID | 種別 | 名称 | 対応要件ID | 正常・異常の要点 |
|---|---|---|---|---|
| FLW-001 | API | 備品予約・取消フロー | REQ-002、REQ-003 | 重複がなければ `confirmed` で保存し、重複時は 409 を返す |

```mermaid
sequenceDiagram
  participant C as "クライアント"
  participant A as "CMP-002"
  C->>A: "POST /v1/reservations (API-002)"
  A-->>C: "201 Created / 409 Conflict"
```

## 横断設計方針

認証・認可: ADR-0002 と NFR-SEC-001 に従い OIDC アクセストークンを検証する。

エラー処理: `api/api-design-booking.md` のエラーコード体系に従う。

トランザクション・冪等性: PostgreSQL トランザクション内で期間重複を検査する。

ログ・監視: `observability/observability-booking.md` の SIG-001〜SIG-003 を出力する。

## 関連設計書・ADRマップ

| 区分 | 参照先または方針 | 状態 |
|---|---|---|
| データ設計 | `design/data-design-booking.md` (TBL-001、TBL-002、STM-001) | 作成済み |
| インターフェース設計 | `api/api-design-booking.md` (API-001〜API-003) | 作成済み |
| 設計判断 (ADR) | `adr/0002-managed-container-and-oidc.md` (ADR-0002) | 作成済み |

## トレードオフと制約

強整合性を優先して単一プライマリ DB とし、NFR-AVL-002 はマルチ AZ 自動フェイルオーバーで満たす。

## 未確認事項

なし
