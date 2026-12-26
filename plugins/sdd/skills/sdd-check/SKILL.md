---
name: sdd-check
description: "仕様駆動開発 (SDD) の複数仕様書と実装・テストコードを横断検査するときに使う。「仕様書の横断整合を検査して」「トレーサビリティを確認して」「Spec Drift を検査して」「仕様とテストの対応漏れを見て」「リリース前の未確認事項を洗い出して」「/sdd:sdd-check」で発動する。REQ・AC・NFR・ADR・DESIGN・DATA・API・SLO・TEST・TASKS の ID 参照切れと失効 ID 参照、ティア別のカバレッジ漏れ、NFR と SLO/負荷試験/移行計画の単位正規化つき数値逆転、テストコード内の AC タグ証跡と契約境界の Git 差分ドリフトをオフライン検査する。"
---

# 仕様横断トレーサビリティ・Spec Drift 検査 (`sdd-check`)

個別スキルの `*-check.py` が「1ファイル単体の記入漏れ・曖昧語・内部矛盾」を検査するのに対し、`sdd-check` は **複数の仕様書どうしのつながり（トレーサビリティ・数値整合）** と **仕様書 ⇄ コード／テストの同期（Spec Drift 防止）** を一括で検査する。

Python 3.9 以上の標準ライブラリだけでオフライン動作し、他のスキルのファイルを `import` しないため、`sdd-check/` フォルダ単体を `.agents/skills/` や `.github/skills/` にコピーしてもそのまま動く。

## 検査の 4 つの層

| 層 | 検査すること | 違反時の扱い |
|---|---|---|
| **1. ID 実在・失効検査** | 文書間および文書内で参照された `REQ` / `AC` / `NFR` / `ADR` / `CMP` / `FLW` / `TBL` / `STM` / `API` / `SIG` / `AL` / `SLO` / `TR` / `PC` / 脅威対策 `M` 等の実在確認と不正範囲表記（逆順など）の検出。現役の仕様が `廃止` 要件や `却下`・`置き換え済み` の旧 ADR（ADR の背景・置き換え欄を除く）を参照していないか | `[NG]` (終了コード 1) |
| **2. カバレッジ・未確認ゲート** | ティア (`lite` / `standard` / `enterprise`) の必須文書が揃っているか（全タスク完了後に `activeTasks: []` へアーカイブした状態は許容）。<br>・全ティア共通: 有効な `REQ` が設計書（対象外を除く）で参照され、対象スコープ内の有効な `AC` が漏れなく `TASK` に割り当てられているか。<br>・Enterprise 追加規則: ①優先度「必須」の `REQ-*` が `system-test-plan` の「テスト範囲」表で参照されているか、②優先度「必須」の `NFR-PRF-*` が `observability` または `performance-test-plan` の対象・基準で参照されているか、③`threat-model` の未完了または追加対策 `M-*` が要件・設計・タスクのいずれかで参照されているか。<br>・`--release` 指定時: 未解決の `未確認 (Q-xxx)`・ブロッカー (`B-xxx`)・ADR 未確認項目・`提案` ステータスの参照 ADR が 0 件か | `[NG]` (終了コード 1)<br>通常時の未確認・ブロッカーは `[未確認]` 表示のみ |
| **3. 数値逆転検査** | 下流 (`SLO`、性能試験の合格基準 `PC`、カットオーバー計画) が上流 `NFR-*` を根拠参照している箇所で、時間 (`ms` / `秒` / `分` / `時間`、桁区切り対応)・割合 (`%`)・スループットを単位正規化し、`未満` と `以下` の境界差も含めて比較する | 同一指標・同一集計軸で下流基準が上流目標より緩い場合は `[NG]` (終了コード 1)。集計軸が異なるか数値を自動抽出できない組は `[要確認]` (終了コード 0) |
| **4. コード・テスト同期 (`--code` / `--code-all` / `--diff` / `--staged`)** | `--code`: `tasks.md` で `完了` にしたタスクの対象 `AC-*`（`--code-all` または `activeTasks: []` 時は全有効 `AC-*`、手動確認専用は除外）がテストコードファイル（`.json` 等のデータファイルを除く）内に出現するか、コード/テスト内に存在しない・`廃止` された仕様 ID が残っていないか。<br>`--diff`: 契約境界パス (`contractBoundaries`) の変更に対応する正本仕様書の更新があるか（フィーチャーブランチ上ではベースブランチからのコミット済み差分も自動合算）。<br>`--staged`: `git commit` 直前のインデックス検査用。未ステージの仕様書変更や未追跡のテストファイルを合格根拠に含めない | 証跡欠落・廃止タグ残存・契約境界の未更新は `[NG]` (終了コード 1)。一般 `src/` のみの変更は内部リファクタリングを妨げないよう既定で `[要確認]` (終了コード 0) |

## 使い方

