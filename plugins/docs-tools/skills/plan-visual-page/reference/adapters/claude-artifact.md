# claude.ai Artifact 公開アダプター

`plan-visual-page` で作ったページを、claude.ai の Artifact ツールで公開するときだけこの手順を適用する。ローカルのスタンドアロン HTML 生成や他ツールでのプレビューでは不要。

## 公開前の確認

- ページは claude.ai にアップロードされるため、公開範囲と「載せない情報」の除外を依頼者に確認してから公開する
- 共有用の版を別途作る場合でも、Artifact に載せる依頼者向けページ自体に秘密情報(アカウント ID・鍵・社内 IP・個人連絡先・秘密事項)を含めない

## Artifact ツールの呼び出し手順

1. 公開用の HTML を書く前に、Artifact ツールを `action: "quickstart"`、`intent: "other"` で呼び、返ってきたページの決まりに従う。このセッション内で既に呼んでいれば呼び直さない
2. quickstart の結果に並ぶ型(Docs・Slides 等)は使わず、通常のページとして作る
3. 公開ツール側が `<!doctype html>`・`<head>`・`<body>` を自動付与する仕様の場合は、スタンドアロン HTML から `<title>`・`<style>`・本体マークアップを抜き出して渡す(通常のファイル出力はスタンドアロン HTML のまま保つ)
4. 共有欄(`reference/share-box.html`)で埋め込み PDF を保存させる場合は、公開時に `capabilities: {"downloads": true}` を付ける
   - `share-box.html` のスクリプトは `window.claude.use('downloads')` が利用可能な環境ではそれを優先し、それ以外の環境では通常の Blob ダウンロードへ自動フォールバックする
5. 公開したら、Artifact のリンクとページに載せた節の一覧を報告する。共有欄を付けたときは、ページ上部の折りたたみ内に保存とコピーの操作があることも書く
