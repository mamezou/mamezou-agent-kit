#!/bin/bash
# harness-ja の hook 合成テスト。
# 一時ディレクトリへ合成の会話履歴 JSONL / hook 入力 / 設定ファイルを作り、9 本の hook を
# 期待値つきで実行する。過去の記録で hook を流す skills/harness-review/replay.sh も、合成の
# 記録で確かめる。project-hooks-relay.sh は tests/project-hooks-relay.test.sh で別に確かめる。
# 末尾に PASS / FAIL 件数を出し、FAIL が 1 件でもあれば exit 1。
#
# 使い方: bash tests/run.sh   (リポジトリ内のどのディレクトリからでも実行できる)
# 必要なコマンド:
#   jq      必須 (hook 本体が使う)

set -euo pipefail

SCRIPT_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
ROOT=$(cd "$SCRIPT_DIR/.." && pwd)
H="$ROOT/hooks"
EX="$ROOT/examples/harness.json"

if ! command -v jq >/dev/null 2>&1; then
  echo "jq が見つかりません。jq を入れてから再実行してください。" >&2
  exit 1
fi
for f in cloud-change-check.sh draft-bash-write-check.sh draft-precheck.sh harness-change-check.sh no-inline-powershell.sh \
         require-reading.sh sdd-commit-check.sh send-gate.sh tool-result-check.sh; do
  if [[ ! -f "$H/$f" ]]; then
    echo "hook が見つかりません: $H/$f" >&2
    exit 1
  fi
done
if [[ ! -f "$EX" ]]; then
  echo "サンプル設定が見つかりません: $EX" >&2
  exit 1
fi
RP="$ROOT/skills/harness-review/replay.sh"
if [[ ! -f "$RP" ]]; then
  echo "再生の道具が見つかりません: $RP" >&2
  exit 1
fi

# ---------------------------------------------------------------------------
# 作業領域 (終了時に削除)
# ---------------------------------------------------------------------------
W=$(mktemp -d)
if [[ -z "$W" || ! -d "$W" ]]; then
  echo "一時ディレクトリを作れません (mktemp -d が失敗しました)。" >&2
  exit 1
fi
trap 'rm -rf "$W"' EXIT

PROJ="$W/proj"
NOCONF="$W/noconf"
CPD="$W/cpd"
TR="$W/tr"
IN="$W/in"
ALT="$W/alt"
mkdir -p "$PROJ/.claude" "$PROJ/docs/drafts" "$PROJ/docs/logs" "$PROJ/docs/runbooks" \
         "$NOCONF" "$CPD" "$TR" "$IN" "$ALT/docs/logs"

CFG="$PROJ/.claude/harness.json"
NOCFG="$NOCONF/none.json"                       # 存在しないパス
BROKEN="$W/broken.json"
LOG="$PROJ/.claude/harness-detections.log"
CPD_LOG="$CPD/.claude/harness-detections.log"
WORKLOG="$PROJ/docs/logs/work-log-YYYYMMDD.md"
ALT_WORKLOG="$ALT/docs/logs/work-log-YYYYMMDD.md"
RUNBOOK="$PROJ/docs/runbooks/rg.md"

# ---------------------------------------------------------------------------
# 設定ファイル
# ---------------------------------------------------------------------------
cat > "$CFG" <<'JSON'
{
  "version": 1,
  "principal": "依頼者",
  "harnessChange": {
    "enabled": true,
    "token": "[harness-go]",
    "excludePatterns": [".claude/projects/"]
  },
  "cloudChange": {
    "enabled": true,
    "projects": [
      {
        "name": "project-a",
        "clis": ["az"],
        "runbookPattern": "(docs/runbooks/.*\\.md|runbook.*\\.md)",
        "runbookHint": "docs/runbooks/*.md",
        "guideRef": "手順書の運用"
      },
      {
        "name": "project-b",
        "clis": ["aws", "cdk"],
        "cwdMatch": "project-b",
        "runbookPattern": "(docs/runbooks/.*\\.md|runbook.*\\.md)",
        "runbookHint": "docs/runbooks/ 配下の .md",
        "guideRef": "手順書の運用"
      }
    ]
  },
  "draftPrecheck": {
    "enabled": true,
    "targets": ["*/docs/drafts/*-draft.md", "*/docs/drafts/*-draft.txt"],
    "excludePatterns": ["-internal-", "_internal", "/archive/"],
    "bannedTerms": ["横串"],
    "honorific": { "name": "取引先", "suffix": "様" },
    "toolRules": [
      { "tool": "__create_draft$", "hint": "下書きの本文" },
      { "tool": "__send_message$", "fields": ["subject", "body"], "requiredFields": ["body"] }
    ]
  },
  "requireReading": {
    "enabled": true,
    "rules": [
      {
        "target": "*/proj/TODO.md",
        "requiredReadPattern": "(^|/)proj/TODO\\.md$",
        "hint": "TODO.md"
      },
      {
        "target": "*/docs/logs/*.md",
        "mode": "logs",
        "requiredReadPattern": "(^|/)docs/logs/.*\\.md$",
        "hint": "docs/logs/"
      }
    ],
    "toolRules": [
      {
        "tool": "__create_draft$",
        "requiredTool": "__read_thread$",
        "sameInput": { "room_id": "room_id", "reply_to": "thread_id" },
        "hint": "送付先のスレッド"
      }
    ]
  },
  "toolResultCheck": {
    "enabled": true,
    "rules": [
      {
        "tool": "__create_draft$",
        "successPattern": "\"created_id\":\\s*\"X[0-9A-Z]+\"",
        "hint": "下書きの ID"
      }
    ]
  },
  "noInlinePowershell": {
    "enabled": true,
    "scriptDirHint": "scripts/{category}/*.ps1"
  }
}
JSON

printf '{ "harnessChange": \n' > "$BROKEN"      # JSON として読めない設定

jq '.noInlinePowershell.enabled=false' "$CFG" > "$PROJ/.claude/harness-psoff.json"
jq '.noInlinePowershell.cwdMatch="project-a"' "$CFG" > "$PROJ/.claude/harness-pscwd.json"
jq '.harnessChange.enabled=false'      "$CFG" > "$PROJ/.claude/harness-hgoff.json"
jq '.draftPrecheck.checks={"internalPaths":false}' "$CFG" > "$PROJ/.claude/harness-dpoff.json"
jq '.toolResultCheck.enabled=false'    "$CFG" > "$PROJ/.claude/harness-tcoff.json"
jq '.requireReading.enabled=false'     "$CFG" > "$PROJ/.claude/harness-rroff.json"
# 2 つ目の規則: スレッドの指定が無い下書きには、部屋の読み取りを求める
jq '.requireReading.toolRules += [{"tool":"__create_draft$","requiredTool":"__read_room$","sameInput":{"room_id":"room_id"},"hint":"送付先の部屋"}]' \
  "$CFG" > "$PROJ/.claude/harness-tl2.json"
# 先頭に、requiredTool / successPattern の無い規則を置く (飛ばして次の規則を使う)
jq '.requireReading.toolRules = [{"tool":"__create_draft$","hint":"書きかけの規則"}] + .requireReading.toolRules
    | .toolResultCheck.rules = [{"tool":"__create_draft$","hint":"書きかけの規則"}] + .toolResultCheck.rules' \
  "$CFG" > "$PROJ/.claude/harness-tlskip.json"
jq '.requireReading.toolRules[0].requiredTool="("' "$CFG" > "$PROJ/.claude/harness-tlbadre.json"
jq '.requireReading.rules = [.requireReading.rules[0]] + [{"target":"*/proj/TODO.md","requiredReadPattern":"(^|/)proj/OPERATIONS\\.md$","hint":"OPERATIONS.md"}] + [.requireReading.rules[1]]' \
  "$CFG" > "$PROJ/.claude/harness-rrmulti.json"
RROFF="$PROJ/.claude/harness-rroff.json"
TL2="$PROJ/.claude/harness-tl2.json"
TLSKIP="$PROJ/.claude/harness-tlskip.json"
TLBADRE="$PROJ/.claude/harness-tlbadre.json"
RRMULTI="$PROJ/.claude/harness-rrmulti.json"
DPOFF="$PROJ/.claude/harness-dpoff.json"
touch "$PROJ/TODO.md" "$RUNBOOK" "$PROJ/OPERATIONS.md"

# ---------------------------------------------------------------------------
# 合成の会話履歴 (JSONL)
# ---------------------------------------------------------------------------
mk_user()    { jq -cn --arg t "$1" '{type:"user",message:{role:"user",content:$t}}'; }
mk_asst()    { jq -cn --arg t "$1" '{type:"assistant",message:{role:"assistant",content:[{type:"text",text:$t}]}}'; }
mk_read()    { jq -cn --arg p "$1" '{type:"assistant",message:{role:"assistant",content:[{type:"tool_use",name:"Read",input:{file_path:$p}}]}}'; }
mk_write()   { jq -cn --arg p "$1" '{type:"assistant",message:{role:"assistant",content:[{type:"tool_use",name:"Write",input:{file_path:$p}}]}}'; }
mk_toolres() { printf '{"type":"user","message":{"role":"user","content":[{"type":"tool_result","tool_use_id":"t1","content":"ok"}]}}\n'; }
# ツール呼び出しと、呼び出しの ID に対応する結果 (第 2 引数 true でエラーの結果)
mk_tool()    { jq -cn --arg id "$1" --arg n "$2" --argjson in "$3" '{type:"assistant",message:{role:"assistant",content:[{type:"tool_use",id:$id,name:$n,input:$in}]}}'; }
mk_toolres_id() { jq -cn --arg id "$1" --argjson err "${2:-false}" '{type:"user",message:{role:"user",content:[{type:"tool_result",tool_use_id:$id,is_error:$err,content:"ok"}]}}'; }
# hook のフィードバック等、依頼者が書いていない user 行
mk_user_meta() { jq -cn --arg t "$1" '{type:"user",isMeta:true,message:{role:"user",content:$t}}'; }
# キーの後ろに空白のある JSON (jq -c では作れないため直接組み立てる)
mk_user_spaced() { printf '{"type": "user", "uuid": "%s", "message": {"role": "user", "content": "%s"}}\n' "$2" "$1"; }
mk_asst_spaced() {
  local t
  t=$(printf '%s' "$1" | jq -Rs .)
  printf '{"type": "assistant", "message": {"role": "assistant", "content": [{"type": "text", "text": %s}]}}\n' "$t"
}

# harness-change-check 用 (ツール結果行を挟む)
{ mk_user "hook を直して"; mk_toolres; } > "$TR/hg-nogo.jsonl"
{ mk_user "$(printf 'hook を直して\n[harness-go]')"; mk_toolres; } > "$TR/hg-go.jsonl"
{ mk_user "[harness-go] とは何ですか"; mk_toolres; } > "$TR/hg-inline.jsonl"

# 入力元 (origin) つきの user 行と、リモートから送った入力の包み。id・時刻・本文はダミー
mk_user_origin() { jq -cn --arg t "$1" --argjson o "$2" '{type:"user",origin:$o,message:{role:"user",content:$t}}'; }
O_HUMAN='{"kind":"human"}'
O_NOTIFY='{"kind":"task-notification"}'
O_RELAY='{"kind":"task-notification","subkind":"projects-relay"}'
wake() { # wake <message 要素の行 (複数可)>
  printf '<wake reason="mention" current-time="2026-01-01T00:00:00Z">\n  <project id="chan_DUMMY" type="project">\n    <thread ts="cmsg_DUMMY0">\n%s\n    </thread>\n  </project>\n</wake>' "$1"
}
W_ATTR='author-id="user_DUMMY" id="cmsg_DUMMY1" sent-at="2026-01-01T00:00:00Z" mention="true"'
NOTE_TEXT=$(printf '<task-notification>\n<task-id>task_DUMMY</task-id>\n<status>completed</status>\n<summary>ダミーの完了通知</summary>\n</task-notification>')
RELAY_GO=$(printf '<relay from="coordinator" session="session_DUMMY" current-time="2026-01-01T00:00:00Z">\n  The note below was written by the coordinator session, a Claude session, not by your user.\n  <note>\nダミーのメモ\n[harness-go]\n  </note>\n</relay>')
# (a) 包みの中の依頼者の発言が [harness-go] だけ (タグと同じ行)
{ mk_user_origin "hook を直して" "$O_HUMAN"; mk_asst "変更の一覧です。"
  mk_user_origin "$(wake "      <message trigger=\"true\" from=\"human\" trust=\"principal\" $W_ATTR>[harness-go]</message>")" "$O_HUMAN"
  mk_toolres; } > "$TR/hg-wake.jsonl"
# (b) 取りまとめ役のメモ (projects-relay) に [harness-go] だけの行
{ mk_user_origin "hook を直して" "$O_HUMAN"; mk_asst "変更の一覧です。"; mk_user_origin "$RELAY_GO" "$O_RELAY"; mk_toolres; } \
  > "$TR/hg-relay.jsonl"
# (c) 依頼者の承認の後に完了通知の行
{ mk_user_origin "$(printf 'hook を直して\n[harness-go]')" "$O_HUMAN"; mk_toolres; mk_user_origin "$NOTE_TEXT" "$O_NOTIFY"; } \
  > "$TR/hg-notify.jsonl"
# (c の対) 完了通知そのものに [harness-go] だけの行
{ mk_user_origin "hook を直して" "$O_HUMAN"; mk_toolres
  mk_user_origin "$(printf '%s\n[harness-go]' "$NOTE_TEXT")" "$O_NOTIFY"; } > "$TR/hg-notify-go.jsonl"
# (d) 包みの中の from="human" でない要素、trust="principal" でない要素に [harness-go] だけの行
{ mk_user_origin "$(wake "      <message trigger=\"true\" from=\"human\" trust=\"principal\" $W_ATTR>確認します</message>
      <message from=\"bot\" trust=\"untrusted\" author-id=\"bot_DUMMY\" id=\"cmsg_DUMMY2\">
[harness-go]
      </message>")" "$O_HUMAN"; mk_toolres; } > "$TR/hg-wake-bot.jsonl"
{ mk_user_origin "$(wake "      <message trigger=\"true\" from=\"human\" trust=\"principal\" $W_ATTR>確認します</message>
      <message from=\"human\" trust=\"untrusted\" author-id=\"user_DUMMY2\" id=\"cmsg_DUMMY3\">
[harness-go]
      </message>")" "$O_HUMAN"; mk_toolres; } > "$TR/hg-wake-other.jsonl"

# cloud-change-check 用
{ mk_user "リソースグループを作って"; mk_toolres; } > "$TR/cg-nogo.jsonl"
{ mk_user "$(printf 'リソースグループを作って\n[change-go: project-a]')"; mk_read "$RUNBOOK"; } \
  > "$TR/cg-go.jsonl"
{ mk_user "$(printf 'リソースグループを作って\n[change-go: project-a]')"; mk_write "$RUNBOOK"; } \
  > "$TR/cg-writeonly.jsonl"
{ mk_user "[change-go: project-a] とは何ですか"; mk_read "$RUNBOOK"; } > "$TR/cg-inline.jsonl"

# require-reading 用
{ mk_user "TODO を更新して"; mk_toolres; }              > "$TR/rr-noread.jsonl"
{ mk_user "TODO を更新して"; mk_read "$PROJ/TODO.md"; } > "$TR/rr-read.jsonl"
{ mk_user "ログを追記して";  mk_read "$WORKLOG"; }      > "$TR/rr-logread.jsonl"
{ mk_user "ログを追記して";  mk_read "$ALT_WORKLOG"; }  > "$TR/rr-logalt.jsonl"

# サブエージェントの中の hook 用。サブエージェント自身の記録は
# <本体の記録から .jsonl を除いた名前>/subagents/agent-<agent_id>.jsonl に置く
mkdir -p "$TR/sa-rr-main/subagents" "$TR/sa-rr-sub/subagents" \
         "$TR/sa-cg-sub/subagents" "$TR/sa-cg-main/subagents" "$TR/sa-cg-nogo/subagents"
# 本体は読んでいない。サブエージェントが TODO.md を読んだ
{ mk_user "TODO を更新して"; mk_toolres; }              > "$TR/sa-rr-sub.jsonl"
{ mk_user "TODO を更新して"; mk_read "$PROJ/TODO.md"; } > "$TR/sa-rr-sub/subagents/agent-sa1.jsonl"
# 本体が TODO.md を読んだ。サブエージェントは読んでいない
{ mk_user "TODO を更新して"; mk_read "$PROJ/TODO.md"; } > "$TR/sa-rr-main.jsonl"
{ mk_user "TODO を更新して"; mk_toolres; }              > "$TR/sa-rr-main/subagents/agent-sa2.jsonl"
# 本体の最後の入力に承認の文字列。手順書はサブエージェントだけが読んだ
{ mk_user "$(printf 'リソースグループを作って\n[change-go: project-a]')"; mk_toolres; } > "$TR/sa-cg-sub.jsonl"
{ mk_user "リソースグループを作って"; mk_read "$RUNBOOK"; } > "$TR/sa-cg-sub/subagents/agent-sc1.jsonl"
# 本体の最後の入力に承認の文字列。手順書は本体だけが読んだ
{ mk_user "$(printf 'リソースグループを作って\n[change-go: project-a]')"; mk_read "$RUNBOOK"; } > "$TR/sa-cg-main.jsonl"
{ mk_user "リソースグループを作って"; mk_toolres; } > "$TR/sa-cg-main/subagents/agent-sc2.jsonl"
# 承認の文字列なし。手順書はサブエージェントが読んだ
{ mk_user "リソースグループを作って"; mk_toolres; } > "$TR/sa-cg-nogo.jsonl"
{ mk_user "リソースグループを作って"; mk_read "$RUNBOOK"; } > "$TR/sa-cg-nogo/subagents/agent-sc3.jsonl"

# require-reading のツールの規則用 (下書きのツールの前に、同じスレッドの読み取りを求める)
TL_READ='{"room_id":"R1","thread_id":"111.222"}'
TL_OTHER='{"room_id":"R1","thread_id":"999.000"}'
{ mk_user "下書きを作って"; mk_toolres; } > "$TR/tl-noread.jsonl"
{ mk_user "下書きを作って"; mk_tool r1 mcp__chat__read_thread "$TL_READ";  mk_toolres_id r1; }      > "$TR/tl-read.jsonl"
{ mk_user "下書きを作って"; mk_tool r1 mcp__chat__read_thread "$TL_OTHER"; mk_toolres_id r1; }      > "$TR/tl-other.jsonl"
{ mk_user "下書きを作って"; mk_tool r1 mcp__chat__read_thread "$TL_READ"; }                         > "$TR/tl-noresult.jsonl"
{ mk_user "下書きを作って"; mk_tool r1 mcp__chat__read_thread "$TL_READ";  mk_toolres_id r1 true; } > "$TR/tl-error.jsonl"
{ mk_user "スレッドを読んで"; mk_tool r1 mcp__chat__read_thread "$TL_READ"; mk_toolres_id r1
  mk_asst "スレッドを読んだ。"; mk_user "下書きを作って"; } > "$TR/tl-stale.jsonl"
{ mk_user "$(printf '下書きを作って\n[hook-bypass: resource-reading]')"; mk_toolres; } > "$TR/tl-bypass.jsonl"
# 読み取りの後に hook のフィードバック行 (isMeta) が入っても、読み取りは数える
{ mk_user "下書きを作って"; mk_tool r1 mcp__chat__read_thread "$TL_READ"; mk_toolres_id r1
  mk_user_meta "Stop hook feedback: 応答を作り直してください"; } > "$TR/tl-meta.jsonl"
