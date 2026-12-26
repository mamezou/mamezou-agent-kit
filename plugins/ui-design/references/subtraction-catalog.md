# 引き算 UI 実装対照集（Before / After）

20のコツと構造規律を、HTML / CSS / Tailwind / JSX の具体的なコード対比でまとめたリファレンス。

---

## 1. 装飾の引き算

### コツ1: カード左端に意味のない色線をつけない
```tsx
// Before: 左端の太い色帯＋二重の枠
<div className="border-l-4 border-indigo-500 rounded-lg border p-4 bg-white">
  <div className="rounded border p-3">通知設定</div>
</div>

// After: 余白と最小限の 1px 細線だけ
<section className="rounded-md border border-neutral-200 p-4 bg-white">
  <h2 className="text-base font-medium text-neutral-900">通知設定</h2>
</section>
```
※ サイドバーのアクティブ行を示す `border-l-2` や `<blockquote>` の引用線は意味のある構造表現なので許容する。

### コツ6: バッジは「遅延」みたいな例外にだけ使う
```tsx
// Before: 通常状態にも色ピルを並べる
<span className="rounded-full bg-emerald-100 px-2 py-0.5 text-xs text-emerald-700">正常</span>
<span className="rounded-full bg-blue-100 px-2 py-0.5 text-xs text-blue-700">公開中</span>

// After: 通常状態は地文テキスト。例外だけ色バッジにする
<span className="text-sm text-neutral-600">正常</span>
<span className="rounded-full bg-amber-100 px-2 py-0.5 text-xs font-medium text-amber-800">遅延</span>
```

### コツ11: 意味のない発光やグラデーションをつけない
```tsx
// Before: 文字グラデ＋ネオン発光シャドウ
<h1 className="bg-gradient-to-r from-cyan-400 to-purple-500 bg-clip-text text-transparent">
  ダッシュボード
</h1>
<button className="bg-gradient-to-r from-indigo-500 to-purple-500 shadow-lg shadow-cyan-500/50">
  作成
</button>

// After: 単色・コントラスト・太さで階層を作る
<h1 className="text-xl font-semibold text-neutral-900">ダッシュボード</h1>
<button className="rounded-md bg-neutral-900 px-4 py-2 text-sm font-medium text-white">
  プロジェクトを作成する
</button>
```

### コツ13: 緑のライブ点は本当にライブ中のものだけ
```tsx
// Before: ただの「有効」設定に点滅する緑ドット
<span className="inline-flex items-center gap-1.5">
  <span className="h-2 w-2 rounded-full bg-green-500 animate-ping" />
  自動バックアップ有効
</span>

// After: 静的設定は文字だけ。本当にライブ通信中の要素だけ data-live="true" で明示
<span className="text-sm text-neutral-600">自動バックアップ有効</span>

<span data-live="true" className="inline-flex items-center gap-1.5 text-sm">
  <span className="h-2 w-2 rounded-full bg-emerald-500 animate-pulse" />
  配信中
</span>
```

### コツ14: 見出し上の小ラベル（アイブロウ）を削る
```html
<!-- Before -->
<span class="text-xs uppercase tracking-widest text-indigo-600">FEATURES</span>
<h2 class="text-2xl font-bold">主な機能</h2>

<!-- After -->
<h2 class="text-xl font-semibold">主な機能</h2>
```

### コツ18: 見慣れない記号を飾りで使わない
```html
<!-- Before -->
<h2>§ 料金プラン</h2>
<p>基本料金 · 月額制 | いつでも解約可能</p>

<!-- After -->
<h2>料金プラン</h2>
<ul class="flex gap-4 text-sm text-neutral-600">
  <li>月額制</li>
  <li>いつでも解約可能</li>
</ul>
```

---

## 2. 言葉と数値の誠実さ

### コツ2: ラベルやボタンと同じことを言う説明を削る
```tsx
// Before: 見出しとラベルの言い換え説明が二重に出ている
<h2>メンバー管理</h2>
<p className="text-sm text-neutral-500">チームのメンバーを確認および管理します。</p>
<label htmlFor="email">メールアドレス</label>
<p className="text-xs text-neutral-400">メールアドレスを入力してください。</p>
<input id="email" type="email" />

// After: 1入力1ラベル。説明がなくても分かる文は削る
<h2>メンバー管理</h2>
<label htmlFor="email">メールアドレス</label>
<input id="email" type="email" />
```

### コツ4・16: ひねらず、押すと何が起きるかをボタンに書く
```tsx
// Before
<button>OK</button>
<button>送信</button>

// After: 目的語＋動詞で具体的な結果を書く
<button>招待を送る</button>
<button>変更を保存する</button>
```

### コツ19: 根拠のない数字を載せない
```html
<!-- Before: 根拠のない実績コピーとダミー統計 -->
<p>利用者1万人突破！従来比10倍速いワークフロー</p>
<div class="stat">+28.4% 先月比</div>

<!-- After: 数値の根拠がなければ数字枠ごと置き換え、実機能や実データを示す -->
<p>設定変更から反映までを画面上で確認できます。</p>
```

---

## 3. タイポグラフィと部品の統一

