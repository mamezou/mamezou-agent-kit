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
| `scripts/render_qa.py` | 全スライドの PNG 画像書き出し（Windows は PowerPoint COM、Linux / macOS は LibreOffice + `pdftoppm`）、`draft-precheck --slides` 用のテキスト抽出、各ページの題（句読点混入・25字超・数の予告・説明文構造・動詞末偏り）および実描画の改行・折り返し（行末1文字落ち・禁則崩れ・読点直後の切れ端・単語や文節途中の自動折り返し）の自動検査（通常は標準エラーに `WARN` を出して終了コードを維持し、`--strict` / `--strict-titles` / `--strict-line-breaks` 指定時は出力完了後に終了コード 1 を返す） |
| `scripts/ooxml_check.py` | 明示指定したフォント・文字サイズ、互換名前空間、`grid:` 名の固定枠のページ間整合を検査する。違反時は終了コード 1、入力の読み取り失敗時は 2 |
| `tests/test_ooxml_check.py` | 合成 OOXML パッケージによる正常系・異常系・境界値と CLI 終了コード、既存スクリプトの名前空間保存の回帰テスト |
| `tests/test_render_qa_titles.py` | 題の検査の回帰テスト。合成した `.pptx` を使い、ネットワークも PowerPoint も使わない。リポジトリの直下から `python3 -m pytest plugins/pptx-design/tests` で実行する（`pytest` が要る） |
| `tests/test_render_qa_line_breaks.py` | 実描画の改行・折り返し検査の回帰テスト。合成した `.pptx` と `pdftotext -bbox-layout` 形式の XML を使い、ネットワークも LibreOffice も使わずに全ルール・表セル・グループ図形・CLI オプションを検証する |

## 題の検査

リポジトリの直下で次を実行すると、画像を書き出さずに題だけを検査できる。

```sh
python3 plugins/pptx-design/scripts/render_qa.py slides.pptx --out-dir out --text-only --strict-titles
```

指摘が無ければ終了コードは 0、1件でもあれば 1 になる。`--strict-titles` を外すと、指摘を表示しても終了コードは 0 のまま。
2枚目の題が「環境を作る前に、構成図で見せる範囲を決める」のとき、標準エラーに次の指摘が出る。

```text
WARN [title]: Slide 02 題に句読点・コロンが含まれています（前置きはリード文へ分離してください）: 「環境を作る前に、構成図で見せる範囲を決める」
WARN [title]: Slide 02 題が「条件・理由 → 結論」の説明文になっています（結論の語を先頭に置くか体言止めにしてください）: 「環境を作る前に、構成図で見せる範囲を決める」
```

修正例の題は、どれも指摘なしで合格する。削った条件や数は、題の下のリード文に書く。

| 違反例 | 指摘に含まれる語 | 修正例（合格例） |
|---|---|---|
| 「環境を作る前に、構成図で見せる範囲を決める」 | 句読点・コロン / 説明文 | 「構成図による範囲の確定」 |
| 「デモ準備は6つの手順で進める」 | 項目の数の予告 | 「デモ準備の流れ」 |
| 「公式アイコンの構成図を使った見せる範囲と対象の担当者の確定」 | 字と長くなっています | 「公式アイコン構成図の範囲と担当者」 |
| 「動作確認から設定漏れに気づける」 | 説明文 | 「動作確認で見つかる設定漏れ」 |

- 字数は空白を除き、全角も半角も1字と数える。25字までは合格、26字から指摘する
- 「〜する」「〜決める」などの動詞末は、題のあるページが4枚以上で、その6割以上を占めるときに指摘する。一部を体言止めに直す
- 2枚以上の資料では、1枚目を表紙とみなして検査しない
- 題が空のページと、題を見つけられないページは指摘しない。題の抜けは画像で確かめる

## 改行・折り返しの検査