# 読み取りの後に完了通知の行 (origin が task-notification) が入っても、読み取りは数える
{ mk_user_origin "下書きを作って" "$O_HUMAN"; mk_tool r1 mcp__chat__read_thread "$TL_READ"; mk_toolres_id r1
  mk_user_origin "$NOTE_TEXT" "$O_NOTIFY"; } > "$TR/tl-notify.jsonl"

# no-inline-powershell 用 (6 行の powershell ブロック)
ps_text=$(printf '確認スクリプトです。\n```powershell\n$a = 1\n$b = 2\n$c = 3\n$d = 4\n$e = 5\n$f = 6\n```\n')
{ mk_user "確認方法を教えて"; mk_asst "$ps_text"; } > "$TR/ps-block.jsonl"
{ mk_user "確認方法を教えて"; mk_asst "確認しました。"; } > "$TR/ps-none.jsonl"
{ mk_user_spaced "確認方法を教えて" "u-ps"; mk_asst_spaced "$ps_text"; } > "$TR/ps-spaced.jsonl"

# replay.sh 用 (セッション ID・時刻・cwd つきの記録。判定に行番号を使うため並びを変えない)
#   1 依頼者の入力 / 2 TODO.md を読まずに Edit (止まる) / 3 結果 / 4 Read / 5 結果 /
#   6 Read の後の Edit (通る) / 7 結果 / 8 PowerShell のインライン提示 (Stop で止まる) /
#   9 Stop hook の差し戻し (isMeta) / 10 作り直した応答 (stop_hook_active=true で通る) /
#   11 依頼者の入力 / 12 az の変更系 (止まる) / 13 結果 / 14 応答 (通る)
rp_user() { jq -cn --arg t "$1" --arg u "$2" --arg ts "$3" --arg cwd "$PROJ" \
  '{type:"user",uuid:$u,timestamp:$ts,sessionId:"s-rp",cwd:$cwd,message:{role:"user",content:$t}}'; }
rp_asst() { jq -cn --arg t "$1" --arg ts "$2" --arg cwd "$PROJ" \
  '{type:"assistant",timestamp:$ts,sessionId:"s-rp",cwd:$cwd,message:{role:"assistant",content:[{type:"text",text:$t}]}}'; }
rp_tool() { jq -cn --arg id "$1" --arg n "$2" --argjson in "$3" --arg ts "$4" --arg cwd "$PROJ" \
  '{type:"assistant",timestamp:$ts,sessionId:"s-rp",cwd:$cwd,message:{role:"assistant",content:[{type:"tool_use",id:$id,name:$n,input:$in}]}}'; }
rp_res() { jq -cn --arg id "$1" \
  '{type:"user",sessionId:"s-rp",message:{role:"user",content:[{type:"tool_result",tool_use_id:$id,content:"ok"}]}}'; }
rp_edit=$(jq -cn --arg p "$PROJ/TODO.md" '{file_path:$p,old_string:"a",new_string:"b"}')
rp_read=$(jq -cn --arg p "$PROJ/TODO.md" '{file_path:$p}')
{ rp_user "TODO を更新して" u-rp1 2026-01-01T00:00:01Z
  rp_tool e1 Edit "$rp_edit" 2026-01-01T00:00:02Z
  rp_res e1
  rp_tool r1 Read "$rp_read" 2026-01-01T00:00:04Z
  rp_res r1
  rp_tool e2 Edit "$rp_edit" 2026-01-01T00:00:06Z
  rp_res e2
  rp_asst "$ps_text" 2026-01-01T00:00:08Z
  jq -cn '{type:"user",isMeta:true,sessionId:"s-rp",message:{role:"user",content:"Stop hook feedback:\n[インライン PowerShell]"}}'
  rp_asst "検知を追加し、テストを実行した。" 2026-01-01T00:00:10Z
  rp_user "リソースグループを作って" u-rp2 2026-01-01T00:00:11Z
  rp_tool b1 Bash '{"command":"az group create --name rg-test --location japaneast"}' 2026-01-01T00:00:12Z
  rp_res b1
  rp_asst "変更系のコマンドは止まった。" 2026-01-01T00:00:14Z
} > "$TR/s-rp.jsonl"
# サブエージェントの記録 (isSidechain:true)。TODO.md を読まずに 2 行目で Edit して終わる
{ jq -cn '{type:"user",isSidechain:true,sessionId:"s-rp",message:{role:"user",content:"TODO を直して"}}'
  jq -cn --argjson in "$rp_edit" --arg cwd "$PROJ" \
    '{type:"assistant",isSidechain:true,timestamp:"2026-01-01T00:01:02Z",sessionId:"s-rp",cwd:$cwd,message:{role:"assistant",content:[{type:"tool_use",id:"x1",name:"Edit",input:$in}]}}'
  jq -cn '{type:"user",isSidechain:true,sessionId:"s-rp",message:{role:"user",content:[{type:"tool_result",tool_use_id:"x1",content:"ok"}]}}'
  jq -cn --arg cwd "$PROJ" \
    '{type:"assistant",isSidechain:true,timestamp:"2026-01-01T00:01:04Z",sessionId:"s-rp",cwd:$cwd,message:{role:"assistant",content:[{type:"text",text:"以後注意します。"}]}}'
} > "$TR/agent-rp1.jsonl"
# Stop の hook の実行の記録 (stop_hook_summary) がある記録。この行の直前だけを Stop の点にする
#   1 入力 / 2 応答 / 3 実行の記録 / 4 他のセッションからのメッセージ (isMeta) /
#   5 PowerShell のインライン提示 (止まる) / 6 実行の記録 / 7 他のセッションからのメッセージ / 8 応答 /
#   9 実行の記録 / 10 入力 / 11 通常の応答 (実行の記録が無いため流さない) / 12 入力 /
#   13 応答 / 14 実行の記録
rp2_user() { jq -cn --arg t "$1" --arg u "$2" \
  '{type:"user",uuid:$u,sessionId:"s-rp2",message:{role:"user",content:$t}}'; }
rp2_meta() { jq -cn '{type:"user",isMeta:true,sessionId:"s-rp2",message:{role:"user",content:"Another Claude session sent a message: 引き継ぎ"}}'; }
rp2_asst() { jq -cn --arg t "$1" --arg ts "$2" --arg cwd "$PROJ" \
  '{type:"assistant",timestamp:$ts,sessionId:"s-rp2",cwd:$cwd,message:{role:"assistant",content:[{type:"text",text:$t}]}}'; }
rp2_sum() { jq -cn '{type:"system",subtype:"stop_hook_summary",sessionId:"s-rp2"}'; }
{ rp2_user "状況を教えて" u-s1; rp2_asst "確認した。" 2026-01-02T00:00:02Z; rp2_sum
  rp2_meta; rp2_asst "$ps_text" 2026-01-02T00:00:05Z; rp2_sum
  rp2_meta; rp2_asst "確認した。" 2026-01-02T00:00:08Z; rp2_sum
  rp2_user "続けて" u-s2; rp2_asst "確認した。" 2026-01-02T00:00:11Z
  rp2_user "どうぞ" u-s3; rp2_asst "検知を追加した。" 2026-01-02T00:00:13Z; rp2_sum
} > "$TR/s-rp2.jsonl"
# 人が付けた正誤のラベル (session_id / 時刻か行 / expected / メモ)
printf '%s\n' \
  $'# session_id\t時刻か行\texpected\tメモ' \
  $'s-rp\t2\tblock\t読まずに編集' \
  $'s-rp\t6\tblock\t読んだ後の編集' \
  $'s-rp\t2026-01-01T00:00:08Z\tpass\tPowerShell のインライン提示' \
  $'s-rp\t10\tpass\t作り直した応答' \
  $'agent-rp1\t2\tblock\tサブエージェントの編集' \
  $'s-rp\t99\tpass\t記録に無い行' > "$W/rp-labels.tsv"
# ---------------------------------------------------------------------------
# hook 入力 JSON
# ---------------------------------------------------------------------------
stop_input() { # stop_input <transcript> <cwd> <stop_hook_active> [session_id]
  jq -cn --arg tr "$1" --arg cwd "$2" --argjson active "$3" --arg sid "${4:-}" \
    '{stop_hook_active:$active,transcript_path:$tr,cwd:$cwd}
     + (if $sid == "" then {} else {session_id:$sid} end)'
}
bash_input() { # bash_input <transcript> <cwd> <command>
  jq -cn --arg tr "$1" --arg cwd "$2" --arg c "$3" \
    '{tool_name:"Bash",tool_input:{command:$c},transcript_path:$tr,cwd:$cwd}'
}
write_input() { # write_input <transcript> <cwd> <file_path> <content>
  jq -cn --arg tr "$1" --arg cwd "$2" --arg p "$3" --arg c "$4" \
    '{tool_name:"Write",tool_input:{file_path:$p,content:$c},transcript_path:$tr,cwd:$cwd}'
}
edit_input() { # edit_input <transcript> <cwd> <file_path> <new_string>
  jq -cn --arg tr "$1" --arg cwd "$2" --arg p "$3" --arg n "$4" \
    '{tool_name:"Edit",tool_input:{file_path:$p,old_string:"a",new_string:$n},transcript_path:$tr,cwd:$cwd}'
}

mcp_input() { # mcp_input <transcript> <cwd> <tool_name> <tool_input の JSON>
  jq -cn --arg tr "$1" --arg cwd "$2" --arg n "$3" --argjson in "$4" \
    '{tool_name:$n,tool_input:$in,transcript_path:$tr,cwd:$cwd}'
}
post_input() { # post_input <cwd> <tool_name> <tool_response の JSON>
  jq -cn --arg cwd "$1" --arg n "$2" --argjson res "$3" \
    '{hook_event_name:"PostToolUse",tool_name:$n,tool_input:{},tool_response:$res,cwd:$cwd}'
}

# harness-change-check
write_input "$TR/hg-nogo.jsonl"   "$PROJ"   "$PROJ/.claude/rules/x.md"            "本文" > "$IN/hg-write.json"
write_input "$TR/hg-go.jsonl"     "$PROJ"   "$PROJ/.claude/rules/x.md"            "本文" > "$IN/hg-go.json"
write_input "$TR/hg-inline.jsonl" "$PROJ"   "$PROJ/.claude/rules/x.md"            "本文" > "$IN/hg-inline.json"
write_input "$TR/hg-nogo.jsonl"   "$PROJ"   "$PROJ/.claude/projects/p/state.json" "{}"   > "$IN/hg-proj.json"
write_input "$TR/hg-nogo.jsonl"   "$PROJ"   "$NOCONF/.claude/harness.json"        "{}"   > "$IN/hg-initcfg.json"
write_input "$TR/hg-nogo.jsonl"   "$PROJ"   "$CFG"                                "{}"   > "$IN/hg-existcfg.json"
write_input "$TR/hg-nogo.jsonl"   "$NOCONF" "$NOCONF/.claude/rules/x.md"          "本文" > "$IN/hg-noconf.json"
bash_input  "$TR/hg-nogo.jsonl" "$PROJ" "echo x > $PROJ/.claude/settings.json"  > "$IN/hg-bash.json"
bash_input  "$TR/hg-nogo.jsonl" "$PROJ" "cp $PROJ/.claude/hooks/x.sh /tmp/"     > "$IN/hg-read.json"
bash_input  "$TR/hg-nogo.jsonl" "$PROJ" 'mkdir -p .claude/rules'                > "$IN/hg-mkdir.json"
bash_input  "$TR/hg-nogo.jsonl" "$PROJ" \
  'cp -n "${CLAUDE_PLUGIN_ROOT}"/examples/harness.json .claude/harness.json'    > "$IN/hg-initcp.json"
for n in wake relay notify notify-go wake-bot wake-other; do
  write_input "$TR/hg-$n.jsonl" "$PROJ" "$PROJ/.claude/rules/x.md" "本文" > "$IN/hg-$n.json"
done

# cloud-change-check
cg_change="az group create --name rg-test --location japaneast"
bash_input "$TR/cg-nogo.jsonl"      "$PROJ"        "$cg_change"                            > "$IN/cg-create.json"
bash_input "$TR/cg-nogo.jsonl"      "$PROJ"        "az group list"                         > "$IN/cg-list.json"
bash_input "$TR/cg-go.jsonl"        "$PROJ"        "$cg_change"                            > "$IN/cg-go.json"
bash_input "$TR/cg-writeonly.jsonl" "$PROJ"        "$cg_change"                            > "$IN/cg-writeonly.json"
bash_input "$TR/cg-inline.jsonl"    "$PROJ"        "$cg_change"                            > "$IN/cg-inline.json"
bash_input "$TR/cg-nogo.jsonl"      "$NOCONF"      "$cg_change"                            > "$IN/cg-noconf.json"
bash_input "$TR/cg-nogo.jsonl"      "/w/project-a" "$cg_change"                            > "$IN/cg-example.json"
bash_input "$TR/cg-nogo.jsonl"      "/w/project-b" "npx cdk deploy MyStack"                > "$IN/cg-cdk.json"
bash_input "$TR/cg-nogo.jsonl"      "/w/project-b" "cdk watch MyStack"                     > "$IN/cg-cdkwatch.json"
bash_input "$TR/cg-nogo.jsonl"      "/w/project-b" "aws s3 sync ./site s3://bucket --delete" > "$IN/cg-s3sync.json"
bash_input "$TR/cg-nogo.jsonl"      "/w/project-b" "aws cloudformation deploy --template-file t.yml --stack-name s" \
  > "$IN/cg-cfndeploy.json"
bash_input "$TR/cg-nogo.jsonl"      "/w/project-b" "aws lambda invoke --function-name f out.json" > "$IN/cg-invoke.json"
bash_input "$TR/cg-nogo.jsonl"      "/w/other"     "aws s3api delete-bucket --bucket b"     > "$IN/cg-nomatch.json"
bash_input "$TR/cg-nogo.jsonl"      "/w/project-a-old" "$cg_change"                        > "$IN/cg-suffix.json"
bash_input "$TR/cg-nogo.jsonl"      "$PROJ"        "az account set --subscription foo"     > "$IN/cg-acct.json"
bash_input "$TR/cg-nogo.jsonl"      "$PROJ"        "az group show --name rg --query set"   > "$IN/cg-query.json"
bash_input "$TR/cg-nogo.jsonl"      "$PROJ"        "echo az group create --name demo"      > "$IN/cg-echo.json"

# draft-precheck
DRAFT="$PROJ/docs/drafts/report-draft.md"
DRAFT_EXCL="$PROJ/docs/drafts/report-internal-draft.md"
DRAFT_OUT="$PROJ/docs/other/report-draft.md"
dp_abs_body=$(printf 'ご確認ください。\n資料は /var/data/report にあります。\n')
dp_clean_body=$(printf 'ご確認ください。\n本日の打ち合わせの件、承知しました。\n')
dp_hon_body=$(printf '# 取引先 ご報告\n横串で確認します。\n')
dp_url_body=$(printf 'ご確認ください。\n手順は https://example.com/docs/setup をご覧ください。\n')
write_input "$TR/rr-noread.jsonl" "$PROJ"   "$DRAFT"      "$dp_abs_body"                  > "$IN/dp-abs.json"
write_input "$TR/rr-noread.jsonl" "$PROJ"   "$DRAFT_EXCL" "$dp_abs_body"                  > "$IN/dp-excl.json"
write_input "$TR/rr-noread.jsonl" "$PROJ"   "$DRAFT"      "$dp_clean_body"                > "$IN/dp-clean.json"
write_input "$TR/rr-noread.jsonl" "$PROJ"   "$DRAFT"      "$dp_url_body"                  > "$IN/dp-url.json"
edit_input  "$TR/rr-noread.jsonl" "$PROJ"   "$DRAFT"      "$dp_hon_body"                  > "$IN/dp-hon.json"
write_input "$TR/rr-noread.jsonl" "$PROJ"   "$DRAFT_OUT"  "資料は /var/data にあります。" > "$IN/dp-nontarget.json"
write_input "$TR/rr-noread.jsonl" "$NOCONF" "$DRAFT"      "資料は /var/data にあります。" > "$IN/dp-noconf.json"

# draft-precheck (MCP ツールの本文)
{ mk_user "$(printf '下書きを作って\n[hook-bypass: draft-precheck]')"; mk_toolres; } > "$TR/dp-bypass.jsonl"
jq '.draftPrecheck.targets=[]' "$CFG" > "$PROJ/.claude/harness-dptoolonly.json"
jq '.draftPrecheck.toolRules[0].tool="("' "$CFG" > "$PROJ/.claude/harness-dpbadre.json"
DPTOOLONLY="$PROJ/.claude/harness-dptoolonly.json"
DPBADRE="$PROJ/.claude/harness-dpbadre.json"
mcp_input "$TR/rr-noread.jsonl" "$PROJ" mcp__chat__create_draft \
  '{"subject":"ご連絡","body":"資料は /var/data/report にあります。"}'    > "$IN/dm-abs.json"
mcp_input "$TR/rr-noread.jsonl" "$PROJ" mcp__chat__create_draft \
  '{"subject":"横串の件","body":"ご確認ください。"}'                      > "$IN/dm-term.json"
mcp_input "$TR/rr-noread.jsonl" "$PROJ" mcp__chat__create_draft \
  '{"subject":"ご連絡","body":"本日の打ち合わせの件、承知しました。"}'    > "$IN/dm-clean.json"
mcp_input "$TR/rr-noread.jsonl" "$PROJ" mcp__chat__create_draft \
  '{"subject":"ご連絡","body":"ご確認ください。","htmlBody":"<p>/var/data/report</p>"}' > "$IN/dm-html.json"
mcp_input "$TR/rr-noread.jsonl" "$PROJ" mcp__chat__read_thread \
  '{"subject":"ご連絡","body":"資料は /var/data/report にあります。"}'    > "$IN/dm-nontarget.json"
mcp_input "$TR/rr-noread.jsonl" "$PROJ" mcp__chat__create_draft \
  '{"draftId":"D1"}'                                                       > "$IN/dm-nocontent-opt.json"
