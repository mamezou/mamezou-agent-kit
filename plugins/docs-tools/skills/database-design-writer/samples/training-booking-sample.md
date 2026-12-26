# データベース設計書: 社内研修申込サービス

| 項目 | 内容 |
|---|---|
| 対象システム | 社内研修申込サービス (架空) |
| データベース | PostgreSQL 16 (単一プライマリ + 非同期リードレプリカ) |
| 設計責任者 | 研修申込サービスの開発リーダー |
| 最終更新日 | 2026-12-25 |
| 版 | 1.0 |
| 想定する読み手 | バックエンド開発者、DB 管理者、SRE、レビュアー |

社員が社内研修の講座を検索し、開催回へ申し込むサービスの永続化データを対象とする。研修のカリキュラム管理画面、申込時のメール送信、人事システム側の社員マスタそのものは対象外とし、このサービスが保有する受講者情報、講座、開催回、申込の範囲に限定する。題材のサービス、組織名、人数、件数はすべて架空のもの。

## 設計方針

命名規則: テーブル名は複数形スネークケース、カラム名は単数形スネークケースとする。外部公開する主キーは `user_id`、`course_id` のような単数形スネークケースとし、インデックスは用途に応じて `idx_`、`uq_`、`ex_` で始める。

日時とタイムゾーン: DB には TIMESTAMPTZ で UTC 保存し、アプリケーションと API では `2027-02-10T09:00:00+09:00` のような JST 付き RFC 3339 形式で扱う。日付だけの値は DATE 型とし、画面表示時だけ JST に変換する。

識別子方針: 外部に見せる ID は UUID v4 を使い、人事システムから同期する社員番号や講座コードは自然キーとして UNIQUE 制約を付ける。旧システムから移行した申込にも新しい UUID を採番し、旧 ID は移行検証用のコメントと移行バッチのログだけに残す。

トランザクション方針: 申込作成と定員判定は同一トランザクションで行い、対象開催回の行を `SELECT ... FOR UPDATE` でロックして直列化する。講座と開催回の同時更新、申込取消と待ち列繰り上げなど複数行へまたがる整合もアプリケーションのサービス層で1トランザクションにまとめる。

削除方針: 受講可否の監査証跡が必要な申込は状態で管理し、即時削除しない。保持期間を過ぎた申込と退職者情報はバッチで物理削除し、削除件数と対象範囲をバッチ実行ログに残す。

## テーブル一覧

| テーブルID | 物理名 | 論理名 | 概要 | 個人情報 | 状態 |
|---|---|---|---|---|---|
| TBL-001 | `users` | 利用者 | 人事システムから同期した社員の識別子、氏名、メールアドレス、権限を保持する | あり | 有効 |
| TBL-002 | `courses` | 講座 | 研修講座のコード、名称、分類、公開状態を保持する | なし | 有効 |
| TBL-003 | `course_sessions` | 開催回 | 講座ごとの開催日時、場所、定員、受付状態、楽観ロック版番号を保持する | なし | 有効 |
| TBL-004 | `enrollments` | 申込 | 開催回ごとの申込、待ち列順、申込状態、楽観ロック版番号を保持する | あり | 有効 |
| TBL-005 | `legacy_enrollments` | 旧申込 | 旧システムから移行した申込の読み取り専用テーブル。移行完了後に削除する | あり | 廃止 |

## ER図

1人の利用者 (`users`) は複数の申込 (`enrollments`) を持ち、1つの講座 (`courses`) は複数の開催回 (`course_sessions`) を持つ。1つの開催回は複数の申込を持つ。`legacy_enrollments` は廃止予定の移行元であり、新しい ER 図には含めない。

```mermaid
erDiagram
    users ||--o{ enrollments : "申し込む"
    courses ||--o{ course_sessions : "開催する"
    course_sessions ||--o{ enrollments : "申込を受ける"

    users {
        uuid user_id PK "利用者ID"
        varchar employee_no UK "社員番号"
        varchar email "メールアドレス"
        varchar display_name "氏名"
        varchar role "権限"
    }

    courses {
        uuid course_id PK "講座ID"
        varchar course_code UK "講座コード"
        varchar title "講座名"
        varchar category "分類"
        varchar status "公開状態"
    }

    course_sessions {
        uuid session_id PK "開催回ID"
        uuid course_id FK "講座ID"
        timestamptz starts_at "開始日時"
        timestamptz ends_at "終了日時"
        integer capacity "定員"
        varchar status "受付状態"
    }

    enrollments {
        uuid enrollment_id PK "申込ID"
        uuid session_id FK "開催回ID"
        uuid user_id FK "利用者ID"
        varchar status "申込状態"
        integer waitlist_position "待ち列順"
    }
```

