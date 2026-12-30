#!/bin/bash
# harness-ja 共通: 利用側プロジェクトの .claude/harness.json を読む。
# 各 hook は `source "$(dirname "${BASH_SOURCE[0]}")/lib/config.sh"` で取り込む。
# Bash 3.2 以降 (macOS 標準 /bin/bash を含む) で動作するよう連想配列 (declare -A / -v) は使わない。
#
# 使い方:
#   harness_load_config "$hook_input_json"   # cwd / CLAUDE_PROJECT_DIR から設定ファイルを特定し入力・主要設定を一括抽出
#   harness_config_guard pre                 # 設定ファイルが壊れているときの共通の止め方
#   cfg '.cloudChange.enabled' 'true'        # jq フィルタで値を取る。null なら第 2 引数の既定値
#   cfg_list '.draftPrecheck.bannedTerms[]?' # 配列を 1 行 1 要素で出す
#   cfg_enabled '.cloudChange'               # 設定ファイルがあり .enabled が false でなければ 0
#   cfg_enabled_optin '.noInlinePowershell'  # .enabled が true のときだけ 0 (既定は無効)

HARNESS_CONFIG_PATH=""
HARNESS_CONFIG_JSON="{}"
HARNESS_CONFIG_BROKEN=0

# harness_load_config が入力 JSON から一括抽出した共通フィールド
HARNESS_IN_TOOL=""
HARNESS_IN_CWD=""
HARNESS_IN_TRANSCRIPT=""
HARNESS_IN_AGENT_ID=""
HARNESS_IN_STOP_ACTIVE="false"
HARNESS_IN_INPUT_TYPE="null"
HARNESS_IN_FILE_PATH=""
HARNESS_IN_COMMAND=""
HARNESS_IN_CONTENT=""
HARNESS_SDD_GATE_STATE="unset"
_HARNESS_LOADED_INPUT=""
_HARNESS_CACHED_JSON=""

# Bash 3.2 互換の事前抽出キャッシュ変数 (_H_C0 .. _H_C33)
_harness_clear_cfg_cache() {
  _HARNESS_CACHED_JSON=""
  _H_C0="";  _H_C1="";  _H_C2="";  _H_C3="";  _H_C4="";  _H_C5="";  _H_C6=""
  _H_C7="";  _H_C8="";  _H_C9="";  _H_C10=""; _H_C11=""; _H_C12=""; _H_C13=""
  _H_C14=""; _H_C15=""; _H_C16=""; _H_C17=""; _H_C18=""; _H_C19=""; _H_C20=""
  _H_C21=""; _H_C22=""; _H_C23=""; _H_C24=""; _H_C25=""; _H_C26=""; _H_C27=""
  _H_C28=""; _H_C29=""; _H_C30=""; _H_C31=""; _H_C32=""; _H_C33=""
}
_harness_clear_cfg_cache

_harness_populate_cfg_cache() {
  _H_C0="$1";   _H_C1="$2";   _H_C2="$3";   _H_C3="$4";   _H_C4="$5";   _H_C5="$6";   _H_C6="$7"
  _H_C7="$8";   _H_C8="$9";   _H_C9="${10}"; _H_C10="${11}"; _H_C11="${12}"; _H_C12="${13}"; _H_C13="${14}"
  _H_C14="${15}"; _H_C15="${16}"; _H_C16="${17}"; _H_C17="${18}"; _H_C18="${19}"; _H_C19="${20}"; _H_C20="${21}"
  _H_C21="${22}"; _H_C22="${23}"; _H_C23="${24}"; _H_C24="${25}"; _H_C25="${26}"; _H_C26="${27}"; _H_C27="${28}"
  _H_C28="${29}"; _H_C29="${30}"; _H_C30="${31}"; _H_C31="${32}"; _H_C32="${33}"; _H_C33="${34}"
  _HARNESS_CACHED_JSON="$HARNESS_CONFIG_JSON"
}