mcp_input "$TR/rr-noread.jsonl" "$PROJ" mcp__chat__send_message \
  '{"draftId":"D1"}'                                                       > "$IN/dm-nocontent-req.json"
mcp_input "$TR/dp-bypass.jsonl" "$PROJ" mcp__chat__create_draft \
  '{"subject":"ご連絡","body":"資料は /var/data/report にあります。"}'    > "$IN/dm-bypass.json"
mcp_input "$TR/rr-noread.jsonl" "$NOCONF" mcp__chat__create_draft \
  '{"subject":"ご連絡","body":"資料は /var/data/report にあります。"}'    > "$IN/dm-noconf.json"
# 異常な入力と設定 (どれも、検査を保証できない形なので 2 で止める)
mcp_input "$TR/rr-noread.jsonl" "$PROJ" mcp__chat__create_draft '["a"]'   > "$IN/dm-arr.json"
mcp_input "$TR/rr-noread.jsonl" "$PROJ" mcp__chat__create_draft '"a"'     > "$IN/dm-str.json"
mcp_input "$TR/rr-noread.jsonl" "$PROJ" mcp__chat__create_draft 'null'    > "$IN/dm-null.json"
mcp_input "$TR/rr-noread.jsonl" "$PROJ" mcp__chat__create_draft \
  '{"to":["a@example.com"],"htmlBody":"<p>資料は /var/data にあります。</p>"}' > "$IN/dm-htmlonly.json"
mcp_input "$TR/rr-noread.jsonl" "$PROJ" mcp__chat__post_message \
  '{"subject":"ご連絡","message":"資料は /var/data/report にあります。"}'  > "$IN/dm-custom-hit.json"
mcp_input "$TR/rr-noread.jsonl" "$PROJ" mcp__chat__post_message \
  '{"subject":"/var/data/report の件"}'                                    > "$IN/dm-custom-miss.json"
mcp_input "$TR/rr-noread.jsonl" "$PROJ" mcp__chat__create_draft_1 \
  '{"subject":"ご連絡","body":"資料は /var/data/report にあります。"}'    > "$IN/dm-digit.json"
jq '.draftPrecheck.toolRules[0].fields="body"'        "$CFG" > "$PROJ/.claude/harness-dpfstr.json"
jq '.draftPrecheck.toolRules[0].fields=[]'            "$CFG" > "$PROJ/.claude/harness-dpfempty.json"
jq '.draftPrecheck.toolRules[0].fields=["body",1]'    "$CFG" > "$PROJ/.claude/harness-dpfnum.json"
jq '.draftPrecheck.toolRules=[{"tool":"__post_message$","fields":["message"]}]' \
  "$CFG" > "$PROJ/.claude/harness-dpcustom.json"
jq '.draftPrecheck.toolRules[0].tool="create_draft_\\d$"' "$CFG" > "$PROJ/.claude/harness-dpdigit.json"
jq 'del(.draftPrecheck.toolRules)'                    "$CFG" > "$PROJ/.claude/harness-dpnokey.json"
jq '.draftPrecheck.toolRules[0].requiredFields=["body"]' "$CFG" > "$PROJ/.claude/harness-dpreq.json"
jq '.draftPrecheck.toolRules="oops"'                  "$CFG" > "$PROJ/.claude/harness-dpshape1.json"
jq '.draftPrecheck.toolRules=[1]'                     "$CFG" > "$PROJ/.claude/harness-dpshape2.json"
jq '.draftPrecheck.toolRules=[{"fields":["body"]}]'   "$CFG" > "$PROJ/.claude/harness-dpshape3.json"
jq '.draftPrecheck.toolRules[0].requiredFields="body"' "$CFG" > "$PROJ/.claude/harness-dpshape4.json"
DPSHAPE1="$PROJ/.claude/harness-dpshape1.json"
DPSHAPE2="$PROJ/.claude/harness-dpshape2.json"
DPSHAPE3="$PROJ/.claude/harness-dpshape3.json"
DPSHAPE4="$PROJ/.claude/harness-dpshape4.json"
mcp_input "$TR/rr-noread.jsonl" "$PROJ" mcp__chat__create_draft \
  '{"subject":"ご連絡","htmlBody":"<p>資料は /var/data にあります。</p>"}' > "$IN/dm-subj-html.json"
mcp_input "$TR/rr-noread.jsonl" "$PROJ" mcp__chat__create_draft \
  '{"subject":"ご連絡","body":"   "}'                                      > "$IN/dm-blank-body.json"
DPFSTR="$PROJ/.claude/harness-dpfstr.json"
DPFEMPTY="$PROJ/.claude/harness-dpfempty.json"
DPFNUM="$PROJ/.claude/harness-dpfnum.json"
DPCUSTOM="$PROJ/.claude/harness-dpcustom.json"
DPDIGIT="$PROJ/.claude/harness-dpdigit.json"
DPNOKEY="$PROJ/.claude/harness-dpnokey.json"
DPREQ="$PROJ/.claude/harness-dpreq.json"
jq -cn --arg tr "$TR/rr-noread.jsonl" --arg cwd "$PROJ" --arg p "$DRAFT" --arg n "資料は /var/data にあります。" \
  '{tool_name:"MultiEdit",tool_input:{file_path:$p,edits:[{old_string:"a",new_string:$n}]},transcript_path:$tr,cwd:$cwd}' \
  > "$IN/dm-multiedit.json"

# require-reading
edit_input  "$TR/rr-noread.jsonl"  "$PROJ"   "$PROJ/TODO.md"   "b"      > "$IN/rr-noread.json"
edit_input  "$TR/rr-read.jsonl"    "$PROJ"   "$PROJ/TODO.md"   "b"      > "$IN/rr-read.json"
edit_input  "$TR/rr-noread.jsonl"  "$NOCONF" "$PROJ/TODO.md"   "b"      > "$IN/rr-noconf.json"
edit_input  "$TR/rr-noread.jsonl"  "$PROJ"   "$PROJ/README.md" "b"      > "$IN/rr-nontarget.json"
write_input "$TR/rr-noread.jsonl"  "$PROJ"   "$WORKLOG"        "# ログ" > "$IN/rr-lognew.json"
edit_input  "$TR/rr-noread.jsonl"  "$PROJ"   "$WORKLOG"        "b"      > "$IN/rr-logedit.json"
edit_input  "$TR/rr-logread.jsonl" "$PROJ"   "$WORKLOG"        "b"      > "$IN/rr-logedit2.json"
edit_input  "$TR/rr-logalt.jsonl"  "$PROJ"   "$WORKLOG"        "b"      > "$IN/rr-logalt.json"

# サブエージェントの中の hook (入力に agent_id と agent_type を足す)
with_agent() { jq -c --arg a "$1" '. + {agent_id:$a, agent_type:"general-purpose"}'; }
edit_input "$TR/sa-rr-sub.jsonl"  "$PROJ" "$PROJ/TODO.md" "b" | with_agent "sa1"        > "$IN/sa-rr-sub.json"
edit_input "$TR/sa-rr-main.jsonl" "$PROJ" "$PROJ/TODO.md" "b" | with_agent "sa2"        > "$IN/sa-rr-main.json"
edit_input "$TR/sa-rr-main.jsonl" "$PROJ" "$PROJ/TODO.md" "b"                           > "$IN/sa-rr-noagent.json"
edit_input "$TR/sa-rr-main.jsonl" "$PROJ" "$PROJ/TODO.md" "b" | with_agent "sa-missing" > "$IN/sa-rr-nofile.json"
edit_input "$TR/sa-rr-sub.jsonl"  "$PROJ" "$PROJ/TODO.md" "b" | with_agent "agent-sa1"  > "$IN/sa-rr-prefix.json"
bash_input "$TR/sa-cg-sub.jsonl"  "$PROJ" "$cg_change" | with_agent "sc1" > "$IN/sa-cg-sub.json"
bash_input "$TR/sa-cg-main.jsonl" "$PROJ" "$cg_change" | with_agent "sc2" > "$IN/sa-cg-main.json"
bash_input "$TR/sa-cg-nogo.jsonl" "$PROJ" "$cg_change" | with_agent "sc3" > "$IN/sa-cg-nogo.json"

# require-reading のツールの規則
TL_DRAFT='{"room_id":"R1","reply_to":"111.222","message":"本文"}'
TL_TOP='{"room_id":"R1","message":"本文"}'
for n in noread read other noresult error stale bypass meta notify; do
  mcp_input "$TR/tl-$n.jsonl" "$PROJ" mcp__chat__create_draft "$TL_DRAFT" > "$IN/tl-$n.json"
done
mcp_input "$TR/tl-noread.jsonl" "$PROJ"   mcp__chat__create_draft "$TL_TOP"   > "$IN/tl-top.json"
mcp_input "$TR/tl-noread.jsonl" "$PROJ"   mcp__chat__read_thread  "$TL_READ"  > "$IN/tl-nontarget.json"
mcp_input "$TR/tl-noread.jsonl" "$NOCONF" mcp__chat__create_draft "$TL_DRAFT" > "$IN/tl-noconf.json"
mcp_input "$TR/none.jsonl"      "$PROJ"   mcp__chat__create_draft "$TL_DRAFT" > "$IN/tl-notr.json"

# tool-result-check (結果がテキストの配列の場合と、オブジェクトの場合)
tc_noid_text='{"link":"https://chat.example.com/R1","result":"created"}'
tc_id_text='{"link":"https://chat.example.com/R1","created_id":"X0ABC123","result":"created"}'
tc_id_spaced='{"link": "https://chat.example.com/R1", "created_id": "X0ABC123", "result": "created"}'
tc_noid_blocks=$(jq -cn --arg t "$tc_noid_text" '[{type:"text",text:$t}]')
tc_id_blocks=$(jq -cn --arg t "$tc_id_text" '[{type:"text",text:$t}]')
tc_id_spaced_blocks=$(jq -cn --arg t "$tc_id_spaced" '[{type:"text",text:$t}]')
post_input "$PROJ"   mcp__chat__create_draft "$tc_noid_blocks"      > "$IN/tc-noid.json"
post_input "$PROJ"   mcp__chat__create_draft "$tc_id_blocks"        > "$IN/tc-id.json"
post_input "$PROJ"   mcp__chat__create_draft "$tc_id_spaced_blocks" > "$IN/tc-spaced.json"
post_input "$PROJ"   mcp__chat__create_draft "$tc_id_text"          > "$IN/tc-obj.json"
post_input "$PROJ"   mcp__chat__create_draft "$tc_noid_text"        > "$IN/tc-objnoid.json"
post_input "$PROJ"   mcp__chat__read_thread  "$tc_noid_blocks"      > "$IN/tc-nontarget.json"
post_input "$NOCONF" mcp__chat__create_draft "$tc_noid_blocks"      > "$IN/tc-noconf.json"
jq -c 'del(.tool_response)' "$IN/tc-id.json"                        > "$IN/tc-nores.json"

# no-inline-powershell
stop_input "$TR/ps-block.jsonl"  "$PROJ"   false > "$IN/ps-block.json"
stop_input "$TR/ps-block.jsonl"  "$PROJ/project-a/docs" false > "$IN/ps-cwd-hit.json"
stop_input "$TR/ps-block.jsonl"  "$PROJ/other"      false > "$IN/ps-cwd-miss.json"
stop_input "$TR/ps-spaced.jsonl" "$PROJ"   false > "$IN/ps-spaced.json"
stop_input "$TR/ps-none.jsonl"    "$PROJ"   false > "$IN/ps-none.json"
stop_input "$TR/ps-block.jsonl"  "$NOCONF" false > "$IN/ps-noconf.json"

# ---------------------------------------------------------------------------
# 判定
# ---------------------------------------------------------------------------
pass=0
fail=0

verdict() { # verdict <名前> <期待> <実際> <PASS|FAIL>
  if [[ "$4" == PASS ]]; then pass=$((pass+1)); else fail=$((fail+1)); fi
  printf '%-56s 期待=%s 実際=%s %s\n' "$1" "$2" "$3" "$4"
}

run() { # run <名前> <期待 exit> <hook> <config> <input> [期待メッセージ断片]
  local name="$1" exp="$2" hook="$3" cfg="$4" inp="$5" want="${6:-}" err rc=0 v
  err=$(env -u CLAUDE_PROJECT_DIR HARNESS_CONFIG="$cfg" bash "$H/$hook" < "$inp" 2>&1 >/dev/null) || rc=$?
  v=PASS
  [[ "$rc" == "$exp" ]] || v=FAIL
  # パイプ (printf | grep -q) は使わない。pipefail の下では、grep が先に閉じると printf が
  # 失敗し、文言が出ていても不一致と判定することがある
  if [[ -n "$want" && "$err" != *"$want"* ]]; then v=FAIL; fi
  verdict "$name" "$exp" "$rc" "$v"
  if [[ "$v" == FAIL && -n "$err" ]]; then printf '%s\n' "$err" | head -6 | sed 's/^/      /'; fi
}

check() { # check <名前> <期待値> <実際値>
  local v=PASS
  [[ "$3" == "$2" ]] || v=FAIL
  verdict "$1" "$2" "$3" "$v"
}

exists() { if [[ -f "$1" ]]; then echo yes; else echo no; fi; }

echo "== cloud-change-check =="
run "CG-1 変更系 (承認・手順書なし) -> block" 2 cloud-change-check.sh "$CFG" "$IN/cg-create.json" "[change-go: project-a]"
run "CG-2 read-only なコマンド -> pass" 0 cloud-change-check.sh "$CFG" "$IN/cg-list.json"
run "CG-3 承認の文字列だけの行 + 手順書 Read -> pass" 0 cloud-change-check.sh "$CFG" "$IN/cg-go.json"
run "CG-4 手順書は Write しただけ -> block" 2 cloud-change-check.sh "$CFG" "$IN/cg-writeonly.json" "直近で手順書"
run "CG-5 承認の文字列が質問文の中 -> block" 2 cloud-change-check.sh "$CFG" "$IN/cg-inline.json" "[change-go: project-a]"
run "CG-6 設定ファイルなし -> pass" 0 cloud-change-check.sh "$NOCFG" "$IN/cg-noconf.json"
run "CG-7 examples 設定 + cwd project-a -> block" 2 cloud-change-check.sh "$EX" "$IN/cg-example.json" "[change-go: project-a]"
run "CG-8 examples 設定 + npx cdk deploy -> block" 2 cloud-change-check.sh "$EX" "$IN/cg-cdk.json" "[change-go: project-b]"
run "CG-9 cdk watch -> block" 2 cloud-change-check.sh "$EX" "$IN/cg-cdkwatch.json" "[change-go: project-b]"
run "CG-10 aws s3 sync --delete -> block" 2 cloud-change-check.sh "$EX" "$IN/cg-s3sync.json" "[change-go: project-b]"
run "CG-11 aws cloudformation deploy -> block" 2 cloud-change-check.sh "$EX" "$IN/cg-cfndeploy.json" "[change-go: project-b]"
run "CG-12 aws lambda invoke -> pass" 0 cloud-change-check.sh "$EX" "$IN/cg-invoke.json"
run "CG-13 どの案件にも一致しない変更系 -> block (設定不足)" 2 cloud-change-check.sh "$EX" "$IN/cg-nomatch.json" "設定不足"
run "CG-14 cwd が project-a-old は一致しない -> block (設定不足)" 2 cloud-change-check.sh "$EX" "$IN/cg-suffix.json" "設定不足"
run "CG-15 ローカル CLI 設定 -> pass (除外)" 0 cloud-change-check.sh "$CFG" "$IN/cg-acct.json"
run "CG-16 az group show --query set -> pass" 0 cloud-change-check.sh "$CFG" "$IN/cg-query.json"
run "CG-17 echo az group create -> pass" 0 cloud-change-check.sh "$CFG" "$IN/cg-echo.json"

echo
echo "== harness-change-check =="
run "HG-1 .claude/rules/ を Write (承認なし) -> block" 2 harness-change-check.sh "$CFG" "$IN/hg-write.json" "[harness-go]"
run "HG-2 Bash のリダイレクト先が .claude/ -> block" 2 harness-change-check.sh "$CFG" "$IN/hg-bash.json" "[harness-go]"
run "HG-3 .claude/ からのコピー (読み取り) -> pass" 0 harness-change-check.sh "$CFG" "$IN/hg-read.json"
run "HG-4 承認の文字列だけの行 -> pass" 0 harness-change-check.sh "$CFG" "$IN/hg-go.json"
run "HG-5 承認の文字列が質問文の中 -> block" 2 harness-change-check.sh "$CFG" "$IN/hg-inline.json" "[harness-go]"
run "HG-6 除外パス (.claude/projects/) -> pass" 0 harness-change-check.sh "$CFG" "$IN/hg-proj.json"
run "HG-7 初期化の cp (プラグイン配下から) -> pass" 0 harness-change-check.sh "$CFG" "$IN/hg-initcp.json"
run "HG-8 mkdir は書き換えに数えない -> pass" 0 harness-change-check.sh "$CFG" "$IN/hg-mkdir.json"
run "HG-9 harness.json の新規作成 -> pass" 0 harness-change-check.sh "$CFG" "$IN/hg-initcfg.json"
run "HG-10 既存の harness.json の書き換え -> block" 2 harness-change-check.sh "$CFG" "$IN/hg-existcfg.json" "[harness-go]"
run "HG-11 enabled:false -> pass" 0 harness-change-check.sh "$PROJ/.claude/harness-hgoff.json" "$IN/hg-write.json"
run "HG-12 包みの中の依頼者の発言が承認の文字列だけ -> pass" 0 harness-change-check.sh "$CFG" "$IN/hg-wake.json"
run "HG-13 取りまとめ役のメモに承認の文字列だけの行 -> block" 2 harness-change-check.sh "$CFG" "$IN/hg-relay.json" "[harness-go]"
run "HG-14 承認の後に完了通知の行 -> pass" 0 harness-change-check.sh "$CFG" "$IN/hg-notify.json"
run "HG-15 完了通知に承認の文字列だけの行 -> block" 2 harness-change-check.sh "$CFG" "$IN/hg-notify-go.json" "[harness-go]"
run "HG-16 包みの中の from=human でない要素 -> block" 2 harness-change-check.sh "$CFG" "$IN/hg-wake-bot.json" "[harness-go]"
run "HG-17 包みの中の trust=principal でない要素 -> block" 2 harness-change-check.sh "$CFG" "$IN/hg-wake-other.json" "[harness-go]"