## テーブル定義

### TBL-001 users

人事システムの SCIM 連携で同期する利用者マスタ。認証は社内 IdP が行い、このテーブルは権限判定と申込の責任者特定に使う。`role` の変更は人事システム側の職務権限連携だけから行う。

#### カラム定義

| カラム名 | 型 | NULL | 既定値 | 制約 | 説明 |
|---|---|---|---|---|---|
| `user_id` | UUID | 不可 | なし | PK | 利用者の識別子 (UUID v4) |
| `employee_no` | VARCHAR(20) | 不可 | なし | UNIQUE, CHECK (employee_no ~ '^[A-Z0-9-]{4,20}$') | 人事システムの社員番号 |
| `email` | VARCHAR(254) | 不可 | なし | UNIQUE | 社員のメールアドレス (個人情報) |
| `display_name` | VARCHAR(100) | 不可 | なし | なし | 画面表示用の氏名 (個人情報) |
| `department` | VARCHAR(100) | 不可 | なし | なし | 所属部署名 |
| `role` | VARCHAR(32) | 不可 | `'employee'` | CHECK (role IN ('employee', 'instructor', 'admin')) | `employee` (一般社員)、`instructor` (講師)、`admin` (研修管理者) |
| `retired_at` | TIMESTAMPTZ | 可 | なし | なし | 退職連携日時。在籍中は NULL |
| `created_at` | TIMESTAMPTZ | 不可 | CURRENT_TIMESTAMP | なし | レコード作成日時 |
| `updated_at` | TIMESTAMPTZ | 不可 | CURRENT_TIMESTAMP | なし | レコード最終更新日時 |

#### インデックス

| インデックス名 | 対象カラム | 一意性 | 目的 |
|---|---|---|---|
| `uq_users_employee_no` | `employee_no` | 一意 | 社員番号の重複防止と人事システム同期時の照合 |
| `uq_users_email` | `email` | 一意 | メールアドレスの重複防止と IdP 連携時の照合 |
| `idx_users_retired_at` | `retired_at` | 非一意 | 退職後 30 日を経過した削除対象の日次バッチ抽出 |

### TBL-002 courses

研修管理者が登録する講座マスタ。公開中の講座だけを一般社員の検索結果へ返す。講座コードは人事部門の研修台帳と一致させる。

#### カラム定義

| カラム名 | 型 | NULL | 既定値 | 制約 | 説明 |
|---|---|---|---|---|---|
| `course_id` | UUID | 不可 | なし | PK | 講座の識別子 (UUID v4) |
| `course_code` | VARCHAR(20) | 不可 | なし | UNIQUE, CHECK (course_code ~ '^[A-Z]{3}-[0-9]{3}$') | 研修台帳の講座コード (例: SEC-101) |
| `title` | VARCHAR(120) | 不可 | なし | なし | 講座名。1 文字以上 120 文字以内 |
| `category` | VARCHAR(32) | 不可 | なし | CHECK (category IN ('security', 'engineering', 'management', 'compliance')) | 講座分類 |
| `description` | TEXT | 不可 | なし | なし | 講座の目的と対象者の説明 |
| `status` | VARCHAR(16) | 不可 | `'draft'` | CHECK (status IN ('draft', 'published', 'archived')) | 公開状態 |
| `created_at` | TIMESTAMPTZ | 不可 | CURRENT_TIMESTAMP | なし | レコード作成日時 |
| `updated_at` | TIMESTAMPTZ | 不可 | CURRENT_TIMESTAMP | なし | レコード最終更新日時 |

#### インデックス

