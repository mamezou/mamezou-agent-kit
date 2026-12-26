# データ設計書: 備品予約サービス

| 項目 | 内容 |
|---|---|
| 対象システム | 備品予約サービス (架空) |
| データストア種別 | PostgreSQL 16 |
| 設計責任者 | 開発リーダー (役割) |
| 最終更新日 | 2026-12-25 |
| 版 | 1.0 |

## データ設計方針

命名規則: スネークケース複数形。

日時とタイムゾーン: `TIMESTAMPTZ` (UTC 保存)。

識別子方針: UUID v4。

削除方針: 予約は状態 `cancelled` で履歴保持し物理削除しない。

## エンティティ・テーブル一覧

| テーブルID | 物理名 | 論理名 | 概要 | 対応要件ID | 個人情報 | 状態 |
|---|---|---|---|---|---|---|
| TBL-001 | `items` | 備品 | 予約対象の備品マスタ | REQ-001 | なし | 有効 |
| TBL-002 | `reservations` | 予約 | 備品の期間予約記録 | REQ-002、REQ-003 | なし | 有効 |

## ER図

```mermaid
erDiagram
  items ||--o{ reservations : "has"
```

## テーブル詳細定義

### TBL-001 items

#### カラム定義

| カラム名 | 型 | NULL | 既定値 | 制約 | 説明 |
|---|---|---|---|---|---|
| `item_id` | UUID | 不可 | なし | PK | 備品識別子 |
| `name` | VARCHAR(100) | 不可 | なし | なし | 備品名 |

#### インデックス

なし (主キーのみ)

### TBL-002 reservations

#### カラム定義

| カラム名 | 型 | NULL | 既定値 | 制約 | 説明 |
|---|---|---|---|---|---|
| `reservation_id` | UUID | 不可 | なし | PK | 予約識別子 |
| `item_id` | UUID | 不可 | なし | FK -> items.item_id | 対象備品 |
| `user_id` | VARCHAR(64) | 不可 | なし | なし | OIDC subject |
| `starts_at` | TIMESTAMPTZ | 不可 | なし | なし | 開始日時 |
| `ends_at` | TIMESTAMPTZ | 不可 | なし | なし | 終了日時 |
| `status` | VARCHAR(16) | 不可 | `'confirmed'` | なし | 予約状態 |

#### インデックス

| インデックス名 | 対象カラム | 一意性 | 目的 |
|---|---|---|---|
| `idx_reservations_item_period` | `item_id`, `starts_at`, `ends_at` | 非一意 | 期間重複検索の高速化 |

## 状態遷移設計

初期状態は `confirmed` (予約作成時に確定)、終端状態は `cancelled` (取消済み) とする。禁止遷移として、`cancelled` から `confirmed` への逆遷移は一切許可しない。

| 遷移ID | 対象 | 遷移元 | 遷移先 | 契機 | ガード条件 |
|---|---|---|---|---|---|
| STM-001 | `reservations.status` | `confirmed` | `cancelled` | API-003 予約取消要求 | 本人または備品管理者であること |

## 保持期間・個人情報・移行方針

個人情報は保持しない (`user_id` は OIDC の匿名 subject のみ)。予約履歴は 3 年間保持する。

## 未確認事項

なし
