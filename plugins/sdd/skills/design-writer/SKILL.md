---
name: design-writer
description: "機能要件から技術設計書を作成・見直すときに使う。「基本設計書」「アーキテクチャ設計書」「コンポーネント構成」「処理フロー設計」「Lite設計書」「ハブ設計書」で発動する。単一の設計判断は adr-writer、API詳細は api-design-writer、データ詳細は data-design-writer を使う。"
---

# 技術設計書の作り方

機能要件定義書 (`REQ-xxx`) や既存コード・要件メモから、責務境界と処理の流れを迷わず実装できる技術設計書を Markdown で作成する。未確定事項は推測で確定させず、仮の方針を置いたうえで「未確認事項」に確認先と期限を残す。`<skill>` はこの `SKILL.md` があるフォルダを指す（Python 3.9+ 標準ライブラリのみでエージェント共通）。

## 起動条件と使い分け

新規設計書作成、既存コードからの設計書化、要件/構成変更に伴う更新・ID 参照点検に使う。

- 機能要件（EARS 指針の `REQ-*` と Given/When/Then 形式の `AC-*`）は `req-writer`、データ詳細は `data-design-writer`、タスク分解は `task-planner`、横断検査は `sdd-check`。
- 単一の方式決定 (`ADR-xxxx`) は `adr-writer`、REST API 詳細は `api-design-writer`、非機能目標は `nfr-writer`、脅威分析は `threat-model-writer`、監視/SLO は `observability-design`（いずれも `docs-tools`）。

## 2つのテンプレートと収録物

| モード | テンプレート (`<skill>/...`) | 選ぶ場面 |
|---|---|---|
| `軽量` (必須6章) | `templates/design-light.md` | **Lite (3枚コース)**。1枚の設計書でデータ構造・IF要点・設計判断まで自己完結させるとき |
| `詳細` (必須7章) | `templates/design-full.md` | **Standard / Enterprise**。テーブル 4 つ以上・複数 API・複数 ADR を束ねる親設計書 (ハブ) にするとき |

完成見本: `samples/booking-design-light-sample.md` / `samples/booking-design-full-sample.md`（各 `NG: 0件`）。検査スクリプト: `scripts/design-check.py`。聞き取り表・検査全項目・エージェント別配置: `references/checker-and-details.md`。

## 作成手順と書くときの決まり

1. 置き場を決め（既定提案 `docs/design/design-<機能/システム名>.md` または `docs/design.md`）、該当テンプレートを複製して前提表（`設計書名`、`対象システム`、`設計モード`、`設計責任者`、`最終更新日`、`版`）を埋める。聞き取り項目表は `references/checker-and-details.md` を参照。
2. アーキテクチャ方針を書く（`詳細` は `mermaid` 構成図を 1 つ以上）。
3. コンポーネント (`CMP-001`〜) と主要フロー (`FLW-001`〜) に ID を振り、全行の `対応要件ID` へ `REQ-001` 形式を 1 件以上紐づける（`軽量` フローは Mermaid 図か番号付きステップ、`詳細` フローは `種別`［`画面`/`API`/`非同期`/`バッチ`/`業務`］＋`mermaid` 図 1 つ以上）。
4. モード固有章を埋める:
   - `軽量`: 「データ構造と状態」（永続化なしは `永続化なし: <理由>`）、「インターフェース要点」、「設計判断と未確認事項」（比較表＋未確認表または `未確認事項: なし`）。
   - `詳細`: 「横断設計方針」4項目（`認証・認可:`、`エラー処理:`、`トランザクション・冪等性:`、`ログ・監視:`）、「関連設計書・ADRマップ」（`データ設計`・`インターフェース設計`・`設計判断 (ADR)` に実パス/ID または `対象外 (<理由>)` と `状態`［`作成済み`/`作成予定`/`対象外`］）、「トレードオフと制約」、「未確認事項」。
5. **規約**: 必須 `##` 見出し名と順を変えない（先頭番号可）。ID は3桁連番（ADR は `ADR-0001` の4桁。現役「承認」ADR のみ参照）。Mermaid は `flowchart`/`graph`/`sequenceDiagram`/`stateDiagram`/`stateDiagram-v2`/`erDiagram`/`classDiagram` で始め、括弧や `/` を含むラベルは二重引用符で囲む。パス変数例は `{id}`（`<...>` 禁止）、行頭 `>` 引用はすべて削除。

## 検査手順と完了条件

```sh
python3 "<skill>/scripts/design-check.py" docs/design/booking-design.md   # --mode auto|light|full
```

終了コード: `0`（違反なし）、`1`（違反あり）、`2`（引数誤り・読取不能）。`NG: 0件` まで直し（未確認仕様を勝手に確定させない）、目視で要件網羅・同時実行排他/冪等性・ADR 現役性/数値整合を確かめて依頼者へ報告する。全検査項目・非検出項目・エージェント別配置は `<skill>/references/checker-and-details.md` を参照。