echo
echo "== draft-precheck =="
run "DP-1 対象パス + 絶対パス -> block" 2 draft-precheck.sh "$CFG" "$IN/dp-abs.json" "絶対パス検出"
run "DP-2 除外パターン (-internal-) -> pass" 0 draft-precheck.sh "$CFG" "$IN/dp-excl.json"
run "DP-3 対象パス + 問題なし -> pass" 0 draft-precheck.sh "$CFG" "$IN/dp-clean.json"
run "DP-4 URL 中の docs/ は内部パスでない -> pass" 0 draft-precheck.sh "$CFG" "$IN/dp-url.json"
run "DP-5 禁止語 + 見出し敬称抜け -> block" 2 draft-precheck.sh "$CFG" "$IN/dp-hon.json" "禁止語"
run "DP-6 checks.internalPaths=false -> pass" 0 draft-precheck.sh "$DPOFF" "$IN/dp-abs.json"
run "DP-7 対象外パス -> pass" 0 draft-precheck.sh "$CFG" "$IN/dp-nontarget.json"
run "DP-8 設定ファイルなし -> pass" 0 draft-precheck.sh "$NOCFG" "$IN/dp-noconf.json"
run "DP-9 examples 設定 (honorific 空) -> pass" 0 draft-precheck.sh "$EX" "$IN/dp-hon.json"

echo
echo "== draft-precheck (MCP ツールの本文) =="
run "DM-1 下書きのツール + 本文に絶対パス -> block" 2 draft-precheck.sh "$CFG" "$IN/dm-abs.json" "絶対パス検出"
run "DM-2 下書きのツール + 件名に禁止語 -> block" 2 draft-precheck.sh "$CFG" "$IN/dm-term.json" "禁止語"
run "DM-3 下書きのツール + 問題なし -> pass" 0 draft-precheck.sh "$CFG" "$IN/dm-clean.json"
run "DM-4 htmlBody だけにある絶対パスは対象外 -> pass" 0 draft-precheck.sh "$CFG" "$IN/dm-html.json"
run "DM-5 toolRules に無いツール -> pass" 0 draft-precheck.sh "$CFG" "$IN/dm-nontarget.json"
run "DM-6 本文が無い呼び出し (requiredFields なし) -> pass" 0 draft-precheck.sh "$CFG" "$IN/dm-nocontent-opt.json"
run "DM-7 必須の引数 (requiredFields) が無い呼び出し -> block" 2 draft-precheck.sh "$CFG" "$IN/dm-nocontent-req.json" "必須の項目"
run "DM-8 バイパスの文字列だけの行 -> pass" 0 draft-precheck.sh "$CFG" "$IN/dm-bypass.json"
run "DM-9 examples 設定 (toolRules なし) -> pass" 0 draft-precheck.sh "$EX" "$IN/dm-abs.json"
run "DM-10 targets が空で toolRules だけある -> block" 2 draft-precheck.sh "$DPTOOLONLY" "$IN/dm-abs.json" "絶対パス検出"
run "DM-11 tool が正規表現として読めない -> block" 2 draft-precheck.sh "$DPBADRE" "$IN/dm-abs.json" "正規表現として読めません"
run "DM-12 設定ファイルなし -> pass" 0 draft-precheck.sh "$NOCFG" "$IN/dm-noconf.json"
run "DM-13 Write の既存の検査は変わらない (toolRules あり) -> block" 2 draft-precheck.sh "$CFG" "$IN/dp-abs.json" "絶対パス検出"
run "DM-14 tool_input が配列 -> block" 2 draft-precheck.sh "$CFG" "$IN/dm-arr.json" "オブジェクトではない"
run "DM-15 tool_input が文字列 -> block" 2 draft-precheck.sh "$CFG" "$IN/dm-str.json" "オブジェクトではない"
run "DM-16 tool_input が null (requiredFields なし) -> pass" 0 draft-precheck.sh "$CFG" "$IN/dm-null.json"
run "DM-17 fields が文字列 -> block" 2 draft-precheck.sh "$DPFSTR" "$IN/dm-abs.json" "形が正しくありません"
run "DM-18 fields が空配列 -> block" 2 draft-precheck.sh "$DPFEMPTY" "$IN/dm-abs.json" "形が正しくありません"
run "DM-19 fields に文字列以外 -> block" 2 draft-precheck.sh "$DPFNUM" "$IN/dm-abs.json" "形が正しくありません"
run "DM-20 fields で引数名を指定 + 該当の引数に絶対パス -> block" 2 draft-precheck.sh "$DPCUSTOM" "$IN/dm-custom-hit.json" "絶対パス検出"
run "DM-21 fields で引数名を指定 + 別の引数だけに絶対パス -> pass" 0 draft-precheck.sh "$DPCUSTOM" "$IN/dm-custom-miss.json"
run "DM-22 tool の正規表現は jq の test() (\\d) -> block" 2 draft-precheck.sh "$DPDIGIT" "$IN/dm-digit.json" "絶対パス検出"
run "DM-23 toolRules キーが無い設定 + MCP -> pass" 0 draft-precheck.sh "$DPNOKEY" "$IN/dm-abs.json"
run "DM-24 toolRules キーが無い設定 + Write -> block" 2 draft-precheck.sh "$DPNOKEY" "$IN/dp-abs.json" "絶対パス検出"
run "DM-25 MultiEdit の検査は変わらない -> block" 2 draft-precheck.sh "$CFG" "$IN/dm-multiedit.json" "絶対パス検出"
run "DM-26 htmlBody だけの呼び出し (requiredFields なし) は検査されない -> pass" 0 draft-precheck.sh "$CFG" "$IN/dm-htmlonly.json"
run "DM-27 htmlBody だけの呼び出し (requiredFields:[body]) -> block" 2 draft-precheck.sh "$DPREQ" "$IN/dm-htmlonly.json" "必須の項目 body"
run "DM-28 subject があり body が無く htmlBody だけ (requiredFields なし) -> pass" 0 draft-precheck.sh "$CFG" "$IN/dm-subj-html.json"
run "DM-29 subject があり body が無く htmlBody だけ (requiredFields:[body]) -> block" 2 draft-precheck.sh "$DPREQ" "$IN/dm-subj-html.json" "必須の項目 body"
run "DM-30 body が空白だけ (requiredFields:[body]) -> block" 2 draft-precheck.sh "$DPREQ" "$IN/dm-blank-body.json" "必須の項目 body"
run "DM-31 body があり問題なし (requiredFields:[body]) -> pass" 0 draft-precheck.sh "$DPREQ" "$IN/dm-clean.json"
run "DM-32 toolRules が文字列 + MCP -> block" 2 draft-precheck.sh "$DPSHAPE1" "$IN/dm-abs.json" "形が正しくありません"
run "DM-33 toolRules の要素が数値 + MCP -> block" 2 draft-precheck.sh "$DPSHAPE2" "$IN/dm-abs.json" "形が正しくありません"
run "DM-34 toolRules の要素に tool が無い + MCP -> block" 2 draft-precheck.sh "$DPSHAPE3" "$IN/dm-abs.json" "形が正しくありません"
run "DM-35 requiredFields が文字列 + MCP -> block" 2 draft-precheck.sh "$DPSHAPE4" "$IN/dm-abs.json" "形が正しくありません"
run "DM-36 toolRules が文字列でも Write の検査は動く -> block" 2 draft-precheck.sh "$DPSHAPE1" "$IN/dp-abs.json" "絶対パス検出"

echo
echo "== require-reading =="
run "RR-1 TODO.md を Read なしで Edit -> block" 2 require-reading.sh "$CFG" "$IN/rr-noread.json" "必読資料の先読みの原則"
run "RR-2 直近に TODO.md の Read あり -> pass" 0 require-reading.sh "$CFG" "$IN/rr-read.json"
rm -f "$WORKLOG"
run "RR-3 logs 新規 + Read なし -> block" 2 require-reading.sh "$CFG" "$IN/rr-lognew.json" "新規ログファイル"
run "RR-4 対象外パス -> pass" 0 require-reading.sh "$CFG" "$IN/rr-nontarget.json"
run "RR-5 設定ファイルなし -> pass" 0 require-reading.sh "$NOCFG" "$IN/rr-noconf.json"
touch "$WORKLOG" "$ALT_WORKLOG"
run "RR-6 logs 既存編集 + 自ファイル Read なし -> block" 2 require-reading.sh "$CFG" "$IN/rr-logedit.json" "既存ログファイル"
run "RR-7 logs 既存編集 + 自ファイル Read あり -> pass" 0 require-reading.sh "$CFG" "$IN/rr-logedit2.json"
run "RR-8 同名ログの別パスを Read しただけ -> block" 2 require-reading.sh "$CFG" "$IN/rr-logalt.json" "既存ログファイル"
run "RR-9 同じ target の 2 件目の必読資料が未読 -> block" 2 require-reading.sh "$RRMULTI" "$IN/rr-read.json" "OPERATIONS.md"

echo
echo "== require-reading (ツールの規則) =="
run "RT-1 スレッドを読まずに下書きのツール -> block" 2 require-reading.sh "$CFG" "$IN/tl-noread.json" "送付先のスレッド を読んでいません"
run "RT-2 同じスレッドを読み、結果を受け取った -> pass" 0 require-reading.sh "$CFG" "$IN/tl-read.json"
run "RT-3 別のスレッドを読んだだけ -> block" 2 require-reading.sh "$CFG" "$IN/tl-other.json" "thread_id=111.222"
run "RT-4 読み取りの結果がまだ返っていない -> block" 2 require-reading.sh "$CFG" "$IN/tl-noresult.json" "送付先のスレッド"
run "RT-5 読み取りがエラーで終わった -> block" 2 require-reading.sh "$CFG" "$IN/tl-error.json" "送付先のスレッド"
run "RT-6 読んだのが依頼者の最後の入力より前 -> block" 2 require-reading.sh "$CFG" "$IN/tl-stale.json" "送付先のスレッド"
run "RT-7 スレッドの指定が無い呼び出しは対象外 -> pass" 0 require-reading.sh "$CFG" "$IN/tl-top.json"
run "RT-8 規則に無いツール -> pass" 0 require-reading.sh "$CFG" "$IN/tl-nontarget.json"
run "RT-9 バイパスの文字列だけの行 -> pass" 0 require-reading.sh "$CFG" "$IN/tl-bypass.json"
run "RT-10 toolRules が空の設定 (examples) -> pass" 0 require-reading.sh "$EX" "$IN/tl-noread.json"
run "RT-11 読み取りの後に isMeta の行 -> pass" 0 require-reading.sh "$CFG" "$IN/tl-meta.json"
run "RT-12 requireReading.enabled:false -> pass" 0 require-reading.sh "$RROFF" "$IN/tl-noread.json"
run "RT-13 先頭の規則が対象外で、次の規則が当たる -> block" 2 require-reading.sh "$TL2" "$IN/tl-top.json" "送付先の部屋 を読んでいません"
run "RT-14 requiredTool の無い規則を飛ばす -> block" 2 require-reading.sh "$TLSKIP" "$IN/tl-noread.json" "送付先のスレッド を読んでいません"
run "RT-15 requiredTool が正規表現として読めない -> block" 2 require-reading.sh "$TLBADRE" "$IN/tl-read.json" "正規表現として読めません"
run "RT-16 transcript が無い -> block" 2 require-reading.sh "$CFG" "$IN/tl-notr.json" "transcript が取得できない"
run "RT-17 読み取りの後に完了通知の行 -> pass" 0 require-reading.sh "$CFG" "$IN/tl-notify.json"

echo
echo "== サブエージェントの中の hook (Read をサブエージェント自身の記録で探す) =="
run "SA-1 サブエージェントが読んだ。本体は読んでいない -> pass" 0 require-reading.sh "$CFG" "$IN/sa-rr-sub.json"
run "SA-2 本体が読んだ。サブエージェントは読んでいない -> block" 2 require-reading.sh "$CFG" "$IN/sa-rr-main.json" "必読資料の先読みの原則"
run "SA-3 本体の中 (agent_id なし)。本体が読んだ -> pass" 0 require-reading.sh "$CFG" "$IN/sa-rr-noagent.json"
run "SA-4 サブエージェントの記録が無い。本体が読んだ -> pass" 0 require-reading.sh "$CFG" "$IN/sa-rr-nofile.json"
run "SA-5 agent_id が agent- で始まる。サブエージェントが読んだ -> pass" 0 require-reading.sh "$CFG" "$IN/sa-rr-prefix.json"
run "SA-6 サブエージェントが手順書を読んだ + 本体に承認 -> pass" 0 cloud-change-check.sh "$CFG" "$IN/sa-cg-sub.json"
run "SA-7 本体だけが手順書を読んだ + 本体に承認 -> block" 2 cloud-change-check.sh "$CFG" "$IN/sa-cg-main.json" "直近で手順書"
run "SA-8 サブエージェントが手順書を読んだ + 承認なし -> block" 2 cloud-change-check.sh "$CFG" "$IN/sa-cg-nogo.json" "[change-go: project-a]"

echo
echo "== send-gate =="
SG_ALLOW="$W/sg-allow.json";   jq '.sendGate={mode:"allow"}' "$CFG" > "$SG_ALLOW"
SG_BLOCK="$W/sg-block.json";   jq '.sendGate={mode:"block"}' "$CFG" > "$SG_BLOCK"
SG_TYPO="$W/sg-typo.json";     jq '.sendGate={mode:"allow "}' "$CFG" > "$SG_TYPO"
SG_OFF="$W/sg-off.json";       jq '.sendGate={enabled:false}' "$CFG" > "$SG_OFF"
SG_EXTRA="$W/sg-extra.json";   jq '.sendGate={extraTools:["__teams_post_message$","(bad"]}' "$CFG" > "$SG_EXTRA"
SG_AEXTRA="$W/sg-aextra.json"; jq '.sendGate={mode:"allow",extraTools:["__teams_post_message$"]}' "$CFG" > "$SG_AEXTRA"
SG_HINT="$W/sg-hint.json";     jq '.sendGate={draftHint:"下書きは chat_draft で作る"}' "$CFG" > "$SG_HINT"
jq 'del(.sendGate)' "$CFG" > "$W/sg-none.json"
sg_in() { mcp_input "$TR/none.jsonl" "$PROJ" "$1" '{"message":"ok"}' > "$IN/sg-$2.json"; }
sg_in mcp__Slack__slack_send_message       slack
sg_in mcp__Slack__slack_schedule_message   sched
sg_in mcp__Gmail__send_message             gsend
sg_in mcp__Gmail__reply                    greply
sg_in mcp__Gmail__forward                  gfwd
sg_in mcp__Slack__slack_send_message_draft sdraft
sg_in mcp__Gmail__create_draft             gdraft
sg_in mcp__Gmail__reply_all_preview        gother
sg_in mcp__Slack__slack_read_thread        read
sg_in mcp__teams__teams_post_message       teams
jq -cn --arg cwd "$PROJ" '{tool_name:"Bash",tool_input:{command:"echo slack_send_message"},cwd:$cwd}' > "$IN/sg-bash.json"
# 設定ファイルなしの場合は、cwd から上にも .claude/harness.json が無いフォルダーで呼ぶ
mcp_input "$TR/none.jsonl" "$NOCONF" mcp__Slack__slack_send_message '{"message":"ok"}' > "$IN/sg-noconf.json"
run "SG-1 設定に sendGate なし + チャットの送信 -> block" 2 send-gate.sh "$W/sg-none.json" "$IN/sg-slack.json" "[送信の停止]"
run "SG-2 block + 予約送信 -> block" 2 send-gate.sh "$SG_BLOCK" "$IN/sg-sched.json" "[送信の停止]"
run "SG-3 block + メールの送信 -> block" 2 send-gate.sh "$SG_BLOCK" "$IN/sg-gsend.json" "送信は依頼者本人"
run "SG-4 block + メールの返信 -> block" 2 send-gate.sh "$SG_BLOCK" "$IN/sg-greply.json"
run "SG-5 block + メールの転送 -> block" 2 send-gate.sh "$SG_BLOCK" "$IN/sg-gfwd.json"
run "SG-6 block + チャットの下書き -> pass" 0 send-gate.sh "$SG_BLOCK" "$IN/sg-sdraft.json"
run "SG-7 block + メールの下書き -> pass" 0 send-gate.sh "$SG_BLOCK" "$IN/sg-gdraft.json"
run "SG-8 block + 名前が reply で始まる別のツール -> pass" 0 send-gate.sh "$SG_BLOCK" "$IN/sg-gother.json"
run "SG-9 block + 読み取りのツール -> pass" 0 send-gate.sh "$SG_BLOCK" "$IN/sg-read.json"
run "SG-10 allow + チャットの送信 -> pass" 0 send-gate.sh "$SG_ALLOW" "$IN/sg-slack.json"
run "SG-11 allow + メールの送信 -> pass" 0 send-gate.sh "$SG_ALLOW" "$IN/sg-gsend.json"
run "SG-12 mode の書き間違い -> block" 2 send-gate.sh "$SG_TYPO" "$IN/sg-slack.json" '"block" として扱いました'
run "SG-13 enabled:false -> pass" 0 send-gate.sh "$SG_OFF" "$IN/sg-slack.json"
run "SG-14 extraTools に足したツール -> block" 2 send-gate.sh "$SG_EXTRA" "$IN/sg-teams.json" "[送信の停止]"
run "SG-15 extraTools に無いツール -> pass" 0 send-gate.sh "$SG_BLOCK" "$IN/sg-teams.json"
run "SG-16 extraTools に読めない正規表現があっても既定は止める -> block" 2 send-gate.sh "$SG_EXTRA" "$IN/sg-slack.json"
run "SG-17 allow + extraTools のツール -> pass" 0 send-gate.sh "$SG_AEXTRA" "$IN/sg-teams.json"
run "SG-18 draftHint の文を示す -> block" 2 send-gate.sh "$SG_HINT" "$IN/sg-slack.json" "下書きは chat_draft で作る"
run "SG-19 設定ファイルなし -> pass" 0 send-gate.sh "$NOCFG" "$IN/sg-noconf.json"
run "SG-20 設定ファイルが壊れている -> block" 2 send-gate.sh "$BROKEN" "$IN/sg-slack.json" "設定ファイルが読めません"
run "SG-21 MCP 以外のツール -> pass" 0 send-gate.sh "$SG_BLOCK" "$IN/sg-bash.json"
run "SG-22 サンプル設定 (examples) + チャットの送信 -> block" 2 send-gate.sh "$EX" "$IN/sg-slack.json"