| インデックス名 | 対象カラム | 一意性 | 目的 |
|---|---|---|---|
| `uq_courses_course_code` | `course_code` | 一意 | 講座コードの重複防止と研修台帳との照合 |
| `idx_courses_category_status` | `category, status, course_code` | 非一意 | 一般社員向け講座一覧の分類絞り込みと公開状態フィルタ |

### TBL-003 course_sessions

1つの講座の開催回。定員変更と申込受付は同じレコードを更新するため、`version` による楽観ロックで管理画面の同時更新を検出する。

#### カラム定義

| カラム名 | 型 | NULL | 既定値 | 制約 | 説明 |
|---|---|---|---|---|---|
| `session_id` | UUID | 不可 | なし | PK | 開催回の識別子 (UUID v4) |
| `course_id` | UUID | 不可 | なし | FK -> courses.course_id | 開催する講座の識別子 |
| `starts_at` | TIMESTAMPTZ | 不可 | なし | CHECK (starts_at < ends_at) | 開催開始日時 |
| `ends_at` | TIMESTAMPTZ | 不可 | なし | CHECK (ends_at <= starts_at + INTERVAL '8 hours') | 開催終了日時。開始から 8 時間以内 |
| `location` | VARCHAR(120) | 不可 | なし | なし | 会議室名またはオンライン開催の案内 |
| `capacity` | INTEGER | 不可 | なし | CHECK (capacity BETWEEN 1 AND 500) | 受講定員。1 人以上 500 人以下 |
| `status` | VARCHAR(16) | 不可 | `'open'` | CHECK (status IN ('open', 'closed', 'cancelled')) | 受付状態 |
| `version` | INTEGER | 不可 | `1` | CHECK (version >= 1) | 管理画面の同時更新を検出する楽観ロック版番号 |
| `created_at` | TIMESTAMPTZ | 不可 | CURRENT_TIMESTAMP | なし | レコード作成日時 |
| `updated_at` | TIMESTAMPTZ | 不可 | CURRENT_TIMESTAMP | なし | レコード最終更新日時 |

#### インデックス

| インデックス名 | 対象カラム | 一意性 | 目的 |
|---|---|---|---|
| `idx_course_sessions_course_starts` | `course_id, starts_at` | 非一意 | 講座詳細画面における開催回一覧の取得 |
| `idx_course_sessions_status_starts` | `status, starts_at` | 非一意 | 受付中の開催回カレンダーと開始前リマインド対象の抽出 |

### TBL-004 enrollments

開催回への申込。`confirmed` は定員内の申込、`waitlisted` は定員超過時の待ち列、`cancelled` は取消を表す。同じ利用者が同じ開催回へ重複して申し込めないよう、`uq_enrollments_session_user` を一意インデックスとして張る。

#### カラム定義

| カラム名 | 型 | NULL | 既定値 | 制約 | 説明 |
|---|---|---|---|---|---|
| `enrollment_id` | UUID | 不可 | なし | PK | 申込の識別子 (UUID v4) |
| `session_id` | UUID | 不可 | なし | FK -> course_sessions.session_id | 申込先の開催回識別子 |
| `user_id` | UUID | 不可 | なし | FK -> users.user_id | 申込した利用者の識別子 |
| `status` | VARCHAR(16) | 不可 | `'confirmed'` | CHECK (status IN ('confirmed', 'waitlisted', 'cancelled')) | 申込状態 |
| `waitlist_position` | INTEGER | 可 | なし | CHECK (waitlist_position >= 1) | 待ち列順。`waitlisted` のときだけ 1 以上の値を入れる |
| `requested_at` | TIMESTAMPTZ | 不可 | CURRENT_TIMESTAMP | なし | 申込受付日時 |
| `cancelled_at` | TIMESTAMPTZ | 可 | なし | なし | 取消日時。未取消は NULL |
| `version` | INTEGER | 不可 | `1` | CHECK (version >= 1) | 取消と待ち列繰り上げの競合を検出する楽観ロック版番号 |
| `created_at` | TIMESTAMPTZ | 不可 | CURRENT_TIMESTAMP | なし | レコード作成日時 |
| `updated_at` | TIMESTAMPTZ | 不可 | CURRENT_TIMESTAMP | なし | レコード最終更新日時 |

#### インデックス

