# harness-ja

クラウド変更・外部送信・設定変更を止める物理安全 hook と、正式資料向けの語彙・日付検査エンジン。
hook は JSON 出力や決まり文句で Claude を正すものではなく、危険な操作を実行前に止めるためのもの。
案件固有の値は利用側の `.claude/harness.json` で指定する。

## 使い方

- Claude Code 専用: hook と `skills/harness-init`・`skills/harness-review`・`skills/project-rules`。Claude Code の hook 仕様と `.claude/harness.json`・会話の記録 (`transcript_path`) を前提とする
- 各種エージェントで利用できる: `skills/verify-init`・`skills/security-model`。`SKILL.md` 形式に対応するエージェントへフォルダごとコピーして使える

Claude Code を起動し、marketplace から次の2行で導入する。

```
/plugin marketplace add mamezou/mamezou-agent-kit
/plugin install harness-ja@mamezou-agent-kit
```

導入後、利用側プロジェクトで `/harness-ja:harness-init` を実行し、
`.claude/harness.json` を作る。設定ファイルが無いプロジェクトでは hook は何もしない。
設定ファイルが JSON として読めないときは、安全側に倒して止める。

`jq` は必須。正式資料向けの語彙検査 (`colloquialTerms`) と日付検査 (`dates`) を使う環境では、
Perl 互換の正規表現が使える `grep -P` と `perl` も要る。

## 収録物

| パス | 内容 |
|---|---|
| `hooks/cloud-change-check.sh` | `az` / `aws` / `cdk` の変更系コマンドを、対象の手順書の Read と `[change-go: <name>]` の承認があるときだけ通す。read-only、AWS の認証確認、設定確認は通す |
| `hooks/harness-change-check.sh` | `.claude/` 配下の書き換えを、依頼者の `[harness-go]` の承認があるときだけ通す。`harness-init` の初回コピーと `harness.json` の新規作成は例外的に通す |
| `hooks/require-reading.sh` | 指定したファイルを編集する前に、対応する資料の Read を強制する。外部へ書き込む MCP ツールの前に、対応する読み取りツールを強制する |
| `hooks/draft-precheck.sh` | 送付文面・公開用資料のファイルや MCP へ渡す本文を検査する。内部パス、ローカル拡張子、禁止語、組版記号、敬称抜け、外部 AI 言及、長い識別子の反復を止める |
| `hooks/draft-bash-write-check.sh` | 送付文面のファイルを Bash やスクリプトで書き換え、`draft-precheck` の検査を避ける操作を止める。`draftPrecheck.checks.bashWrites` を有効にしたプロジェクトだけで動く |
| `hooks/send-gate.sh` | 人に届く送信・投稿の MCP ツールを止める。`sendGate.mode` が `"allow"` のプロジェクトだけ通す |
| `hooks/tool-result-check.sh` | MCP ツールの結果に、作成・更新が成立した印 (`successPattern`) があるかを確かめる。結果が無いときは Claude へ通知する |
| `hooks/no-inline-powershell.sh` | 長い PowerShell を応答に直接書く形、貼り付け実行に向かない形を止める。`noInlinePowershell.enabled` を `true` にしたプロジェクトだけで動く |
| `hooks/project-hooks-relay.sh` | クラウドのセッションで、起動時に読み込めなかったプロジェクト固有の hook を中継する。`projectHooksRelay.enabled` を `true` にしたプロジェクトだけで動く |
| `hooks/sdd-commit-check.sh` | `git commit` や `gh pr create` の実行前に `sdd-check.py` で仕様とコード・テストの整合を検査し、違反があれば止める。`sddGate.enabled` を `true` にしたプロジェクトだけで動く |
| `hooks/lib/doc-text.sh` | 正式資料向けの語彙・日付検査エンジン。`draft-precheck.sh` と `draft-bash-write-check.sh` から使う |
| `hooks/data/colloquial-terms.tsv` | 正式資料向けの語彙検査のオプトイン辞書。話し言葉・独自の言い換え・造語と、代わりに使う書き言葉の対応表 |
| `hooks/hooks.json` | 各 hook の配線。`require-reading.sh`、`draft-precheck.sh`、`send-gate.sh` は MCP ツールも対象にする |
| `examples/harness.json` | `.claude/harness.json` の雛形。`/harness-ja:harness-init` がコピーする |
| `skills/harness-init/SKILL.md` | `.claude/harness.json` の初期化 |
| `skills/harness-review/SKILL.md` | hook や設定の変更案を、過去の会話の記録で試す手順 |
| `skills/project-rules/SKILL.md` | 本人送信・事実確認・安全な承認境界を中心にしたプロジェクトの決まりの導入手順 |
| `skills/verify-init/SKILL.md` | 変更後のローカル検査・異常系確認を行う `verify` スキルを対象リポジトリへ配置する手順 (雛形同梱) |
| `skills/security-model/SKILL.md` | `CLAUDE.md` / `AGENTS.md` の重複を削ぎ落としつつ、必要な案件に安全境界と脅威モデル `docs/SECURITY.md` を整える手順 (雛形同梱) |
| `tests/run.sh` | 各 hook、`doc-text.sh`、語彙辞書、`replay.sh` の合成テスト |