echo
echo "== tool-result-check =="
run "TC-1 結果のテキストに下書きの ID がない -> 通知" 2 tool-result-check.sh "$CFG" "$IN/tc-noid.json" "下書きの ID がありません"
run "TC-2 結果のテキストに下書きの ID がある -> pass" 0 tool-result-check.sh "$CFG" "$IN/tc-id.json"
run "TC-3 結果がオブジェクトで ID がある -> pass" 0 tool-result-check.sh "$CFG" "$IN/tc-obj.json"
run "TC-4 結果がオブジェクトで ID がない -> 通知" 2 tool-result-check.sh "$CFG" "$IN/tc-objnoid.json" "成立していないものとして"
run "TC-5 規則に無いツール -> pass" 0 tool-result-check.sh "$CFG" "$IN/tc-nontarget.json"
run "TC-6 enabled:false -> pass" 0 tool-result-check.sh "$PROJ/.claude/harness-tcoff.json" "$IN/tc-noid.json"
run "TC-7 rules が空の設定 (examples) -> pass" 0 tool-result-check.sh "$EX" "$IN/tc-noid.json"
run "TC-8 コロンの後に空白のある結果に ID がある -> pass" 0 tool-result-check.sh "$CFG" "$IN/tc-spaced.json"
run "TC-9 successPattern の無い規則を飛ばす -> 通知" 2 tool-result-check.sh "$TLSKIP" "$IN/tc-noid.json" "下書きの ID がありません"
run "TC-10 入力に tool_response が無い -> 通知" 2 tool-result-check.sh "$CFG" "$IN/tc-nores.json" "下書きの ID がありません"

echo
echo "== no-inline-powershell =="
run "PS-1 6 行の powershell ブロック -> block" 2 no-inline-powershell.sh "$CFG" "$IN/ps-block.json" "scripts/{category}/*.ps1"
run "PS-2 空白入り JSON でも検知 -> block" 2 no-inline-powershell.sh "$CFG" "$IN/ps-spaced.json" "scripts/{category}/*.ps1"
run "PS-3 ブロックなし -> pass" 0 no-inline-powershell.sh "$CFG" "$IN/ps-none.json"
run "PS-4 enabled:false -> pass" 0 no-inline-powershell.sh "$PROJ/.claude/harness-psoff.json" "$IN/ps-block.json"
run "PS-5 cwdMatch 一致 -> block" 2 no-inline-powershell.sh "$PROJ/.claude/harness-pscwd.json" "$IN/ps-cwd-hit.json"
run "PS-6 cwdMatch 不一致 -> pass" 0 no-inline-powershell.sh "$PROJ/.claude/harness-pscwd.json" "$IN/ps-cwd-miss.json"

echo
echo "== 設定ファイルなし (全 hook が何もしない) =="
run "NC-2 no-inline-powershell -> pass" 0 no-inline-powershell.sh "$NOCFG" "$IN/ps-noconf.json"
run "NC-3 cloud-change-check -> pass" 0 cloud-change-check.sh "$NOCFG" "$IN/cg-noconf.json"
run "NC-4 harness-change-check -> pass" 0 harness-change-check.sh "$NOCFG" "$IN/hg-noconf.json"
run "NC-5 draft-precheck -> pass" 0 draft-precheck.sh "$NOCFG" "$IN/dp-noconf.json"
run "NC-6 require-reading -> pass" 0 require-reading.sh "$NOCFG" "$IN/rr-noconf.json"
run "NC-7 require-reading (ツールの規則) -> pass" 0 require-reading.sh "$NOCFG" "$IN/tl-noconf.json"
run "NC-8 tool-result-check -> pass" 0 tool-result-check.sh "$NOCFG" "$IN/tc-noconf.json"

echo
echo "== 設定ファイルが JSON として読めない =="
run "BC-1 PreToolUse (cloud-change) -> block" 2 cloud-change-check.sh "$BROKEN" "$IN/cg-create.json" "設定ファイルが読めません"
run "BC-2 PreToolUse (harness-change) -> block" 2 harness-change-check.sh "$BROKEN" "$IN/hg-write.json" "設定ファイルが読めません"
run "BC-3 PreToolUse (draft-precheck) -> block" 2 draft-precheck.sh "$BROKEN" "$IN/dp-abs.json" "設定ファイルが読めません"
run "BC-4 PreToolUse (require-reading) -> block" 2 require-reading.sh "$BROKEN" "$IN/rr-noread.json" "設定ファイルが読めません"
run "BC-6 Stop (no-inline-powershell) -> pass + 通知" 0 no-inline-powershell.sh "$BROKEN" "$IN/ps-block.json" "設定ファイルが読めません"
run "BC-7 PreToolUse (require-reading のツールの規則) -> block" 2 require-reading.sh "$BROKEN" "$IN/tl-noread.json" "設定ファイルが読めません"
run "BC-8 PostToolUse (tool-result-check) -> pass + 通知" 0 tool-result-check.sh "$BROKEN" "$IN/tc-noid.json" "設定ファイルが読めません"

echo
echo "== 一括 jq 抽出の境界条件・安全側動作 (NUL・不正要素・相対 cwd・他セクション型不正・制御文字) =="
printf '{"tool_name":"Write","cwd":"%s","transcript_path":"%s","tool_input":{"file_path":".claude/settings.json","content":"a\\u00001\\u0000{}\\u0000x\\u0000false\\u0000false"}}\n' "$PROJ" "$TR/hg-nogo.jsonl" > "$IN/hg-nul.json"
run "HG-18 本文に NUL (\\u0000) を含めても設定キャッシュを上書きできず block" 2 harness-change-check.sh "$EX" "$IN/hg-nul.json" "[harness-go]"
printf '{"tool_name":"MultiEdit","cwd":"%s","transcript_path":"%s","tool_input":{"file_path":".claude/settings.json","edits":["bad",{"new_string":{}}]}}\n' "$PROJ" "$TR/hg-nogo.jsonl" > "$IN/hg-badmulti.json"
run "HG-19 不正な MultiEdit 要素でもファイル保護が無効にならず block" 2 harness-change-check.sh "$CFG" "$IN/hg-badmulti.json" "[harness-go]"

CFG_BADTYPES="$W/badtypes.json"
jq '.toolResultCheck.rules=true | .cloudChange=false | .draftPrecheck.honorific="x"' "$CFG" > "$CFG_BADTYPES"
bash_input "$TR/cg-nogo.jsonl" "$PROJ" "echo hi" > "$IN/bc-echohi.json"
run "BC-9 無関係なセクションの型エラーで通常の echo hi を止めない -> pass" 0 cloud-change-check.sh "$CFG_BADTYPES" "$IN/bc-echohi.json"

mkdir -p "$PROJ/subrel"
printf '{"tool_name":"Edit","cwd":"subrel","transcript_path":"%s","tool_input":{"file_path":"%s","old_string":"a","new_string":"b"}}\n' "$TR/rr-noread.jsonl" "$PROJ/TODO.md" > "$IN/rr-relcwd.json"
rel_rc=0
(cd "$PROJ" && env -u CLAUDE_PROJECT_DIR -u HARNESS_CONFIG bash "$H/require-reading.sh" < "$IN/rr-relcwd.json" >/dev/null 2>&1) || rel_rc=$?
check "RR-10 相対 cwd (subrel) からの親ディレクトリ探索が無限ループせず発火" 2 "$rel_rc"

CFG_RRML="$W/rrml.json"
jq '.requireReading.rules=[{"target":"*","hint":{"obj":1}},{"target":"*/docs/logs/*.md","requiredReadPattern":"(^|/)docs/logs/.*\\.md$","hint":"1行目\n2行目\u001f3行目","mode":"logs"}]' "$CFG" > "$CFG_RRML"
touch "$WORKLOG" "$ALT_WORKLOG"
run "RR-11 複数行・\\u001f 入り hint や先行オブジェクト hint でも既存ログ必読が効く -> block" 2 require-reading.sh "$CFG_RRML" "$IN/rr-logalt.json" "既存ログファイル"

CFG_CGCOMMA="$W/cgcomma.json"
jq '.cloudChange.projects=[{"name":"p1","clis":["aws,cdk"],"runbookPattern":"rg\\.md"},{"name":"p2","clis":["aws"],"runbookPattern":"rg\u001fnotfound\\.md","runbookHint":"hint\u001f1"}]' "$CFG" > "$CFG_CGCOMMA"
bash_input "$TR/cg-go.jsonl" "$PROJ" "aws s3 rm s3://b/k" > "$IN/cg-comma.json"
run "CG-18 clis のカンマ非分割と runbookPattern 内の \\u001f 保持 -> block" 2 cloud-change-check.sh "$CFG_CGCOMMA" "$IN/cg-comma.json" "直近で手順書"

CFG_TC1F="$W/tc1f.json"
jq '.toolResultCheck.rules=[{"tool":"__create_draft$","successPattern":"id\u001f=[0-9]+","hint":"ID"}]' "$CFG" > "$CFG_TC1F"
run "TC-11 successPattern 内の \\u001f が途中で切れず不一致を通知" 2 tool-result-check.sh "$CFG_TC1F" "$IN/tc-id.json" "成立していないものとして"

CFG_DM1F="$W/dm1f.json"
jq '.draftPrecheck.toolRules=[{"tool":"__create_draft$","fields":["body"],"requiredFields":["\u001ffoo"]}]' "$CFG" > "$CFG_DM1F"
run "DM-37 requiredFields が \\u001f で始まっても欠落を検知 -> block" 2 draft-precheck.sh "$CFG_DM1F" "$IN/dm-clean.json" "必須の項目"

echo
echo "== replay.sh (過去の記録での再生) =="
# 出力の 1 行: 時刻 / session_id / 行 / hook / ツール / メッセージの 1 行目 (TSV)
rp_count() { # rp_count <出力> <固定文字列>  一致する行数を出す
  grep -cF -- "$2" <<< "$1" || true
}
rm -f "$LOG" "$CPD_LOG"
rp_rc=0
rp_out=$(CLAUDE_PROJECT_DIR="$CPD" bash "$RP" --config "$CFG" --labels "$W/rp-labels.tsv" \
  "$TR/s-rp.jsonl" "$TR/agent-rp1.jsonl" 2>"$W/rp-err") || rp_rc=$?
check "RP-1 再生の終了コード" 0 "$rp_rc"
# 止めた点の節 (hook ごとの件数とラベルの照合表を除く)
rp_blocks=$(sed '/^== hook ごとの件数 ==/,$d' <<< "$rp_out")
check "RP-2 PreToolUse: Read の前の Edit -> block" 1 \
  "$(rp_count "$rp_blocks" $'\ts-rp\t2\trequire-reading\tEdit\t[必読資料の未読]')"
check "RP-3 PreToolUse: Read の後の Edit -> pass" 0 "$(rp_count "$rp_blocks" $'\ts-rp\t6\t')"
check "RP-4 PreToolUse: az の変更系 -> block" 1 \
  "$(rp_count "$rp_blocks" $'\ts-rp\t12\tcloud-change-check\tBash\t')"
check "RP-5 Stop: PowerShell のインライン提示 -> block" 1 \
  "$(rp_count "$rp_blocks" $'2026-01-01T00:00:08Z\ts-rp\t8\tno-inline-powershell\t(Stop)\t')"
check "RP-6 Stop: 差し戻しの後に作り直した応答 -> pass" 0 "$(rp_count "$rp_blocks" $'\ts-rp\t10\t')"
check "RP-7 Stop: 最後の応答 -> pass" 0 "$(rp_count "$rp_blocks" $'\ts-rp\t14\t')"
check "RP-8 hook ごとの件数 (require-reading 3 回中 2 回止めた)" 1 \
  "$(rp_count "$rp_out" $'require-reading\t3\t2\t0')"
check "RP-9 サブエージェントの記録: PreToolUse を流す -> block" 1 \
  "$(rp_count "$rp_blocks" $'\tagent-rp1\t2\trequire-reading\tEdit\t')"
check "RP-10 サブエージェントの記録: Stop は流さない" 0 "$(rp_count "$rp_blocks" $'\tagent-rp1\t4\t')"
check "RP-11 ラベルの照合の件数" 1 "$(rp_count "$rp_out" \
  '件数: 止めるべきを止めた 2 / 止めるべきでないのに止めた 1 / 止めるべきを止めなかった 1 / 止めるべきでないのを通した 1 / 記録に無い 1')"
check "RP-12 ラベル: 時刻で指した Stop を誤って止めた" 1 \
  "$(rp_count "$rp_out" $'止めるべきでないのに止めた\ts-rp\t2026-01-01T00:00:08Z\tpass\tblock\tno-inline-powershell\t')"
check "RP-13 ラベル: 止めるべきを止めなかった行" 1 \
  "$(rp_count "$rp_out" $'止めるべきを止めなかった\ts-rp\t6\tblock\tpass\t')"
check "RP-14 本物の検知ログ (logPath 相対) に書かない" no "$(exists "$LOG")"
check "RP-15 CLAUDE_PROJECT_DIR の下の検知ログに書かない" no "$(exists "$CPD_LOG")"

rp_rc=0
rp_out=$(bash "$RP" --config "$CFG" --hook no-inline-powershell.sh \
  "$TR/s-rp.jsonl" "$TR/s-rp2.jsonl" 2>/dev/null) || rp_rc=$?
check "RP-16 --hook で絞った再生の終了コード" 0 "$rp_rc"
rp_blocks=$(sed '/^== hook ごとの件数 ==/,$d' <<< "$rp_out")
check "RP-17 --hook: 指定した hook だけを流す" "1 0" \
  "$(rp_count "$rp_blocks" $'\ts-rp\t8\tno-inline-powershell\t(Stop)\t') $(rp_count "$rp_out" 'require-reading')"
check "RP-18 実行の記録あり: 他のセッションからのメッセージで始まった応答 -> block" 1 \
  "$(rp_count "$rp_blocks" $'\ts-rp2\t5\tno-inline-powershell\t(Stop)\t')"
check "RP-19 実行の記録あり: 実行の記録の無い応答は流さない" 0 "$(rp_count "$rp_blocks" $'\ts-rp2\t11\t')"
check "RP-20 Stop を流した点 (s-rp 3 件 + s-rp2 4 件)" 1 "$(rp_count "$rp_out" 'Stop を流した点 7 件')"

rp_rc=0
bash "$RP" --config "$CFG" --hook tool-result-check "$TR/s-rp.jsonl" >/dev/null 2>&1 || rp_rc=$?
check "RP-21 PostToolUse の hook の名前 -> 1" 1 "$rp_rc"
rp_rc=0
bash "$RP" --config "$CFG" "$TR/none.jsonl" >/dev/null 2>&1 || rp_rc=$?
check "RP-22 記録のファイルが無い -> 1" 1 "$rp_rc"

# ---------------------------------------------------------------------------
# no-inline-powershell: 貼り付けて実行する形の検査 (pasteRun)
# ---------------------------------------------------------------------------
echo
echo "== no-inline-powershell (pasteRun) =="
PRCFG="$PROJ/.claude/harness-pr.json"
PRCWD="$PROJ/.claude/harness-prcwd.json"
jq '.noInlinePowershell.pasteRun={enabled:true, scriptGlobs:["scripts/*/*.ps1"], docGlobs:["docs/reference/*.md"]}' \
  "$CFG" > "$PRCFG"
jq '.noInlinePowershell.cwdMatch="nomatch"' "$PRCFG" > "$PRCWD"
mkrepo() { # mkrepo <dir>: 空のコミットを 1 つ持つリポジトリを作る
  mkdir -p "$1"
  git -C "$1" init -q
  git -C "$1" -c user.email=t@example.com -c user.name=t commit -q --allow-empty -m init
}
good_ps=$'# header\n& {\n$ErrorActionPreference = \'Stop\'\nWrite-Host \'CHECK: OK\'\n}\n# end of good.ps1'
for r in good param nowrap blank doc old shallow; do mkrepo "$W/pr-$r"; mkdir -p "$W/pr-$r/scripts/x" "$W/pr-$r/docs/reference"; done
printf '%s\n' "$good_ps" > "$W/pr-good/scripts/x/good.ps1"
printf '%s\n' '& {' 'param([string]$Mode)' 'Write-Host x' '}' > "$W/pr-param/scripts/x/param.ps1"
printf '%s\n' 'param([string]$Mode)' 'Write-Host x' > "$W/pr-nowrap/scripts/x/nowrap.ps1"
printf '%s\n' '& {' 'Write-Host a' '' 'Write-Host b' '}' > "$W/pr-blank/scripts/x/blank.ps1"
printf '%s\n' '# 手順' '' 'PowerShell -ExecutionPolicy Bypass -File C:\temp\x.ps1' > "$W/pr-doc/docs/reference/rb.md"
cp "$W/pr-param/scripts/x/param.ps1" "$W/pr-old/scripts/x/param.ps1"
touch -d '2020-01-01 00:00:00' "$W/pr-old/scripts/x/param.ps1"
printf '%s\n' 'param([string]$Mode)' > "$W/pr-shallow/scripts/top.ps1"
mk_user_ts() { jq -cn --arg t "$1" --arg ts "$2" '{type:"user",timestamp:$ts,message:{role:"user",content:$t}}'; }
{ mk_user "確認して"; mk_asst "確認しました。"; } > "$TR/pr-plain.jsonl"
{ mk_user_ts "確認して" "$(date -u +%Y-%m-%dT%H:%M:%S.000Z)"; mk_asst "確認しました。"; } > "$TR/pr-ts.jsonl"
{ mk_user "確認して"; mk_asst "$(printf '次を実行してください。\n```\nPowerShell -ExecutionPolicy Bypass -File C:\\temp\\x.ps1\n```')"; } > "$TR/pr-text.jsonl"
{ mk_user "確認して"; mk_asst '変更前: `PowerShell -ExecutionPolicy Bypass -File C:\temp\x.ps1` を消しました。'; } > "$TR/pr-inline.jsonl"
{ mk_user "確認して"; mk_asst "$(printf '> PowerShell -ExecutionPolicy Bypass -File C:\\temp\\x.ps1\n\n前の手順の引用です。')"; } > "$TR/pr-quote.jsonl"
stop_input "$TR/pr-plain.jsonl"  "$W/pr-good"      false > "$IN/pr-good.json"
stop_input "$TR/pr-plain.jsonl"  "$W/pr-param"     false > "$IN/pr-param.json"
stop_input "$TR/pr-plain.jsonl"  "$W/pr-nowrap"    false > "$IN/pr-nowrap.json"
stop_input "$TR/pr-plain.jsonl"  "$W/pr-blank"     false > "$IN/pr-blank.json"
stop_input "$TR/pr-plain.jsonl"  "$W/pr-doc/docs"  false > "$IN/pr-doc.json"
stop_input "$TR/pr-text.jsonl"   "$W/pr-good"      false > "$IN/pr-text.json"
stop_input "$TR/pr-inline.jsonl" "$W/pr-good"      false > "$IN/pr-inline.json"
stop_input "$TR/pr-quote.jsonl"  "$W/pr-good"      false > "$IN/pr-quote.json"
stop_input "$TR/pr-plain.jsonl"  "$W/pr-param"     true  > "$IN/pr-active.json"
stop_input "$TR/pr-ts.jsonl"     "$W/pr-old"       false > "$IN/pr-old-ts.json"
stop_input "$TR/pr-plain.jsonl"  "$W/pr-old"       false > "$IN/pr-old-nots.json"
stop_input "$TR/pr-plain.jsonl"  "$W/pr-shallow"   false > "$IN/pr-shallow.json"
stop_input "$TR/pr-plain.jsonl"  "$PROJ"           false > "$IN/pr-norepo.json"
run "PR-1 & { } で包んだスクリプト -> pass" 0 no-inline-powershell.sh "$PRCFG" "$IN/pr-good.json"
run "PR-2 param( がある -> block" 2 no-inline-powershell.sh "$PRCFG" "$IN/pr-param.json" "scripts/x/param.ps1:2: param( がある"
run "PR-3 & { } で包んでいない -> block" 2 no-inline-powershell.sh "$PRCFG" "$IN/pr-nowrap.json" "全体が & { } で包まれていない"
run "PR-4 ブロックの中に空行 -> block" 2 no-inline-powershell.sh "$PRCFG" "$IN/pr-blank.json" "scripts/x/blank.ps1:3: ブロックの中に空行がある"
run "PR-5 文書に -File での実行 (cwd はサブディレクトリ) -> block" 2 no-inline-powershell.sh "$PRCFG" "$IN/pr-doc.json" "docs/reference/rb.md:3: -File での実行が書いてある"
run "PR-6 応答のコードブロックに -File での実行 -> block" 2 no-inline-powershell.sh "$PRCFG" "$IN/pr-text.json" "応答の本文に -File での実行"
run "PR-7 バッククォートの中の -File は見ない -> pass" 0 no-inline-powershell.sh "$PRCFG" "$IN/pr-inline.json"
run "PR-8 引用行の -File は見ない -> pass" 0 no-inline-powershell.sh "$PRCFG" "$IN/pr-quote.json"
run "PR-9 差し戻し後の再生成ではファイルを見ない -> pass" 0 no-inline-powershell.sh "$PRCFG" "$IN/pr-active.json"
run "PR-10 pasteRun が無効 -> pass" 0 no-inline-powershell.sh "$CFG" "$IN/pr-param.json"
run "PR-11 cwdMatch が不一致なら pasteRun も見ない -> pass" 0 no-inline-powershell.sh "$PRCWD" "$IN/pr-param.json"
run "PR-12 最後の入力より前に更新したファイルは見ない -> pass" 0 no-inline-powershell.sh "$PRCFG" "$IN/pr-old-ts.json"
run "PR-13 入力の時刻が無ければ全部見る -> block" 2 no-inline-powershell.sh "$PRCFG" "$IN/pr-old-nots.json" "param( がある"
run "PR-14 scriptGlobs に当たらないファイルは見ない -> pass" 0 no-inline-powershell.sh "$PRCFG" "$IN/pr-shallow.json"
run "PR-15 リポジトリの外 -> pass" 0 no-inline-powershell.sh "$PRCFG" "$IN/pr-norepo.json"