| インデックス名 | 対象カラム | 一意性 | 目的 |
|---|---|---|---|
| `uq_enrollments_session_user` | `session_id, user_id` | 一意 | 同一開催回への重複申込の防止 |
| `idx_enrollments_user_requested` | `user_id, requested_at DESC, enrollment_id` | 非一意 | 利用者の申込履歴を新しい順にページングする |
| `idx_enrollments_session_status` | `session_id, status, waitlist_position` | 非一意 | 開催回ごとの参加者名簿と待ち列繰り上げ対象の抽出 |
| `idx_enrollments_requested_at` | `requested_at` | 非一意 | 保持期間経過レコードの日次バッチ抽出 |

## 制約・整合性設計

| 制約ID | 対象 | 内容 | 実現方法 | 検証方法 |
|---|---|---|---|---|
| CST-001 | TBL-004 (`enrollments`) | 同一利用者は同一開催回へ 1 件だけ申込できる。取消済みを再申込へ戻す場合も新規行を足さず既存行を更新する | `uq_enrollments_session_user` の一意インデックスで DB 制約として防止し、アプリケーションは一意制約違反を 409 へ変換する | 同一 `session_id` と `user_id` で 2 件挿入する結合テストで一意制約違反を確認する |
| CST-002 | TBL-003 (`course_sessions`) と TBL-004 (`enrollments`) | `confirmed` の申込数は開催回の `capacity` を超えない。超過分は `waitlisted` にする | 申込作成トランザクション内で開催回行を `SELECT ... FOR UPDATE` でロックし、現在件数を数えてから挿入する。DB の CHECK だけでは表せないためアプリケーションのトランザクションで守る | 並行 20 リクエストの負荷テストで `confirmed` 件数が定員以下であることを SQL 集計で確認する |
| CST-003 | TBL-003 (`course_sessions`) | 開催終了日時は開始日時より後で、開始から 8 時間以内とする | `starts_at` と `ends_at` の CHECK 制約で DB レベルに防止する | 境界値 (同時刻、8 時間ちょうど、8 時間 1 分) の単体テストとマイグレーション後の制約確認 SQL で検証する |
| CST-004 | TBL-004 (`enrollments`) | `waitlisted` のレコードだけ `waitlist_position` を 1 以上で持ち、`confirmed` と `cancelled` では NULL にする | アプリケーションの状態更新トランザクションで状態と待ち列順を同時更新し、移行後検証では条件違反を 0 件とする SQL を実行する。将来の DB CHECK 追加候補として残す | 状態ごとの NULL 不整合件数を確認する SQL と、繰り上げ処理の結合テストで検証する |
| CST-005 | TBL-001 (`users`) と TBL-004 (`enrollments`) | 退職連携後の利用者は未来の開催回へ申込できず、退職時点で未来の申込は `cancelled` にする | 人事同期バッチが利用者更新と未来申込の取消を同一トランザクションで行い、申込 API でも退職日時を確認する | 退職連携の結合テストで未来申込 0 件を SQL 集計し、API が 409 を返すことを確認する |

## インデックス設計

| 検索ID | 利用場面 | 対象テーブル | 検索条件・並び順 | 使用インデックス | 想定頻度 |
|---|---|---|---|---|---|
| QRY-001 | 一般社員の講座一覧 | TBL-002 (`courses`) | `category` で等価絞り込み、`status = 'published'`、`course_code` 昇順 | `idx_courses_category_status` | ピーク時 30 回/秒 |
| QRY-002 | 講座詳細の開催回一覧 | TBL-003 (`course_sessions`) | `course_id` で等価絞り込み、`starts_at` 昇順 | `idx_course_sessions_course_starts` | ピーク時 25 回/秒 |
| QRY-003 | 受付中開催回カレンダー | TBL-003 (`course_sessions`) | `status = 'open'`、今日以降の `starts_at` 昇順 | `idx_course_sessions_status_starts` | ピーク時 15 回/秒 |
| QRY-004 | 利用者の申込履歴 | TBL-004 (`enrollments`) | `user_id` で等価絞り込み、`requested_at` 降順、`enrollment_id` をカーソルのタイブレーカに使う | `idx_enrollments_user_requested` | ピーク時 20 回/秒 |
| QRY-005 | 開催回の参加者名簿と待ち列 | TBL-004 (`enrollments`) | `session_id` で等価絞り込み、`status` 別、`waitlist_position` 昇順 | `idx_enrollments_session_status` | 開催前の 1 時間に 100 回/分 |
| QRY-006 | 退職者削除バッチ | TBL-001 (`users`) | `retired_at` が削除基準日以前の行を抽出 | `idx_users_retired_at` | 1 日 1 回 |
| QRY-007 | 申込保持期間削除バッチ | TBL-004 (`enrollments`) | `requested_at` が保持期限以前の行を抽出 | `idx_enrollments_requested_at` | 1 日 1 回 |

