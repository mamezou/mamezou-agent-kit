---
name: ui-design
description: "画面UIの作成・修正・レビューとデザイントークン（DESIGN.md）の定義・抽出に使う。「AIっぽいUIを直して」「引き算して」「deslop」で発動する。用途別骨格で土台を固め、余計な装飾や重複説明を削る。図解は plan-visual-page、スライドは pptx-design、構成図は architecture-diagram を使う。"
---

# 骨格固定と引き算の画面 UI 設計・レビュー

用途に合った数値骨格（間隔スケール・グリッド・文字階層・コントラスト基準）を先に固め、徹底的な引き算で「読みたい情報と押したい操作が迷わず見つかる画面 UI」を作る・直す。
既存デザインシステム（`DESIGN.md`、CSS 変数、Tailwind テーマ、共通部品）があれば必ず先に探して再利用する。プロジェクト固有規約と衝突する場合はプロジェクト規約を優先し、機械検査は `--ignore UIxxx` で外す。`plan-visual-page` の図解ページには `ui_check.py` をかけない。

## 画面モード（Surface Mode）

対象画面の役割から3モードのどれかを先に決める（詳細基準と3系統プリセットは `${CLAUDE_SKILL_DIR}/references/design-foundations.md`）。

| モード | 対象画面 | 文字サイズ目安 | 設計の軸 |
|---|---|---|---|
| **Operate** (`--mode operate`) | 管理画面、業務アプリ、設定、フォーム、一覧・詳細、ダッシュボード | 3〜4 段階 | 走査性とタスク完了速度を最優先。標準 UI 慣習を守る |
| **Persuade** (`--mode persuade`) | LP、製品紹介、料金、導入事例 | 4〜5 段階 | 価値理解と CTA を最優先。大余白（`48〜96px`）と実画面デモを主役にする |
| **Read** (`--mode read`) | ドキュメント、ヘルプ、規約、記事 | 3〜5 段階 | 可読性と見出し階層を最優先。1行字数（和文 35〜45 字 / 欧文 60〜75ch）と上余白＞下余白 |

※ `Persuade` でも架空数字、見出し上小ラベル、文字グラデ、ネオン発光、絵文字アイコン、左端太色線は使わない。

## 使い分けと手順

| モード | 依頼 | 手順 |
|---|---|---|
| **A. 新規作成** | 画面・部品を新規作成／全面刷新 | **A-1** 画面モード決定・既存トークン/部品調査（無ければ `references/design-foundations.md` の①高密度4px / ②標準SaaS 8px / ③タッチ優先44px から1系統だけ固定しスケール混在禁止） → **A-2** 主役と行動を一文決定（塗りプライマリボタン1画面1つ） → **A-3** 原則20項目と `references/subtraction-catalog.md` で最小実装（WCAG AA 4.5:1/3.0:1、5状態 default/focus-visible・hover/loading/empty/error） → **A-4** 二段引き算（不要な枠・ラベル・説明・統計・アイコンをもう一段削除） → **A-5** `ui_check.py --strict --mode <mode>` 実行と 1280〜1440px / 375px 表示確認 |
| **B. 引き算改修** | 既存画面の AI っぽさを抜く | **B-1** `ui_check.py --mode <mode>` で現状診断 → **B-2** 違反と重複説明・操作部品/ローディング不統一・モーダル連鎖・端数余白を修正 → **B-3** 二段引き算と不要 props/state/CSS/import の掃除 → **B-4** `ui_check.py --strict` 再検査と変更理由・要実機確認箇所の報告 |
| **C. レビュー専任** | 改善案のみ（変更なし） | **C-1** `ui_check.py --mode <mode>` 実行 → **C-2** `references/review-checklist.md` で手動観点点検 → **C-3** 優先度順に「箇所 / 観点 / 問題 / 直し方」を報告 |
| **D. トークン定義** | `DESIGN.md` の定義・抽出 | **D-1** 既存 CSS/Tailwind から抽出、または `references/design-foundations.md` から1系統選定（既存上書きは差分確認） → **D-2** テンプレートに従い YAML フロントマター（引用符付き `#RRGGBB`・4/8px `spacing`・`{colors.*}` 参照）とルール作成 → **D-3** `ui_check.py --strict DESIGN.md` で `UI014〜UI016` が 0 件を確認 |

## 原則（引き算の20項目）

Before / After コード例は `${CLAUDE_SKILL_DIR}/references/subtraction-catalog.md`、アンチパターン表と指示テンプレートは `${CLAUDE_SKILL_DIR}/references/ui-check-and-prompts.md` を参照。