# ---------------------------------------------------------------------------
# 話し言葉の語・日付・Bash での書き換え (0.8.0。既定は無効)
# ---------------------------------------------------------------------------
echo
echo "== 語の表 (colloquial-terms.tsv と例文) =="
TSV="$H/data/colloquial-terms.tsv"
check "CT-2 tsv の行は 2〜4 列で、正規表現が空でない" 0 "$(grep -v '^#' "$TSV" | awk -F'\t' 'NF && (NF<3 || NF>4 || $2=="")' | wc -l | tr -d ' ')"
check "CT-3 正規表現が - の行には理由がある" 0 "$(grep -v '^#' "$TSV" | awk -F'\t' '$2=="-" && $4==""' | wc -l | tr -d ' ')"
# 例文 (tests/colloquial-cases.tsv) を語の表に流し、当たるはずの行に当たり、当たらないはずの文に当たらないことを見る
ct_bad=0; ct_n=0
source "$H/lib/doc-text.sh"
while IFS=$'\t' read -r ct_want ct_text; do
  case "$ct_want" in ''|'#'*) continue ;; esac
  ct_n=$((ct_n+1))
  ct_got=$(printf '%s\n' "$ct_text" | HARNESS_HITS_MAX=100 harness_colloquial_hits)
  if [[ "$ct_want" == "-" ]]; then
    [[ -z "$ct_got" ]] || { ct_bad=$((ct_bad+1)); echo "      当たらないはず: $ct_text => $ct_got"; }
  else
    [[ "$ct_got" == *"[表の行: $ct_want]"* ]] || { ct_bad=$((ct_bad+1)); echo "      当たるはず ($ct_want): $ct_text"; }
  fi
done < "$SCRIPT_DIR/colloquial-cases.tsv"
check "CT-4 例文 ${ct_n} 件が、期待した表の行に当たる・当たらない" 0 "$ct_bad"
check "CT-5 例文の「当たるはずの行」は、すべて tsv にある" 0 "$(grep -v '^#' "$SCRIPT_DIR/colloquial-cases.tsv" | awk -F'\t' 'NF && $1 != "-" {print $1}' | sort -u | grep -vxF -f <(grep -v '^#' "$TSV" | cut -f1) | wc -l | tr -d ' ')"

echo
echo "== draft-precheck (話し言葉の語・日付) =="
DPCOL="$PROJ/.claude/harness-dpcol.json"
jq '.draftPrecheck.checks={"colloquialTerms":true,"dates":true,"bashWrites":true}
    | .draftPrecheck.colloquial={"extraTerms":[{"pattern":"めっちゃ","use":"非常に"},
        {"term":"止まる","pattern":"止ま[らりるれっ]","use":"停止する","targets":["*/docs/drafts/design-*-draft.md"]}]}
    | .draftPrecheck.dates={"targets":["*/docs/drafts/design-*-draft.md","*/docs/other/*.md"],"strictTargets":["*/docs/drafts/strict-*-draft.md"]}
    | .draftPrecheck.bashWriteDirs=["docs/drafts/"]' "$CFG" > "$DPCOL"
DPCOLX="$PROJ/.claude/harness-dpcolx.json"
jq '.draftPrecheck.colloquial.excludeTerms=["足りる"]' "$DPCOL" > "$DPCOLX"
# main の examples/harness.json と同じ形 (新しいキーを書いていない設定)
EXMAIN="$PROJ/.claude/harness-exmain.json"
jq 'del(.draftPrecheck.checks.colloquialTerms, .draftPrecheck.checks.dates, .draftPrecheck.checks.bashWrites,
        .draftPrecheck.colloquial, .draftPrecheck.dates, .draftPrecheck.bashWriteDirs)' "$EX" > "$EXMAIN"
check "DC-0 examples の新しい 3 つの検査は false" true "$(jq -r '[.draftPrecheck.checks.colloquialTerms, .draftPrecheck.checks.dates, .draftPrecheck.checks.bashWrites] | all(. == false)' "$EX")"
DESIGN="$PROJ/docs/drafts/design-network-draft.md"
STRICT="$PROJ/docs/drafts/strict-network-draft.md"
NOTION="$PROJ/docs/notion/network.md"
mkdir -p "$PROJ/docs/notion" "$PROJ/docs/other"
dc_in() { write_input "$TR/rr-noread.jsonl" "$PROJ" "$2" "$3" > "$IN/dc-$1.json"; }
dc_edit() { # dc_edit <名前> <ファイル> <old_string> <new_string>
  jq -cn --arg tr "$TR/rr-noread.jsonl" --arg cwd "$PROJ" --arg p "$2" --arg o "$3" --arg n "$4" \
    '{tool_name:"Edit",tool_input:{file_path:$p,old_string:$o,new_string:$n},transcript_path:$tr,cwd:$cwd}' > "$IN/dc-$1.json"
}
ex_sentence="2026-08-16に追加したRAGチャットボットを含む計7本に対して、DEV 16アプリ分の枠は将来の追加を含めて足りる。"
dc_in mix      "$DRAFT"  "$ex_sentence 先方に聞く。"
dc_in exmain   "$NOTION" "$ex_sentence"
dc_in tariru   "$DRAFT"  "枠は将来の追加を含めて足りる。"
dc_in tasu     "$DRAFT"  "サブネットを足しました。"
dc_in fusoku   "$DRAFT"  "アドレスが不足するため、サブネットを追加しました。"
dc_in monotari "$DRAFT"  "説明が物足りないとの指摘は、取るに足りないものではありません。"
dc_in quote    "$DRAFT"  "画面の「足りる」の表示は変更しません。"
dc_in tomaru   "$DRAFT"  "サーバーが止まる場合があります。"
dc_in tomaru-d "$DESIGN" "サーバーが止まる場合がある。"
dc_in extra    "$DRAFT"  "めっちゃ速くなりました。"
dc_in date     "$DESIGN" "2026-08-16に追加したRAGチャットボットを含む。"
dc_in asof     "$DESIGN" "2026年7月時点の東京リージョンの単価を使用する。"
dc_in asof-s   "$STRICT" "2026年7月時点の東京リージョンの単価を使用する。"
dc_in date-nt  "$DRAFT"  "2026-08-16に追加しました。"
dc_in date-out "$DRAFT_OUT" "2026-08-16に追加しました。"
dc_in date-tbl "$DESIGN" "$(printf '| 日付 | 内容 |\n|---|---|\n| 2026-08-16 | RAGチャットボットを追加 |\n')"
dc_in date-code "$DESIGN" "$(printf '実行例を示す。\n```\n2026-08-16 12:00 start\n```\n出力は `2026-08-16` の形になる。\n')"
dc_in date-file "$DESIGN" "結果は report-2026-08-16.pdf と work-log-20260816.csv に保存する。手順は https://example.com/2026/08/16/guide にある。"
dc_in date-rec "$DESIGN" "$(printf '# 設計\n\n方式Aを採用する。\n\n## 変更履歴\n\n- 2026-08-16 初版\n')"
dc_in date-rec2 "$DESIGN" "$(printf '# 設計\n\n## 変更履歴\n\n- 2026-08-16 初版\n\n## 方式\n\n2026-08-16に確認した。\n')"
# Edit: 置き換えた後の全文で場所を判定する
printf '# 設計\n\n方式Aを採用する。\n\n| 項目 | 開始日 |\n|---|---|\n| 移行 | 未定 |\n\n## 変更履歴\n\n- 初版\n' > "$DESIGN"
dc_edit e-cell   "$DESIGN" "未定" "2026-08-16"
dc_edit e-body   "$DESIGN" "方式Aを採用する。" "方式Aを採用する。2026-08-16に確認した。"
dc_edit e-rec    "$DESIGN" "- 初版" "- 2026-08-16 初版"
printf '# 設計\n\n2026-08-01に確認した。\n\n方式Aを採用する。\n' > "$STRICT"
dc_edit e-old    "$STRICT" "方式Aを採用する。" "方式Bを採用する。"
mcp_input "$TR/rr-noread.jsonl" "$PROJ" "mcp__mail__create_draft" '{"subject":"ご連絡","body":"先方に聞きます。"}' > "$IN/dc-mcp.json"
mcp_input "$TR/rr-noread.jsonl" "$PROJ" "mcp__mail__create_draft" '{"subject":"ご連絡","body":"2026-08-16に追加しました。"}' > "$IN/dc-mcp-date.json"
mcp_input "$TR/dp-bypass.jsonl" "$PROJ" "mcp__mail__create_draft" '{"subject":"ご連絡","body":"先方に聞きます。"}' > "$IN/dc-bypass.json"
run "DC-1 検査のキーを書いていない設定 -> pass" 0 draft-precheck.sh "$CFG" "$IN/dc-mix.json"
run "DC-2 main の examples と同じ設定で、例の文 -> pass" 0 draft-precheck.sh "$EXMAIN" "$IN/dc-exmain.json"
run "DC-3 今の examples (3 つとも false) で、例の文 -> pass" 0 draft-precheck.sh "$EX" "$IN/dc-exmain.json"
run "DC-4 「足りる」 -> block" 2 draft-precheck.sh "$DPCOL" "$IN/dc-tariru.json" "十分である"
run "DC-5 「足す」 -> block" 2 draft-precheck.sh "$DPCOL" "$IN/dc-tasu.json" "追加した"
run "DC-6 「不足」は当たらない -> pass" 0 draft-precheck.sh "$DPCOL" "$IN/dc-fusoku.json"
run "DC-7 「物足りない」「取るに足りない」は当たらない -> pass" 0 draft-precheck.sh "$DPCOL" "$IN/dc-monotari.json"
run "DC-8 「」の中は見ない -> pass" 0 draft-precheck.sh "$DPCOL" "$IN/dc-quote.json"
run "DC-9 excludeTerms で「足りる」の行を外す -> pass" 0 draft-precheck.sh "$DPCOLX" "$IN/dc-tariru.json"
run "DC-10 excludeTerms に無い行は止める -> block" 2 draft-precheck.sh "$DPCOLX" "$IN/dc-tasu.json" "追加した"
run "DC-11 extraTerms の語 -> block" 2 draft-precheck.sh "$DPCOL" "$IN/dc-extra.json" "非常に"
run "DC-12 targets 付きの extraTerms は、ほかのファイルで見ない -> pass" 0 draft-precheck.sh "$DPCOL" "$IN/dc-tomaru.json"
run "DC-13 targets 付きの extraTerms を、一致するファイルで -> block" 2 draft-precheck.sh "$DPCOL" "$IN/dc-tomaru-d.json" "停止する"
run "DC-14 MCP ツールの本文の「聞く」 -> block" 2 draft-precheck.sh "$DPCOL" "$IN/dc-mcp.json" "確認する"
run "DC-15 バイパスの文字列だけの行 -> pass" 0 draft-precheck.sh "$DPCOL" "$IN/dc-bypass.json"
run "DD-1 dates.targets + 本文の 2026-08-16 -> block" 2 draft-precheck.sh "$DPCOL" "$IN/dc-date.json" "本文の日付検出"
run "DD-2 dates.targets + 「時点」の日付 -> pass" 0 draft-precheck.sh "$DPCOL" "$IN/dc-asof.json"
run "DD-3 dates.strictTargets + 「時点」の日付 -> block" 2 draft-precheck.sh "$DPCOL" "$IN/dc-asof-s.json" "本文の日付検出"
run "DD-4 dates の対象でないファイルの日付 -> pass" 0 draft-precheck.sh "$DPCOL" "$IN/dc-date-nt.json"
run "DD-5 dates.targets にあり draftPrecheck.targets に無いパス -> pass" 0 draft-precheck.sh "$DPCOL" "$IN/dc-date-out.json"
run "DD-6 表の行の日付 -> pass" 0 draft-precheck.sh "$DPCOL" "$IN/dc-date-tbl.json"
run "DD-7 コードブロックとバッククォートの中の日付 -> pass" 0 draft-precheck.sh "$DPCOL" "$IN/dc-date-code.json"
run "DD-8 ファイル名と URL の中の日付 -> pass" 0 draft-precheck.sh "$DPCOL" "$IN/dc-date-file.json"
run "DD-9 記録の節の日付 -> pass" 0 draft-precheck.sh "$DPCOL" "$IN/dc-date-rec.json"
run "DD-10 記録の節の後の、別の節の日付 -> block" 2 draft-precheck.sh "$DPCOL" "$IN/dc-date-rec2.json" "2026-08-16に確認した"
run "DD-11 Edit で表の 1 セルを日付に書き換える -> pass" 0 draft-precheck.sh "$DPCOL" "$IN/dc-e-cell.json"
run "DD-12 Edit で本文に日付の文を追加する -> block" 2 draft-precheck.sh "$DPCOL" "$IN/dc-e-body.json" "本文の日付検出"
run "DD-13 Edit で記録の節に日付を追記する -> pass" 0 draft-precheck.sh "$DPCOL" "$IN/dc-e-rec.json"
run "DD-14 Edit の前からある日付の行は止めない -> pass" 0 draft-precheck.sh "$DPCOL" "$IN/dc-e-old.json"
run "DD-15 MCP ツールの本文の日付は見ない -> pass" 0 draft-precheck.sh "$DPCOL" "$IN/dc-mcp-date.json"
# --- レビューの指摘から追加した試験 (件数の多い文、設定の誤り、活用の形、Edit の前後、表と見出し) ---
cfg_with() { jq "$2" "$DPCOL" > "$PROJ/.claude/harness-$1.json"; printf '%s' "$PROJ/.claude/harness-$1.json"; }
dc_multi() { # dc_multi <名前> <ファイル> <edits の JSON>
  jq -cn --arg tr "$TR/rr-noread.jsonl" --arg cwd "$PROJ" --arg p "$2" --argjson e "$3" \
    '{tool_name:"MultiEdit",tool_input:{file_path:$p,edits:$e},transcript_path:$tr,cwd:$cwd}' > "$IN/dc-$1.json"
}
dc_in many     "$DRAFT"  "$(awk 'BEGIN{for(i=0;i<3000;i++) print "先方に聞く。"}')"
dc_in many-d   "$DESIGN" "$(awk 'BEGIN{for(i=0;i<3000;i++) print "2026-08-16に確認した。"}')"
dc_in stems    "$DRAFT"  "素足しか見えません。遠足した日です。音が聞こえる状態です。"
dc_in tara     "$DRAFT"  "枠が足らない場合があります。"
dc_in hama     "$DRAFT"  "この手順ではハマらないようにします。"
dc_in kakukoto "$DRAFT"  "確かめることを次に示します。"
dc_in kakumasu "$DRAFT"  "動作を確かめます。"
dc_in url      "$DRAFT"  "手順は https://example.com/guide。先方に聞く。"
dc_in tilde    "$DRAFT"  "$(printf '実行例を示します。\n~~~\n先方に聞く\n~~~\n')"
dc_in extra-la "$DRAFT"  "めっちゃ速くなりました。A/B の比較です。"
dc_in d-head   "$DESIGN" "$(printf '# 2026-08-16に確認\n\n方式Aを採用する。\n')"
dc_in d-nest   "$DESIGN" "$(printf '# 設計\n\n## 変更履歴\n\n### 作業記録\n\n- 2026-08-01 着手\n\n### 設計の変更\n\n- 2026-08-16 方式Aに変更\n')"
dc_in d-tbl2   "$DESIGN" "$(printf '項目 | 開始日\n--- | ---\n移行 | 2026-08-16\n')"
dc_in d-title  "$DESIGN" "<title>2026-08-16の確認</title>"
dc_in d-asofsp "$DESIGN" "2026年8月16日 時点の単価を使用する。"
dc_in d-url    "$DESIGN" "手順は https://example.com/guide。2026-08-16に確認した。"
CFG_BADT=$(cfg_with badt '.draftPrecheck.colloquial.extraTerms=[{"pattern":"めっちゃ","use":{},"targets":1}]')
CFG_BADA=$(cfg_with bada '.draftPrecheck.colloquial.excludeTerms="足りる"')
CFG_BADR=$(cfg_with badr '.draftPrecheck.colloquial.extraTerms=[{"pattern":"(","use":"x"}]')
CFG_BADH=$(cfg_with badh '.draftPrecheck.dates.recordHeadings="("')
CFG_BADD=$(cfg_with badd '.draftPrecheck.dates.targets="*/docs/*.md"')
CFG_BADB=$(cfg_with badb '.draftPrecheck.bashWriteDirs="docs/drafts/"')
CFG_LA=$(cfg_with la '.draftPrecheck.colloquial.extraTerms=[{"pattern":"めっちゃ","use":"非常に","except":"めっちゃ(?=速)"},{"pattern":"比較","use":"x","except":"A/B の比較"}]')
CFG_T0=$(cfg_with t0 '.draftPrecheck.colloquial.extraTerms=[{"pattern":"めっちゃ","use":"非常に","targets":[]}]')
CFG_XK=$(cfg_with xk '.draftPrecheck.colloquial.excludeTerms=["確かめます / 確かめられます"]')
printf '# 設計\n\n表示は「未定」とする。\n\n```\nstatus: 未定\n```\n\n方式Aを採用する。\n\n2026-08-16に確認した。\n\n## 方式\n\n方式Bは採用しない。\n' > "$DESIGN"
dc_edit e-quote  "$DESIGN" "表示は「未定」とする。" "表示は「足りる」とする。"
dc_edit e-code   "$DESIGN" "status: 未定" "status: 足りる"
dc_edit e-word   "$DESIGN" "方式Aを採用する。" "方式Aを採用する。枠は足りる。"
dc_edit e-same   "$DESIGN" "方式Bは採用しない。" "$(printf '方式Bは採用しない。\n\n2026-08-16に確認した。')"
dc_multi m-date  "$DESIGN" '[{"old_string":"方式Aを採用する。","new_string":"方式Cを採用する。"},{"old_string":"方式Bは採用しない。","new_string":"2026-08-20に方式Bを外した。"}]'
dc_multi m-ok    "$DESIGN" '[{"old_string":"方式Aを採用する。","new_string":"方式Cを採用する。"},{"old_string":"未定","new_string":"確定","replace_all":true}]'
run "DC-16 当たりが 3 千行ある文 -> block (141 で終わらない)" 2 draft-precheck.sh "$DPCOL" "$IN/dc-many.json" "話し言葉の語検出"
run "DC-17 extraTerms の型の誤り (targets が数、use がオブジェクト) -> block" 2 draft-precheck.sh "$CFG_BADT" "$IN/dc-tariru.json" "設定の誤り"
run "DC-18 excludeTerms が配列でない -> block" 2 draft-precheck.sh "$CFG_BADA" "$IN/dc-tariru.json" "設定の誤り"
run "DC-19 extraTerms の正規表現が読めない -> block" 2 draft-precheck.sh "$CFG_BADR" "$IN/dc-fusoku.json" "正規表現を読めません"
run "DC-20 except の先読みと / を含む式 -> pass" 0 draft-precheck.sh "$CFG_LA" "$IN/dc-extra-la.json"
run "DC-21 extraTerms の targets が空の配列 -> すべての対象で block" 2 draft-precheck.sh "$CFG_T0" "$IN/dc-extra.json" "非常に"
run "DC-22 「素足しか」「遠足した」「聞こえる」は当たらない -> pass" 0 draft-precheck.sh "$DPCOL" "$IN/dc-stems.json"
run "DC-23 「足らない」 -> block" 2 draft-precheck.sh "$DPCOL" "$IN/dc-tara.json" "十分である"
run "DC-24 「ハマらない」 -> block" 2 draft-precheck.sh "$DPCOL" "$IN/dc-hama.json" "つまずいた"
run "DC-25 「確かめること」は、その行の使う語を示す -> block" 2 draft-precheck.sh "$DPCOL" "$IN/dc-kakukoto.json" "確認事項"
run "DC-26 「確かめます」は、その行の使う語を示す -> block" 2 draft-precheck.sh "$DPCOL" "$IN/dc-kakumasu.json" "確認します"
run "DC-27 excludeTerms で「確かめます」の行を外す -> pass" 0 draft-precheck.sh "$CFG_XK" "$IN/dc-kakumasu.json"
run "DC-28 「確かめます」の行を外しても、「確かめること」は止める -> block" 2 draft-precheck.sh "$CFG_XK" "$IN/dc-kakukoto.json" "確認事項"
run "DC-29 URL の直後の「。」の後ろの文は見る -> block" 2 draft-precheck.sh "$DPCOL" "$IN/dc-url.json" "確認する"
run "DC-30 ~~~ のコードブロックの中は見ない -> pass" 0 draft-precheck.sh "$DPCOL" "$IN/dc-tilde.json"
run "DC-31 Edit で、既にある「」の中だけを書き換える -> pass" 0 draft-precheck.sh "$DPCOL" "$IN/dc-e-quote.json"
run "DC-32 Edit で、既にあるコードブロックの中だけを書き換える -> pass" 0 draft-precheck.sh "$DPCOL" "$IN/dc-e-code.json"
run "DC-33 Edit で、本文に話し言葉の語を追加する -> block" 2 draft-precheck.sh "$DPCOL" "$IN/dc-e-word.json" "十分である"
rc_c=0; env -u CLAUDE_PROJECT_DIR LC_ALL=C HARNESS_CONFIG="$DPCOL" bash "$H/draft-precheck.sh" < "$IN/dc-monotari.json" >/dev/null 2>&1 || rc_c=$?
rc_u=0; env -u CLAUDE_PROJECT_DIR LC_ALL=C.UTF-8 HARNESS_CONFIG="$DPCOL" bash "$H/draft-precheck.sh" < "$IN/dc-tariru.json" >/dev/null 2>&1 || rc_u=$?
rc_c2=0; env -u CLAUDE_PROJECT_DIR LC_ALL=C HARNESS_CONFIG="$DPCOL" bash "$H/draft-precheck.sh" < "$IN/dc-tariru.json" >/dev/null 2>&1 || rc_c2=$?
check "DC-34 外側のロケールが C でも UTF-8 でも、結果が同じ (通す文 0、止める文 2・2)" "0 2 2" "$rc_c $rc_u $rc_c2"
# 空一致・PCRE 固有構文・ASCII 単語境界/数字・CRLF・空列保持・負の上限値の単体検査
ch_zero=$(printf 'x\n' | HARNESS_EXTRA_TERMS=$'空一致\t$\t-\nゼロ以上\ta*\t-' harness_colloquial_hits)
check "DC-35 空文字に一致する extraTerms ($, a*) で無限ループしない" "" "$ch_zero"
ch_pcre=$(printf '日本語NASA使用 １２３ foo1bar2bar\n' \
  | HARNESS_EXTRA_TERMS=$'境界\t\\bNASA\\b\t宇宙機関\n数字\t\\d+\t半角数字\n非貪欲\t(?U)foo.*bar\t最短' harness_colloquial_hits)
