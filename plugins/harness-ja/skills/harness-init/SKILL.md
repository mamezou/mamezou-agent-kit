---
name: harness-init
description: harness-ja を利用側プロジェクトへ初期設定する。.claude/harness.json を作成し、案件に合わせた安全 hook の設定へ書き換える手順を案内する。「harness-ja を初期化」「/harness-ja:harness-init」で呼び出す。
---

# harness-ja の初期設定

利用側プロジェクトに、hook が読む設定ファイル `.claude/harness.json` を配置する。
このファイルが無い間、hook は何もしない。設定ファイルが壊れていると、安全側に倒して止める。

## 手順

1. 現在地がプロジェクトルート (git のトップレベル) であることを `git rev-parse --show-toplevel` で確認する。
2. 設定ファイルを置く。既にあれば上書きしない。

```bash
mkdir -p .claude
[ -f .claude/harness.json ] || cp "${CLAUDE_PLUGIN_ROOT}/examples/harness.json" .claude/harness.json
```

3. `.claude/harness.json` を開き、案件に合わせて書き換える。サンプル値 (`project-a` 等) を
   そのまま残さない。使わない機能は `"enabled": false` にする。

| 項目 | 決めること |
|---|---|
| `principal` | 通知文で使う利用者の呼称 |
| `harnessChange` | `.claude/` 配下の書き換えを通す承認の文字列と除外パス |
| `cloudChange.projects[]` | クラウド変更コマンドを止める対象。`clis`、`cwdMatch`、必読の手順書 |
| `draftPrecheck.targets[]` | 送付文面・公開用資料の置き場。`bannedTerms[]`、検査項目ごとの `checks`、MCP へ渡す本文の `toolRules` |
| `draftPrecheck.colloquial` / `draftPrecheck.dates` | 正式資料向けの語彙・日付検査。必要なプロジェクトだけ `checks` で有効化する |
| `draftPrecheck.bashWriteDirs` | 送付文面のファイルを Bash で書き換える操作を止める対象 |
| `requireReading.rules[]` | 編集前に必読とする資料の対応表 |
| `requireReading.toolRules[]` | 外部へ書き込む MCP のツールの前に呼んでおく読み取りのツールの対応表 |
| `sendGate.mode` | 人に届く送信のツールを止めるなら `"block"`、Claude が送ってよいプロジェクトなら `"allow"`。どちらにするかは利用者に聞いて決める |
| `sendGate.extraTools[]` | 既定に無い、人に届く送信・投稿のツール名の正規表現 |
| `toolResultCheck.rules[]` | MCP のツールの結果にあるはずの成立の印の対応表 |
| `noInlinePowershell` | PowerShell のインライン提示や貼り付け実行の形を止める設定。必要なプロジェクトだけ有効化する |
| `projectHooksRelay.enabled` | プロジェクト固有の hook があるときだけ `true` にする |

4. JSON として読めることを確かめる。

```bash
jq . .claude/harness.json >/dev/null
```

5. 設定内容を要約して報告する。作成したファイルのパス、有効にした機能、利用者が決める必要がある項目
   (特に `sendGate.mode` とクラウド対象) を書く。

## 完了条件

- `.claude/harness.json` が存在し、`jq . .claude/harness.json` が通る
- サンプル値をプロジェクト固有の値に置き換えたか、使わない機能を `enabled: false` にした
- 送信を止める運用なら `sendGate.mode` が `"block"`、送ってよい運用なら `"allow"` になっている