## 設定の入口

`examples/harness.json` をコピーした後、少なくとも次を案件に合わせる。

- `cloudChange.projects[]`: クラウド変更コマンドを止める対象。`clis`、`cwdMatch`、必読の手順書
- `draftPrecheck.targets[]`: 送付文面・公開用資料の置き場。`bannedTerms[]` や `toolRules[]` も必要に応じて設定
- `requireReading.rules[]` / `requireReading.toolRules[]`: 編集前・外部書き込み前に読ませる対象
- `sendGate.mode`: 人に届く送信を止めるなら `"block"`、Claude が送ってよいなら `"allow"`
- `toolResultCheck.rules[]`: 作成・更新系 MCP ツールの成功の印
- `sddGate`: SDD 運用案件で `git commit` / `gh pr create` 前に仕様整合検査 (`sdd-check.py`) を強制するなら `enabled` を `true` にする (既定は無効)。Claude Code プラグインとして導入した環境ではプラグインキャッシュ配下は自動探索されないため、リポジトリ内の `.agents/skills/sdd-check/` (または `.claude/skills/sdd-check/`) へ `sdd-check` スキルを配置するか、`checkScript` に `sdd-check.py` のパスを指定する。`args` は省略でき、省略時は通常のステージ済み `git commit` で `["docs/sdd.json" (無ければ "docs"), "--code", "--diff", "--staged"]`、`git commit -a` / `git add && git commit` / `gh pr create` で `["docs/sdd.json" (無ければ "docs"), "--code", "--diff"]` が自動で選ばれる (固定したい場合のみ `["docs/sdd.json", "--code", "--diff"]` 等の文字列配列を指定する)
- 使わない機能の `enabled`: `false`

正式資料向けの語彙・日付検査は、既定では無効。必要なプロジェクトでだけ、
`draftPrecheck.checks.colloquialTerms` / `draftPrecheck.checks.dates` を `true` にする。

```json
{
  "draftPrecheck": {
    "checks": {
      "colloquialTerms": true,
      "dates": true
    },
    "dates": {
      "targets": ["*/docs/notion/*.md"],
      "strictTargets": []
    }
  }
}
```

## バイパス

緊急時は、依頼者の最後のテキスト入力に次の文字列だけの行を置くと、対応する hook を1回だけ通せる。
引用や説明文の中にあるだけでは効かない。

| 文字列 | 対象 |
|---|---|
| `[hook-bypass: cloud-change]` | `cloud-change-check.sh` |
| `[hook-bypass: resource-reading]` | `require-reading.sh` |
| `[hook-bypass: draft-precheck]` | `draft-precheck.sh` |
| `[hook-bypass: sdd-check]` | `sdd-commit-check.sh` |
| `[harness-go]` | `harness-change-check.sh` |
| `[change-go: <name>]` | `cloud-change-check.sh` の対象案件 |

`send-gate.sh` にバイパスはない。送信してよいプロジェクトでは、利用者が設定を `"allow"` に変える。

## hook の変更案を試す

`/harness-ja:harness-review` は、hook や `.claude/harness.json` の変更案を過去の会話の記録で試す。
`replay.sh` は会話の記録を読み、記録の中のツール呼び出しごとに PreToolUse の hook を、
Stop の点ごとに Stop の hook を流し直す。ラベルを付けると、止めるべき場面と止めてはいけない場面を
件数で比較できる。

```bash
bash "${CLAUDE_PLUGIN_ROOT}/skills/harness-review/replay.sh" \
  --config .claude/harness.json --labels labels.tsv transcript.jsonl
```

## テスト

リポジトリの直下から実行する。

```bash
bash plugins/harness-ja/tests/run.sh
```

`project-hooks-relay.sh` の詳細テストは、`tests/run.sh` の末尾から
`tests/project-hooks-relay.test.sh` として実行される。

## 限界

- hook は会話の記録 (`transcript_path`) に残る Read と依頼者の入力を見る。記録が無い環境では、
  必読の確認ができないため止めるか警告するかを `requireReading.onMissingTranscript` で選ぶ
- Bash の判定は文字列の形で行う。変数展開、`cd` 後の相対パス、スクリプト内部の書き込みは、
  対象のパスがコマンド文字列に出ないと止められない
- `send-gate.sh` は MCP ツール名で判定する。`sendGate.extraTools[]` に無い送信ツールは止められない

## ライセンス

Apache License 2.0。`LICENSE` を参照。
