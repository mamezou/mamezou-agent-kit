# ui-design

徹底的な引き算で、読みたい情報と押したい操作が迷わず見つかる画面 UI を設計・実装・レビューするための Agent Skill。
AI 生成の画面にありがちなノイズ（カード左端の無意味な色線、発光やグラデーション、絵文字アイコン、過剰バッジ、曖昧なボタン文言、重複説明、根拠のない実績数字、モーダルの重ね掛け、ホバー時のレイアウトシフト）を削ぎ落とす。

計画書や手順書を合意用の1枚スタンドアロン HTML 図解資料・A4 PDF にする用途は `docs-tools` の `plan-visual-page` が担い、このプラグインは Web アプリ・管理画面・業務画面・設定画面・フォーム・LP などの操作する画面 UI を担う。単体でも動作する。

## 使い方

Claude Code では、marketplace から導入する。

```
/plugin marketplace add mamezou/mamezou-agent-kit
/plugin install ui-design@mamezou-agent-kit
```

「UIを作って」「画面をすっきりさせて」「AIっぽいUIを直して」「引き算して」「deslop」「UIレビュー」を含む依頼で読み込まれる。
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
| `SKILL.md` | 使い分け（新規作成・引き算改修・レビュー専任）、手順、引き算の20項目＋構造規律、AIっぽい癖と直し方、指示の型、確認項目 |
| `references/subtraction-catalog.md` | 20のコツ＋構造規律の Before / After コード対照集（HTML / CSS / Tailwind / JSX） |
| `references/review-checklist.md` | 機械検査できない観点を含む既存 UI レビューの点検表・優先度基準・出力フォーマット |
| `scripts/ui_check.py` | HTML / CSS / SCSS / JSX / TSX / Vue / Svelte を対象とする UI 機械検査スクリプト（Python 3.9+ 標準ライブラリのみ・オフライン動作） |
| `tests/run.sh` | CLI 終了コード（0 / 1 / 2）スモーク検査と `pytest` 回帰テストの一括実行スクリプト |
| `tests/test_ui_check.py` | 各ルールの正常系・異常系・誤検知抑止境界値・CLI オプション・ネットワーク遮断の単体テスト |
| `tests/fixtures/` | 合格見本（`clean_admin.tsx`, `clean_page.html`）と不合格見本（`slop_dashboard.tsx`, `slop_landing.html`） |

## 機械検査スクリプト（`ui_check.py`）

リポジトリ直下または任意のプロジェクトで、対象ファイル・ディレクトリを次のように検査する。入力ファイルは変更しない。

```sh
# 通常実行（ERROR で終了コード 1、WARN のみなら 0）
python3 plugins/ui-design/scripts/ui_check.py src/components/

# 厳格実行（エージェントの自己検証向け: WARN でも終了コード 1）
python3 plugins/ui-design/scripts/ui_check.py --strict src/pages/settings.tsx

# JSON 出力や特定ルールの除外
python3 plugins/ui-design/scripts/ui_check.py --format json --ignore UI011 src/
```

ディレクトリを指定すると `.html`, `.htm`, `.css`, `.scss`, `.jsx`, `.tsx`, `.vue`, `.svelte` を再帰走査し、探索起点より下の `node_modules/`, `.git/`, `dist/`, `build/`, `.next/`, `coverage/`, `*.min.css`, `*.test.*`, `*.spec.*`, `*.stories.*` は自動除外する（テストファイルも含める場合は `--include-tests`）。`.js` 内に書かれた JSX、引用符なしの HTML 属性、Vue の `:class` バインディングは対象外。

正当な例外はコメント内に `ui-check-ignore: UIxxx` とルール ID を明記して抑制できる（コードと同一行に書いた場合はその行のみ、単独コメント行なら次の非空行または直後の CSS ブロックに適用）。ファイル単位で抑制する場合は `ui-check-ignore-file: UIxxx` を使う。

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
| `UI011` | `WARN` | 1ファイル内の文字サイズ段階数超過（既定上限 5、`--max-font-sizes` で変更可） | トークン定義ファイル（`tokens.css` 等）、`@media print` |
| `UI012` | `ERROR` | `:hover` / `hover:` での `font-weight`・`border-width`・`padding` 変更 | 色・背景・枠線色・影・`transform` のみのホバー変化 |
| `UI013` | `WARN` | 単体 HTML の同一要素／同一規則内の濃色背景 `overflow-y: auto/scroll` でスクロールバー未調整 | コンポーネント単体（`.tsx`/`.jsx` 等）、明色要素、`overflow-x-auto` 単体 |

### 検出できないこと

ラベルと説明文の意味重複、平易な語彙選定、二段引き算の妥当性、実アプリの観察、別ファイル間のローディング・操作部品統一、別コンポーネント経由のモーダル重ね、一覧の行全体クリック実装、実ブラウザ描画後の崩れは静的検査では判定しない。`SKILL.md` の手順と `references/review-checklist.md` で確認する。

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
