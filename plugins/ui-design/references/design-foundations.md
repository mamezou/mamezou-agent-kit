# 画面モード・骨格プリセット・DESIGN.md 基準

既存のデザインシステムがない新規開発（グリーンフィールド）や、既存コードから視覚仕様を明文化するときに使う設計骨格リファレンス。
外部のデザインシステム URL を毎回読みに行く代わりに、主要デザインシステム（Apple HIG / Material Design 3 / Microsoft Fluent 2 / IBM Carbon / Atlassian Design System / Ant Design）の共通定石を用途別の数値基準として定義する。

---

## 1. 画面モード（Surface Mode）の判定

プロダクト単位ではなく**対象画面の役割**で、最初に以下の3モードから1つを決める。

| モード | 対象画面 | 最優先すること | 文字サイズ段階 | 余白と視覚表現の基準 |
|---|---|---|---|---|
| **Operate（操作）** | 管理画面、業務アプリ、設定、フォーム、一覧・詳細、ダッシュボード | 迷わず操作できること、走査性、部品と状態の一貫性 | **3〜4 段階**（`ui_check.py --mode operate` で上限 4） | 標準コントロールの慣習を守る。表現は配色・タイポグラフィ・情報密度の規律に留め、演出で操作を邪魔しない |
| **Persuade（訴求）** | LP、製品紹介、料金プラン、導入事例ページ | 価値の理解と行動喚起（CTA）、第一印象の明快さ | **4〜5 段階**（ヒーロー見出しを含む。`--mode persuade` で上限 6） | セクション間に大きな余白（`48〜96px`）を取り、実画面スクリーンショットや実機能デモを主役にする |
| **Read（読解）** | ドキュメント、ヘルプ、利用規約、技術記事 | 長文の可読性と見出し階層の把握 | **3〜5 段階**（`--mode read` で上限 5） | 1行の文字数を制限し（和文 35〜45 字 / 欧文 60〜75ch）、見出しの上余白＞下余白で構造を示す |

**全モード共通の絶対禁止（引き算の底）**:
`Persuade`（LP）であっても、根拠のない実績数字・架空 KPI、見出し上の飾り小ラベル（`FEATURES` / `01`）、文字グラデーション、ネオン発光シャドウ、絵文字アイコン代用、カード左端の太い色線、3列アイコンカードの惰性配置は使わない。

---

## 2. グリーンフィールド用の3つの骨格プリセット

既存デザインシステムがない場合は、画面の用途に合う**1系統だけ**を選び、トークン（CSS Custom Properties または Tailwind テーマ / `DESIGN.md`）を先に固定する。**複数系統のスケールや部品寸法を混ぜない。**

### 系統1: 高密度オペレーション（Dense Operations — IBM Carbon / Ant Design 系）
多列テーブル・検索条件・ステータス監視が並ぶ業務管理画面向け。

- **間隔スケール（4px 基準）**: `2px`, `4px`, `8px`, `12px`, `16px`, `24px`, `32px`, `48px`
- **グリッド**: 12 または 24 カラム（流体幅または `max-width: 1440px〜1600px`、列間 `gap: 16px`、画面端余白 `16px〜24px`）
- **部品高さ・角丸**: 標準ボタン／入力 `32px`（テーブル内インライン操作は `28px`）、角丸 `4px`
- **文字スケール**: 画面題 `20px` (`font-weight: 600`) / セクション見出し `16px` (`600`) / 本文・表セル・入力 `13px〜14px` (`400`、数値列は `tabular-nums`) / 補足 `12px`
- **区切り**: 背景面は白（`#FFFFFF`）と極薄グレー（`#F8FAFC`）の2層までに抑え、`1px` の無彩色細線（`#E2E8F0`）で区切る

### 系統2: 標準 SaaS・業務 Web アプリ（Balanced SaaS — Fluent 2 / Atlassian 系）
一般的な Web アプリ、設定画面、申請フォーム、チーム協業ツール向け（迷ったらこれを選ぶ）。