`render_qa.py` で画像を書き出すと（または `--text-only --pdf` で書き出し済み PDF を渡すと）、OOXML 上の段落・明示改行（`<a:p>` / `<a:br/>`）と `pdftotext -bbox-layout` の実描画行を突き合わせ、意図しない折り返し崩れを自動検査する。自動書き出し時の作業用 PDF は一時ディレクトリに作成されるため、`--out-dir` 内の既存 PDF を削除・上書きしない。`--strict-line-breaks`（または題の検査も合わせた `--strict`）を付けると、指摘が1件でもあれば終了コード 1 を返す。

```sh
python3 plugins/pptx-design/scripts/render_qa.py slides.pptx --out-dir out --strict
python3 plugins/pptx-design/scripts/render_qa.py slides.pptx --out-dir out --text-only --pdf out/slides.pdf --strict-line-breaks
```

標準エラーには `WARN [line-break]: Slide 02 ...` の形式で出力される。空白・スラッシュ・句読点位置での自然な折り返し、画面外（`x = 36 cm` 等）へ退避した変形用図形、縦書き枠（`a:bodyPr/@vert`・`a:tcPr/@vert`）、非表示スライド（`show="0"` / `"false"`）、文字ランが等幅コード書体の段落は指摘しない。`<a:br/>` による明示改行は原則として意図した改行位置として尊重するが、句読点・閉じ括弧を行頭に置く禁則違反と、助詞・区切り記号の後ではない行末1文字落ち（例：`…設定を確<a:br/>認`。`判定結果は<a:br/>可` は許容）は指摘する。

別パーツにあるグラフ（`ppt/charts/*.xml`）・SmartArt（`ppt/diagrams/*.xml`）や、保存時と描画時で値が変わる動的フィールド（`<a:fld>`）は対象外。PDF 側で照合できない段落がある場合は `WARN [coverage]: Slide NN ...` を標準エラーに出すため、画像で目視確認する。入力 `.pptx` や指定 `--pdf` が読めない・ページ数が合わない場合、`--pdf` を `--text-only` なしで指定した場合、`--text-only` と `--strict` / `--strict-line-breaks` を `--pdf` なしで併用した場合、および `--pdf` 指定または厳格指定時に `pdftotext` がない場合、さらに厳格指定時（`--strict` / `--strict-line-breaks`）に対象段落の照合率が5割未満（別資料の PDF や文字抽出不能 PDF）の場合は終了コード 2 を返す（非厳格時は `WARN [coverage]` を出して終了コードを維持する）。

| 分類 | 失敗例 | 修正例 |
|---|---|---|
| 行末1文字落ち | 最終行に句読点を除き1文字だけ残る（例：`…設定を確／認`、`…経由す／る。`） | 文節の切れ目で `<a:br/>` を入れるか、文言・枠幅を調整する |
| 禁則位置での折り返し | 行末に開き括弧が残る、または行頭に句読点・閉じ括弧・小書き仮名・長音が落ちる（例：`…依頼(インフラ／）`） | 括弧で囲んだ語句ごと次行へ送るか、手前の文節で改行する |
| 読点直後の切れ端 | 読点・句点の後ろに1文字、または語・文節途中で切れる2文字だけ残して自動折り返しされる（例：`…作成して、見せ／る範囲`） | 読点の直後で `<a:br/>` を入れる（`…確認し、次に／実行する` のような完結した2字副詞は許容） |
| 英数字・単位の分断 | 空白のない英単語・識別子、または数値・接頭辞と単位・助数詞の途中で切れる（例：`Subscriptio／n境界`、`100／ms`、`2025／年`） | 単語や数値＋単位を一体で次行へ送るか、枠幅を広げる |
| カタカナ語・漢字連続の分断 | カタカナ語や漢字連続箇所が枠端で自動分断される（例：`監視対象のサー／バー群`、`検証・開発環／境を設置`） | 文節の切れ目で明示改行を入れる（狭い枠で意図的に `<a:br/>` を入れた熟語は対象外） |
| 文節途中の折り返し | 助詞や活用語尾が前の語から切り離されて次行頭に落ちる（例：`管理サーバ等／をすべて確認`、`設定を確認／しました。`） | 助詞・活用語尾までを前の行に含めて文節単位で改行する |

