# 実装タスク計画書: 備品予約サービス本実装

| 項目 | 内容 |
|---|---|
| 計画名 | 備品予約サービス Enterprise 実装 |
| 対象システム | 備品予約サービス (架空) |
| 対象スコープ | 全体 |
| 仕様変更なし理由 | 該当なし |
| 計画責任者 | 開発リーダー (役割) |
| 最終更新日 | 2026-12-25 |

## 実装順序と方針

DB スキーマと OIDC 認可 (M-01) を先に整え、API-001〜API-003 を実装する。

## タスク一覧

| タスクID | タスク名 | 対応要件・条件ID | 関連設計ID | 依存タスク | 状態 |
|---|---|---|---|---|---|
| TASK-001 | DB テーブルと OIDC 認可の実装 | REQ-001、AC-001-01 | CMP-001、TBL-001、TBL-002、ADR-0002、M-01 | なし | 完了 |
| TASK-002 | 備品予約・重複防止 API の実装 | REQ-002、AC-002-01、AC-002-02 | CMP-002、FLW-001、API-001、API-002 | TASK-001 | 完了 |
| TASK-003 | 予約取消・所有者検査 API の実装 | REQ-003、AC-003-01 | CMP-002、STM-001、API-003、M-01 | TASK-002 | 完了 |

## タスク詳細と完了条件

### TASK-001 DB テーブルと OIDC 認可の実装

変更対象: `db/migrations/001_init.sql`, `src/api/items.py`, `tests/test_booking.py`

実装内容: TBL-001・TBL-002 と CMP-001、API-001 を実装する。

検証コマンド: `python3 -m pytest tests/test_booking.py`

完了条件: `AC-001-01` のテストが合格すること。

### TASK-002 備品予約・重複防止 API の実装

変更対象: `src/api/reservations.py`, `tests/test_booking.py`

実装内容: API-002 の期間重複検査を実装する。

検証コマンド: `python3 -m pytest tests/test_booking.py`

完了条件: `AC-002-01` と `AC-002-02` のテストが合格すること。

### TASK-003 予約取消・所有者検査 API の実装

変更対象: `src/api/reservations.py`, `tests/test_booking.py`

実装内容: API-003 の所有者照合 (M-01) と STM-001 遷移を実装する。

検証コマンド: `python3 -m pytest tests/test_booking.py`

完了条件: `AC-003-01` のテストが合格すること。

## 統合検証チェック

`sdd-check.py sdd.json --release --code` が `NG: 0件` で通ることを確認する。

## ブロッカー・未確認事項

なし