### コツ12: 絵文字でアイコンを代用せず、同じテイストに揃える
```tsx
// Before: 絵文字混在
<nav>
  <a href="/home">🚀 ダッシュボード</a>
  <a href="/settings">⚙️ 設定</a>
</nav>

// After: 単一アイコンセット（同じ線幅・サイズ）に揃える
<nav>
  <a href="/home" className="inline-flex items-center gap-2">
    <LayoutDashboard className="h-4 w-4" aria-hidden="true" />
    ダッシュボード
  </a>
  <a href="/settings" className="inline-flex items-center gap-2">
    <Settings className="h-4 w-4" aria-hidden="true" />
    設定
  </a>
</nav>
```

### コツ17: 文字サイズを増やしすぎず、役割ごとに固定する
1画面の目安は **3〜4 段階**:
- ページ題: `text-xl` (`20px`)
- セクション見出し: `text-base` (`16px`)
- 本文・表セル・入力: `text-sm` (`14px`)
- 補助・タイムスタンプ: `text-xs` (`12px`)

### コツ20: 同じ操作には同じ部品を使う
| 操作の性質 | 統一する部品 |
|---|---|
| 即時反映のオン・オフ（通知設定、公開切替） | Switch（トグルスイッチ） |
| 保存ボタンで確定する複数選択 | Checkbox |
| 少項目（2〜5件）の単一選択 | Radio（または Segmented Control） |
| 多項目（6件以上）の単一選択 | Select / Combobox |

### コツ15: スクロールバーだけ浮いて見えないようにする
```css
/* 濃色サイドバーや内側スクロール領域では背景トーンに合わせる */
.sidebar-scroll {
  overflow-y: auto;
  color-scheme: dark;
  scrollbar-width: thin;
  scrollbar-color: rgba(255, 255, 255, 0.24) transparent;
}
```

---

## 4. 操作範囲とレイアウト安定

### コツ3: モーダルの上にモーダルを重ねない
```tsx
// Before: モーダルの中でさらに確認モーダルを開く
<Modal open={openEdit}>
  <button onClick={() => setOpenConfirm(true)}>削除</button>
  <ConfirmModal open={openConfirm} />
</Modal>

// After: 同一モーダル内のインライン確認に切り替える
<Modal open={openEdit}>
  {confirming ? (
    <div className="flex items-center gap-2">
      <span className="text-sm">この項目を削除しますか？</span>
      <button onClick={handleDelete}>削除を実行する</button>
      <button onClick={() => setConfirming(false)}>キャンセル</button>
    </div>
  ) : (
    <button onClick={() => setConfirming(true)}>この項目を削除する</button>
  )}
</Modal>
```

### コツ7: 読み込みやホバーで位置をずらさない
```tsx
// Before: hover で文字が太くなり横幅が揺れる
<a className="px-3 py-2 text-neutral-600 hover:font-bold hover:text-neutral-900">設定</a>

// After: 太さは固定し、色と背景だけで変化を表す
<a className="px-3 py-2 font-medium text-neutral-600 hover:bg-neutral-100 hover:text-neutral-900">
  設定
</a>
```

### コツ8: 一覧は矢印だけでなく行全体を押せるようにする
```html
<!-- Before: 右端の「→」リンクだけ小さい -->
<li class="flex items-center justify-between py-3">
  <span>請求書 #2026-04</span>
  <a href="/invoices/2026-04">→</a>
</li>

<!-- After: 行全体を <a> にしてクリック領域を広げる -->
<li>
  <a href="/invoices/2026-04" class="flex items-center justify-between py-3 hover:bg-neutral-50">
    <span>請求書 #2026-04</span>
    <span aria-hidden="true">→</span>
  </a>
</li>
```

### コツ10: 読み込み中の表示は画面ごとに作り分けず統一する
- アプリ全体で共通の `<PageSkeleton />` または `<InlineSpinner />` を1種類ずつ決める。
- スケルトンは最終レイアウトと同じ行数・幅比率で1回だけ出し、スケルトン→空表示→実データのちらつきを避ける。

---

## 5. 観察と二段引き算のプロセス

### コツ9: 実際に使われているアプリを観察する
- AI の手癖（3列アイコンカード＋4連 KPI タイル＋グラデーション見出し）をそのまま組まず、同領域の定番業務アプリや OS 標準設定画面の「1画面あたりの情報量・枠線の少なさ・操作配置」を観察してから構造を決める。

### コツ5: 一度見直して、なくても困らないものをさらに削る
```tsx
// Before: 一通り組んだ直後の状態（サマリー箱・補足文・アイコンがまだ多い）
<section className="space-y-4">
  <div className="grid grid-cols-3 gap-4">
    <div className="rounded border p-3">総件数: {items.length}</div>
    <div className="rounded border p-3">更新日: 今日</div>
    <div className="rounded border p-3">状態: 正常</div>
  </div>
  <p className="text-sm text-neutral-500">一覧から項目を選んで詳細を確認できます。</p>
  <ItemList items={items} />
</section>

// After: 二段引き算（主役の一覧だけを残し、使わなくなった補助 state や CSS も同時に削除）
<section>
  <ItemList items={items} />
</section>
```