- **装飾の引き算**: **コツ1** 左端の太い色線（`border-l-4` 等）・枠の入れ子禁止（余白と `1px` 細線） / **コツ6** 色バッジは遅延・失敗など例外状態のみ（通常状態禁止） / **コツ11** 発光影・文字グラデ・意味のない背景グラデ禁止 / **コツ13** 点滅・緑ライブ点は進行中のリアルタイムのみ / **コツ14** 見出し上の飾り小ラベル（`FEATURES`/`STEP 01`）削除 / **コツ18** `¶`/`§`/`✦` 飾りや `·`/`|` 詰め込み禁止
- **言葉と数値**: **コツ2** ラベルと重複する説明文を削除（1ラベル原則、補足はツールチップ、異常時のみエラー） / **コツ4** 誇張や不要な技術語を避け1概念1用語 / **コツ16** 「OK」「送信」ではなく「招待を送る」など目的語＋動詞 / **コツ19** 根拠のない実績数字・架空 KPI タイル禁止
- **骨格と部品統一**: **コツ12** 絵文字アイコン代用禁止（単一線幅セットに統一、不要なら無アイコン） / **コツ17** 文字サイズ段数と 4px/8px 間隔スケールを固定（数値列は `tabular-nums`、等幅は ID/コードのみ） / **コツ20** 即時切替は Switch、保存付き複数選択は Checkbox、少項目単一選択は Radio に統一 / **コツ15** 小枠の内側スクロール削減、必要時は `scrollbar-width: thin` 等で馴染ませる
- **操作・安定・工程**: **コツ3** モーダル重ね禁止（インライン確認・ステップ・ドロワー・別ページへ） / **コツ8** 詳細一覧は行全体クリック（複数操作行を除く）、タブ/絞込は URL 保持 / **コツ7** 読み込み・エラー・ホバー（`font-weight`/`border-width` 変化）による位置ずれ防止 / **コツ10** 共通ローディング/スケルトン部品へ統一 / **コツ9** 定番実アプリの情報密度を基準にする / **コツ5** 完成後にもう1周削る二段引き算＋未使用コード掃除

## 検査スクリプト

```sh
python3 "${CLAUDE_SKILL_DIR}/scripts/ui_check.py" --strict --mode operate <対象ファイル・DESIGN.md・またはディレクトリ>
```

※ 非 Claude Code 環境では `${CLAUDE_SKILL_DIR}` を配置先ディレクトリへ読み替える。終了コード: `0`（違反なし）、`1`（`ERROR`、または `--strict` 時の `WARN`）、`2`（入力/引数エラー）。正当な例外のみコメントへ `ui-check-ignore: UIxxx`（行単位・次行適用）または `ui-check-ignore-file: UIxxx` を明示する。全16ルール（`UI001〜UI016`）と非検出項目は `${CLAUDE_SKILL_DIR}/references/ui-check-and-prompts.md` を参照。

## 確認

- [ ] 画面モードを決め、既存デザインシステム再利用または単一骨格（4px/8px、WCAG AA 4.5:1/3.0:1）で固定した
- [ ] 二段引き算で不要な枠・小ラベル・重複説明・架空 KPI・未使用コードを削った
- [ ] プライマリボタンは1画面1つ＋具体的な動作文言、バッジは例外のみ、ライブ点は進行中のみ、絵文字アイコンなし
- [ ] 操作部品・ローディング表示を統一し、モーダル重ね・ホバー横揺れを排除した
- [ ] `ui_check.py --strict` を通した（正当例外のみ `ui-check-ignore` 明記）

## 参照

- `${CLAUDE_SKILL_DIR}/references/design-foundations.md`: 画面モード、3系統骨格プリセット、WCAG AA、`DESIGN.md` テンプレート
- `${CLAUDE_SKILL_DIR}/references/subtraction-catalog.md`: 20のコツ Before / After コード対照集
- `${CLAUDE_SKILL_DIR}/references/review-checklist.md`: 既存 UI レビュー観点表・優先度・指摘フォーマット
- `${CLAUDE_SKILL_DIR}/references/ui-check-and-prompts.md`: アンチパターン表、指示テンプレート、`ui_check.py` 全ルール仕様 (`UI001〜UI016`) と非検出項目
- `${CLAUDE_SKILL_DIR}/scripts/ui_check.py`: HTML / CSS / JSX / TSX / Vue / Svelte / `DESIGN.md` 機械検査スクリプト
