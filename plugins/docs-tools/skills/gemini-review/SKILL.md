---
name: gemini-review
description: 成果物のクロスレビューを Antigravity CLI (agy、Google の Gemini) に依頼する。codex-review と並ぶ他社モデルとして、構成図・試算・資料・文面・共通基盤変更の検証に使う。「Gemini に見せて」「クロスレビューして」と頼まれたとき、またはプロジェクト・リポジトリの規約で事前レビューが定められているときに使う。
argument-hint: <対象ファイルパス> <レビュー観点>
allowed-tools: Bash(agy -p:*) Bash(agy --version) Bash(agy models) Bash(mktemp:*) Bash(wc:*) Bash(cat:*) Bash(sha256sum:*) Bash(python3 -c:*)
---

# Gemini (Antigravity CLI) レビュー

引数:

- `$0`: レビュー対象ファイルのパス。複数のファイルを読ませるときは、下の `for f in` にパスを並べる
- `$1`: レビュー観点 (例: 「コスト試算の妥当性」「先方提出資料としての敬称・造語チェック」)

## 動かす場所

- agy は、依頼者がインストールしてログインしたマシンでだけ動く。`agy --version` が通らない環境では実行しない
- クラウドのセッション (agy の無い環境) からは、依頼者のマシンのセッション (Remote Control) に、
  この Skill の手順での実行を頼む。結果は講評のファイルの中身で受け取る
- ログインはマシンのユーザーごとのため、同じマシンならどのフォルダー・どの案件からでも動く。
  作業用のフォルダーは毎回 `/tmp` に作る

## 送ってよい資料か

- 個人の Google アカウントでログインした agy は、資料を Google のサービスへ送る。顧客の資料、
  未公開の設計の情報、秘密の値、個人の情報を含む資料は、依頼者が外部へ送ってよいと決めている
  ときだけ送る。決まっていなければ、送る前に依頼者に聞く
- ログイン時の「Interactions data を Google の改善に使う」の同意は外しておく (アカウント側に保存
  される設定で、`settings.json` には残らない)

## 形

資料の本文を指示文の中に入れて渡し、agy には道具を一切使わせない (`toolPermission` を `strict`)。
ファイルを書き換えられない状態で動き、講評が標準出力に直接返る。

- `--mode plan` は使わない。講評ではなく「実行計画を承認してほしい」で止まり、本文は agy の作業
  フォルダの計画書に書かれる
- 標準入力のパイプでは資料が届かない (`-p` の指示文だけが渡る)
- `--mode` を付けずにファイル名で読ませると、agy は auto モード (書き込みとコマンドを確認なしで
  実行できる) で動く。レビューには使わない
- `--dangerously-skip-permissions` は使わない

## コマンド

レビューごとに新しい作業用のフォルダーを作り、そこで実行する (agy はホームフォルダー全体の
信頼を求めることがあり、断るために空のフォルダーで動かす)。

```bash
work=$(mktemp -d /tmp/gemini-review.XXXXXX)
{
  printf '%s\n\n' "次の資料を「$1」の観点でレビューし、指摘を1件ずつ、場所(ファイル名と行)・原文・問題・重要度(高/中/低)で返してください。道具は使わず、ファイルを作成・変更しないでください。"
  for f in "$0"; do
    printf -- '--- 資料: %s ---\n' "$f"
    cat -n "$f"
    printf '\n'
  done
} > "$work/prompt.txt"
wc -c "$work/prompt.txt"   # 60000 バイトを超えたら資料を分けて複数回に (High 推論の時間切れ防止)
cd "$work" && agy -p "$(cat "$work/prompt.txt")" \
  --sandbox --settings '{"toolPermission":"strict"}' \
  --model gemini-4-carbon-high --output-format json --print-timeout 20m \
  < /dev/null > "$work/out.json" 2> "$work/err.log"; echo "exit=$?"
python3 -c 'import json,sys; d=json.load(open(sys.argv[1])); print(d.get("status")); print(d.get("response",""))' "$work/out.json" > "$work/review-gemini.md"
cat "$work/review-gemini.md"
```

## 注意点

- `< /dev/null` を付ける
- 終了コードが 0 で、1行目の `status` が `SUCCESS` のときだけ講評を読む。それ以外は `err.log` を読む。フォルダーはレビューごとに新しく作るため、前回の結果を読み違えない
- 時間の目安は、Gemini 4 Carbon (High) で 50 行ほどの資料に約 3 分
- High 推論モデル (`gemini-4-carbon-high`) での時間切れと Linux 引数上限を避けるため、指示文は 60000 バイト以下を目安にする。超えるときは
  資料を分けて複数回にする
- 行番号を付けて渡す (`cat -n`)。指摘の場所を元のファイルで確かめるため
- モデル名は `--model` で指定する。JSON の出力にモデル名は無い。使われたモデルは agy のログの
  `Resolving model` の行で確かめる。`agy models` の一覧には Claude のモデルも含まれるため、
  別の会社のモデルの目にするには Gemini のモデルを指定する
- 実行の後に、対象のファイルが変わっていないことを確かめる (`git status -s`、または実行前後の
  `sha256sum`)。変わっていたら戻さずに依頼者に伝える
- 結果を 1 件ずつ現物で評価して採否を示す (鵜呑み禁止)。codex-review と両方が挙げた指摘は先に直す
- 推奨は 1 つに絞る。選択肢羅列で依頼者に選ばせるのは禁止
- 外部送付物に「Gemini や agy を使った事実」を書かない。レビュー反映を伝える必要があれば
  「内部レビュー反映」「クロスレビュー反映」の中立表現で
- 失敗したときは、同じコマンドを繰り返さない。`err.log` と `out.json` の `status` を読み、
  依頼文かフォルダーの誤りなら直して 1 回だけやり直す。権限を広げてやり直さない

## 用途例

codex-review と同じ。構成図 (draw.io XML)、コスト試算、ヒアリングシートの観点漏れ、先方向け
ドキュメントの造語・敬称。