# jq 共通定義:
# - 引数は値渡し ($v) ではなくフィルタ渡し (f) にし、式評価時の型エラーも個別の try ... catch で捕捉する
# - 入力値に含まれる NUL (\u0000) は Bash の $(jq -r ...) と同じく除去してから区切り用の \u0000 を付与し、
#   区切り衝突によるフィールドずれ (設定キャッシュ上書き) を防止する
_HARNESS_JQ_DEFS='
  def clean: gsub("\u0000"; "") | sub("\n+$"; "");
  def s(f): (try f catch "") | if . == null or . == false then "" elif type == "string" then . else tostring end | clean;
  def val(f): (try (f // "") catch "") | if . == null or . == false then "" elif type == "string" then . else tostring end | clean;
  def en(f): (try (if (f).enabled == false then "false" else "true" end) catch "true");
  def optin(f): (try (if (f).enabled == true then "true" else "false" end) catch "false");
  def flg(f): (try ((f) | if . == null then "" else tostring end) catch "") | clean;
  def sdd_state(f): (try (
    (f) as $g
    | if ($g == null) then "unset"
      elif ($g | type) != "object" then "invalid_gate"
      elif ($g | has("enabled")) and ($g.enabled != null) and (($g.enabled | type) != "boolean") then "invalid_enabled"
      elif ($g.enabled == true) then "enabled"
      else "disabled" end
  ) catch "invalid_gate");
  def extract_in($in):
    (if ($in | type) == "object" then $in else {} end) as $o
    | s($o.tool_name // "") as $tn
    | ($o.tool_input | type) as $it
    | (if $it == "object" then $o.tool_input else {} end) as $ti
    | (if $tn == "Write" then s($ti.content // "")
       elif $tn == "Edit" then s($ti.new_string // "")
       elif $tn == "MultiEdit" then (try ([($ti.edits // [])[]? | .new_string] | join("\n") | clean) catch "")
       else "" end) as $content
    | [
        $tn,
        s($o.cwd // ""),
        s($o.transcript_path // ""),
        s($o.agent_id // ""),
        (($o.stop_hook_active // false) | tostring | clean),
        $it,
        s($ti.file_path // $ti.path // ""),
        s($ti.command // ""),
        $content
      ];
  def extract_cfg($c):
    [
      val($c.principal),
      en($c.cloudChange),
      en($c.harnessChange),
      en($c.draftPrecheck),
      en($c.requireReading),
      en($c.sendGate),
      en($c.toolResultCheck),
      optin($c.noInlinePowershell),
      optin($c.noInlinePowershell.pasteRun),
      val($c.cloudChange.projects | length),
      val($c.harnessChange.token),
      val($c.draftPrecheck.targets | length),
      val($c.draftPrecheck.toolRules | length),
      val($c.draftPrecheck.honorific.name),
      val($c.draftPrecheck.honorific.suffix),
      val($c.draftPrecheck.dates.recordHeadings),
      val($c.requireReading.rules | length),
      val($c.requireReading.toolRules | length),
      val($c.requireReading.onMissingTranscript),
      val($c.sendGate.mode),
      val($c.sendGate.draftHint),
      val($c.noInlinePowershell.scriptDirHint),
      val($c.noInlinePowershell.cwdMatch),
      flg($c.draftPrecheck.checks.bannedTerms),
      flg($c.draftPrecheck.checks.internalPaths),
      flg($c.draftPrecheck.checks.extensions),
      flg($c.draftPrecheck.checks.typography),
      flg($c.draftPrecheck.checks.honorific),
      flg($c.draftPrecheck.checks.externalAi),
      flg($c.draftPrecheck.checks.longIdentifiers),
      flg($c.draftPrecheck.checks.colloquialTerms),
      flg($c.draftPrecheck.checks.dates),
      flg($c.draftPrecheck.checks.bashWrites),
      val($c.toolResultCheck.rules | length),
      sdd_state($c.sddGate)
    ];
'

harness_load_config() {
  local input="${1:-}" dir="" item
  local -a fields=()
  HARNESS_CONFIG_PATH=""
  HARNESS_CONFIG_JSON="{}"
  HARNESS_CONFIG_BROKEN=0
  HARNESS_IN_TOOL=""
  HARNESS_IN_CWD=""
  HARNESS_IN_TRANSCRIPT=""
  HARNESS_IN_AGENT_ID=""
  HARNESS_IN_STOP_ACTIVE="false"
  HARNESS_IN_INPUT_TYPE="null"
  HARNESS_IN_FILE_PATH=""
  HARNESS_IN_COMMAND=""
  HARNESS_IN_CONTENT=""
  HARNESS_SDD_GATE_STATE="unset"
  _HARNESS_LOADED_INPUT="$input"
  _harness_clear_cfg_cache

  if [[ -n "${HARNESS_CONFIG:-}" && -f "${HARNESS_CONFIG}" ]]; then
    HARNESS_CONFIG_PATH="${HARNESS_CONFIG}"
  elif [[ -n "${CLAUDE_PROJECT_DIR:-}" && -f "${CLAUDE_PROJECT_DIR}/.claude/harness.json" ]]; then
    HARNESS_CONFIG_PATH="${CLAUDE_PROJECT_DIR}/.claude/harness.json"
  fi

  if [[ -n "$HARNESS_CONFIG_PATH" ]]; then
    while IFS= read -r -d '' item; do
      fields+=("$item")
    done < <(printf '%s' "$input" | jq -j -R -s --rawfile cfg_raw "$HARNESS_CONFIG_PATH" "$_HARNESS_JQ_DEFS"'
      (try fromjson catch {}) as $in
      | (try ($cfg_raw | fromjson | {ok: "1", json: (tojson | gsub("\u0000"; "")), c: .}) catch {ok: "0", json: "{}", c: {}}) as $parsed
      | (extract_in($in) + [$parsed.ok, $parsed.json] + extract_cfg($parsed.c))
      | map(. + "\u0000") | join("")
    ' 2>/dev/null || true)

    if (( ${#fields[@]} == 46 )); then
      HARNESS_IN_TOOL="${fields[0]}"
      HARNESS_IN_CWD="${fields[1]}"
      HARNESS_IN_TRANSCRIPT="${fields[2]}"
      HARNESS_IN_AGENT_ID="${fields[3]}"
      HARNESS_IN_STOP_ACTIVE="${fields[4]}"
      HARNESS_IN_INPUT_TYPE="${fields[5]}"
      HARNESS_IN_FILE_PATH="${fields[6]}"
      HARNESS_IN_COMMAND="${fields[7]}"
      HARNESS_IN_CONTENT="${fields[8]}"
      if [[ "${fields[9]}" == "1" ]]; then
        HARNESS_CONFIG_BROKEN=0
        HARNESS_CONFIG_JSON="${fields[10]}"
        _harness_populate_cfg_cache "${fields[@]:11:34}"
        HARNESS_SDD_GATE_STATE="${fields[45]}"
      else
        HARNESS_CONFIG_BROKEN=1
        HARNESS_CONFIG_JSON="{}"
      fi
    else
      # 抽出要素数が一致しない異常時はフェイルクローズで停止対象にする
      HARNESS_CONFIG_BROKEN=1
      HARNESS_CONFIG_JSON="{}"
    fi
    return 0
  fi

  # パス未確定時: まず入力 JSON を 1 回の jq で読み、cwd を絶対パスへ解決してから親ディレクトリを辿る
  while IFS= read -r -d '' item; do
    fields+=("$item")
  done < <(printf '%s' "$input" | jq -j -R -s "$_HARNESS_JQ_DEFS"'
    (try fromjson catch {}) as $in
    | extract_in($in) | map(. + "\u0000") | join("")
  ' 2>/dev/null || true)

  if (( ${#fields[@]} == 9 )); then
    HARNESS_IN_TOOL="${fields[0]}"
    HARNESS_IN_CWD="${fields[1]}"
    HARNESS_IN_TRANSCRIPT="${fields[2]}"
    HARNESS_IN_AGENT_ID="${fields[3]}"
    HARNESS_IN_STOP_ACTIVE="${fields[4]}"
    HARNESS_IN_INPUT_TYPE="${fields[5]}"
    HARNESS_IN_FILE_PATH="${fields[6]}"
    HARNESS_IN_COMMAND="${fields[7]}"
    HARNESS_IN_CONTENT="${fields[8]}"
  else
    HARNESS_CONFIG_BROKEN=1
    HARNESS_CONFIG_JSON="{}"
    return 0
  fi

  dir="${HARNESS_IN_CWD:-$PWD}"
  if [[ "$dir" != /* ]]; then
    if [[ -d "$dir" ]]; then
      dir=$(cd "$dir" 2>/dev/null && pwd || printf '%s/%s' "${PWD%/}" "${dir#./}")
    else
      dir="${PWD%/}/${dir#./}"
    fi
  fi
  dir="${dir%/}"
  while [[ -n "$dir" && "$dir" != "/" ]]; do
    if [[ -f "$dir/.claude/harness.json" ]]; then
      HARNESS_CONFIG_PATH="$dir/.claude/harness.json"
      break
    fi
    dir="${dir%/*}"
  done
  if [[ -z "$HARNESS_CONFIG_PATH" && -f "/.claude/harness.json" ]]; then
    HARNESS_CONFIG_PATH="/.claude/harness.json"
  fi

  if [[ -n "$HARNESS_CONFIG_PATH" ]]; then
    local -a cfields=()
    while IFS= read -r -d '' item; do
      cfields+=("$item")
    done < <(jq -j -R -s "$_HARNESS_JQ_DEFS"'
      (try (fromjson | {ok: "1", json: (tojson | gsub("\u0000"; "")), c: .}) catch {ok: "0", json: "{}", c: {}}) as $parsed
      | ([$parsed.ok, $parsed.json] + extract_cfg($parsed.c))
      | map(. + "\u0000") | join("")
    ' "$HARNESS_CONFIG_PATH" 2>/dev/null || true)

    if (( ${#cfields[@]} == 37 )) && [[ "${cfields[0]}" == "1" ]]; then
      HARNESS_CONFIG_BROKEN=0
      HARNESS_CONFIG_JSON="${cfields[1]}"
      _harness_populate_cfg_cache "${cfields[@]:2:34}"
      HARNESS_SDD_GATE_STATE="${cfields[36]}"
    else
      HARNESS_CONFIG_JSON="{}"
      HARNESS_CONFIG_BROKEN=1
    fi
  fi
}

# harness_config_guard <pre|stop>
harness_config_guard() {
  [[ "$HARNESS_CONFIG_BROKEN" -eq 1 ]] || return 0
  printf '設定ファイルが読めません: %s\n' "$HARNESS_CONFIG_PATH" >&2
  if [[ "${1:-pre}" == "stop" ]]; then
    exit 0
  fi
  exit 2
}

# cfg <jq filter> [default]
cfg() {
  local filter="$1" default="${2:-}" val="" hit=0
  if [[ -n "$_HARNESS_CACHED_JSON" && "$HARNESS_CONFIG_JSON" == "$_HARNESS_CACHED_JSON" ]]; then
    hit=1
    case "$filter" in
      '.principal') val="$_H_C0" ;;
      '.cloudChange.projects | length') val="$_H_C9" ;;
      '.harnessChange.token') val="$_H_C10" ;;
      '.draftPrecheck.targets | length') val="$_H_C11" ;;
      '.draftPrecheck.toolRules | length') val="$_H_C12" ;;
      '.draftPrecheck.honorific.name') val="$_H_C13" ;;
      '.draftPrecheck.honorific.suffix') val="$_H_C14" ;;
      '.draftPrecheck.dates.recordHeadings') val="$_H_C15" ;;
      '.requireReading.rules | length') val="$_H_C16" ;;
      '.requireReading.toolRules | length') val="$_H_C17" ;;
      '.requireReading.onMissingTranscript') val="$_H_C18" ;;
      '.sendGate.mode') val="$_H_C19" ;;
      '.sendGate.draftHint') val="$_H_C20" ;;
      '.noInlinePowershell.scriptDirHint') val="$_H_C21" ;;
      '.noInlinePowershell.cwdMatch') val="$_H_C22" ;;
      '.toolResultCheck.rules | length') val="$_H_C33" ;;
      *) hit=0 ;;
    esac
  fi
  if [[ "$hit" -eq 0 ]]; then
    val=$(printf '%s' "$HARNESS_CONFIG_JSON" | jq -r "${filter} // empty" 2>/dev/null || true)
  fi
  if [[ -z "$val" ]]; then
    printf '%s' "$default"
  else
    printf '%s' "$val"
  fi
}

# cfg_list <jq filter producing multiple values>
cfg_list() {
  printf '%s' "$HARNESS_CONFIG_JSON" | jq -r "$1" 2>/dev/null || true
}

# cfg_enabled <jq path of a section>
cfg_enabled() {
  local v="" hit=0
  [[ -n "$HARNESS_CONFIG_PATH" ]] || return 1
  if [[ -n "$_HARNESS_CACHED_JSON" && "$HARNESS_CONFIG_JSON" == "$_HARNESS_CACHED_JSON" ]]; then
    hit=1
    case "$1" in
      '.cloudChange') v="$_H_C1" ;;
      '.harnessChange') v="$_H_C2" ;;
      '.draftPrecheck') v="$_H_C3" ;;
      '.requireReading') v="$_H_C4" ;;
      '.sendGate') v="$_H_C5" ;;
      '.toolResultCheck') v="$_H_C6" ;;
      *) hit=0 ;;
    esac
  fi
  if [[ "$hit" -eq 0 ]]; then
    v=$(printf '%s' "$HARNESS_CONFIG_JSON" | jq -r "if ${1}.enabled == false then \"false\" else \"true\" end" 2>/dev/null || echo true)
  fi
  [[ "$v" != "false" ]]
}

# cfg_enabled_optin <jq path of a section>
cfg_enabled_optin() {
  local v="" hit=0
  [[ -n "$HARNESS_CONFIG_PATH" ]] || return 1
  if [[ -n "$_HARNESS_CACHED_JSON" && "$HARNESS_CONFIG_JSON" == "$_HARNESS_CACHED_JSON" ]]; then
    hit=1
    case "$1" in
      '.noInlinePowershell') v="$_H_C7" ;;
      '.noInlinePowershell.pasteRun') v="$_H_C8" ;;
      *) hit=0 ;;
    esac
  fi
  if [[ "$hit" -eq 0 ]]; then
    v=$(printf '%s' "$HARNESS_CONFIG_JSON" | jq -r "if ${1}.enabled == true then \"true\" else \"false\" end" 2>/dev/null || echo false)
  fi
  [[ "$v" == "true" ]]
}

# cfg_flag <jq path> [既定 "true" | "false"]
cfg_flag() {
  local path="$1" default="${2:-true}" v="" hit=0
  if [[ -n "$_HARNESS_CACHED_JSON" && "$HARNESS_CONFIG_JSON" == "$_HARNESS_CACHED_JSON" ]]; then
    hit=1
    case "$path" in
      '.draftPrecheck.checks.bannedTerms') v="$_H_C23" ;;
      '.draftPrecheck.checks.internalPaths') v="$_H_C24" ;;
      '.draftPrecheck.checks.extensions') v="$_H_C25" ;;
      '.draftPrecheck.checks.typography') v="$_H_C26" ;;
      '.draftPrecheck.checks.honorific') v="$_H_C27" ;;
      '.draftPrecheck.checks.externalAi') v="$_H_C28" ;;
      '.draftPrecheck.checks.longIdentifiers') v="$_H_C29" ;;
      '.draftPrecheck.checks.colloquialTerms') v="$_H_C30" ;;
      '.draftPrecheck.checks.dates') v="$_H_C31" ;;
      '.draftPrecheck.checks.bashWrites') v="$_H_C32" ;;
      *) hit=0 ;;
    esac
  fi
  if [[ "$hit" -eq 0 ]]; then
    v=$(printf '%s' "$HARNESS_CONFIG_JSON" | jq -r "${path} | if . == null then \"\" else tostring end" 2>/dev/null || true)
  fi
  [[ -n "$v" ]] || v="$default"
  [[ "$v" == "true" ]]
}

harness_principal() {
  cfg '.principal' '依頼者'
}

harness_has_token() {
  local text="${1:-}" token="${2:-}"
  [[ -n "$token" ]] || return 1
  [[ -n "$text" ]] || return 1
  printf '%s\n' "$text" | awk -v tok="$token" '
    {
      line = $0
      gsub(/\r/, "", line)
      gsub(/^[ \t]+|[ \t]+$/, "", line)
      if (line == tok) { found = 1; exit }
    }
    END { exit(found ? 0 : 1) }'
}

HARNESS_JQ_USER_INPUT='
  def raw_user_text:
    if (.message.content|type)=="string" then .message.content
    else ([.message.content[]? | select(.type=="text") | .text] | join("\n")) end;
  def xml_unescape:
    gsub("&lt;"; "<") | gsub("&gt;"; ">") | gsub("&quot;"; "\"") | gsub("&apos;"; "\u0027")
    | gsub("&amp;"; "&");
  def user_text:
    raw_user_text as $t
    | if ($t | test("<message(\\s[^>]*)?\\sfrom=\"")) then
        [$t | scan("<message(\\s[^>]*)>([\\s\\S]*?)</message>")
         | select((.[0] | test("\\sfrom=\"human\"")) and (.[0] | test("\\strust=\"principal\"")))
         | .[1] | xml_unescape]
        | join("\n")
      else $t end;
  def is_turn_input:
    .type=="user" and ((.isMeta // false) | not)
    and ((.message.content|type)=="string"
         or ((.message.content|type)=="array"
             and ([.message.content[]? | select(.type=="tool_result")] | length)==0))
    and (raw_user_text | test("^\\s*<(command-name|local-command-stdout|local-command-caveat)") | not);
  def is_user_input:
    is_turn_input
    and (if (.origin | type)=="object" and (.origin | has("kind")) then .origin.kind=="human" else true end);
'

harness_last_user_entry() {
  local transcript="$1" tail_lines="${2:-2000}"
  [[ -f "$transcript" ]] || return 0
  tail -n "$tail_lines" "$transcript" | jq -cR -n "$HARNESS_JQ_USER_INPUT"'
    [inputs | fromjson? // empty
     | select(is_user_input)
     | {uuid: (.uuid // ""), text: user_text}]
    | last // empty' 2>/dev/null || true
}

harness_last_turn_uuid() {
  local transcript="$1" tail_lines="${2:-2000}"
  [[ -f "$transcript" ]] || return 0
  tail -n "$tail_lines" "$transcript" | jq -rR -n "$HARNESS_JQ_USER_INPUT"'
    [inputs | fromjson? // empty | select(is_turn_input) | (.uuid // "")] | last // empty' 2>/dev/null || true
}

harness_last_user_message() {
  local transcript="$1" tail_lines="${2:-2000}"
  [[ -f "$transcript" ]] || return 0
  tail -n "$tail_lines" "$transcript" | jq -rR -n "$HARNESS_JQ_USER_INPUT"'
    [inputs | fromjson? // empty | select(is_user_input) | user_text] | last // empty' 2>/dev/null || true
}

harness_tool_uses_since_user() {
  local transcript="$1" tail_lines="${2:-2000}"
  [[ -f "$transcript" ]] || return 0
  tail -n "$tail_lines" "$transcript" | jq -cR -n "$HARNESS_JQ_USER_INPUT"'
    [inputs | fromjson? // empty] as $all
    | ($all | map(is_user_input) | rindex(true)) as $i
    | $all[(($i // -1)+1):] as $seg
    | [$seg[] | select(.type=="user") | .message.content | select(type=="array") | .[]
       | select(.type=="tool_result" and ((.is_error // false) | not)) | .tool_use_id] as $ok
    | $seg[] | select(.type=="assistant") | .message.content[]? | select(.type=="tool_use")
    | {name: (.name // ""), input: (.input // {}), done: (.id as $id | ($ok | index($id)) != null)}' \
    2>/dev/null || true
}

harness_read_transcript() {
  local input="$1" transcript agent_id sub
  if [[ "$input" == "$_HARNESS_LOADED_INPUT" ]]; then
    transcript="$HARNESS_IN_TRANSCRIPT"
    agent_id="$HARNESS_IN_AGENT_ID"
  else
    transcript=$(printf '%s' "$input" | jq -r '.transcript_path // empty' 2>/dev/null || true)
    agent_id=$(printf '%s' "$input" | jq -r '.agent_id // empty' 2>/dev/null || true)
  fi
  agent_id="${agent_id#agent-}"
  if [[ -n "$agent_id" && -n "$transcript" ]]; then
    sub="${transcript%.jsonl}/subagents/agent-${agent_id}.jsonl"
    if [[ -f "$sub" ]]; then
      printf '%s' "$sub"
      return 0
    fi
  fi
  printf '%s' "$transcript"
}