### 1. 仕様書間の横断検査（設定ファイルなし／マニフェストあり両対応）

`docs/sdd.json` があればそれを読み、無ければ指定ディレクトリ配下（`archive/` を除く）の Markdown 見出し構成から文書種別を自動判定する。マニフェスト無しの自動判定は既定で `lite` として動き、上位ティアの必須文書が一式揃っている場合のみ自動昇格する。

```sh
# Lite コースなど、マニフェスト無しで docs/ 配下を自動検出して検査する
python3 <skill>/scripts/sdd-check.py docs

# マニフェストを指定して検査する
python3 <skill>/scripts/sdd-check.py docs/sdd.json

# リリース判定ゲート (未解決の Q-xxx / B-xxx や提案中 ADR の参照も NG にする)
python3 <skill>/scripts/sdd-check.py docs/sdd.json --release
```

### 2. テスト証跡と契約境界の Spec Drift 検査

```sh
# git commit 前のステージ済みインデックス検査 (未ステージの仕様書による偽装通過を防ぐ)
python3 <skill>/scripts/sdd-check.py docs/sdd.json --code --diff --staged

# 開発中・PR 作成前にフィーチャーブランチ全体 + 作業ツリーを検査する
python3 <skill>/scripts/sdd-check.py docs/sdd.json --code --diff

# CI (プルリクエスト) でベースブランチを指定し、全有効 AC の証跡も検査する
python3 <skill>/scripts/sdd-check.py docs/sdd.json --code-all --diff origin/main

# 契約境界ファイル自体の純粋な内部整理で仕様変更が不要な場合のみ明示フラグを付ける
python3 <skill>/scripts/sdd-check.py docs/sdd.json --code --diff origin/main --allow-spec-unchanged
```

`tasks.md` の前提表で `対象スコープ` を `仕様変更なし`（かつ具体的な `仕様変更なし理由` を明記）にした場合は、一般ソースコード (`sourceGlobs`) 変更時の `[要確認]` 警告だけが免除される。**契約境界 (`contractBoundaries`: DB マイグレーションや API ルート等) の変更は `仕様変更なし` タスクでは免除されない**（意図しない境界変更を防ぐため。境界ファイル自体の整理には `--allow-spec-unchanged` を明示する）。

## テストコードへの `AC-*` タグの書き方

言語やテストフレームワークを問わず、テストコード（`.py`, `.ts`, `.go`, `.java` 等）のテスト名・docstring・コメントのいずれかに `AC-001-01` のような受け入れ条件 ID を含める。

```python
# Python (pytest) の例
def test_create_reservation_conflict():
    """AC-003-02: 同一備品の予約期間が重複する場合は 409 を返す"""
    ...
```

```typescript
// TypeScript (Vitest / Jest) の例
it("AC-003-03: 既存予約の終了時刻と開始時刻が一致する連続予約を許可する", async () => {
  // ...
});
```

機械検査 (`sdd-check.py --code`) はテストコード内のタグの有無と ID の有効性を確かめる。テストの中身のアサーションが受け入れ条件を実質的に検証しているかは、`verify` スキルやレビュー手順で現物を照合する。

## 終了コードと検出範囲

| 終了コード | 意味 |
|---|---|
| 0 | `[NG]` が 0 件 (`[要確認]` や通常モードの `[未確認]` があっても 0) |
| 1 | `[NG]` が 1 件以上ある |
| 2 | 引数の誤り、読めないファイル、壊れた `sdd.json` |

検出できないこと:

- 各仕様書内部の章順序・空欄・曖昧語そのものの網羅検査（必ず各スキルの単体 `*-check.py` を先に通す）
- テストコードが `AC-*` タグを持ちながら中身で実質的なアサーションを行っていないケース（`verify` スキルでの意味照合で補う）
- `NFR-*` の ID を明記せずに自然文だけで書いた下流目標値の数値比較、および定性的な条件の緩厳比較

## 対応エージェント別の使い方

| エージェント | 置き場 | 呼び方 |
|---|---|---|
| Claude Code (プラグイン) | `/plugin install sdd@mamezou-agent-kit` で導入 (`harness-ja` の `sddGate` や CI から呼ぶ場合は `.agents/skills/sdd-check/` にもコピーする) | `/sdd:sdd-check` |
| Claude Code (手動配置) | `.claude/skills/sdd-check/` または `~/.claude/skills/sdd-check/` | `/sdd-check` |
| OpenAI Codex | `.agents/skills/sdd-check/` または `~/.agents/skills/sdd-check/` | 依頼文で `sdd-check` を指定する |
| Google Antigravity | `.agents/skills/sdd-check/` または `~/.gemini/config/skills/sdd-check/` | 同上 |
| GitHub Copilot | `.github/skills/sdd-check/` または `~/.copilot/skills/sdd-check/` | 同上 |