- **間隔スケール（8px リズム）**: `4px`（アイコンとラベル等の最小間隔のみ）, `8px`, `12px`, `16px`, `24px`, `32px`, `48px`, `64px`
- **グリッド**: 12 カラム（`max-width: 1200px〜1280px`、列間 `gap: 16px〜24px`、画面端余白 `24px〜32px`）
- **部品高さ・角丸**: 標準ボタン／入力 `36px〜40px`、角丸 `6px`（小部品）〜 `8px`（カード・ダイアログ）
- **文字スケール**: 画面題 `20px〜24px` (`600`) / セクション見出し `16px〜18px` (`600`) / 本文・入力 `14px〜16px` (`400`) / 補足・ラベル `12px` (`500`)
- **区切り**: 二重枠を避け、セクション間は `24px〜32px` の余白、カード内は `16px〜24px` のパディングで揃える

### 系統3: コンシューマ・タッチ優先（Touch & Consumer — Apple HIG / Material 3 系）
スマートフォン利用が中心の Web サービス、予約・EC・一般利用者向けマイページ向け。

- **間隔スケール（8px リズム）**: `4px`, `8px`, `12px`, `16px`, `24px`, `32px`, `48px`, `64px`
- **グリッド**: モバイル 4 カラム（端余白 `16px`、`gap: 12px`）/ タブレット 8 カラム / デスクトップ 12 カラム（`max-width: 1040px〜1200px`）
- **タッチ領域・角丸**: 押せる要素のヒット領域は最小 **`44×44px`**（HIG 基準）、`<input>` / `<select>` / `<textarea>` の文字サイズは **`16px` 以上**（iOS Safari の自動ズーム防止）、角丸 `8px〜12px`
- **文字スケール**: 画面題 `22px〜28px` (`700`) / セクション見出し `17px〜18px` (`600`) / 本文・入力 `16px` (`400`) / 補足 `13px`
- **区切り**: 枠線（`border`）を極力減らし、背景色差と余白の近接でまとまりを作る

---

## 3. 全系統共通の数値・アクセシビリティ規律

1. **スペーシングスケールの混在禁止**: `8px` 以上の余白・間隔はすべて **`4px` の倍数**（`8, 12, 16, 20, 24, 32, 40, 48, 64, 80, 96px`）に揃える。`5px`, `10px`, `15px`, `18px`, `22px`, `30px` のような別スケール端数を混ぜない（`8px` 未満の微調整も `1px`, `2px`, `4px`, `6px` に限る）
2. **見出しの近接（上余白 ＞ 下余白）**: 見出しの上余白は下余白の **1.5〜2.5 倍**（例: 上 `32px` / 下 `12px`）を取り、直後の内容との結びつきを明確にする
3. **コントラスト比（WCAG 2.1 AA）**:
   - 通常テキスト・プレースホルダー: 背景に対して **4.5:1 以上**
   - 大きなテキスト（`24px` 以上、または `18.66px` かつ `font-weight: 700` 以上）および入力枠・操作部品の境界: **3.0:1 以上**
   - 色付きの面の上に補助文字を置くときは、無彩色グレー（`#888888` 等）を乗せず背景色と同系色で明度差をつける
4. **意味のある色割り当て**: 有彩色トークンは「プライマリ（主行動・選択状態）」「危険（削除・エラー）」「警告（遅延・注意）」に絞り、通常状態や背景装飾に有彩色を増やさない
5. **5つの状態の事前定義**: 新規画面では `default` / `hover・:focus-visible`（キーボード操作時のフォーカスリング必須）/ `loading` / `empty` / `error` を同じトークンで揃える

---

## 4. `DESIGN.md` によるトークン仕様の固定