ch_pcre_want=$'1行: NASA → 宇宙機関 [表の行: 境界]\n1行: 1 → 半角数字 [表の行: 数字]\n1行: 2 → 半角数字 [表の行: 数字]\n1行: foo1bar → 最短 [表の行: 非貪欲]'
check "DC-36 extraTerms の PCRE 構文 ((?U))・ASCII \\b・\\d (全角数字除外) が効く" "$ch_pcre_want" "$ch_pcre"
ch_empty_sub=$(printf 'めっちゃ速い。\r\nめっちゃ遅い。\r\n' \
  | HARNESS_EXTRA_TERMS=$'めっちゃ\tめっちゃ\t\tめっちゃ(?=速)' harness_colloquial_hits)
check "DC-37 空の use と except の列保持・CRLF 行末正規化 (1行目を除外し2行目だけ検出)" "2行: めっちゃ →  [表の行: めっちゃ]" "$ch_empty_sub"
ch_unicode_exc=$(printf '１２３個。\n数個。\n' \
  | HARNESS_EXTRA_TERMS=$'個\t個\t点\t\\d+個' harness_colloquial_hits)
check "DC-37b except の Unicode \\d (1行目の全角数字を除外し2行目だけ検出)" "2行: 個 → 点 [表の行: 個]" "$ch_unicode_exc"
ch_neg_max=$(printf '枠は足りる。\n' | HARNESS_HITS_MAX=-1 harness_colloquial_hits)
check "DC-38 HARNESS_HITS_MAX=-1 は 0 件を返す" "" "$ch_neg_max"
run "DD-16 日付の行が 3 千行ある文 -> block (141 で終わらない)" 2 draft-precheck.sh "$DPCOL" "$IN/dc-many-d.json" "本文の日付検出"
run "DD-17 記録の節でない見出しの日付 -> block" 2 draft-precheck.sh "$DPCOL" "$IN/dc-d-head.json" "本文の日付検出"
run "DD-18 記録の節の中の、深い見出しの下の日付 -> pass" 0 draft-precheck.sh "$DPCOL" "$IN/dc-d-nest.json"
run "DD-19 先頭に | が無い表の日付 -> pass" 0 draft-precheck.sh "$DPCOL" "$IN/dc-d-tbl2.json"
run "DD-20 <title> の行は表として扱わない -> block" 2 draft-precheck.sh "$DPCOL" "$IN/dc-d-title.json" "本文の日付検出"
run "DD-21 日付と「時点」の間に空白がある -> pass" 0 draft-precheck.sh "$DPCOL" "$IN/dc-d-asofsp.json"
run "DD-22 URL の直後の「。」の後ろの日付は見る -> block" 2 draft-precheck.sh "$DPCOL" "$IN/dc-d-url.json" "本文の日付検出"
run "DD-23 Edit で、既にある日付の行と同じ行を追加する -> block" 2 draft-precheck.sh "$DPCOL" "$IN/dc-e-same.json" "本文の日付検出"
run "DD-24 MultiEdit で、本文に日付の文を追加する -> block" 2 draft-precheck.sh "$DPCOL" "$IN/dc-m-date.json" "2026-08-20"
run "DD-25 MultiEdit と replace_all で、日付を追加しない -> pass" 0 draft-precheck.sh "$DPCOL" "$IN/dc-m-ok.json"
run "DD-26 recordHeadings の正規表現が読めない -> block" 2 draft-precheck.sh "$CFG_BADH" "$IN/dc-date.json" "正規表現を読めません"
run "DD-27 dates.targets が配列でない -> block" 2 draft-precheck.sh "$CFG_BADD" "$IN/dc-date.json" "設定の誤り"
rm -f "$DESIGN" "$STRICT"

echo
echo "== draft-bash-write-check =="
db_in() { bash_input "${3:-$TR/rr-noread.jsonl}" "$PROJ" "$2" > "$IN/db-$1.json"; }
db_in sed     "sed -i 's/a/b/' docs/drafts/report-draft.md"
db_in sed-n   "sed -i 's/a/b/' docs/notion/network.md"
db_in redir   "echo 追記 >> docs/drafts/report-draft.md"
db_in py      "python3 -c \"open('docs/drafts/report-draft.md','w').write('x')\""
db_in py-read "python3 -c \"print(len(open('docs/drafts/report-draft.md').read()))\""
db_in cp-in   "cp /tmp/new.md docs/drafts/report-draft.md"
db_in cp-out  "cp docs/drafts/report-draft.md /tmp/"
db_in mv-in   "mv /tmp/new.md docs/drafts/report-draft.md"
db_in mv-out  "mv docs/drafts/report-draft.md /tmp/old.md"
db_in gitmv   "git mv docs/drafts/a-draft.md docs/drafts/b-draft.md"
db_in gitapply "git apply --directory=docs/drafts/ /tmp/x.patch"
db_in grep    "grep -n 追加 docs/drafts/a-draft.md > /tmp/out"
db_in git     "git add docs/drafts/report-draft.md && git commit -m x"
db_in gitco   "git checkout -- docs/drafts/report-draft.md"
db_in rm      "rm docs/drafts/old-draft.md"
db_in other   "sed -i 's/a/b/' docs/logs/work.md"
db_in text    "printf 'docs/drafts/ のファイルは sed -i で書き換えない' >> docs/logs/work.md"
db_in bypass  "git mv docs/drafts/a-draft.md docs/drafts/b-draft.md" "$TR/dp-bypass.jsonl"
run "DB-1 検査のキーを書いていない設定で sed -i -> pass" 0 draft-bash-write-check.sh "$CFG" "$IN/db-sed.json"
run "DB-2 main の examples と同じ設定で sed -i -> pass" 0 draft-bash-write-check.sh "$EXMAIN" "$IN/db-sed-n.json"
run "DB-3 今の examples (false) で sed -i -> pass" 0 draft-bash-write-check.sh "$EX" "$IN/db-sed-n.json"
run "DB-4 sed -i -> block" 2 draft-bash-write-check.sh "$DPCOL" "$IN/db-sed.json" "書き換えの停止"
run "DB-5 対象のフォルダーへのリダイレクト -> block" 2 draft-bash-write-check.sh "$DPCOL" "$IN/db-redir.json" "リダイレクト"
run "DB-6 スクリプトでの書き込み -> block" 2 draft-bash-write-check.sh "$DPCOL" "$IN/db-py.json" "スクリプト"
run "DB-7 スクリプトでの読み取り -> pass" 0 draft-bash-write-check.sh "$DPCOL" "$IN/db-py-read.json"
run "DB-8 cp のコピー先が対象 -> block" 2 draft-bash-write-check.sh "$DPCOL" "$IN/db-cp-in.json" "コピー先"
run "DB-9 cp のコピー元が対象 -> pass" 0 draft-bash-write-check.sh "$DPCOL" "$IN/db-cp-out.json"
run "DB-10 mv の移動先が対象 -> block" 2 draft-bash-write-check.sh "$DPCOL" "$IN/db-mv-in.json" "移動先"
run "DB-11 mv で対象の外へ出す -> pass" 0 draft-bash-write-check.sh "$DPCOL" "$IN/db-mv-out.json"
run "DB-12 git mv -> block" 2 draft-bash-write-check.sh "$DPCOL" "$IN/db-gitmv.json" "移動先"
run "DB-13 git apply -> block" 2 draft-bash-write-check.sh "$DPCOL" "$IN/db-gitapply.json" "git apply"
run "DB-14 grep の結果を、ほかの場所へリダイレクト -> pass" 0 draft-bash-write-check.sh "$DPCOL" "$IN/db-grep.json"
run "DB-15 git add と commit -> pass" 0 draft-bash-write-check.sh "$DPCOL" "$IN/db-git.json"
run "DB-16 git checkout -> pass" 0 draft-bash-write-check.sh "$DPCOL" "$IN/db-gitco.json"
run "DB-17 rm -> pass" 0 draft-bash-write-check.sh "$DPCOL" "$IN/db-rm.json"
run "DB-18 対象でないフォルダーの sed -i -> pass" 0 draft-bash-write-check.sh "$DPCOL" "$IN/db-other.json"
run "DB-19 本文にパスと sed -i の文字があり、書く先は別 -> pass" 0 draft-bash-write-check.sh "$DPCOL" "$IN/db-text.json"
run "DB-20 バイパスの文字列だけの行で git mv -> pass" 0 draft-bash-write-check.sh "$DPCOL" "$IN/db-bypass.json"
run "DB-21 設定ファイルなし -> pass" 0 draft-bash-write-check.sh "$NOCFG" "$IN/db-sed.json"
run "DB-22 設定ファイルが壊れている -> block" 2 draft-bash-write-check.sh "$BROKEN" "$IN/db-sed.json" "設定ファイルが読めません"
db_in sed-e    "sed -e s/a/b/ -i docs/drafts/a-draft.md"
db_in sed-path "/bin/sed -i s/a/b/ docs/drafts/a-draft.md"
db_in cp-t     "cp -t docs/drafts/ /tmp/a.md"
db_in cp-opt   "cp /tmp/a.md docs/drafts/a-draft.md --verbose"
db_in cp-opt-o "cp docs/drafts/a-draft.md /tmp/ -v"
db_in py-x     "python3 -c \"open('docs/drafts/a-draft.md','x')\""
db_in py-wname "python3 -c \"print(open('docs/drafts/work-draft.md').read())\""
db_in tee-in   "tee /tmp/out < docs/drafts/a-draft.md"
db_in tee      "echo x | tee docs/drafts/a-draft.md"
db_in gitrs    "git restore --source=HEAD~1 --worktree docs/drafts/a-draft.md"
run "DB-23 sed の -i が、ほかの引数の後にある -> block" 2 draft-bash-write-check.sh "$DPCOL" "$IN/db-sed-e.json" "書き換えの停止"
run "DB-24 実行ファイルのパス付きの sed -i -> block" 2 draft-bash-write-check.sh "$DPCOL" "$IN/db-sed-path.json" "書き換えの停止"
run "DB-25 cp -t でコピー先が対象 -> block" 2 draft-bash-write-check.sh "$DPCOL" "$IN/db-cp-t.json" "コピー先"
run "DB-26 cp のコピー先の後ろにオプション -> block" 2 draft-bash-write-check.sh "$DPCOL" "$IN/db-cp-opt.json" "コピー先"
run "DB-27 cp のコピー元が対象で、後ろにオプション -> pass" 0 draft-bash-write-check.sh "$DPCOL" "$IN/db-cp-opt-o.json"
run "DB-28 open の 'x' のモード -> block" 2 draft-bash-write-check.sh "$DPCOL" "$IN/db-py-x.json" "スクリプト"
run "DB-29 名前が w で始まるファイルの読み取り -> pass" 0 draft-bash-write-check.sh "$DPCOL" "$IN/db-py-wname.json"
run "DB-30 tee の入力のリダイレクトの元が対象 -> pass" 0 draft-bash-write-check.sh "$DPCOL" "$IN/db-tee-in.json"
run "DB-31 tee の書く先が対象 -> block" 2 draft-bash-write-check.sh "$DPCOL" "$IN/db-tee.json" "tee"
run "DB-32 git restore は対象外 (README の限界) -> pass" 0 draft-bash-write-check.sh "$DPCOL" "$IN/db-gitrs.json"
run "DB-33 bashWriteDirs が配列でない -> block" 2 draft-bash-write-check.sh "$CFG_BADB" "$IN/db-sed.json" "設定の誤り"