## 保持期間・個人情報

| 対象テーブル | 個人情報・保護方針 | 保持期間 | 削除・匿名化方針 |
|---|---|---|---|
| TBL-001 (`users`) | 氏名 (`display_name`)、メールアドレス (`email`)、所属部署 (`department`) を個人情報として保持する。保存時暗号化と TLS 通信暗号化を適用し、一般社員には自分の氏名とメールアドレスだけを返し、研修管理者以外には利用者一覧を開放しない | 在籍中および退職日時 (`retired_at`) から 30 日以内 | 退職後 30 日以内に日次バッチで物理削除する。参照整合を保つため、対象利用者の未来の申込を先に `cancelled` へ更新し、保持期間を過ぎた `enrollments` と同じバッチで削除する |
| TBL-002 (`courses`) | なし (講座の業務情報だけを保持し個人情報を保持しないため) | 講座のアーカイブから 3 年 | アーカイブ後 3 年を経過し、紐づく開催回と申込が削除済みの講座を月次バッチで物理削除する |
| TBL-003 (`course_sessions`) | なし (開催日時と場所だけを保持し個人情報を保持しないため) | 開催終了日時から 3 年 | 保持期間経過後に月次バッチで物理削除する。削除前に紐づく申込の削除が完了していることを件数確認する |
| TBL-004 (`enrollments`) | 利用者 ID と受講履歴を、利用者マスタと容易に照合できる間接的な個人情報として保持する。DB アクセスはアプリケーションのサービスアカウントと運用担当に限定し、一般社員には自分の履歴だけ、研修管理者には業務上必要な開催回の名簿だけを返す | 申込受付日時 (`requested_at`) から 3 年。ただし利用者が退職した場合は退職後 30 日以内 | 保持期間経過後に日次バッチで物理削除する。監査用集計が必要な期間は開催回 ID と状態だけの匿名集計へ月度で移し、個人を特定できる申込行は残さない |
| TBL-005 (`legacy_enrollments`) | 旧システムの社員番号を含む移行検証用の個人情報であり、移行バッチのサービスアカウントと移行検証担当だけに参照権限を限定する | 移行検証の完了後、最長 2 リリースまたは 3 か月 | 移行検証完了後に MIG-006 で物理削除し、適用前バックアップは DROP 後 30 日の切り戻し期間を過ぎてから削除する |

## マイグレーション設計

管理方式: SQL マイグレーションファイルを Flyway 10 で管理し、`V<連番>__<概要>.sql` の命名で Git レビューを必須にする。本番適用は CI が検証環境で `migrate` と `validate` を実行し、成功した artifact だけをリリースジョブで使う。

適用戦略: 通常リリースは Expand-Contract で後方互換を保つ。まず NULL 許容カラムや新規インデックスを追加し、アプリケーションを切り替え、少なくとも 1 リリースの様子見後に旧制約や旧オブジェクトを削除する。`CREATE INDEX CONCURRENTLY` を使うステップはトランザクション外で実行する。

データ移行: 旧システムの `legacy_enrollments` から、2024-04-01 以降の申込約 18,000 件を `enrollments` へコピーする。文字コードは UTF-8 へ統一し、重複する旧申込は開催回 ID と社員番号の組で件数確認してから移行しない。旧 ID は移行バッチログにのみ残し、新テーブルには残さない。

切り戻し方針: アプリケーションの切り戻しでは DB を即時に戻さず、後方互換のあるスキーマを残したまま旧版へ戻す。DB 変更を戻す必要があるときは各ステップの逆 migration を使う。データコピーや破壊的変更は、適用前バックアップ、件数検証、復元手順の確認を前提とする。

