# ui-design

画面モード（`Operate` / `Persuade` / `Read`）と用途別骨格プリセット・`DESIGN.md` トークン仕様で設計の土台を固め、徹底的な引き算で読みたい情報と押したい操作が迷わず見つかる画面 UI を設計・実装・レビューするための Agent Skill。
AI 生成の画面にありがちなノイズ（場当たり的な余白スケール混在、低コントラスト配色、カード左端の無意味な色線、発光やグラデーション、絵文字アイコン、過剰バッジ、曖昧なボタン文言、重複説明、根拠のない実績数字、モーダルの重ね掛け、ホバー時のレイアウトシフト）を削ぎ落とす。

計画書や手順書を合意用の1枚スタンドアロン HTML 図解資料・A4 PDF にする用途は `docs-tools` の `plan-visual-page` が担い、このプラグインは Web アプリ・管理画面・業務画面・設定画面・フォーム・LP などの操作する画面 UI および `DESIGN.md` トークン定義を担う。単体でも動作する。

## 使い方

Claude Code では、marketplace から導入する。

```
/plugin marketplace add mamezou/mamezou-agent-kit
/plugin install ui-design@mamezou-agent-kit
```

「UIを作って」「画面をすっきりさせて」「AIっぽいUIを直して」「引き算して」「deslop」「UIレビュー」「DESIGN.mdを作って」を含む依頼で読み込まれる。
手動で呼ぶときの名前は `/ui-design:ui-design`。

`SKILL.md` 形式に対応する他のコーディングエージェントで使う場合は、リポジトリを clone し `plugins/ui-design/` を各エージェントの skills ディレクトリへ配置する。

```sh
git clone https://github.com/mamezou/mamezou-agent-kit

# GitHub Copilot（プロジェクト共有）
mkdir -p .github/skills
cp -r mamezou-agent-kit/plugins/ui-design .github/skills/ui-design

# Codex / Antigravity / Copilot 共通（個人）
mkdir -p ~/.agents/skills
cp -r mamezou-agent-kit/plugins/ui-design ~/.agents/skills/ui-design

# Claude Code（marketplace を使わない手動配置）
mkdir -p ~/.claude/skills
cp -r mamezou-agent-kit/plugins/ui-design ~/.claude/skills/ui-design
```

## 中身

| パス | 内容 |
|---|---|
| `SKILL.md` | 画面モード（Operate / Persuade / Read）、使い分け（新規作成・引き算改修・レビュー専任・トークン定義）、手順、引き算の20項目＋構造規律、指示の型、確認項目 |
| `references/design-foundations.md` | 画面モード基準、主要デザインシステムの定石を蒸留した用途別3系統の骨格プリセット（高密度4px / 標準SaaS 8px / タッチ優先44px）、WCAG AA 基準、`DESIGN.md` テンプレート |
| `references/subtraction-catalog.md` | 20のコツ＋構造規律の Before / After コード対照集（HTML / CSS / Tailwind / JSX） |
| `references/review-checklist.md` | 機械検査できない観点を含む既存 UI レビューの点検表・優先度基準・出力フォーマット |
| `scripts/ui_check.py` | HTML / CSS / SCSS / JSX / TSX / Vue / Svelte および `DESIGN.md` を対象とする UI 機械検査スクリプト（Python 3.9+ 標準ライブラリのみ・オフライン動作） |
| `tests/run.sh` | CLI 終了コード（0 / 1 / 2）スモーク検査と `pytest` 回帰テストの一括実行スクリプト |
| `tests/test_ui_check.py` | 各ルールの正常系・異常系・誤検知抑止境界値・CLI オプション・ネットワーク遮断の単体テスト |
| `tests/fixtures/` | 合格見本（`clean_admin.tsx`, `clean_page.html`, `clean_design.md`）と不合格見本（`slop_dashboard.tsx`, `slop_landing.html`, `slop_design.md`） |

## 機械検査スクリプト（`ui_check.py`）

リポジトリ直下または任意のプロジェクトで、対象ファイル・`DESIGN.md`・ディレクトリを次のように検査する。入力ファイルは変更しない。

```sh
# 通常実行（ERROR で終了コード 1、WARN のみなら 0）
python3 plugins/ui-design/scripts/ui_check.py src/components/

# 厳格実行＋画面モード指定（operate: 文字サイズ上限 4 / read: 5 / persuade: 6）
python3 plugins/ui-design/scripts/ui_check.py --strict --mode operate src/pages/settings.tsx

# DESIGN.md のトークン参照・スペーシングスケール・WCAG AA コントラスト検査
python3 plugins/ui-design/scripts/ui_check.py --strict DESIGN.md

# JSON 出力や特定ルールの除外
python3 plugins/ui-design/scripts/ui_check.py --format json --ignore UI011 src/
```

ディレクトリを指定すると `.html`, `.htm`, `.css`, `.scss`, `.jsx`, `.tsx`, `.vue`, `.svelte`、および YAML トークン定義を持つ `DESIGN.md` を再帰走査し、探索起点より下の `node_modules/`, `.git/`, `dist/`, `build/`, `.next/`, `coverage/`, `*.min.css`, `*.test.*`, `*.spec.*`, `*.stories.*` は自動除外する（テストファイルも含める場合は `--include-tests`）。`.js` 内に書かれた JSX、引用符なしの HTML 属性、Vue の `:class` バインディングは対象外。