## OOXML の検査

リポジトリの直下から、明示スタイルで作成した資料を次のように検査する。入力ファイルは変更しない。

```sh
python3 plugins/pptx-design/scripts/ooxml_check.py slides.pptx
```

合格時は `OK: OOXML design checks passed` を表示して終了コード 0、違反時は標準エラーに
`[namespace]`・`[font]`・`[size]`・`[grid]` などを表示して 1 を返す。
ファイルがない、ZIP として読めない、参照先パーツがない場合などは 2 を返す。
ZIP エントリの途中切れ、圧縮データの破損、XML 宣言の未知エンコーディングも読み取り失敗（2）とする。
XML の構文エラーは `[namespace]` の違反（1）になる。違反を警告だけに変えるオプションはない。

### 対象と指定方法

- 名前空間: 全 `.xml` / `.rels` パーツの構文と、`mc:Ignorable` / `mc:Choice@Requires` の
  プレフィックスがその要素のスコープで宣言されているかを調べる。スライドのルートとテキスト本体の直下要素の名前空間も確認する。
  名前空間 URI が同じなら `p:`・`a:` 以外のプレフィックスでも合格する。
- フォント: スライド XML 内の図形・表のセル・グループ内図形にある、空でないテキストランとフィールドの `a:rPr` で、
  `a:latin`・`a:ea`・`a:cs` がすべて `BIZ UDPGothic` に解決されることを確認する。
  テーマ参照（`+mn-ea` など）や未指定は違反とする。段落の `a:pPr/a:defRPr` では代用できない。
- 文字サイズ: ランの `a:rPr@sz` が整数で、`a:bodyPr/a:normAutofit@fontScale` による縮小後も
  `1400`（14 pt）以上であることを確認する。縮小率は `100000` が100%、省略時も100%として扱う。
  例えば `sz="1400"`・`fontScale="50000"` は7 pt相当なので違反、`sz="2800"`・同率なら合格する。
  縮小率は1〜100000の整数とし、サイズ・縮小率・座標の数値は符号と半角数字のみ許可する（空白・桁区切りは禁止）。
  空白だけのランは対象外。これは短い補足ラベルも含めた下限の検査であり、題や単独本文の 28 pt 基準まで保証するものではない。
- グリッド整合: 固定枠の図形名（`p:cNvPr@name`）を `grid:title`・`grid:lead` などにする。
  同じ名前の `p:sp` の `a:xfrm/a:off`（x・y）と `a:ext`（cx・cy）を、最初の出現と全ページで比較する。
  1 EMU の差でも違反とし、座標の欠落・非整数、幅や高さが 0 以下、同一ページ内の名前重複も検出する。
  別レイアウトには別名を使う。`grid:` 以外の図形、画像、グループの座標変換、12カラム式そのものは対象外。
- 互換分岐: スライド内の `mc:AlternateContent` は、`Requires` がコアの DrawingML・PresentationML・
  Office relationships 名前空間のみを指す最初の `Choice`、なければ `Fallback` を選んで検査する。
  選ばなかった分岐のフォント・サイズ・グリッドは検査せず、同名図形を重複として数えない。
  対応する `Choice` も `Fallback` もなければ、その分岐を除去して続行する（MCE では `Fallback` を省略できる）。
  全分岐の XML 構文・互換プレフィックス宣言は引き続き検査する。
  これは検査器の対応範囲による選択であり、拡張機能を持つ PowerPoint が選ぶ分岐まで保証しない。

別の書体や配る資料の下限を使う場合は、採用した設計基準を明示して実行する。

```sh
python3 plugins/pptx-design/scripts/ooxml_check.py handout.pptx --font '游ゴシック' --min-size 1600
```

