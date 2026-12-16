# OOXML モーション・変形（Morph）実装ガイド

PowerPoint（`.pptx`）は ZIP アーカイブ内の XML 集合であり、`python-pptx` が未対応の画面切り替え（変形 / Morph）やアニメーション（`<p:timing>`）も、`ppt/slides/slideN.xml` の直接操作で正確に制御できる。

## 1. `<p:sld>` 直下の子要素順序（XSD スキーマ順）

要素順序が崩れると PowerPoint 起動時に「修復」ダイアログが出るため、必ず次の順序を守る。

1. `<p:cSld>`（図形ツリー `<p:spTree>`）
2. `<p:clrMapOvr>`（カラーマップ上書き）
3. `<p:transition>` または `<mc:AlternateContent>`（画面切り替え）
4. `<p:timing>`（スライド内アニメーション）
5. `<p:extLst>`（拡張データ）

アニメーション付き図形を削除したときは、`<p:timing>` 内の対応する `<p:spTgt spid="X"/>` も削除しないと孤立参照エラーになる。`scripts/morph_helper.py verify` で検出できる。

## 2. 変形（Morph）トランジションと `!!` 命名規約

### 2.1 `!!` オブジェクト名による明示ペアリング

PowerPoint の変形エンジンは、連続する2スライド間で `<p:cNvPr id="..." name="!!共通名"/>` が一致する図形同士の座標・寸法・回転・塗り色・不透明度・文字サイズを補間する。

| プレフィックス | 役割 | 退場時の扱い |
|---|---|---|
| `!!scene-*` | セクションを通じて維持される枠・背景帯・進行バー | 最終ページまで同じ名前を維持する |
| `!!actor-*` | スライド間で拡大・移動・ハイライト変化する主役図形 | いきなり削除すると単なるフェードになるため、退場スライドで `x = 36 cm`（`12960000 EMU`、右端 `33.87 cm` の外）へ配置してから次スライド以降で外す |
| `#sN-*`（または通常名） | そのスライド固有のカード・説明文 | ペアリングさせず、クロスフェードまたは `<p:timing>` で出現させる |

### 2.2 変形（Morph）XML（Fallback 付き）

遷移先スライド（Slide $N+1$）の `<p:timing>`（無ければ `<p:extLst>` または末尾）の直前に挿入する。`p14:dur` は既定の `2000`（2秒）だと間延びするため、`800`〜`1000`（0.8〜1.0秒）を基準にする。

```xml
<mc:AlternateContent xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006">
  <mc:Choice xmlns:p159="http://schemas.microsoft.com/office/powerpoint/2015/09/main" Requires="p159">
    <p:transition xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"
                  xmlns:p14="http://schemas.microsoft.com/office/powerpoint/2010/main"
                  spd="med" p14:dur="900">
      <p159:morph option="byObject"/>
    </p:transition>
  </mc:Choice>
  <mc:Fallback>
    <p:transition xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" spd="med">
      <p:fade/>
    </p:transition>
  </mc:Fallback>
</mc:AlternateContent>
```

### 2.3 全体マップから部分へのカメラズーム座標計算

16:9 ワイド画面（幅 $W = 12192000\text{ EMU}$、高さ $H = 6858000\text{ EMU}$、中心 $C_x = W/2, C_y = H/2$）において、仮想キャンバス上の要素 $(wx_i, wy_i, ww_i, wh_i, pt_i)$ をカメラ $(cam_x, cam_y, s)$ で射影する式：

- $vx_i = (wx_i - cam_x) \cdot s + C_x$
- $vy_i = (wy_i - cam_y) \cdot s + C_y$
- $vw_i = ww_i \cdot s,\quad vh_i = wh_i \cdot s,\quad vpt_i = \text{round}(pt_i \cdot s)$

部分へズームインしている間は、非注目要素の塗りに `<a:alpha val="25000"/>`（不透明度 25%）を設定するか淡色へ変え、注目要素のみ 100% コントラストにしてスポットライトを当てる。

## 3. 端正なマイクロモーションの数値基準

長距離のフライインや等速移動を避け、次のパラメータを使う。

- **移動距離（`<p:animMotion>`）**: 正規化座標（スライド幅・高さ = `1.0`）で `0.01`〜`0.04`（画面の `1〜4%`、例：`path="M 0 0.025 L 0 0"` で下から `2.5%` せり上がる）。
- **イージング（`<p:cTn>` 属性、最大 `100000` = 100%）**:
  - 純粋なスムーズ終了：`accel="0" decel="100000"`
  - 非対称イージング：`accel="21000" decel="79000"`
- **継続時間（`dur`）**:
  - カード・テキスト出現：`300`〜`500`（`0.3〜0.5秒`）
  - 短い線・矢印のワイプ：`200`〜`400`（`0.2〜0.4秒`）
- **時間差（`delay`）**: 並列カード・箇条書き・グラフ系列は `100`〜`150`（`0.1〜0.15秒`）刻みで `withPrevious` 連鎖にする。
- **効果の選定**: `フェード`、`微小直線モーションパス`、`ワイプ`（線・棒グラフの伸長）、`アピール`（マスク図形背後からのせり出し、または `<p:iterate type="lt"><p:tmAbs val="50"/></p:iterate>` による 50ms 文字送り）に絞り、`バウンス`・`回転`・長距離 `フライイン` を使わない。
