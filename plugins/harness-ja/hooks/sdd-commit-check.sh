#!/bin/bash
# SDD (仕様駆動開発) の仕様整合チェッカー (sdd-check.py) を git commit / gh pr create の実行前に
# 走らせ、仕様とコード・テストのトレーサビリティ不整合があれば止める (PreToolUse, matcher=Bash)
#
# 既定は無効 (オプトイン)。使う場合は .claude/harness.json で明示的に有効化する
# ("sddGate": { "enabled": true })。既存の harness.json には影響しない。
#
# 発火条件:
#   - sddGate.enabled が true
#   - tool_name が Bash
#   - tool_input.command に git commit (git -C ... commit、コマンド置換 $(...) / `...`、
#     サブシェル (...)、bash -c / sh -lc、リダイレクト前置・挟み込み、exec / command / env /
#     sudo / nice / nohup / timeout 等を含む) または gh pr create を実行するコマンドが含まれる
#     (--dry-run / --help / -h / --version のみの実行は除外)
#
# 対象リポジトリ境界:
#   - git -C / --work-tree / --git-dir / GIT_DIR / GIT_WORK_TREE や cd 等で設定された
#     プロジェクト基準ディレクトリ (proj_dir) の外または別 Git リポジトリを対象とする操作は、
#     proj_dir の合格結果ですり抜けないよう exit 2 でブロックする
#
# チェッカーの探索順:
#   - sddGate.checkScript が設定されていればそのパス (相対パスは proj_dir 基準)
#   - 未設定なら proj_dir 配下を次の順に探す:
#       1. .agents/skills/sdd-check/scripts/sdd-check.py
#       2. .claude/skills/sdd-check/scripts/sdd-check.py
#       3. plugins/sdd/skills/sdd-check/scripts/sdd-check.py
#   - 見つからなければ設定不備として exit 2 で止める
#
# 引数の既定値:
#   - sddGate.args (文字列配列) が設定されていればそれを使う
#   - 未設定なら <spec> を proj_dir/docs/sdd.json (無ければ docs) として:
#       - 通常のステージ済み git commit (-a / --all 無し、かつ先行する git add / git stage 無し):
#           (<spec> "--code" "--diff" "--staged")
#       - git commit -a / --all、git add && git commit、gh pr create:
#           (<spec> "--code" "--diff")
#
# バイパス:
#   - 依頼者の最後のテキスト入力に [hook-bypass: sdd-check] がそれだけの行としてあり、
#     かつその入力の後に git commit / gh pr create がまだ成功実行されていない場合のみ 1 回だけ通す

set -euo pipefail
source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/lib/config.sh"

input=$(cat)
harness_load_config "$input"
harness_config_guard pre

[[ -n "$HARNESS_CONFIG_PATH" ]] || exit 0
[[ "$(printf '%s' "$input" | jq -r '.tool_name // empty')" == "Bash" ]] || exit 0

principal=$(harness_principal)