複数画面を新規作成するときや、既存プロジェクトのトークンを明文化してエージェント間で共有するときは、[DESIGN.md 形式](https://raw.githubusercontent.com/google-labs-code/design.md/main/docs/spec.md)（YAML フロントマター＋Markdown 本文）でプロジェクト直下に `DESIGN.md` を作成する。

### `DESIGN.md` 記述ルール（`ui_check.py` 検査対象）

- YAML 内の `#` から始まる 16 進カラーコードは必ず引用符で囲む（例: `"#18181B"`。引用符がないと YAML コメントになり値が消える）
- トップレベルのトークン群は `colors`, `typography`, `spacing`, `rounded`, `motion`, `components` を使い、同一キーを複数ブロックで重複定義しない
- `components` 内のトークン参照は `{colors.primary}` や `{rounded.md}` のように実在するプリミティブ（または `typography` の複合定義）を指す
- `spacing` は `4px / 8px` スケールに統一し、`components` の `backgroundColor` と `textColor` の組は WCAG AA コントラスト比（通常文字 4.5:1 以上、大文字 3.0:1 以上）を満たす
- `<project title>` や `TBD` / `TODO` などの未確定プレースホルダーを残さない

### 最小構成テンプレート（系統2: 標準 SaaS の例）

```markdown
---
name: Order Console
description: 部品受発注・在庫確認のための業務Webアプリケーション
colors:
  primary: "#18181B"
  primary-hover: "#27272A"
  on-primary: "#FFFFFF"
  background: "#FFFFFF"
  surface-subtle: "#F8FAFC"
  foreground: "#0F172A"
  foreground-muted: "#475569"
  border: "#CBD5E1"
  border-input: "#64748B"
  danger: "#B91C1C"
  on-danger: "#FFFFFF"
  warning-bg: "#FEF3C7"
  warning-text: "#92400E"
typography:
  page-title:
    fontFamily: "system-ui, -apple-system, 'Segoe UI', sans-serif"
    fontSize: "20px"
    fontWeight: 600
    lineHeight: 1.4
  section-title:
    fontFamily: "system-ui, -apple-system, 'Segoe UI', sans-serif"
    fontSize: "16px"
    fontWeight: 600
    lineHeight: 1.5
  body:
    fontFamily: "system-ui, -apple-system, 'Segoe UI', sans-serif"
    fontSize: "14px"
    fontWeight: 400
    lineHeight: 1.6
  caption:
    fontFamily: "system-ui, -apple-system, 'Segoe UI', sans-serif"
    fontSize: "12px"
    fontWeight: 500
    lineHeight: 1.5
spacing:
  xs: "4px"
  sm: "8px"
  md: "16px"
  lg: "24px"
  xl: "32px"
  2xl: "48px"
rounded:
  sm: "6px"
  md: "8px"
components:
  button-primary:
    backgroundColor: "{colors.primary}"
    textColor: "{colors.on-primary}"
    typography: "{typography.body}"
    rounded: "{rounded.sm}"
    padding: "8px 16px"
    height: "36px"
  button-danger:
    backgroundColor: "{colors.danger}"
    textColor: "{colors.on-danger}"
    typography: "{typography.body}"
    rounded: "{rounded.sm}"
    padding: "8px 16px"
    height: "36px"
  badge-warning:
    backgroundColor: "{colors.warning-bg}"
    textColor: "{colors.warning-text}"
    typography: "{typography.caption}"
    rounded: "{rounded.sm}"
    padding: "2px 8px"
---

## Overview

受発注担当者が日次で操作する業務画面（Surface Mode: `Operate`、骨格: 系統2 標準 SaaS）。装飾を排し、状態異常（遅延・在庫不足）のみを有彩色で示す。

## Colors

背景は `background`（白）と `surface-subtle` の2層のみ。`border` は区切り線専用とし、入力枠には背景比 3.0:1 以上の `border-input` を使う。`warning-*` と `danger` は例外状態・破壊的操作に限定し、「正常」「有効」には色バッジを使わない。

## Typography

文字サイズは `20px` / `16px` / `14px` / `12px` の4段階に固定する。金額・数量・日時の列には `font-variant-numeric: tabular-nums` を適用する。

## Layout

12カラム（`max-width: 1280px`）、セクション間隔は `spacing.xl`（`32px`）、カード・フォーム内余白は `spacing.md`〜`spacing.lg`（`16px〜24px`）を基準にする。

## Components

プライマリボタン（`button-primary`）は1画面1つとし、文言は「発注を確定する」のように目的語＋動詞で書く。

## Do's and Don'ts

- Do: 即時反映のオン・オフは Switch、保存確定を伴う複数選択は Checkbox に統一する
- Don't: カード左端の太い色線、見出し上のアイブロウ小ラベル、絵文字アイコン、モーダルの重ね掛けを使わない
```

### CSS Custom Properties への対応例

単体 HTML や CSS ベースのプロジェクトでは、確定したトークンを `:root` にそのまま展開してから各コンポーネントを組む。

```css
:root {
  --color-primary: #18181b;
  --color-on-primary: #ffffff;
  --color-bg: #ffffff;
  --color-surface-subtle: #f8fafc;
  --color-fg: #0f172a;
  --color-fg-muted: #475569;
  --color-border: #cbd5e1;
  --color-border-input: #64748b;

  --space-xs: 4px;
  --space-sm: 8px;
  --space-md: 16px;
  --space-lg: 24px;
  --space-xl: 32px;

  --radius-sm: 6px;
  --radius-md: 8px;
}
```