停止可否: 通常のマイグレーションとアプリケーション切り替えは無停止で行う。`legacy_enrollments` の最終削除だけ、読み書きを止めないが監査担当の承認を得た深夜帯に実施する。

| ステップID | 対象 | 変更内容 | 適用順 | 後方互換 | 切り戻し | 検証方法 |
|---|---|---|---|---|---|---|
| MIG-001 | スキーマ全体 | `users`、`courses`、`course_sessions`、`enrollments` を CREATE TABLE し、主キー、外部キー、CHECK、基本インデックスを作成する | 1 | あり (新規オブジェクト追加のみ) | 逆 migration で依存順を考慮して `enrollments`、`course_sessions`、`courses`、`users` を DROP する | 検証環境で `migrate` と `validate` を実行し、制約一覧 SQL で PK/FK/CHECK 件数を確認する |
| MIG-002 | TBL-004 (`enrollments`) | `waitlist_position` カラムと `idx_enrollments_session_status` を追加する | 2 | あり (NULL 許容カラムと索引の追加のみで旧版は参照しない) | `idx_enrollments_session_status` を DROP し、アプリ切り戻し後に `waitlist_position` を DROP する | 既存行で NULL 件数が総件数と一致すること、`idxscan` が発生することを SQL で確認する |
| MIG-003 | TBL-005 (`legacy_enrollments`) から TBL-004 (`enrollments`) | 2024-04-01 以降の旧申込を新しい UUID を採番してコピーし、状態名を `confirmed`、`waitlisted`、`cancelled` へ変換する | 3 | あり (既存アプリの参照先を変えず、新規データ追加のみ) | 移行バッチが記録した対象 `enrollment_id` を持つ行だけを削除する。適用前に両テーブルのバックアップを取得する | 移行元件数、移行先件数、重複除外件数を SQL 集計で突き合わせ、差異 0 件を確認する |
| MIG-004 | TBL-004 (`enrollments`) | 重複申込データの解消後に `uq_enrollments_session_user` を `CREATE UNIQUE INDEX CONCURRENTLY` で作成する | 4 | あり (一意制約の追加で読み書きを停止しない) | `uq_enrollments_session_user` を DROP INDEX CONCURRENTLY で削除する | 重複組が 0 件であることを事前 SQL で確認し、本番適用後に一意制約違反テストを実行する |
| MIG-005 | TBL-005 (`legacy_enrollments`) | 旧テーブルへの書き込み権限を取り消し、読み取り専用の移行検証期間へ移す | 5 | なし (旧システムの書き込みは停止するため、移行計画で別途停止を合意する) | 緊急時は旧システム停止中に限り書き込み権限を戻す。戻した場合は差分データの再移行件数を確認する | 旧システムからの書き込みが拒否されるテストと、アクセスログの書き込み 0 件確認を行う |
| MIG-006 | TBL-005 (`legacy_enrollments`) | 2 リリースの様子見後に `DROP TABLE legacy_enrollments` を実行し、移行元を廃棄する | 6 | あり (現行アプリは参照せず、旧テーブルは既に読み取り専用) | 適用直前の論理バックアップからテーブルを復元する。復元手順は検証環境で事前に確かめる | DROP 前にバックアップ取得とリストア演習を完了し、DROP 後に依存オブジェクトとアプリエラーが 0 件であることを確認する |

## 未確認事項

| 確認番号 | 内容 | 確認先 | 期限 | 状態 |
|---|---|---|---|---|
| Q-001 | `waitlisted` のレコードだけ `waitlist_position` を持つ制約を、現時点ではアプリケーションで守る仮方針とした。PostgreSQL の CHECK で表現する場合の移行影響と運用負荷 | DB 管理者とバックエンド開発リーダー | 2027-01-15 | 確認中 |
| Q-002 | 退職後 30 日以内に `users` を物理削除する際、過去の受講実績を監査用に匿名集計へ残す期間を仮に 3 年とした。人事部門の規程上の保存期間との整合 | 人事部門の研修担当と情報管理担当 | 2027-01-20 | 確認中 |