sdd_gate_state=$(printf '%s' "$HARNESS_CONFIG_JSON" | jq -r '
  if (.sddGate == null) then "unset"
  elif (.sddGate | type) != "object" then "invalid_gate"
  elif (.sddGate | has("enabled")) and (.sddGate.enabled != null) and ((.sddGate.enabled | type) != "boolean") then "invalid_enabled"
  elif (.sddGate.enabled == true) then "enabled"
  else "disabled"
  end' 2>/dev/null || echo "invalid_gate")

if [[ "$sdd_gate_state" == "unset" || "$sdd_gate_state" == "disabled" ]]; then
  exit 0
elif [[ "$sdd_gate_state" == "invalid_gate" ]]; then
  cat >&2 <<MSG
[SDD 仕様整合ゲート]
設定不備: .claude/harness.json の sddGate はオブジェクトで指定してください。
緊急時のみ、${principal}が [hook-bypass: sdd-check] だけの行を書くことで回避できます。
MSG
  exit 2
elif [[ "$sdd_gate_state" == "invalid_enabled" ]]; then
  cat >&2 <<MSG
[SDD 仕様整合ゲート]
設定不備: .claude/harness.json の sddGate.enabled は真偽値 (true / false) で指定してください。
緊急時のみ、${principal}が [hook-bypass: sdd-check] だけの行を書くことで回避できます。
MSG
  exit 2
fi

command=$(printf '%s' "$input" | jq -r '.tool_input.command // empty' 2>/dev/null || true)
[[ -n "$command" ]] || exit 0

# git / gh (およびクォート分割・エスケープ・変数展開・コマンド置換) の可能性が一切無ければ即通過
if [[ "$command" != *git* && "$command" != *gh* && "$command" != *g[\'\"\\]* && "$command" != *\$* && "$command" != *\`* ]]; then
  exit 0
fi

cwd=$(printf '%s' "$input" | jq -r '.cwd // empty')

# プロジェクト基準ディレクトリ proj_dir の決定 (harness_load_config の解決順と整合):
#   1. HARNESS_CONFIG_PATH が <proj>/.claude/<file> にある場合は、その親の親 (<proj>)
#   2. ${CLAUDE_PROJECT_DIR:-}
#   3. cwd
#   4. HARNESS_CONFIG_PATH の親ディレクトリ / $PWD
proj_dir=""
if [[ -n "${HARNESS_CONFIG_PATH:-}" ]]; then
  cfg_dir=$(cd "$(dirname "$HARNESS_CONFIG_PATH")" 2>/dev/null && pwd || dirname "$HARNESS_CONFIG_PATH")
  if [[ "$(basename "$cfg_dir")" == ".claude" ]]; then
    proj_dir=$(dirname "$cfg_dir")
  fi
fi
if [[ -z "$proj_dir" ]]; then
  if [[ -n "${CLAUDE_PROJECT_DIR:-}" ]]; then
    proj_dir="$CLAUDE_PROJECT_DIR"
  elif [[ -n "$cwd" ]]; then
    proj_dir="$cwd"
  elif [[ -n "${HARNESS_CONFIG_PATH:-}" ]]; then
    proj_dir=$(dirname "$HARNESS_CONFIG_PATH")
  else
    proj_dir="$PWD"
  fi
fi

base_cwd="${cwd:-$proj_dir}"

# Python 組み込みシェル字句・構文スキャナ
#   mode=analyze:     SDD_CMD を解析し 4 行 (triggered / diff_mode / block_kind / reason) を出力
#   mode=bypass_used: stdin の harness_tool_uses_since_user JSONL を読み、成功済みの commit/PR があれば used を出力
sdd_run_python_analyzer() {
  local mode="$1" pdir="$2" bcwd="$3" cmd_str="${4:-}"
  SDD_MODE="$mode" SDD_PROJ_DIR="$pdir" SDD_BASE_CWD="$bcwd" SDD_CMD="$cmd_str" python3 -c '
import json
import os
import re
import shlex
import sys

SHELLS = {"sh", "bash", "dash", "zsh", "ksh", "ash", "mksh", "yash"}
KEYWORDS = {
    "if", "then", "elif", "else", "fi",
    "while", "until", "do", "done",
    "!", "{", "}", "time", "coproc",
}
ASSIGN_RE = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)(\+?=)(.*)$", re.DOTALL)
VAR_NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
GIT_GH_WORD_RE = re.compile(r"(?<![A-Za-z0-9_])(git|gh)(?![A-Za-z0-9_])")
MAX_DEPTH = 16


class RawWord:
    __slots__ = ("segments", "cmdsubs", "assign_info")

    def __init__(self, segments, cmdsubs, assign_info=None):
        self.segments = segments
        self.cmdsubs = cmdsubs
        self.assign_info = assign_info


class EvalWord:
    __slots__ = ("text", "quoted", "has_dynamic")

    def __init__(self, text, quoted=False, has_dynamic=False):
        self.text = text
        self.quoted = quoted
        self.has_dynamic = has_dynamic


class Token:
    __slots__ = ("kind", "val", "word", "heredoc_body", "heredoc_expand")

    def __init__(self, kind, val="", word=None):
        self.kind = kind
        self.val = val
        self.word = word
        self.heredoc_body = None
        self.heredoc_expand = False


def decode_ansi_c(s):
    out = []
    i = 0
    n = len(s)
    esc_map = {
        "a": "\a", "b": "\b", "e": "\x1b", "E": "\x1b", "f": "\f",
        "n": "\n", "r": "\r", "t": "\t", "v": "\v",
        "\\": "\\", "\x27": "\x27", "\"": "\"", "?": "?",
    }
    while i < n:
        c = s[i]
        if c != "\\":
            out.append(c)
            i += 1
            continue
        i += 1
        if i >= n:
            out.append("\\")
            break
        d = s[i]
        if d in esc_map:
            out.append(esc_map[d])
            i += 1
        elif d == "x":
            i += 1
            m = re.match(r"[0-9A-Fa-f]{1,2}", s[i:])
            if m:
                out.append(chr(int(m.group(0), 16)))
                i += len(m.group(0))
            else:
                out.append("\\x")
        elif d in ("u", "U"):
            maxlen = 4 if d == "u" else 8
            i += 1
            m = re.match(rf"[0-9A-Fa-f]{{1,{maxlen}}}", s[i:])
            if m:
                cp = int(m.group(0), 16)
                out.append(chr(cp) if cp <= 0x10FFFF and not (0xD800 <= cp <= 0xDFFF) else "?")
                i += len(m.group(0))
            else:
                out.append("\\" + d)
        elif "0" <= d <= "7":
            m = re.match(r"[0-7]{1,3}", s[i:])
            out.append(chr(int(m.group(0), 8) & 0xFF))
            i += len(m.group(0))
        elif d == "c" and i + 1 < n:
            out.append(chr(ord(s[i + 1]) & 0x1F))
            i += 2
        else:
            out.append("\\" + d)
            i += 1
    return "".join(out)


class ShellLexer:
    def __init__(self, src):
        self.src = src
        self.n = len(src)
        self.pos = 0
        self.syntax_error = False
        self.pending_heredocs = []

    def _consume_heredocs(self):
        if not self.pending_heredocs:
            return
        queue = self.pending_heredocs
        self.pending_heredocs = []
        s = self.src
        n = self.n
        for redir_tok, delim, strip_tabs, expand_body in queue:
            body_lines = []
            while self.pos < n:
                nl = s.find("\n", self.pos)
                if nl == -1:
                    line = s[self.pos:]
                    self.pos = n
                    has_nl = False
                else:
                    line = s[self.pos:nl]
                    self.pos = nl + 1
                    has_nl = True
                chk = line[:-1] if line.endswith("\r") else line
                if strip_tabs:
                    chk = chk.lstrip("\t")
                if chk == delim:
                    break
                body_lines.append(line + ("\n" if has_nl else ""))
            body = "".join(body_lines)
            redir_tok.heredoc_body = body
            redir_tok.heredoc_expand = expand_body
            if expand_body and body and ("$(" in body or "`" in body):
                if redir_tok.word is not None:
                    redir_tok.word.cmdsubs.extend(self._scan_heredoc_cmdsubs(body))

    def _scan_heredoc_cmdsubs(self, body):
        subs = []
        sub_lex = ShellLexer(body)
        while sub_lex.pos < sub_lex.n:
            c = body[sub_lex.pos]
            if c == "\\":
                sub_lex.pos += 2
            elif c == "`":
                subs.append(("SCRIPT", sub_lex._read_backtick(in_dquote=True)))
            elif c == "$" and sub_lex.pos + 1 < sub_lex.n and body[sub_lex.pos + 1] == "(":
                subs.extend(sub_lex._read_dollar_paren())
            else:
                sub_lex.pos += 1
        if sub_lex.syntax_error:
            self.syntax_error = True
        return subs

    def _read_single_quote(self):
        self.pos += 1
        end = self.src.find("\x27", self.pos)
        if end == -1:
            self.syntax_error = True
            val = self.src[self.pos:]
            self.pos = self.n
            return val
        val = self.src[self.pos:end]
        self.pos = end + 1
        return val

    def _read_ansi_c_quote(self):
        self.pos += 2
        start = self.pos
        s = self.src
        n = self.n
        while self.pos < n:
            c = s[self.pos]
            if c == "\\":
                self.pos += 2
                continue
            if c == "\x27":
                raw = s[start:self.pos]
                self.pos += 1
                return decode_ansi_c(raw)
            self.pos += 1
        self.syntax_error = True
        return decode_ansi_c(s[start:])

    def _read_backtick(self, in_dquote=False):
        self.pos += 1
        s = self.src
        n = self.n
        buf = []
        while self.pos < n:
            c = s[self.pos]
            if c == "`":
                self.pos += 1
                return "".join(buf)
            if c == "\\" and self.pos + 1 < n:
                nxt = s[self.pos + 1]
                if nxt in ("$", "`", "\\", "\n") or (in_dquote and nxt == "\""):
                    if nxt != "\n":
                        buf.append(nxt)
                    self.pos += 2
                    continue
            buf.append(c)
            self.pos += 1
        self.syntax_error = True
        return "".join(buf)

    def _try_read_arith(self, open_len=3):
        save_pos = self.pos
        save_err = self.syntax_error
        self.pos += open_len
        s = self.src
        n = self.n
        depth = 1
        subs = []
        while self.pos < n and depth > 0:
            c = s[self.pos]
            if c == "\\":
                self.pos += 2
            elif c == "\x27":
                self._read_single_quote()
            elif c == "$" and self.pos + 1 < n and s[self.pos + 1] == "\x27":
                self._read_ansi_c_quote()
            elif c == "\"":
                _, dq_subs = self._read_double_quote()
                subs.extend(dq_subs)
            elif c == "`":
                subs.append(("SCRIPT", self._read_backtick(in_dquote=False)))
            elif c == "$" and self.pos + 1 < n and s[self.pos + 1] == "(":
                subs.extend(self._read_dollar_paren())
            elif c == "$" and self.pos + 1 < n and s[self.pos + 1] == "{":
                _, br_subs = self._read_braced_param(in_dquote=False)
                subs.extend(br_subs)
            elif c == "(":
                depth += 1
                self.pos += 1
            elif c == ")":
                depth -= 1
                if depth == 0:
                    if self.pos + 1 < n and s[self.pos + 1] == ")":
                        self.pos += 2
                        return True, subs
                    self.pos = save_pos
                    self.syntax_error = save_err
                    return False, []
                self.pos += 1
            else:
                self.pos += 1
        self.syntax_error = True
        return True, subs

    def _read_dollar_paren(self):
        if self.src[self.pos:self.pos + 3] == "$((":
            ok, subs = self._try_read_arith(3)
            if ok:
                return subs
        self.pos += 2
        sub_tokens = self.read_tokens(stop_on_rparen=True)
        return [("TOKENS", sub_tokens)]

    def _read_braced_param(self, in_dquote=False):
        self.pos += 2
        s = self.src
        n = self.n
        start = self.pos
        subs = []
        simple = True
        while self.pos < n:
            c = s[self.pos]
            if c == "}":
                inner = s[start:self.pos]
                self.pos += 1
                if simple and (VAR_NAME_RE.match(inner) or inner.isdigit()):
                    return ("VAR", inner, in_dquote), subs
                return ("DYN", "${" + inner + "}", in_dquote), subs
            if c == "\\":
                simple = False
                self.pos += 2
            elif c == "\x27":
                simple = False
                self._read_single_quote()
            elif c == "$" and self.pos + 1 < n and s[self.pos + 1] == "\x27":
                simple = False
                self._read_ansi_c_quote()
            elif c == "\"":
                simple = False
                _, dq_subs = self._read_double_quote()
                subs.extend(dq_subs)
            elif c == "`":
                simple = False
                subs.append(("SCRIPT", self._read_backtick(in_dquote=in_dquote)))
            elif c == "$" and self.pos + 1 < n and s[self.pos + 1] == "(":
                simple = False
                subs.extend(self._read_dollar_paren())
            elif c == "$" and self.pos + 1 < n and s[self.pos + 1] == "{":
                simple = False
                _, br_subs = self._read_braced_param(in_dquote=in_dquote)
                subs.extend(br_subs)
            else:
                self.pos += 1
        self.syntax_error = True
        return ("DYN", "${", in_dquote), subs

    def _read_dollar(self, in_dquote=False):
        s = self.src
        n = self.n
        if self.pos + 1 >= n:
            self.pos += 1
            return [("LIT", "$", in_dquote)], []
        nxt = s[self.pos + 1]
        if nxt == "(":
            subs = self._read_dollar_paren()
            return [("DYN", "$()", in_dquote)], subs
        if nxt == "{":
            seg, subs = self._read_braced_param(in_dquote=in_dquote)
            return [seg], subs
        if nxt == "\x27" and not in_dquote:
            return [("LIT", self._read_ansi_c_quote(), True)], []
        if nxt == "\"" and not in_dquote:
            self.pos += 1
            return self._read_double_quote()
        m = re.match(r"[A-Za-z_][A-Za-z0-9_]*", s[self.pos + 1:])
        if m:
            vname = m.group(0)
            self.pos += 1 + len(vname)
            return [("VAR", vname, in_dquote)], []
        if nxt in "0123456789@*#?-$!_":
            self.pos += 2
            if nxt.isdigit():
                return [("VAR", nxt, in_dquote)], []
            return [("DYN", "$" + nxt, in_dquote)], []
        self.pos += 1
        return [("LIT", "$", in_dquote)], []

    def _read_double_quote(self):
        self.pos += 1
        s = self.src
        n = self.n
        segs = []
        subs = []
        lit = []

        def flush_lit():
            if lit:
                segs.append(("LIT", "".join(lit), True))
                lit.clear()

        while self.pos < n:
            c = s[self.pos]
            if c == "\"":
                self.pos += 1
                flush_lit()
                if not segs:
                    segs.append(("LIT", "", True))
                return segs, subs
            if c == "\\":
                if self.pos + 1 < n:
                    nxt = s[self.pos + 1]
                    if nxt == "\n":
                        self.pos += 2
                        continue
                    if nxt in ("\"", "\\", "$", "`"):
                        lit.append(nxt)
                        self.pos += 2
                        continue
                lit.append("\\")
                self.pos += 1
                continue
            if c == "`":
                flush_lit()
                subs.append(("SCRIPT", self._read_backtick(in_dquote=True)))
                segs.append(("DYN", "``", True))
                continue
            if c == "$":
                flush_lit()
                d_segs, d_subs = self._read_dollar(in_dquote=True)
                segs.extend(d_segs)
                subs.extend(d_subs)
                continue
            lit.append(c)
            self.pos += 1
        self.syntax_error = True
        flush_lit()
        return segs, subs

    def _read_word(self):
        s = self.src
        n = self.n
        segs = []
        subs = []
        lit = []

        def flush_lit():
            if lit:
                segs.append(("LIT", "".join(lit), False))
                lit.clear()

        while self.pos < n:
            c = s[self.pos]
            if c in " \t\r\n;|&()<>":
                if c in ("<", ">") and self.pos + 1 < n and s[self.pos + 1] == "(":
                    flush_lit()
                    subs.extend(self._read_dollar_paren())
                    segs.append(("DYN", c + "()", False))
                    continue
                break
            if c == "\\":
                if self.pos + 1 < n:
                    if s[self.pos + 1] == "\n":
                        self.pos += 2
                        continue
                    flush_lit()
                    segs.append(("LIT", s[self.pos + 1], True))
                    self.pos += 2
                    continue
                self.syntax_error = True
                self.pos += 1
                break
            if c == "\x27":
                flush_lit()
                segs.append(("LIT", self._read_single_quote(), True))
                continue
            if c == "\"":
                flush_lit()
                dq_segs, dq_subs = self._read_double_quote()
                segs.extend(dq_segs)
                subs.extend(dq_subs)
                continue
            if c == "`":
                flush_lit()
                subs.append(("SCRIPT", self._read_backtick(in_dquote=False)))
                segs.append(("DYN", "``", False))
                continue
            if c == "$":
                flush_lit()
                d_segs, d_subs = self._read_dollar(in_dquote=False)
                segs.extend(d_segs)
                subs.extend(d_subs)
                continue
            lit.append(c)
            self.pos += 1
        flush_lit()
        if not segs and not subs:
            return None
        assign_info = None
        if segs and segs[0][0] == "LIT" and not segs[0][2]:
            m = ASSIGN_RE.match(segs[0][1])
            if m:
                vname, vop, first_rhs = m.group(1), m.group(2), m.group(3)
                rhs_segs = ([("LIT", first_rhs, False)] if first_rhs else []) + segs[1:]
                assign_info = (vname, vop, rhs_segs)
        return RawWord(segs, subs, assign_info)

    def read_tokens(self, stop_on_rparen=False):
        s = self.src
        n = self.n
        tokens = []
        paren_depth = 0
        case_stack = []
        at_cmd_start = True
        expect_redir_target = None

        while self.pos < n:
            while self.pos < n:
                c = s[self.pos]
                if c in " \t\r":
                    self.pos += 1
                elif c == "\\" and self.pos + 1 < n and s[self.pos + 1] == "\n":
                    self.pos += 2
                else:
                    break
            if self.pos >= n:
                break
            c = s[self.pos]

            if c == "#":
                nl = s.find("\n", self.pos)
                self.pos = n if nl == -1 else nl
                continue

            if c == "\n":
                expect_redir_target = None
                tokens.append(Token("OP", "\n"))
                self.pos += 1
                self._consume_heredocs()
                if not (case_stack and case_stack[-1] == "WAIT_IN"):
                    at_cmd_start = True
                continue

            if expect_redir_target is None and (c.isdigit() or c == "{"):
                m_io = re.match(r"(?:[0-9]+|\{[A-Za-z_][A-Za-z0-9_]*\})(?=[<>])", s[self.pos:])
                if m_io:
                    self.pos += len(m_io.group(0))
                    c = s[self.pos]

            if c in "<>" and self.pos + 1 < n and s[self.pos + 1] == "(" and (self.pos == 0 or s[self.pos - 1] not in "<>"):
                w = self._read_word()
                if w is not None:
                    if expect_redir_target is not None:
                        expect_redir_target.word = w
                        expect_redir_target = None
                    else:
                        tokens.append(Token("WORD", word=w))
                        at_cmd_start = False
                continue

            if c in "<>" or (c == "&" and self.pos + 1 < n and s[self.pos + 1] == ">"):
                op = None
                for cand in ("&>>", "&>", "<<-", "<<<", "<<", ">>", ">&", "<&", "<>", ">|", ">", "<"):
                    if s.startswith(cand, self.pos):
                        op = cand
                        break
                self.pos += len(op)
                rtok = Token("REDIR", op)
                tokens.append(rtok)
                expect_redir_target = rtok
                continue

            if c in ";&|()":
                expect_redir_target = None
                if c == ")":
                    if case_stack and case_stack[-1] == "WAIT_PAT":
                        case_stack[-1] = "IN_BODY"
                        tokens.append(Token("OP", ")"))
                        self.pos += 1
                        at_cmd_start = True
                        continue
                    if stop_on_rparen and paren_depth == 0:
                        self.pos += 1
                        return tokens
                    if paren_depth > 0:
                        paren_depth -= 1
                    tokens.append(Token("OP", ")"))
                    self.pos += 1
                    at_cmd_start = True
                    continue
                if c == "(":
                    if case_stack and case_stack[-1] == "WAIT_PAT":
                        self.pos += 1
                        continue
                    if s.startswith("((", self.pos):
                        ok, arith_subs = self._try_read_arith(2)
                        if ok:
                            tokens.append(Token("WORD", word=RawWord([("LIT", "((arith))", True)], arith_subs)))
                            at_cmd_start = False
                            continue
                    paren_depth += 1
                    tokens.append(Token("OP", "("))
                    self.pos += 1
                    at_cmd_start = True
                    continue
                op = None
                for cand in (";;&", ";&", ";;", "&&", "||", "|&", "|", ";", "&"):
                    if s.startswith(cand, self.pos):
                        op = cand
                        break
                self.pos += len(op)
                tokens.append(Token("OP", op))
                if op in (";;", ";&", ";;&") and case_stack and case_stack[-1] == "IN_BODY":
                    case_stack[-1] = "WAIT_PAT"
                at_cmd_start = True
                continue

            w = self._read_word()
            if w is None:
                self.pos += 1
                continue
            if expect_redir_target is not None:
                rtok = expect_redir_target
                expect_redir_target = None
                rtok.word = w
                if rtok.val in ("<<", "<<-"):
                    delim_parts = []
                    for sk, sv, _ in w.segments:
                        delim_parts.append(("$" + sv) if sk == "VAR" else sv)
                    delim = "".join(delim_parts)
                    any_quoted = any(seg[2] for seg in w.segments)
                    self.pending_heredocs.append((rtok, delim, rtok.val == "<<-", not any_quoted))
                continue

            tokens.append(Token("WORD", word=w))
            lit_only = (len(w.segments) == 1 and w.segments[0][0] == "LIT" and not w.segments[0][2])
            kw = w.segments[0][1] if lit_only else ""
            if case_stack:
                st = case_stack[-1]
                if st == "WAIT_WORD":
                    case_stack[-1] = "WAIT_IN"
                    at_cmd_start = False
                    continue
                if st == "WAIT_IN":
                    if kw == "in":
                        case_stack[-1] = "WAIT_PAT"
                    continue
                if st == "WAIT_PAT":
                    if kw == "esac":
                        case_stack.pop()
                        at_cmd_start = False
                    continue
                if st == "IN_BODY" and at_cmd_start and kw == "esac":
                    case_stack.pop()
                    at_cmd_start = False
                    continue
            if at_cmd_start:
                if kw == "case":
                    case_stack.append("WAIT_WORD")
                    at_cmd_start = False
                elif kw in KEYWORDS or w.assign_info is not None:
                    at_cmd_start = True
                else:
                    at_cmd_start = False

        if stop_on_rparen:
            self.syntax_error = True
        return tokens


def eval_segments_scalar(segments, scope_vars):
    parts = []
    dyn = False
    for kind, val, _ in segments:
        if kind == "LIT":
            parts.append(val)
        elif kind == "VAR":
            if val in scope_vars:
                v_str, v_dyn = scope_vars[val]
                parts.append(v_str)
                if v_dyn:
                    dyn = True
            else:
                parts.append("$" + val)
                dyn = True
        else:
            dyn = True
    return "".join(parts), dyn


def expand_word(rw, scope_vars):
    out = []
    cur_text = []
    cur_q = False
    cur_dyn = False
    started = False

    def emit():
        nonlocal cur_q, cur_dyn, started
        if started or cur_q:
            out.append(EvalWord("".join(cur_text), cur_q, cur_dyn))
        cur_text.clear()
        cur_q = False
        cur_dyn = False
        started = False

    for kind, val, is_q in rw.segments:
        if kind == "LIT":
            cur_text.append(val)
            cur_q = cur_q or is_q
            started = True
        elif kind == "DYN":
            cur_dyn = True
            cur_q = cur_q or is_q
            started = True
        elif kind == "VAR":
            if val in scope_vars:
                v_str, v_dyn = scope_vars[val]
                if v_dyn:
                    cur_text.append(v_str)
                    cur_dyn = True
                    cur_q = cur_q or is_q
                    started = True
                elif is_q:
                    cur_text.append(v_str)
                    cur_q = True
                    started = True
                else:
                    if not v_str or v_str.strip(" \t\r\n") == "":
                        if v_str and started:
                            emit()
                    else:
                        lead_ws = v_str[0] in " \t\r\n"
                        trail_ws = v_str[-1] in " \t\r\n"
                        pieces = [p for p in re.split(r"[ \t\r\n]+", v_str) if p]
                        if lead_ws and started:
                            emit()
                        for idx_p, piece in enumerate(pieces):
                            if idx_p > 0:
                                emit()
                            cur_text.append(piece)
                            started = True
                        if trail_ws:
                            emit()
            else:
                cur_text.append("$" + val)
                cur_dyn = True
                cur_q = cur_q or is_q
                started = True
    emit()
    return out


class Scope:
    def __init__(self, cwd, cwd_dyn=False, oldpwd=None, oldpwd_dyn=False, dir_stack=None, vars_map=None):
        self.cwd = cwd
        self.cwd_dyn = cwd_dyn
        self.oldpwd = oldpwd
        self.oldpwd_dyn = oldpwd_dyn
        self.dir_stack = list(dir_stack) if dir_stack else []
        self.vars = dict(vars_map) if vars_map else {}
        self.vars["PWD"] = (cwd, cwd_dyn)

    def clone(self):
        return Scope(self.cwd, self.cwd_dyn, self.oldpwd, self.oldpwd_dyn, self.dir_stack, self.vars)

    def set_cwd(self, new_cwd, new_dyn=False):
        self.oldpwd, self.oldpwd_dyn = self.cwd, self.cwd_dyn
        self.cwd, self.cwd_dyn = new_cwd, new_dyn
        self.vars["OLDPWD"] = (self.oldpwd or "", self.oldpwd_dyn)
        self.vars["PWD"] = (self.cwd, self.cwd_dyn)


def resolve_dir(base_dir, target, expand_tilde=True):
    if expand_tilde and (target == "~" or target.startswith("~/")):
        target = os.path.expanduser(target)
    if os.path.isabs(target):
        return os.path.normpath(target)
    return os.path.normpath(os.path.join(base_dir, target))


class Analyzer:
    def __init__(self, proj_dir, base_cwd):
        self.proj_dir = proj_dir
        self.real_proj = os.path.realpath(proj_dir) if proj_dir else ""
        self.base_cwd = base_cwd or proj_dir
        self.triggered = False
        self.needs_worktree_diff = False
        self.saw_git_add = False
        self.outside_project = False
        self.outside_reason = ""
        self.syntax_blocked = False

    def _flag_outside(self, reason):
        if not self.outside_project:
            self.outside_project = True
            self.outside_reason = reason

    def _check_target_dir(self, work_dir, work_dyn, git_dir=None, git_dir_dyn=False, label="コミット"):
        if work_dyn or git_dir_dyn:
            self._flag_outside(
                f"対象ディレクトリを静的に特定できない{label}操作は sddGate で検査できないためブロックしました (プロジェクトルート: {self.proj_dir})。"
            )
            return
        if not self.real_proj:
            return
        real_work = os.path.realpath(work_dir)
        if real_work != self.real_proj and not real_work.startswith(self.real_proj + os.sep):
            self._flag_outside(
                f"設定されたプロジェクトルート ({self.proj_dir}) 外の Git リポジトリ ({work_dir}) への{label}は sddGate で検査できないためブロックしました。"
            )
            return
        if real_work != self.real_proj:
            d = real_work
            while d != self.real_proj and len(d) > len(self.real_proj):
                if os.path.exists(os.path.join(d, ".git")):
                    self._flag_outside(
                        f"設定されたプロジェクトルート ({self.proj_dir}) とは別のネストされた Git リポジトリ ({d}) への{label}は sddGate で検査できないためブロックしました。"
                    )
                    return
                parent = os.path.dirname(d)
                if parent == d:
                    break
                d = parent
        if git_dir is not None:
            real_gdir = os.path.realpath(git_dir)
            proj_dot_git = os.path.join(self.real_proj, ".git")
            if real_gdir != self.real_proj and real_gdir != proj_dot_git and not real_gdir.startswith(proj_dot_git + os.sep):
                self._flag_outside(
                    f"設定されたプロジェクトルート ({self.proj_dir}) 外または別リポジトリの --git-dir ({git_dir}) への{label}は sddGate で検査できないためブロックしました。"
                )

    def analyze_script(self, src, scope, depth=0):
        if depth > MAX_DEPTH:
            self.triggered = True
            self.needs_worktree_diff = True
            self.syntax_blocked = True
            return
        lx = ShellLexer(src)
        tokens = lx.read_tokens()
        self.analyze_tokens(tokens, scope, depth)
        if lx.syntax_error and GIT_GH_WORD_RE.search(src):
            self.triggered = True
            self.needs_worktree_diff = True
            self.syntax_blocked = True

    def _run_cmdsubs(self, raw_word, scope, depth):
        for kind, payload in raw_word.cmdsubs:
            sub_scope = scope.clone()
            if kind == "TOKENS":
                self.analyze_tokens(payload, sub_scope, depth + 1)
            else:
                self.analyze_script(payload, sub_scope, depth + 1)

    def analyze_tokens(self, tokens, scope, depth=0):
        if depth > MAX_DEPTH:
            self.triggered = True
            self.needs_worktree_diff = True
            self.syntax_blocked = True
            return
        scope_stack = []
        cur_words = []
        cur_redirs = []
        in_pipeline = False
        pre_pipe_scope = None

        def flush_simple(next_op=""):
            nonlocal cur_words, cur_redirs, in_pipeline, pre_pipe_scope
            if not cur_words and not cur_redirs:
                if next_op not in ("|", "|&") and in_pipeline:
                    in_pipeline = False
                    if pre_pipe_scope is not None:
                        scope.cwd, scope.cwd_dyn = pre_pipe_scope.cwd, pre_pipe_scope.cwd_dyn
                        scope.oldpwd, scope.oldpwd_dyn = pre_pipe_scope.oldpwd, pre_pipe_scope.oldpwd_dyn
                        scope.dir_stack = pre_pipe_scope.dir_stack
                        scope.vars = pre_pipe_scope.vars
                        pre_pipe_scope = None
                return

            is_pipe_stage = in_pipeline or next_op in ("|", "|&")
            if next_op in ("|", "|&") and not in_pipeline:
                in_pipeline = True
                pre_pipe_scope = scope.clone()

            cmd_scope = scope.clone() if is_pipe_stage else scope
            self._eval_simple_command(cur_words, cur_redirs, cmd_scope, depth)
            cur_words = []
            cur_redirs = []

            if next_op not in ("|", "|&") and in_pipeline:
                in_pipeline = False
                if pre_pipe_scope is not None:
                    scope.cwd, scope.cwd_dyn = pre_pipe_scope.cwd, pre_pipe_scope.cwd_dyn
                    scope.oldpwd, scope.oldpwd_dyn = pre_pipe_scope.oldpwd, pre_pipe_scope.oldpwd_dyn
                    scope.dir_stack = pre_pipe_scope.dir_stack
                    scope.vars = pre_pipe_scope.vars
                    pre_pipe_scope = None

        for tok in tokens:
            if tok.kind == "WORD":
                cur_words.append(tok.word)
            elif tok.kind == "REDIR":
                cur_redirs.append(tok)
            elif tok.kind == "OP":
                op = tok.val
                if op == "(":
                    flush_simple("(")
                    scope_stack.append(scope.clone())
                elif op == ")":
                    flush_simple(")")
                    if scope_stack:
                        prev = scope_stack.pop()
                        scope.cwd, scope.cwd_dyn = prev.cwd, prev.cwd_dyn
                        scope.oldpwd, scope.oldpwd_dyn = prev.oldpwd, prev.oldpwd_dyn
                        scope.dir_stack = prev.dir_stack
                        scope.vars = prev.vars
                else:
                    flush_simple(op)
        flush_simple("")

    def _eval_simple_command(self, raw_words, redirs, scope, depth):
        for rw in raw_words:
            self._run_cmdsubs(rw, scope, depth)
        for rt in redirs:
            if rt.word is not None:
                self._run_cmdsubs(rt.word, scope, depth)

        if not raw_words:
            return

        rw_idx = 0
        while rw_idx < len(raw_words):
            rw = raw_words[rw_idx]
            if len(rw.segments) == 1 and rw.segments[0][0] == "LIT" and not rw.segments[0][2]:
                kw = rw.segments[0][1]
                if kw in ("if", "then", "elif", "else", "while", "until", "do", "!", "{", "coproc"):
                    rw_idx += 1
                    continue
                if kw == "time":
                    rw_idx += 1
                    while rw_idx < len(raw_words):
                        ew_peek = expand_word(raw_words[rw_idx], scope.vars)
                        if len(ew_peek) == 1 and ew_peek[0].text in ("-p", "--"):
                            rw_idx += 1
                            if ew_peek[0].text == "--":
                                break
                        else:
                            break
                    continue
                if kw == "function" and rw_idx + 1 < len(raw_words):
                    return
            break

        cmd_env = dict(scope.vars)
        assigns = []
        while rw_idx < len(raw_words) and raw_words[rw_idx].assign_info is not None:
            vname, vop, rhs_segs = raw_words[rw_idx].assign_info
            val_str, val_dyn = eval_segments_scalar(rhs_segs, cmd_env)
            if vop == "+=" and vname in cmd_env:
                prev_s, prev_d = cmd_env[vname]
                val_str = prev_s + val_str
                val_dyn = prev_d or val_dyn
            assigns.append((vname, val_str, val_dyn))
            cmd_env[vname] = (val_str, val_dyn)
            rw_idx += 1

        if rw_idx >= len(raw_words):
            for vname, val_str, val_dyn in assigns:
                scope.vars[vname] = (val_str, val_dyn)
            return

        words = []
        for rw in raw_words[rw_idx:]:
            words.extend(expand_word(rw, scope.vars))
        if not words:
            return

        cmd_cwd = scope.cwd
        cmd_cwd_dyn = scope.cwd_dyn

        def apply_chdir(ew):
            nonlocal cmd_cwd, cmd_cwd_dyn
            if ew.has_dynamic:
                cmd_cwd_dyn = True
            elif not cmd_cwd_dyn:
                cmd_cwd = resolve_dir(cmd_cwd, ew.text, expand_tilde=not ew.quoted)

        idx = 0
        while idx < len(words):
            c0 = os.path.basename(words[idx].text)
            if c0 == "command":
                idx += 1
                while idx < len(words) and words[idx].text.startswith("-"):
                    opt = words[idx].text
                    if opt == "--":
                        idx += 1
                        break
                    if "v" in opt[1:] or "V" in opt[1:]:
                        return
                    idx += 1
                continue

            if c0 == "exec":
                idx += 1
                while idx < len(words) and words[idx].text.startswith("-"):
                    opt = words[idx].text
                    if opt == "--":
                        idx += 1
                        break
                    if opt == "-a" or (not opt.startswith("--") and opt.endswith("a")):
                        idx += 2
                    else:
                        idx += 1
                continue

            if c0 == "env":
                idx += 1
                while idx < len(words):
                    t = words[idx].text
                    if t == "--":
                        idx += 1
                        break
                    if t == "-":
                        idx += 1
                        continue
                    if t in ("-u", "--unset", "-P", "--altpath", "-a", "--argv0"):
                        idx += 2
                        continue
                    if t.startswith(("--unset=", "--altpath=", "--argv0=")) or (t.startswith(("-u", "-P", "-a")) and len(t) > 2):
                        idx += 1
                        continue
                    if t in ("-C", "--chdir"):
                        if idx + 1 < len(words):
                            apply_chdir(words[idx + 1])
                        idx += 2
                        continue
                    if t.startswith("--chdir="):
                        apply_chdir(EvalWord(t[8:], words[idx].quoted, words[idx].has_dynamic))
                        idx += 1
                        continue
                    if t.startswith("-C") and len(t) > 2:
                        apply_chdir(EvalWord(t[2:], words[idx].quoted, words[idx].has_dynamic))
                        idx += 1
                        continue
                    if t in ("-S", "--split-string"):
                        if idx + 1 < len(words):
                            sub_sc = Scope(cmd_cwd, cmd_cwd_dyn, vars_map=cmd_env)
                            self.analyze_script(words[idx + 1].text, sub_sc, depth + 1)
                        return
                    if t.startswith("--split-string="):
                        sub_sc = Scope(cmd_cwd, cmd_cwd_dyn, vars_map=cmd_env)
                        self.analyze_script(t[15:], sub_sc, depth + 1)
                        return
                    if t.startswith("-S") and len(t) > 2:
                        sub_sc = Scope(cmd_cwd, cmd_cwd_dyn, vars_map=cmd_env)
                        self.analyze_script(t[2:], sub_sc, depth + 1)
                        return
                    if t.startswith("-"):
                        idx += 1
                        continue
                    break
                while idx < len(words):
                    m = ASSIGN_RE.match(words[idx].text)
                    if m:
                        cmd_env[m.group(1)] = (m.group(3), words[idx].has_dynamic)
                        idx += 1
                    else:
                        break
                continue

            if c0 == "sudo":
                idx += 1
                sudo_arg_opts = {
                    "-u", "--user", "-g", "--group", "-C", "--close-from",
                    "-h", "--host", "-p", "--prompt", "-r", "--role",
                    "-t", "--type", "-T", "--command-timeout", "-U", "--other-user",
                }
                while idx < len(words) and words[idx].text.startswith("-"):
                    t = words[idx].text
                    if t == "--":
                        idx += 1
                        break
                    if t in ("-D", "--chdir"):
                        if idx + 1 < len(words):
                            apply_chdir(words[idx + 1])
                        idx += 2
                        continue
                    if t.startswith("--chdir="):
                        apply_chdir(EvalWord(t[8:], words[idx].quoted, words[idx].has_dynamic))
                        idx += 1
                        continue
                    if t.startswith("-D") and len(t) > 2:
                        apply_chdir(EvalWord(t[2:], words[idx].quoted, words[idx].has_dynamic))
                        idx += 1
                        continue
                    if t in sudo_arg_opts:
                        idx += 2
                        continue
                    idx += 1
                while idx < len(words):
                    m = ASSIGN_RE.match(words[idx].text)
                    if m:
                        cmd_env[m.group(1)] = (m.group(3), words[idx].has_dynamic)
                        idx += 1
                    else:
                        break
                continue

            if c0 == "nohup":
                idx += 1
                if idx < len(words) and words[idx].text == "--":
                    idx += 1
                continue

            if c0 == "nice":
                idx += 1
                while idx < len(words) and words[idx].text.startswith("-"):
                    t = words[idx].text
                    if t == "--":
                        idx += 1
                        break
                    if t in ("-n", "--adjustment"):
                        idx += 2
                        continue
                    idx += 1
                continue

            if c0 == "timeout":
                idx += 1
                while idx < len(words) and words[idx].text.startswith("-"):
                    t = words[idx].text
                    if t == "--":
                        idx += 1
                        break
                    if t in ("-k", "--kill-after", "-s", "--signal"):
                        idx += 2
                        continue
                    idx += 1
                if idx < len(words):
                    idx += 1
                continue

            if c0 == "stdbuf":
                idx += 1
                while idx < len(words) and words[idx].text.startswith("-"):
                    t = words[idx].text
                    if t == "--":
                        idx += 1
                        break
                    if t in ("-i", "--input", "-o", "--output", "-e", "--error"):
                        idx += 2
                        continue
                    idx += 1
                continue

            if c0 in ("ionice", "setsid"):
                idx += 1
                while idx < len(words) and words[idx].text.startswith("-"):
                    t = words[idx].text
                    if t == "--":
                        idx += 1
                        break
                    if c0 == "ionice" and t in ("-c", "--class", "-n", "--classdata", "-p", "--pid"):
                        idx += 2
                        continue
                    idx += 1
                continue

            if c0 == "xargs":
                idx += 1
                xargs_arg_opts = {
                    "-a", "--arg-file", "-d", "--delimiter", "-E", "-I", "-L", "--max-lines",
                    "-n", "--max-args", "-P", "--max-procs", "-s", "--max-chars", "--process-slot-var",
                }
                while idx < len(words) and words[idx].text.startswith("-"):
                    t = words[idx].text
                    if t == "--":
                        idx += 1
                        break
                    if t in xargs_arg_opts:
                        idx += 2
                        continue
                    idx += 1
                continue

            if c0 == "eval":
                idx += 1
                if idx < len(words) and words[idx].text == "--":
                    idx += 1
                if idx < len(words):
                    joined = " ".join(w.text for w in words[idx:])
                    self.analyze_script(joined, scope, depth + 1)
                return

            if c0 in SHELLS:
                self._handle_shell_invocation(words[idx:], redirs, cmd_cwd, cmd_cwd_dyn, cmd_env, depth)
                return

            break

        if idx >= len(words):
            return

        c0 = os.path.basename(words[idx].text)

        if c0 in ("export", "declare", "typeset", "local", "readonly"):
            for w in words[idx + 1:]:
                if w.text.startswith("-"):
                    continue
                m = ASSIGN_RE.match(w.text)
                if m:
                    scope.vars[m.group(1)] = (m.group(3), w.has_dynamic)
            return

        if c0 in ("cd", "pushd"):
            j = idx + 1
            while j < len(words) and words[j].text.startswith("-") and words[j].text != "-":
                if words[j].text == "--":
                    j += 1
                    break
                j += 1
            if c0 == "pushd":
                scope.dir_stack.append((scope.cwd, scope.cwd_dyn))
            if j >= len(words):
                if c0 == "cd":
                    home = os.environ.get("HOME", "")
                    if home:
                        scope.set_cwd(os.path.normpath(home), False)
                    else:
                        scope.set_cwd(scope.cwd, True)
                return
            arg = words[j]
            if c0 == "cd" and arg.text == "-" and not arg.quoted:
                if scope.oldpwd is not None:
                    scope.set_cwd(scope.oldpwd, scope.oldpwd_dyn)
                else:
                    scope.set_cwd(scope.cwd, True)
            elif arg.has_dynamic or scope.cwd_dyn:
                scope.set_cwd(scope.cwd, True)
            else:
                scope.set_cwd(resolve_dir(scope.cwd, arg.text, expand_tilde=not arg.quoted), False)
            return

        if c0 == "popd":
            if scope.dir_stack:
                prev_d, prev_dyn = scope.dir_stack.pop()
                scope.set_cwd(prev_d, prev_dyn)
            return

        if c0 == "git":
            self._handle_git(words[idx + 1:], cmd_cwd, cmd_cwd_dyn, cmd_env, depth)
        elif c0 == "gh":
            self._handle_gh(words[idx + 1:], cmd_cwd, cmd_cwd_dyn)

    def _handle_shell_invocation(self, sh_words, redirs, cmd_cwd, cmd_cwd_dyn, cmd_env, depth):
        j = 1
        has_c = False
        while j < len(sh_words):
            t = sh_words[j].text
            if t == "--":
                j += 1
                break
            if t in ("-", "+"):
                j += 1
                break
            if t.startswith("--"):
                if t in ("--help", "--version"):
                    return
                if t in ("--rcfile", "--init-file"):
                    j += 2
                    continue
                j += 1
                continue
            if t.startswith(("-", "+")):
                is_minus = (t[0] == "-")
                consume_extra = 0
                for ch in t[1:]:
                    if is_minus and ch == "c":
                        has_c = True
                    elif ch in ("o", "O"):
                        consume_extra += 1
                j += 1 + consume_extra
                continue
            break

        if has_c:
            if j < len(sh_words):
                cmd_str = sh_words[j].text
                child_vars = dict(cmd_env)
                for p_idx, pw in enumerate(sh_words[j + 1:]):
                    child_vars[str(p_idx)] = (pw.text, pw.has_dynamic)
                sub_sc = Scope(cmd_cwd, cmd_cwd_dyn, vars_map=child_vars)
                self.analyze_script(cmd_str, sub_sc, depth + 1)
            return

        if j >= len(sh_words):
            for rt in redirs:
                if rt.val in ("<<", "<<-") and rt.heredoc_body:
                    sub_sc = Scope(cmd_cwd, cmd_cwd_dyn, vars_map=cmd_env)
                    self.analyze_script(rt.heredoc_body, sub_sc, depth + 1)
                elif rt.val == "<<<" and rt.word is not None:
                    ew = expand_word(rt.word, cmd_env)
                    if ew:
                        sub_sc = Scope(cmd_cwd, cmd_cwd_dyn, vars_map=cmd_env)
                        self.analyze_script(ew[0].text, sub_sc, depth + 1)

    def _handle_git(self, args, cmd_cwd, cmd_cwd_dyn, cmd_env, depth):
        eff_dir = cmd_cwd
        eff_dyn = cmd_cwd_dyn
        work_tree = None
        work_tree_dyn = False
        git_dir = None
        git_dir_dyn = False
        inline_aliases = {}

        def record_git_cfg(kv_str):
            if "=" in kv_str:
                k, v = kv_str.split("=", 1)
                kl = k.strip().lower()
                if kl.startswith("alias.") and len(kl) > 6:
                    inline_aliases[kl[6:]] = v

        i = 0
        subcmd = ""
        while i < len(args):
            w = args[i]
            t = w.text
            if t in ("-h", "--help", "help", "--version", "-v"):
                return
            if t == "--":
                i += 1
                if i < len(args):
                    subcmd = args[i].text
                    i += 1
                break
            if t == "-C":
                if i + 1 < len(args):
                    nw = args[i + 1]
                    if nw.has_dynamic:
                        eff_dyn = True
                    elif nw.text and not eff_dyn:
                        eff_dir = resolve_dir(eff_dir, nw.text, expand_tilde=not nw.quoted)
                i += 2
                continue
            if t.startswith("-C") and len(t) > 2:
                if w.has_dynamic:
                    eff_dyn = True
                elif not eff_dyn:
                    eff_dir = resolve_dir(eff_dir, t[2:], expand_tilde=not w.quoted)
                i += 1
                continue
            if t == "--work-tree":
                if i + 1 < len(args):
                    work_tree = args[i + 1].text
                    work_tree_dyn = args[i + 1].has_dynamic
                i += 2
                continue
            if t.startswith("--work-tree="):
                work_tree = t[len("--work-tree="):]
                work_tree_dyn = w.has_dynamic
                i += 1
                continue
            if t == "--git-dir":
                if i + 1 < len(args):
                    git_dir = args[i + 1].text
                    git_dir_dyn = args[i + 1].has_dynamic
                i += 2
                continue
            if t.startswith("--git-dir="):
                git_dir = t[len("--git-dir="):]
                git_dir_dyn = w.has_dynamic
                i += 1
                continue
            if t == "-c":
                if i + 1 < len(args):
                    record_git_cfg(args[i + 1].text)
                i += 2
                continue
            if t.startswith("-c") and len(t) > 2:
                record_git_cfg(t[2:])
                i += 1
                continue
            if t in ("--namespace", "--super-prefix", "--config-env", "--attr-source"):
                i += 2
                continue
            if t.startswith("-"):
                i += 1
                continue
            subcmd = t
            i += 1
            break

        if subcmd and subcmd.lower() in inline_aliases and depth <= MAX_DEPTH:
            aval = inline_aliases[subcmd.lower()]
            if aval.startswith("!"):
                sub_sc = Scope(eff_dir, eff_dyn, vars_map=cmd_env)
                self.analyze_script(aval[1:], sub_sc, depth + 1)
                return
            try:
                alias_parts = [EvalWord(p) for p in shlex.split(aval)]
            except ValueError:
                self.triggered = True
                self.needs_worktree_diff = True
                self.syntax_blocked = True
                return
            if alias_parts:
                subcmd = alias_parts[0].text
                args = args[:i] + alias_parts[1:] + args[i:]

        if subcmd in ("add", "stage"):
            for w in args[i:]:
                if w.text == "--":
                    break
                if w.text in ("-h", "--help", "--dry-run", "-n"):
                    return
            self.saw_git_add = True
            return

        if subcmd != "commit":
            return

        has_all = False
        commit_arg_opts = {
            "--message", "--file", "--reuse-message", "--reedit-message",
            "--fixup", "--squash", "--author", "--date", "--template",
            "--cleanup", "--pathspec-from-file", "--trailer",
        }
        while i < len(args):
            t = args[i].text
            if t == "--":
                break
            if t in ("-h", "--help", "--version", "--dry-run", "--short", "--porcelain", "--long"):
                return
            if t == "--all":
                has_all = True
                i += 1
                continue
            if t in commit_arg_opts:
                i += 2
                continue
            if t.startswith("-") and not t.startswith("--") and len(t) > 1:
                skip_next = False
                for k, ch in enumerate(t[1:], start=1):
                    if ch == "h":
                        return
                    if ch == "a":
                        has_all = True
                    elif ch in "mFCct":
                        if k == len(t) - 1:
                            skip_next = True
                        break
                    elif ch in "Su":
                        break
                i += 2 if skip_next else 1
                continue
            i += 1

        if work_tree is None and "GIT_WORK_TREE" in cmd_env:
            work_tree, work_tree_dyn = cmd_env["GIT_WORK_TREE"]
        if git_dir is None and "GIT_DIR" in cmd_env:
            git_dir, git_dir_dyn = cmd_env["GIT_DIR"]

        final_work_dyn = eff_dyn or work_tree_dyn
        final_work_dir = eff_dir
        if not final_work_dyn and work_tree is not None and work_tree != "":
            final_work_dir = resolve_dir(eff_dir, work_tree, expand_tilde=False)

        final_git_dir = None
        final_git_dyn = git_dir_dyn
        if git_dir is not None:
            if eff_dyn or git_dir_dyn:
                final_git_dyn = True
            else:
                final_git_dir = resolve_dir(eff_dir, git_dir, expand_tilde=False)

        self.triggered = True
        if has_all or self.saw_git_add:
            self.needs_worktree_diff = True
        self._check_target_dir(final_work_dir, final_work_dyn, final_git_dir, final_git_dyn, label="コミット")

    def _handle_gh(self, args, cmd_cwd, cmd_cwd_dyn):
        gh_long_arg_opts = {
            "--repo", "--hostname", "--title", "--body", "--body-file",
            "--base", "--head", "--assignee", "--label", "--project",
            "--milestone", "--reviewer", "--template", "--recover",
        }
        gh_short_arg_chars = set("RtbFBHalpmrT")
        i = 0
        pos = []
        while i < len(args):
            t = args[i].text
            if t == "--":
                break
            if t in ("-h", "--help", "--version"):
                return
            if not pos and t == "help":
                return
            if t in gh_long_arg_opts:
                i += 2
                continue
            if t.startswith("-") and not t.startswith("--") and len(t) > 1:
                skip_next = False
                for k, ch in enumerate(t[1:], start=1):
                    if ch == "h":
                        return
                    if ch in gh_short_arg_chars:
                        if k == len(t) - 1:
                            skip_next = True
                        break
                i += 2 if skip_next else 1
                continue
            if t.startswith("--"):
                i += 1
                continue
            pos.append(t)
            i += 1

        if len(pos) >= 2 and pos[0] == "pr" and pos[1] == "create":
            self.triggered = True
            self.needs_worktree_diff = True
            self._check_target_dir(cmd_cwd, cmd_cwd_dyn, label="PR 作成")


def make_init_vars():
    v = {}
    for k in ("CLAUDE_PROJECT_DIR", "HOME"):
        if os.environ.get(k):
            v[k] = (os.environ[k], False)
    return v


mode = os.environ.get("SDD_MODE", "analyze")
proj_dir = os.environ.get("SDD_PROJ_DIR", "")
base_cwd = os.environ.get("SDD_BASE_CWD", "") or proj_dir

if mode == "bypass_used":
    init_vars = make_init_vars()
    used = False
    for raw_line in sys.stdin:
        raw_line = raw_line.strip()
        if not raw_line:
            continue
        try:
            obj = json.loads(raw_line)
        except Exception:
            continue
        if not isinstance(obj, dict):
            continue
        if obj.get("name") != "Bash" or obj.get("done") is not True:
            continue
        inp = obj.get("input")
        if not isinstance(inp, dict):
            continue
        c = inp.get("command")
        if not isinstance(c, str) or not c:
            continue
        az = Analyzer(proj_dir, base_cwd)
        az.analyze_script(c, Scope(base_cwd, False, vars_map=init_vars))
        if az.triggered:
            used = True
            break
    print("used" if used else "unused")
else:
    cmd = os.environ.get("SDD_CMD", "")
    az = Analyzer(proj_dir, base_cwd)
    az.analyze_script(cmd, Scope(base_cwd, False, vars_map=make_init_vars()))
    trig = "yes" if az.triggered else "no"
    dmode = "worktree" if az.needs_worktree_diff else "staged"
    if az.syntax_blocked:
        bkind = "syntax"
        reason = "コマンド文字列に未閉鎖のクォートまたは解釈できない構文が含まれており、git / gh 操作の安全性を確認できないためブロックしました。"
    elif az.outside_project:
        bkind = "outside"
        reason = az.outside_reason
    else:
        bkind = "ok"
        reason = ""
    print(trig)
    print(dmode)
    print(bkind)
    print(reason)
'
}

analysis_out=$(sdd_run_python_analyzer analyze "$proj_dir" "$base_cwd" "$command")
{
  IFS= read -r is_commit_or_pr || is_commit_or_pr="no"
  IFS= read -r diff_mode || diff_mode="worktree"
  IFS= read -r block_kind || block_kind="ok"
  IFS= read -r block_reason || block_reason=""
} <<< "$analysis_out"

if [[ "$is_commit_or_pr" != "yes" ]]; then
  exit 0
fi

# バイパス判定 (それだけの行にあり、かつ同じ依頼者ターン内でまだ消費されていない場合のみ 1 回だけ有効)
transcript=$(printf '%s' "$input" | jq -r '.transcript_path // empty')
if [[ -n "$transcript" && -f "$transcript" ]]; then
  last_user_msg=$(harness_last_user_message "$transcript")
  if harness_has_token "$last_user_msg" '[hook-bypass: sdd-check]'; then
    sub_transcript=$(harness_read_transcript "$input")
    tool_uses=$(harness_tool_uses_since_user "$transcript")
    if [[ -n "$sub_transcript" && "$sub_transcript" != "$transcript" && -f "$sub_transcript" ]]; then
      tool_uses=$(printf '%s\n%s' "$tool_uses" "$(harness_tool_uses_since_user "$sub_transcript")")
    fi
    bypass_state=$(printf '%s\n' "$tool_uses" | sdd_run_python_analyzer bypass_used "$proj_dir" "$base_cwd")
    if [[ "$bypass_state" != "used" ]]; then
      exit 0
    fi
  fi
fi

if [[ -z "$proj_dir" || ! -d "$proj_dir" ]]; then
  cat >&2 <<MSG
[SDD 仕様整合ゲート]
設定不備: プロジェクト基準ディレクトリが見つかりません: ${proj_dir}
緊急時のみ、${principal}が [hook-bypass: sdd-check] だけの行を書くことで 1 回だけ回避できます。
MSG
  exit 2
fi

if [[ "$block_kind" == "syntax" || "$block_kind" == "outside" ]]; then
  cat >&2 <<MSG
[SDD 仕様整合ゲート]
${block_reason}
緊急時のみ、${principal}が [hook-bypass: sdd-check] だけの行を書くことで 1 回だけ回避できます。
MSG
  exit 2
fi

# チェッカースクリプトの特定 (jq の // による false の null 化を防ぐため明示的に型検査する)
check_script_state=$(printf '%s' "$HARNESS_CONFIG_JSON" | jq -r '
  if (.sddGate | has("checkScript") | not) or .sddGate.checkScript == null then "unset"
  elif (.sddGate.checkScript | type) == "string" then "string"
  else "invalid"
  end' 2>/dev/null || echo "invalid")
if [[ "$check_script_state" == "invalid" ]]; then
  cat >&2 <<MSG
[SDD 仕様整合ゲート]
設定不備: .claude/harness.json の sddGate.checkScript は文字列で指定してください。
緊急時のみ、${principal}が [hook-bypass: sdd-check] だけの行を書くことで 1 回だけ回避できます。
MSG
  exit 2
fi

check_script=""
if [[ "$check_script_state" == "string" ]]; then
  check_script=$(printf '%s' "$HARNESS_CONFIG_JSON" | jq -r '.sddGate.checkScript')
fi

script_path=""
if [[ -n "$check_script" ]]; then
  if [[ "$check_script" == /* ]]; then
    script_path="$check_script"
  else
    script_path="$proj_dir/$check_script"
  fi
  if [[ ! -f "$script_path" ]]; then
    cat >&2 <<MSG
[SDD 仕様整合ゲート]
設定不備: sddGate.checkScript に指定されたスクリプトが見つかりません: ${script_path}
Claude Code プラグインとして導入した環境では、対象リポジトリ内の .agents/skills/sdd-check/ (または .claude/skills/sdd-check/) に sdd-check スキルを配置するか、.claude/harness.json の sddGate.checkScript に sdd-check.py の正しいパスを指定してください。
緊急時のみ、${principal}が [hook-bypass: sdd-check] だけの行を書くことで 1 回だけ回避できます。
MSG
    exit 2
  fi
else
  for rel_cand in \
    ".agents/skills/sdd-check/scripts/sdd-check.py" \
    ".claude/skills/sdd-check/scripts/sdd-check.py" \
    "plugins/sdd/skills/sdd-check/scripts/sdd-check.py"; do
    if [[ -f "$proj_dir/$rel_cand" ]]; then
      script_path="$proj_dir/$rel_cand"
      break
    fi
  done
  if [[ -z "$script_path" ]]; then
    cat >&2 <<MSG
[SDD 仕様整合ゲート]
設定不備: SDD チェッカー (sdd-check.py) が見つかりません (基準ディレクトリ: ${proj_dir})。
既定の探索順:
  1. .agents/skills/sdd-check/scripts/sdd-check.py
  2. .claude/skills/sdd-check/scripts/sdd-check.py
  3. plugins/sdd/skills/sdd-check/scripts/sdd-check.py
Claude Code プラグインとして導入した環境ではプラグインキャッシュ配下は自動探索されないため、リポジトリ内の .agents/skills/sdd-check/ 等へ sdd-check スキルを配置するか、.claude/harness.json の sddGate.checkScript を設定してください。
緊急時のみ、${principal}が [hook-bypass: sdd-check] だけの行を書くことで 1 回だけ回避できます。
MSG
    exit 2
  fi
fi

# 引数の決定 (jq の // による false の null 化を防ぐため明示的に型検査する)
args=()
args_state=$(printf '%s' "$HARNESS_CONFIG_JSON" | jq -r '
  if (.sddGate | has("args") | not) or .sddGate.args == null then "unset"
  elif (.sddGate.args | type) == "array" and ([.sddGate.args[] | (type != "string")] | any | not) then "array"
  else "invalid"
  end' 2>/dev/null || echo "invalid")

if [[ "$args_state" == "invalid" ]]; then
  cat >&2 <<MSG
[SDD 仕様整合ゲート]
設定不備: .claude/harness.json の sddGate.args は文字列の配列で指定してください。
緊急時のみ、${principal}が [hook-bypass: sdd-check] だけの行を書くことで 1 回だけ回避できます。
MSG
  exit 2
elif [[ "$args_state" == "array" ]]; then
  while IFS= read -r -d '' a; do
    args+=("$a")
  done < <(printf '%s' "$HARNESS_CONFIG_JSON" | jq -j '.sddGate.args[] | ., "\u0000"')
else
  spec_target="docs"
  if [[ -f "$proj_dir/docs/sdd.json" ]]; then
    spec_target="docs/sdd.json"
  fi
  if [[ "$diff_mode" == "staged" ]]; then
    args=("$spec_target" "--code" "--diff" "--staged")
  else
    args=("$spec_target" "--code" "--diff")
  fi
fi

# SDD 整合検査の実行
check_rc=0
check_out=$(cd "$proj_dir" && python3 "$script_path" ${args[@]+"${args[@]}"} 2>&1) || check_rc=$?

if [[ "$check_rc" -eq 0 ]]; then
  exit 0
fi

cat >&2 <<MSG
[SDD 仕様整合ゲート]
コミットまたは PR 作成の直前に実行した SDD 仕様整合検査が失敗しました (終了コード: ${check_rc})。

実行した検査結果:
${check_out:-  (出力なし)}

直し方:
1. 上記の指摘に従い、要件・受入条件・設計 (REQ-*・AC-*・CMP-*・FLW-* 等) と実装・テストのトレーサビリティタグや参照整合を修正する
2. ローカルで \`python3 ${script_path} ${args[*]+"${args[*]}"}\` を実行して通ることを確認する
3. 再度コミットまたは PR 作成を実行する

緊急時のみ、${principal}が [hook-bypass: sdd-check] だけの行を書くことで 1 回だけ回避できます。
MSG
exit 2
