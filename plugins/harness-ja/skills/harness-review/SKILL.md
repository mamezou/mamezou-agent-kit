---
name: harness-review
description: harness-ja の hook や .claude/harness.json の変更案を、過去の会話の記録で再生して検証する。誤って止めた場面と止めるべき場面にラベルを付け、変更前後の結果を比較する。「hook の変更を試して」「誤検知を確認して」「/harness-ja:harness-review」で呼び出す。
---

# hook 変更案の再生レビュー

hook と設定の変更は、過去の会話の記録で効くかを確かめてから反映する。
`replay.sh` は記録の中のツール呼び出しへ PreToolUse の hook を、Stop の点へ Stop の hook を流し直す。
`HARNESS_DETECTIONS_LOG` は一時ディレクトリへ向けるため、利用者のログを汚さない。

## 手順

1. 何を止めたいか、何を止めてはいけないかを1文ずつ決める。対象の hook と設定キーを特定する
2. 試す会話の記録を集める。Claude Code の記録は通常
   `~/.claude/projects/<プロジェクトのパスの / を - に替えた名前>/<セッション ID>.jsonl`
   にある。再発した場面と、正当だった場面を含める
3. 変更前の設定で `replay.sh` を流し、止めた点を確認する
4. 場面ごとにラベルを作る。止めるべきなら `block`、止めてはいけないなら `pass`。
   block と pass を1件以上ずつ入れる
5. 変更案を入れた設定またはプラグインの写しで `replay.sh` を流し直す
6. 次の2つを確かめてから反映案を出す
   - block のラベルの場面で止まるか
   - pass のラベルの場面で止まらないか
7. 反映は依頼者の承認後に行う。止められない、または誤って止める結果が残るときは、
   結果と対象の記録を明示して判断を仰ぐ

## replay.sh の使い方

```bash
bash "${CLAUDE_PLUGIN_ROOT}/skills/harness-review/replay.sh" \
  [--config <harness.json>] [--labels <labels.tsv>] [--hook <hook名>]... <記録.jsonl>...
```

- 設定の案: `.claude/harness.json` を一時ディレクトリへ写して変更し、`--config` で渡す。
  元の設定と変更後の設定で1回ずつ流して比べる
- hook の案: プラグインのディレクトリを一時ディレクトリへ写して hook を変更し、写しの中の
  `skills/harness-review/replay.sh` を実行する。`replay.sh` は自分と同じプラグインの hook を流す
- `--hook` で流す hook を名前で絞る (例: `--hook no-inline-powershell`。`.sh` は付けても付けなくてもよい)。
  複数回指定できる。省略時は `hooks/hooks.json` の PreToolUse と Stop の hook をすべて流す
- `--config` を省くと、最初に渡した記録に残る `cwd` から上へ辿って最初に見つかる
  `.claude/harness.json` を使う。`cwd` の違う記録を一緒に渡すときは `--config` を指定する

出力は、止めた点を1行ずつ (時刻 / session_id / 行 / hook / ツール / メッセージの1行目) 出し、
最後に hook ごとの流した回数・止めた回数・エラーの件数を出す。

## ラベル

`--labels` のファイルは TSV。列はタブで区切る。

| 列 | 内容 |
|---|---|
| session_id | 出力の session_id の列の値 |
| 時刻か行 | 出力の時刻の列の値、または行の列の値 |
| expected | 止めるべきなら `block`、止めるべきでないなら `pass` |
| メモ | 場面の説明 |

例:

```bash
printf '%s\t%s\t%s\t%s\n' "<セッション ID>" 479 block 'TODO.md を読まずに編集' >> labels.tsv
```

行は記録のファイルの行番号で、PreToolUse はツール呼び出しの行、Stop は応答の最後の
assistant の行を指す。止めなかった場面の行と時刻は、次で一覧できる。

```bash
jq -rR 'fromjson? // empty | select(.type == "assistant")
  | [input_line_number, (.timestamp // "-"),
     (.message.content[]? | if .type == "tool_use" then "tool_use " + .name
        elif .type == "text" then "text " + (.text | gsub("\n"; " ") | .[0:40]) else empty end)]
  | @tsv' <記録.jsonl>
```

照合結果は「止めるべきを止めた」「止めるべきでないのに止めた」「止めるべきを止めなかった」
「止めるべきでないのを通した」「記録に無い」に分けて出る。「記録に無い」はラベルの行または時刻が
再生の点に当たっていない。ラベルを直して流し直す。

## summarize.sh の位置づけ

`summarize.sh` は、既存の検知ログが `.claude/harness-detections.log` 形式で残っている場合だけ、
件数の概観を見る任意の道具として使う。現在の本体 hook は検知ログへ書き込まないため、
ログが無いことは異常ではない。再生レビューの必須手順ではない。

```bash
bash "${CLAUDE_PLUGIN_ROOT}/skills/harness-review/summarize.sh" [--log <path>] [--days N]
```

## 限界

- ファイルの状態を見る検査は、今のファイルで判定する。過去の時点の状態ではない
  (例: `require-reading.sh` の mode が logs の規則、`harness-change-check.sh` の `harness.json` の新規作成)
- 過去の設定とプラグインの版は復元しない。記録の当時に実際に止まったかとは一致しないことがある
- Stop を流す点は、記録に `stop_hook_summary` の行があればその行の直前だけにする。
  無ければ依頼者の入力の直前、Stop hook の差し戻しの直前、記録の末尾を点にする
- PostToolUse の hook (`tool-result-check.sh`) は流さない
- サブエージェントの記録 (`<セッション ID>/subagents/agent-*.jsonl`) を引数に渡すと、
  PreToolUse だけを流す。実際の実行でサブエージェントの hook にどちらの記録が渡るかは未確認のため、
  結果は参考にとどめる
- 同じ応答で並べたツール呼び出しは、それぞれの行までを切り出して流す。実際の実行で hook が
  動いた時点に後ろの行が書かれていたかは未確認

## 報告

```
【報告】
- 対象: <hook 名と設定キー>
- 目的: <止めたい場面 / 止めてはいけない場面>
- 再生結果: block <止めた件数> / <ラベル件数>、pass の誤停止 <件数>
- 主な差分: <変更前後で変わった点。記録と行番号>
- 未確認: <確かめていないこと>
```

## 完了条件

- block と pass のラベルが1件以上ずつある
- 変更前後の `replay.sh` の結果を比較した
- 反映案に、対象の実名、変更前後の内容、再生結果、未確認の事項が付いている
- 反映は承認された項目だけ行った