正当な例外はコメント内に `ui-check-ignore: UIxxx` とルール ID を明記して抑制できる（コードと同一行に書いた場合はその行のみ、単独コメント行なら次の非空行または直後の CSS ブロックに適用。`DESIGN.md` では YAML `#` コメントと HTML コメントに対応）。ファイル単位で抑制する場合は `ui-check-ignore-file: UIxxx` を使う。

### 検査ルール一覧

| ID | 深刻度 | 検査内容 | 誤検知を抑える主な除外 |
|---|---|---|---|
| `UI001` | `ERROR` | カード左端の太い色線（`border-l-4`/`8`, `border-left >= 3px solid` 有彩色） | `1px` 罫線、`border-l-2`、CSS 三角形、`<blockquote>` |
| `UI002` | `ERROR` | ボタン・見出し・ナビ・ラベル等の UI 部品内にある絵文字アイコン代用 | `<p>` 通常本文、`<code>`/`<pre>`、矢印等の一般記号 |
| `UI003` | `ERROR` | 飾り記号（`¶`, `§`, `✦`, `✧`, `❖`） | `<code>`/`<pre>`、`§3`・`§3.2`・法令条文などの節番号参照 |
| `UI004` | `ERROR` | 曖昧な単独ボタン文言（`OK`, `送信`, `実行`, `Submit`, `Confirm`, `Click here` 等） | 目的語付きの「招待を送る」、離脱操作の「キャンセル」「閉じる」 |
| `UI005` | `ERROR` | 同一ファイル内のモーダル要素ネスト（`<dialog>` / `<Modal>` 内の別モーダル） | 兄弟並列モーダル、`<DialogContent>` 等の同一モーダル内サブ部品 |
| `UI006` | `ERROR` / `WARN` | 文字グラデーション・有彩色ネオン発光シャドウ（`ERROR`）、背景グラデ（`WARN`） | 通常の無彩色影、`to-transparent` 透明フェード、スケルトン |
| `UI007` | `WARN` | 根拠のない誇張実績・ハードコード統計（`利用者○万人`, `○倍速い`, 固定 `+24% 先月比`） | JSX の動的変数バインディング（`{stats.count}` 等） |
| `UI008` | `WARN` | 見出し直上の装飾小ラベル（`eyebrow`/`overline` や `uppercase tracking-wid*` 飾り） | パンくず `<nav>`、`<time>`、動的バインディング |
| `UI009` | `WARN` | `animate-ping` / `animate-pulse` 付き有彩色丸ドット | 無彩色スケルトン、`data-live="true"` 明示 |
| `UI010` | `WARN` | 通常状態（`正常`, `有効`, `公開中`, `Active` 等）への色バッジ | 例外状態（`遅延`, `失敗`, `期限切れ` 等）、操作ボタン `<button>` |
| `UI011` | `WARN` | 1ファイル内の文字サイズ段階数超過（既定上限 5、`--mode` または `--max-font-sizes` で変更可） | トークン定義ファイル（`tokens.css` 等）、`@media print` |
| `UI012` | `ERROR` | `:hover` / `hover:` での `font-weight`・`border-width`・`padding` 変更 | 色・背景・枠線色・影・`transform` のみのホバー変化 |
| `UI013` | `WARN` | 単体 HTML の同一要素／同一規則内の濃色背景 `overflow-y: auto/scroll` でスクロールバー未調整 | コンポーネント単体（`.tsx`/`.jsx` 等）、明色要素、`overflow-x-auto` 単体 |
| `UI014` | `ERROR` | `DESIGN.md` の YAML トークン構造エラー、引用符なし `#` 色コード、未定義/循環トークン参照、未確定プレースホルダー | `components` からの `{typography.<role>}` 複合参照、`README.md` 等の一般文書、トークン群を持たない `yaml` コードブロック。`colors: { ... }` のようなフロー形式は中身を検査しない |
| `UI015` | `WARN` | `DESIGN.md` の `spacing` トークンにおける `4px / 8px` スケール外の端数混在（`10px`, `15px` 等） | `0`, `1px`, `2px`, `4px`, `6px` の微細トークンと `8px` 以上の `4px` 倍数、単位なしの数値（列数・比率） |
| `UI016` | `ERROR` | `DESIGN.md` の `components`（背景×文字）および `colors`（基本背景×基本文字）の WCAG 2.1 AA コントラスト比不足 | 大文字（`>=24px` 等）の 3.0:1 緩和、半透明色や `oklch()` 等の非 sRGB 指定 |

### 検出できないこと

ラベルと説明文の意味重複、平易な語彙選定、二段引き算の妥当性、実アプリの観察、別ファイル間のローディング・操作部品統一、別コンポーネント経由のモーダル重ね、一覧の行全体クリック実装、CSS 変数展開後や画像背景上の実描画コントラスト、実ブラウザ描画後の崩れは静的検査では判定しない。`SKILL.md` の手順と `references/review-checklist.md` で確認する。

## 回帰テストの実行

`pytest` のある環境で次を実行する。ネットワークは使わない。

```sh
bash plugins/ui-design/tests/run.sh
```

または `pytest` 単体で実行する。

```sh
python3 -m pytest plugins/ui-design/tests -q
```

## 動作環境

- `ui_check.py` は `python3`（3.9 以上、標準ライブラリのみ）で動作し、追加パッケージやネットワーク接続を必要としない

## ライセンス

Apache-2.0。`LICENSE` を参照。