echo
echo "== sdd-commit-check =="
SDD_PROJ="$W/sdd-proj"
SDD_OTHER="$W/other"
mkdir -p "$SDD_PROJ/.claude" "$SDD_PROJ/.agents/skills/sdd-check/scripts" "$SDD_PROJ/docs" "$SDD_PROJ/scripts" "$SDD_OTHER"
cat > "$SDD_PROJ/scripts/sdd-ok.py" <<'PY'
import sys
print("SDD CHECK OK:", " ".join(sys.argv[1:]))
sys.exit(0)
PY
cat > "$SDD_PROJ/scripts/sdd-ng.py" <<'PY'
import sys
print("ERROR: AC-LOGIN-001 に対応する @ac タグがテストに見つかりません", file=sys.stderr)
print("ARGS:", " ".join(sys.argv[1:]))
sys.exit(1)
PY
cp "$SDD_PROJ/scripts/sdd-ng.py" "$SDD_PROJ/.agents/skills/sdd-check/scripts/sdd-check.py"
printf '{"version":1}\n' > "$SDD_PROJ/docs/sdd.json"

SDD_OFF="$SDD_PROJ/.claude/harness-off.json"
SDD_OK="$SDD_PROJ/.claude/harness-ok.json"
SDD_NG="$SDD_PROJ/.claude/harness-ng.json"
SDD_AUTO="$SDD_PROJ/.claude/harness-auto.json"
SDD_MISS="$SDD_PROJ/.claude/harness-miss.json"
SDD_BADARGS="$SDD_PROJ/.claude/harness-badargs.json"
SDD_FALSE_SCRIPT="$SDD_PROJ/.claude/harness-false-script.json"
SDD_NUM_SCRIPT="$SDD_PROJ/.claude/harness-num-script.json"
SDD_FALSE_ARGS="$SDD_PROJ/.claude/harness-false-args.json"
SDD_NUM_ARGS="$SDD_PROJ/.claude/harness-num-args.json"
jq '.sddGate={enabled:false, checkScript:"scripts/sdd-ng.py", args:["docs/sdd.json","--code","--diff"]}' "$CFG" > "$SDD_OFF"
jq '.sddGate={enabled:true,  checkScript:"scripts/sdd-ok.py", args:["docs/sdd.json","--code","--diff"]}' "$CFG" > "$SDD_OK"
jq '.sddGate={enabled:true,  checkScript:"scripts/sdd-ng.py", args:["docs/sdd.json","--code","--diff"]}' "$CFG" > "$SDD_NG"
jq '.sddGate={enabled:true}' "$CFG" > "$SDD_AUTO"
jq '.sddGate={enabled:true,  checkScript:"scripts/no-such-sdd-check.py"}' "$CFG" > "$SDD_MISS"
jq '.sddGate={enabled:true,  checkScript:"scripts/sdd-ok.py", args:"docs/sdd.json"}' "$CFG" > "$SDD_BADARGS"
jq '.sddGate={enabled:true,  checkScript:false}' "$CFG" > "$SDD_FALSE_SCRIPT"
jq '.sddGate={enabled:true,  checkScript:123}' "$CFG" > "$SDD_NUM_SCRIPT"
jq '.sddGate={enabled:true,  checkScript:"scripts/sdd-ok.py", args:false}' "$CFG" > "$SDD_FALSE_ARGS"
jq '.sddGate={enabled:true,  checkScript:"scripts/sdd-ok.py", args:[123]}' "$CFG" > "$SDD_NUM_ARGS"

{ mk_user "コミットして"; mk_toolres; } > "$TR/sdd-normal.jsonl"
{ mk_user "$(printf '緊急なのでコミットして\n[hook-bypass: sdd-check]')"; mk_toolres; } > "$TR/sdd-bypass.jsonl"
{ mk_user "$(printf '緊急なのでコミットして\n[hook-bypass: sdd-check]')"
  mk_tool t_py Bash '{"command":"pytest -q"}'; mk_toolres_id t_py
  mk_tool t_fail Bash '{"command":"git commit -m \"failed attempt\""}'; mk_toolres_id t_fail true
} > "$TR/sdd-bypass-pre.jsonl"
{ mk_user "$(printf '緊急なのでコミットして\n[hook-bypass: sdd-check]')"
  mk_tool t_c1 Bash '{"command":"git commit -m \"first\""}'; mk_toolres_id t_c1
} > "$TR/sdd-bypass-used.jsonl"
{ mk_user "「[hook-bypass: sdd-check] とは」を教えて"; mk_toolres; } > "$TR/sdd-quote.jsonl"

sdd_in() { bash_input "${3:-$TR/sdd-normal.jsonl}" "$SDD_PROJ" "$2" > "$IN/sdd-$1.json"; }
sdd_in commit       'git commit -m "feat: add"'
sdd_in commit-am    'git commit -am "feat: add"'
sdd_in commit-c     'git -C . commit -m "feat: add"'
sdd_in chain        'git add -A && git commit -m "feat: add"'
sdd_in pr           'gh pr create --title "feat: add" --body "summary"'
sdd_in status       'git status'
sdd_in pytest       'pytest -q'
sdd_in help-git     'git commit --help'
sdd_in help-gh      'gh pr create -h'
sdd_in dry-run      'git commit --dry-run'
sdd_in dry-run-msg  'git commit -m "--dry-run"'
sdd_in git-ver      'git --version'
sdd_in cmd-v        'command -v git'
sdd_in pr-list      'gh pr list'
sdd_in echo         'echo "git commit -m test"'
sdd_in heredoc      "$(printf 'cat <<\x27EOF\x27 > /tmp/sdd-note.md\ngit commit -m "example"\nEOF')"
sdd_in cmdsub       'msg=$(git commit -m test)'
sdd_in backtick     'msg=`git commit -m test`'
sdd_in subshell     '(git commit -m ok)'
sdd_in bash-c       'bash -c "gh pr create --fill"'
sdd_in sh-lc        "sh -lc 'git commit -m ok'"
sdd_in redir-lead   '>result git commit -m ok'
sdd_in redir-mid    'git 2>/dev/null commit -m ok'
sdd_in exec-wrap    'exec git commit -m xx'
sdd_in cmd-wrap     'command git commit -m xx'
sdd_in env-wrap     'env GIT_AUTHOR_NAME=x git commit -m xx'
sdd_in nice-wrap    'nice -n 5 nohup timeout 10 git commit -m xx'
sdd_in quoted-hd    'echo "<<EOF" && git commit -m ok'
sdd_in unclosed     'echo "unclosed && git commit -m ok'
sdd_in other-c      'git -C ../other commit -m "feat: out"'
sdd_in other-c2     'git -C . -C ../other commit -m "feat: out"'
sdd_in other-wt     'git --work-tree=../other commit -m "feat: out"'
sdd_in other-cd     'cd ../other && git commit -m "feat: out"'
sdd_in bypass       'git commit -m "feat: add"' "$TR/sdd-bypass.jsonl"
sdd_in bypass-pre   'git commit -m "feat: add"' "$TR/sdd-bypass-pre.jsonl"
sdd_in bypass-2nd   'git commit -m "feat: second"' "$TR/sdd-bypass-used.jsonl"
sdd_in bypass-2ndpr 'gh pr create --title "feat: pr" --body "summary"' "$TR/sdd-bypass-used.jsonl"
sdd_in quote        'git commit -m "feat: add"' "$TR/sdd-quote.jsonl"
write_input "$TR/sdd-normal.jsonl" "$SDD_PROJ" "$SDD_PROJ/README.md" "x" > "$IN/sdd-write.json"

run "SDD-1 sddGate 未設定 (既定) で git commit -> pass" 0 sdd-commit-check.sh "$CFG" "$IN/sdd-commit.json"
run "SDD-2 sddGate.enabled:false (examples) で git commit -> pass" 0 sdd-commit-check.sh "$EX" "$IN/sdd-commit.json"
run "SDD-3 sddGate.enabled:false (明示) で git commit -> pass" 0 sdd-commit-check.sh "$SDD_OFF" "$IN/sdd-commit.json"
run "SDD-4 enabled:true + git status -> pass" 0 sdd-commit-check.sh "$SDD_NG" "$IN/sdd-status.json"
run "SDD-5 enabled:true + pytest -> pass" 0 sdd-commit-check.sh "$SDD_NG" "$IN/sdd-pytest.json"
run "SDD-6 enabled:true + git commit --help -> pass" 0 sdd-commit-check.sh "$SDD_NG" "$IN/sdd-help-git.json"
run "SDD-7 enabled:true + gh pr create -h -> pass" 0 sdd-commit-check.sh "$SDD_NG" "$IN/sdd-help-gh.json"
run "SDD-8 enabled:true + gh pr list -> pass" 0 sdd-commit-check.sh "$SDD_NG" "$IN/sdd-pr-list.json"
run "SDD-9 enabled:true + echo の文字列中 -> pass" 0 sdd-commit-check.sh "$SDD_NG" "$IN/sdd-echo.json"
run "SDD-10 enabled:true + heredoc 本文中の git commit -> pass" 0 sdd-commit-check.sh "$SDD_NG" "$IN/sdd-heredoc.json"
run "SDD-11 enabled:true + Bash 以外のツール -> pass" 0 sdd-commit-check.sh "$SDD_NG" "$IN/sdd-write.json"
run "SDD-12 enabled:true + チェッカー exit 1 + git commit -> block" 2 sdd-commit-check.sh "$SDD_NG" "$IN/sdd-commit.json" "[SDD 仕様整合ゲート]"
run "SDD-13 enabled:true + チェッカー exit 1 + エラー詳細と ID 案内" 2 sdd-commit-check.sh "$SDD_NG" "$IN/sdd-commit.json" "CMP-*・FLW-*"
run "SDD-14 enabled:true + チェッカー exit 1 + gh pr create -> block" 2 sdd-commit-check.sh "$SDD_NG" "$IN/sdd-pr.json" "[hook-bypass: sdd-check]"
run "SDD-15 enabled:true + チェッカー exit 1 + git -C . commit -> block" 2 sdd-commit-check.sh "$SDD_NG" "$IN/sdd-commit-c.json" "[SDD 仕様整合ゲート]"
run "SDD-16 enabled:true + チェッカー exit 1 + git add && git commit -> block" 2 sdd-commit-check.sh "$SDD_NG" "$IN/sdd-chain.json" "[SDD 仕様整合ゲート]"
run "SDD-17 enabled:true + チェッカー exit 0 + git commit -> pass" 0 sdd-commit-check.sh "$SDD_OK" "$IN/sdd-commit.json"
run "SDD-18 既定 args: 通常 git commit は --staged 付き -> block" 2 sdd-commit-check.sh "$SDD_AUTO" "$IN/sdd-commit.json" $'ARGS: docs/sdd.json --code --diff --staged\n'
run "SDD-18b 既定 args: gh pr create は --staged なし -> block" 2 sdd-commit-check.sh "$SDD_AUTO" "$IN/sdd-pr.json" $'ARGS: docs/sdd.json --code --diff\n'
run "SDD-18c 既定 args: git commit -am は --staged なし -> block" 2 sdd-commit-check.sh "$SDD_AUTO" "$IN/sdd-commit-am.json" $'ARGS: docs/sdd.json --code --diff\n'
run "SDD-18d 既定 args: git add && git commit は --staged なし -> block" 2 sdd-commit-check.sh "$SDD_AUTO" "$IN/sdd-chain.json" $'ARGS: docs/sdd.json --code --diff\n'
rm -f "$SDD_PROJ/docs/sdd.json"
run "SDD-19 docs/sdd.json 無し + 通常 git commit (docs --code --diff --staged) -> block" 2 sdd-commit-check.sh "$SDD_AUTO" "$IN/sdd-commit.json" $'ARGS: docs --code --diff --staged\n'
run "SDD-19b docs/sdd.json 無し + gh pr create (docs --code --diff) -> block" 2 sdd-commit-check.sh "$SDD_AUTO" "$IN/sdd-pr.json" $'ARGS: docs --code --diff\n'
run "SDD-20 チェッカーが見つからない設定不備 -> block" 2 sdd-commit-check.sh "$SDD_MISS" "$IN/sdd-commit.json" "設定不備"
run "SDD-21 args が配列でない設定不備 -> block" 2 sdd-commit-check.sh "$SDD_BADARGS" "$IN/sdd-commit.json" "設定不備"
run "SDD-22 チェッカー exit 1 + [hook-bypass: sdd-check] 1 回目 -> pass" 0 sdd-commit-check.sh "$SDD_NG" "$IN/sdd-bypass.json"
run "SDD-22b 非コミット/失敗コミット後の 1 回目バイパス -> pass" 0 sdd-commit-check.sh "$SDD_NG" "$IN/sdd-bypass-pre.json"
run "SDD-22c 同一ターン内の 2 回目コミットはバイパス再利用不可 -> block" 2 sdd-commit-check.sh "$SDD_NG" "$IN/sdd-bypass-2nd.json" "[SDD 仕様整合ゲート]"
run "SDD-22d 同一ターン内の 2 回目 PR 作成もバイパス再利用不可 -> block" 2 sdd-commit-check.sh "$SDD_NG" "$IN/sdd-bypass-2ndpr.json" "[SDD 仕様整合ゲート]"
run "SDD-23 チェッカー exit 1 + 文中の引用「[hook-bypass: sdd-check] とは」 -> block" 2 sdd-commit-check.sh "$SDD_NG" "$IN/sdd-quote.json" "[SDD 仕様整合ゲート]"
run "SDD-24 設定ファイルなし -> pass" 0 sdd-commit-check.sh "$NOCFG" "$IN/sdd-commit.json"
run "SDD-25 設定ファイルが壊れている -> block" 2 sdd-commit-check.sh "$BROKEN" "$IN/sdd-commit.json" "設定ファイルが読めません"
run "SDD-26 コマンド置換 msg=\$(git commit ...) -> block" 2 sdd-commit-check.sh "$SDD_NG" "$IN/sdd-cmdsub.json" "[SDD 仕様整合ゲート]"
run "SDD-27 バッククォート msg=\`git commit ...\` -> block" 2 sdd-commit-check.sh "$SDD_NG" "$IN/sdd-backtick.json" "[SDD 仕様整合ゲート]"
run "SDD-28 サブシェル (git commit ...) -> block" 2 sdd-commit-check.sh "$SDD_NG" "$IN/sdd-subshell.json" "[SDD 仕様整合ゲート]"
run "SDD-29 bash -c \"gh pr create --fill\" -> block" 2 sdd-commit-check.sh "$SDD_NG" "$IN/sdd-bash-c.json" "[SDD 仕様整合ゲート]"
run "SDD-30 sh -lc 'git commit -m ok' -> block" 2 sdd-commit-check.sh "$SDD_NG" "$IN/sdd-sh-lc.json" "[SDD 仕様整合ゲート]"
run "SDD-31 先頭リダイレクト >result git commit -> block" 2 sdd-commit-check.sh "$SDD_NG" "$IN/sdd-redir-lead.json" "[SDD 仕様整合ゲート]"
run "SDD-32 途中リダイレクト git 2>/dev/null commit -> block" 2 sdd-commit-check.sh "$SDD_NG" "$IN/sdd-redir-mid.json" "[SDD 仕様整合ゲート]"
run "SDD-33 exec git commit -> block" 2 sdd-commit-check.sh "$SDD_NG" "$IN/sdd-exec-wrap.json" "[SDD 仕様整合ゲート]"
run "SDD-34 command git commit -> block" 2 sdd-commit-check.sh "$SDD_NG" "$IN/sdd-cmd-wrap.json" "[SDD 仕様整合ゲート]"
run "SDD-35 env K=V git commit -> block" 2 sdd-commit-check.sh "$SDD_NG" "$IN/sdd-env-wrap.json" "[SDD 仕様整合ゲート]"
run "SDD-36 nice / nohup / timeout git commit -> block" 2 sdd-commit-check.sh "$SDD_NG" "$IN/sdd-nice-wrap.json" "[SDD 仕様整合ゲート]"
run "SDD-37 クォート内の <<EOF 誤認防止 (echo \"<<EOF\" && git commit) -> block" 2 sdd-commit-check.sh "$SDD_NG" "$IN/sdd-quoted-hd.json" "[SDD 仕様整合ゲート]"
run "SDD-38 未閉鎖クォート + git は安全側ブロック -> block" 2 sdd-commit-check.sh "$SDD_OK" "$IN/sdd-unclosed.json" "[SDD 仕様整合ゲート]"
run "SDD-39 git commit --dry-run はブロックしない -> pass" 0 sdd-commit-check.sh "$SDD_NG" "$IN/sdd-dry-run.json"
run "SDD-40 git commit -m \"--dry-run\" (メッセージ値) はブロック -> block" 2 sdd-commit-check.sh "$SDD_NG" "$IN/sdd-dry-run-msg.json" "[SDD 仕様整合ゲート]"
run "SDD-41 git --version / command -v git はブロックしない -> pass" 0 sdd-commit-check.sh "$SDD_NG" "$IN/sdd-git-ver.json"
run "SDD-41b command -v git はブロックしない -> pass" 0 sdd-commit-check.sh "$SDD_NG" "$IN/sdd-cmd-v.json"
run "SDD-42 git -C ../other commit は合格チェッカーでも素通りせずブロック -> block" 2 sdd-commit-check.sh "$SDD_OK" "$IN/sdd-other-c.json" "プロジェクトルート"
run "SDD-43 複数 -C (git -C . -C ../other commit) もブロック -> block" 2 sdd-commit-check.sh "$SDD_OK" "$IN/sdd-other-c2.json" "プロジェクトルート"
run "SDD-44 git --work-tree=../other commit もブロック -> block" 2 sdd-commit-check.sh "$SDD_OK" "$IN/sdd-other-wt.json" "プロジェクトルート"
run "SDD-45 cd ../other && git commit もブロック -> block" 2 sdd-commit-check.sh "$SDD_OK" "$IN/sdd-other-cd.json" "プロジェクトルート"
run "SDD-46 checkScript: false は設定エラー -> block" 2 sdd-commit-check.sh "$SDD_FALSE_SCRIPT" "$IN/sdd-commit.json" "設定不備"
run "SDD-47 checkScript: 123 は設定エラー -> block" 2 sdd-commit-check.sh "$SDD_NUM_SCRIPT" "$IN/sdd-commit.json" "設定不備"
run "SDD-48 args: false は設定エラー -> block" 2 sdd-commit-check.sh "$SDD_FALSE_ARGS" "$IN/sdd-commit.json" "設定不備"
run "SDD-49 args: [123] は設定エラー -> block" 2 sdd-commit-check.sh "$SDD_NUM_ARGS" "$IN/sdd-commit.json" "設定不備"

if bash "$SCRIPT_DIR/project-hooks-relay.test.sh" >/dev/null 2>&1; then
  check "RELAY プロジェクトの hook の中継 (tests/project-hooks-relay.test.sh)" 0 0
else
  check "RELAY プロジェクトの hook の中継 (tests/project-hooks-relay.test.sh)" 0 1
fi

echo
echo "PASS ${pass} / FAIL ${fail}"
if [[ "$fail" -ne 0 ]]; then
  exit 1
fi
exit 0