この検査は、テーマ・マスター・レイアウトからのスタイル継承を解決しない。
それらに依存する既存資料は、意図した書体とサイズを各ランの `a:rPr` に明示してから使う。
これは継承の解釈差による見逃しを避けるための検査規約であり、段落既定値の PowerPoint 実機での描画挙動は未検証。
この追加コマンドは明示スタイルの資料を対象とする設計事前検査で、任意の正常な PPTX の適合判定には使わない。
`grid:` はこの検査へ固定枠を登録する任意の命名規約であり、既存コマンドの必須条件は変更しない。
完全な OOXML スキーマ検証、フォントのインストール状態、文字切れの検証は行わない。
別パーツにあるグラフ（`ppt/charts/*.xml`）と SmartArt（`ppt/diagrams/*.xml`）のフォント・文字サイズは対象外。
該当パーツがあれば、標準エラーにパーツ名付きの `WARN … [coverage]` を表示する。
この通知自体は終了コードを変えないため、`OK` と併記されても、そのパーツのスタイルが合格したことは意味しない。
例えばグラフ内の `Aptos`・7 pt のラベルはこの検査では違反にならない。
PowerPoint のグラフ／SmartArt 編集画面で書体とサイズを設計基準に揃え、画像と実機でも確認する。
対象外パーツも XML 構文・互換プレフィックス宣言の検査は行う。
既存の `morph_helper.py verify` と題の検査も併用し、最後に画像と実機で確認する。

### 代表的な失敗と修正

| 分類 | 失敗例 | 修正例 |
|---|---|---|
| 名前空間 | `mc:Ignorable="p159"` があるのに `xmlns:p159` がない | 同じ要素または祖先に `xmlns:p159="http://schemas.microsoft.com/office/powerpoint/2015/09/main"` を宣言する |
| フォント | `a:latin` / `a:cs` は `BIZ UDPGothic`、`a:ea` だけ `Bahnschrift` | 3枠とも `typeface="BIZ UDPGothic"` に統一する |
| 文字サイズ | 非空白ランの `sz="1399"`（13.99 pt） | 補足ラベルなら `sz="1400"` 以上にする。単独本文は `sz="2800"` 以上にして、収まらなければ文章を削るかページを分ける |
| 自動縮小 | `sz="1400"` と `a:normAutofit fontScale="50000"` によって7 pt相当になる | 文章を削るかページを分け、縮小率を含めたサイズを14 pt以上にする。属性だけを変更せず描画後の収まりも確認する |
| グリッド整合 | `grid:title` の x が1ページ目は `648000`、2ページ目は `648001` | 固定枠なら x を `648000` に揃える。意図的に異なるレイアウトなら図形名を分ける |

### 回帰テストの実行

`pytest` のある環境で次を実行する。テストは一時ディレクトリに最小の検査用パッケージを生成し、
正常系・壊したサンプル・境界値・終了コードを確認する。PowerPoint で開けることを検証する描画用サンプルではない。
表のセル・グループ内図形のスタイル、Fallback のない拡張、`inject-morph` の出力、
グラフ／SmartArt の未検査通知と圧縮データ・エンコーディングの読み取り失敗も回帰対象とする。
ネットワーク、PowerPoint、LibreOffice は使わない。

```sh
python3 -m pytest plugins/pptx-design/tests -q
```

## 動作環境

- `morph_helper.py`、`flatten_handout.py`、および `render_qa.py --text-only` は `python3`（標準ライブラリのみ）で動作し、追加パッケージを必要としない
- `ooxml_check.py` も `python3` の標準ライブラリのみを使う
- `render_qa.py` による PNG 画像書き出しには、Windows では Microsoft PowerPoint、Linux / macOS では LibreOffice（`soffice`）と `pdftoppm`（poppler-utils）を使う。実描画の改行・折り返し検査には poppler-utils に含まれる `pdftotext` を使う（Windows で改行検査を有効にする場合も poppler の `pdftotext` を `PATH` に通す）

## ライセンス

Apache License 2.0。`LICENSE` を参照。
