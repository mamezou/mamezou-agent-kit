# pptx-design

視線を迷わせない PowerPoint スライド（`.pptx`）を作る・直す・変換するための Agent Skill。
登壇して映す「見せる資料」と、1人で読む「配る資料」を先に分け、AI 生成にありがちな装飾
（題の下線、上辺や左端の色帯カード、注記だけを囲むパステル背景の箱、角丸カードの反復、長距離フライイン）を排する。

構成とページの題・リードの設計は `docs-tools` の `doc-structure`、文面の検査は `draft-precheck` と連携し、
このプラグインは 12 カラムグリッドの視覚設計、ネイティブ図解・グラフ、OOXML レベルのモーション制御
（`!!` 名による変形ズーム・スポットライト、微小距離パス＋スムーズ終了イージング）、見せる資料から配る静的資料への変換、
および Microsoft 365 Copilot in PowerPoint 用カスタムスキル（`SKILL.md`）の作成を担う。単体でも動作する。

## 使い方

Claude Code では、marketplace から導入する。Claude Code を起動し、次の 2 行を実行する。

```
/plugin marketplace add mamezou/mamezou-agent-kit
/plugin install pptx-design@mamezou-agent-kit
```

「スライドを作って」「PowerPoint」「パワポ」「変形」「動くスライド」「配る資料に変換」「Copilotでスライド」を含む依頼で読み込まれる。
手動で呼ぶときの名前は `/pptx-design:pptx-design`。

`SKILL.md` 形式に対応する他のコーディングエージェントで使う場合は、リポジトリを clone し
`plugins/pptx-design/` を各エージェントの skills ディレクトリへ置く。
配置先は GitHub Copilot が `.github/skills/` または `~/.copilot/skills/`、
Codex と Antigravity が `.agents/skills/` または `~/.agents/skills/`
（Antigravity は `~/.gemini/config/skills/` や `agy plugin install` も使える）。

```sh
git clone https://github.com/mamezou/mamezou-agent-kit

# GitHub Copilot（プロジェクト共有）
mkdir -p .github/skills
cp -r mamezou-agent-kit/plugins/pptx-design .github/skills/pptx-design

# Codex / Antigravity / Copilot 共通（個人）
mkdir -p ~/.agents/skills
cp -r mamezou-agent-kit/plugins/pptx-design ~/.agents/skills/pptx-design

# Claude Code（marketplace を使わない手動配置）
mkdir -p ~/.claude/skills
cp -r mamezou-agent-kit/plugins/pptx-design ~/.claude/skills/pptx-design
```

PowerPoint（Web 版など）の Microsoft 365 Copilot に登録するカスタムスキルは、このプラグイン本体（`plugins/pptx-design/`）ではなく
`assets/copilot-skill-template/slide-polish/`（またはこの Skill で出力したスキルフォルダ）を使う。
`scripts/morph_helper.py pack-copilot-skill` で ZIP 化して PowerPoint 上からアップロードするか、OneDrive の
`Documents/Copilot/Microsoft PowerPoint/skills/` 配下へ置く。手順は `references/copilot-skills.md` を参照。

## 中身

| パス | 内容 |
|---|---|
| `SKILL.md` | 使い分け、手順、レイアウト・文字・色・図表・モーション・変換のルール、AI っぽい癖と直し方、指示の型、確認項目 |
| `references/ooxml-motion.md` | OOXML の要素順序、`p159:morph`（変形）の注入、`!!scene-*` / `!!actor-*` 命名規約と画面外退避、カメラズーム座標変換式、微小距離 `<p:timing>` 仕様 |
| `references/copilot-skills.md` | Copilot in PowerPoint のカスタムスキル（`SKILL.md`）仕様、OneDrive パスと Web 版初回登録手順、Agent Builder との ZIP 構造の違い、プロンプト＋参照画像／スライドマスター投入手順 |
| `references/layout-catalog.md` | 16:9 ワイド画面（`33.87 × 19.05 cm`）の 12 カラムグリッド計算式、全体図・現在地バー・2〜4 カラムカードの基準座標 |
| `assets/copilot-skill-template/slide-polish/SKILL.md` | PowerPoint（Web 版）へそのまま ZIP 化して登録できる Copilot 用カスタムスキルのひな形 |
| `scripts/morph_helper.py` | `!!` ペアと画面外退避・孤立アニメーション参照の検査（`verify`）、変形トランジション注入（`inject-morph`）、イージングと秒数の補正（`tune-timing`）、Copilot 用スキル ZIP 作成（`pack-copilot-skill`） |
| `scripts/flatten_handout.py` | 見せる資料（変形・アニメーション付き `.pptx`）から中間フレーム畳み込み・ノート統合・画面外図形除去・アニメーション除去を行い、配る静的 `.pptx` を出力する |
| `scripts/render_qa.py` | 全スライドの PNG 画像書き出し（Windows は PowerPoint COM、Linux / macOS は LibreOffice + `pdftoppm`）、`draft-precheck --slides` 用のテキスト抽出、および各ページの題（句読点混入・25字超・数の予告・説明文構造・動詞末偏り）の自動検査（通常は標準エラーに `WARN` を出して終了コードを維持し、`--strict-titles` 指定時は出力完了後に終了コード 1 を返す） |

## 動作環境

- `morph_helper.py`、`flatten_handout.py`、および `render_qa.py --text-only` は `python3`（標準ライブラリのみ）で動作し、追加パッケージを必要としない
- `render_qa.py` による PNG 画像書き出しには、Windows では Microsoft PowerPoint、Linux / macOS では LibreOffice（`soffice`）と `pdftoppm`（poppler-utils）を使う

## ライセンス

Apache License 2.0。`LICENSE` を参照。
