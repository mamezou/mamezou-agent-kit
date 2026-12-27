#!/usr/bin/env python3
"""UI の引き算原則に基づく静的機械検査スクリプト。

HTML / CSS / SCSS / JSX / TSX / Vue / Svelte ファイルから、
AI 生成 UI にありがちな過剰装飾・曖昧文言・レイアウトシフト要因を検出する。

Python 3.9+ 標準ライブラリのみ使用。ネットワーク接続なし。

終了コード:
  0: ERROR が 0 件（通常実行時は WARN のみでも 0）
  1: ERROR が 1 件以上（--strict 指定時は WARN でも 1）
  2: 引数不正、対象不在、またはファイル読み取り・文字コードエラー
"""

from __future__ import annotations

import argparse
from bisect import bisect_right
from dataclasses import asdict, dataclass
import html as html_lib
import json
import os
from pathlib import Path
import re
import sys
from typing import Dict, List, Optional, Sequence, Set, Tuple

MARKUP_EXTS = {".html", ".htm", ".jsx", ".tsx", ".vue", ".svelte"}
STYLE_EXTS = {".css", ".scss"}
TARGET_EXTS = MARKUP_EXTS | STYLE_EXTS

SKIP_DIRS = {
    "node_modules",
    ".git",
    "dist",
    "build",
    ".next",
    "coverage",
    "__pycache__",
    ".venv",
    "venv",
}

TOKEN_FILE_RE = re.compile(r"^_?(?:tokens|variables|theme|typography)\.", re.IGNORECASE)
TEST_FILE_RE = re.compile(r"\.(?:test|spec|stories)\.[^.]+$", re.IGNORECASE)

# コメント内でのみ有効な抑制ディレクティブ
IGNORE_DIRECTIVE_RE = re.compile(r"ui-check-ignore(?P<file>-file)?\s*:\s*([A-Za-z0-9_,\s-]+)")

# UI001: 太い左端色線
TW_THICK_LEFT_BORDER_RE = re.compile(
    r"(?:^|\s)(?:[a-z0-9\[\]-]+:)*(?:border-[ls]-(?:4|8)|border-[ls]-\[(\d+(?:\.\d+)?)(px|rem)\])(?=$|\s)"
)
TW_CHROMATIC_BORDER_RE = re.compile(
    r"(?:^|\s)(?:[a-z0-9\[\]-]+:)*border-(?:[ls]-)?(?:"
    r"(?:red|orange|amber|yellow|lime|green|emerald|teal|cyan|sky|blue|indigo|violet|purple|fuchsia|pink|rose|primary|accent|destructive)(?:-\d{2,3}(?:/\d+)?)?"
    r"|\[#[0-9a-fA-F]{3,8}\])(?=$|\s)"
)
CSS_LEFT_BORDER_RE = re.compile(
    r"(?<![a-z0-9-])border-(?:left|inline-start)\s*:\s*([^;}\n]+)",
    re.IGNORECASE,
)

# UI002: UI 部品内の絵文字アイコン代用
EMOJI_RE = re.compile(
    r"[\U0001F300-\U0001FAFF\u2699\u26A1\u2728\u2B50\u26A0\u267B\u2705\u274C\u2757\u2753\u2709\u270F\u2764]"
)
UI_EMOJI_TAGS = {
    "button",
    "a",
    "link",
    "nav",
    "h1",
    "h2",
    "h3",
    "h4",
    "h5",
    "h6",
    "label",
    "summary",
}
UI_EMOJI_CLASS_RE = re.compile(r"\b(?:icon|badge|nav|tab|heading|title)\b", re.IGNORECASE)

# UI003: 飾り記号
DECOR_SYMBOL_RE = re.compile(r"[¶§✦✧❖]|&para;|&sect;")
LEGAL_SECTION_RE = re.compile(r"(?:第[0-9０-９]+条|Section\s+\d+|Art\.\s*\d+|条文)", re.IGNORECASE)

# UI004: 曖昧な単独ボタン文言
VAGUE_BUTTON_LABELS = {
    "ok",
    "ｏｋ",
    "送信",
    "送信する",
    "実行",
    "実行する",
    "はい",
    "いいえ",
    "確定",
    "submit",
    "confirm",
    "yes",
    "no",
    "click here",
}

# UI005: モーダルルート要素
MODAL_ROOT_NAMES = {
    "dialog",
    "modal",
    "alertdialog",
    "confirmmodal",
    "confirmdialog",
    "drawer",
}
MODAL_SUFFIX_RE = re.compile(r"(?:Modal|Dialog)$")
MODAL_SUBPART_RE = re.compile(
    r"(?:Content|Header|Footer|Title|Description|Trigger|Overlay|Portal|Close|Body|Actions?)$"
)

# UI006: 文字グラデ・ネオン発光・装飾グラデ
TW_GLOW_SHADOW_RE = re.compile(
    r"(?:^|\s)(?:[a-z0-9\[\]-]+:)*shadow-(?:cyan|sky|blue|indigo|violet|purple|fuchsia|pink|rose|emerald|green|teal|amber|orange|red|lime|yellow)-\d{2,3}(?:/\d+)?(?=$|\s)"
)
TW_BG_GRADIENT_RE = re.compile(r"(?:^|\s)(?:[a-z0-9\[\]-]+:)*bg-(?:gradient|linear)-to-[a-z]{1,2}(?=$|\s)")
CSS_TEXT_CLIP_RE = re.compile(r"(?:-webkit-)?background-clip\s*:\s*text\b", re.IGNORECASE)
CSS_BOX_SHADOW_RE = re.compile(r"(?<![a-z0-9-])box-shadow\s*:\s*([^;}\n]+)", re.IGNORECASE)

# UI007: 根拠なき誇張数字・固定統計
UNSUPPORTED_NUM_PATTERNS = [
    (re.compile(r"利用者\s*[0-9,]+万?人"), "根拠のない利用者数コピー"),
    (re.compile(r"導入企業\s*[0-9,]+社"), "根拠のない導入企業数コピー"),
    (re.compile(r"[0-9.]+\s*倍速い"), "根拠のない倍率コピー"),
    (re.compile(r"\b[0-9.]+x\s+faster\b", re.IGNORECASE), "根拠のない倍率コピー"),
    (re.compile(r"満足度\s*9[0-9](?:\.[0-9])?%"), "根拠のない満足度コピー"),
    (
        re.compile(
            r"(?:[+-]\d+(?:\.\d+)?%\s*(?:先月比|前月比|前年比|from last month|vs last month)"
            r"|(?:先月比|前月比|前年比)\s*[+-]\d+(?:\.\d+)?%)",
            re.IGNORECASE,
        ),
        "ハードコードされた増減統計",
    ),
]

# UI008: 見出し直上の小ラベル（アイブロウ）
EYEBROW_CLASS_RE = re.compile(r"\b(?:eyebrow|kicker|overline)\b", re.IGNORECASE)
ZERO_PAD_NUM_RE = re.compile(r"^(?:STEP\s*)?0[1-9]$", re.IGNORECASE)

# UI009: 点滅有彩色ドット
TW_PULSE_RE = re.compile(r"(?:^|\s)(?:[a-z0-9\[\]-]+:)*animate-(?:ping|pulse)(?=$|\s)")
TW_CHROMATIC_BG_RE = re.compile(
    r"(?:^|\s)(?:[a-z0-9\[\]-]+:)*bg-(?:green|emerald|lime|teal|red|rose|amber|orange|blue|sky|cyan|indigo|violet|purple|fuchsia|pink|yellow)-\d{2,3}(?:/\d+)?(?=$|\s)"
)

# UI010: 通常状態への色バッジ
NORMAL_BADGE_LABELS = {
    "正常",
    "有効",
    "公開中",
    "標準",
    "稼働中",
    "完了",
    "active",
    "normal",
    "published",
    "enabled",
    "healthy",
    "ok",
}
BADGE_CLASS_RE = re.compile(r"\b(?:badge|chip|pill)\b", re.IGNORECASE)
TW_BADGE_BG_RE = re.compile(
    r"(?:^|\s)(?:[a-z0-9\[\]-]+:)*bg-(?:green|emerald|lime|teal|blue|sky|indigo|cyan|purple|violet|amber|orange|red|rose|pink|yellow)-(?:50|100|200|500/10|500/15|500/20)(?=$|\s)"
)

# UI011: 文字サイズ
TW_FONT_SIZE_MAP = {
    "xs": 12.0,
    "sm": 14.0,
    "base": 16.0,
    "lg": 18.0,
    "xl": 20.0,
    "2xl": 24.0,
    "3xl": 30.0,
    "4xl": 36.0,
    "5xl": 48.0,
    "6xl": 60.0,
    "7xl": 72.0,
    "8xl": 96.0,
    "9xl": 128.0,
}
TW_FONT_SIZE_RE = re.compile(
    r"(?:^|\s)(?:[a-z0-9\[\]-]+:)*text-(xs|sm|base|lg|xl|[2-9]xl|\[(\d+(?:\.\d+)?)(px|rem)\])(?=$|\s)"
)
CSS_FONT_SIZE_RE = re.compile(r"(?<![a-z0-9-])font-size\s*:\s*(\d+(?:\.\d+)?)(px|rem|em)\b", re.IGNORECASE)

# UI012: ホバー・アクティブ時のレイアウトシフト
TW_SHIFT_RE = re.compile(
    r"(?:^|\s)(?:[a-z0-9\[\]-]+:)*(?:hover|active|focus|group-hover|data-\[state=active\]):(?:font-(?:thin|extralight|light|normal|medium|semibold|bold|extrabold|black)|border-(?:0|2|4|8|\[\d+px\])|p[xytrbl]?-\d+(?:\.\d+)?)(?=$|\s)"
)
CSS_SHIFT_PROP_RE = re.compile(
    r"(?<![a-z0-9-])(?:font-weight|border-width|padding(?:-(?:top|right|bottom|left))?)\s*:",
    re.IGNORECASE,
)

# UI013: 単体 HTML の同一要素・同一ブロック濃色背景内スクロールバー未調整
TW_DARK_BG_RE = re.compile(r"(?:^|\s)(?:[a-z0-9\[\]-]+:)*(?:bg-(?:slate|gray|zinc|neutral|stone)-(?:800|900|950)|bg-black)(?=$|\s)")
CSS_BG_COLOR_RE = re.compile(r"(?<![a-z0-9-])background(?:-color)?\s*:\s*([^;}\n]+)", re.IGNORECASE)
SCROLL_Y_RE = re.compile(r"(?:overflow-y-(?:auto|scroll)|(?<![a-z0-9-])overflow-y\s*:\s*(?:auto|scroll))", re.IGNORECASE)
SCROLLBAR_STYLE_RE = re.compile(
    r"(?:scrollbar-width|scrollbar-color|scrollbar-gutter|color-scheme\s*:\s*dark|::-webkit-scrollbar)",
    re.IGNORECASE,
)

VOID_HTML_TAGS = {
    "area",
    "base",
    "br",
    "col",
    "embed",
    "hr",
    "img",
    "input",
    "link",
    "meta",
    "param",
    "source",
    "track",
    "wbr",
}

ALL_RULE_IDS = {f"UI{i:03d}" for i in range(1, 17)}

MODE_MAX_FONT_SIZES = {
    "operate": 4,
    "read": 5,
    "persuade": 6,
}

DESIGN_TOKEN_GROUPS = {"colors", "typography", "spacing", "rounded", "motion", "components"}
# ディレクトリ走査で UI トークン定義とみなすグループ。components は OpenAPI 等でも使われるため単独では根拠にしない
DESIGN_VISUAL_GROUPS = DESIGN_TOKEN_GROUPS - {"components"}
DESIGN_PLACEHOLDER_VALUES = {"TBD", "TODO", "FIXME", "XXX", "未定", "未記入", "要確認"}
DESIGN_UNQUOTED_HEX_RE = re.compile(
    r"^[ ]*([\"']?)[A-Za-z0-9_][A-Za-z0-9_.-]*\1:[ \t]+#(?:[0-9a-fA-F]{3,4}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})(?:[ \t]|$)"
)
DESIGN_KV_RE = re.compile(r"^([\"']?)([A-Za-z0-9_][A-Za-z0-9_.-]*)\1:(?:[ \t]+(.*))?$")
DESIGN_BLOCK_SCALAR_RE = re.compile(r"^[|>](?:[+-]?[1-9]?|[1-9][+-])$")
DESIGN_FENCE_RE = re.compile(r"^[ ]{0,3}(`{3,}|~{3,})([ \t]*([^\s`~]+))?[ \t]*$")
DESIGN_PLACEHOLDER_ANGLE_RE = re.compile(r"<[A-Za-z][^>\n]*>")
DESIGN_REF_RE = re.compile(r"\{([^{}\s]+)\}")


@dataclass(frozen=True)
class Finding:
    path: str
    line: int
    rule_id: str
    severity: str  # "ERROR" or "WARN"
    message: str


@dataclass(frozen=True)
class TagToken:
    is_close: bool
    name_orig: str
    name_low: str
    attrs: str
    is_self: bool
    start: int
    end: int


class LineIndex:
    """オフセットから 1-indexed 行番号を O(log N) で求める索引。"""

    def __init__(self, text: str) -> None:
        self._newlines = [i for i, ch in enumerate(text) if ch == "\n"]

    def line_of(self, pos: int) -> int:
        return bisect_right(self._newlines, pos - 1) + 1


def _mask_preserving_newlines(text: str) -> str:
    return re.sub(r"[^\n]", " ", text)


def _find_comment_spans(text: str, ext: str) -> List[Tuple[int, int]]:
    """文字列リテラル外のコメント区間 (start, end) を返す。"""
    spans: List[Tuple[int, int]] = []
    n = len(text)
    i = 0
    allow_line_comment = ext in {".jsx", ".tsx", ".css", ".scss"}
    in_quote: Optional[str] = None

    while i < n:
        ch = text[i]
        if in_quote:
            if ch == "\\" and i + 1 < n:
                i += 2
                continue
            if ch == in_quote:
                in_quote = None
            i += 1
            continue

        # HTML コメント <!-- ... -->
        if text.startswith("<!--", i):
            end = text.find("-->", i + 4)
            end = n if end == -1 else end + 3
            spans.append((i, end))
            i = end
            continue
        # JSX コメント {/* ... */}
        if text.startswith("{/*", i):
            end = text.find("*/}", i + 3)
            end = n if end == -1 else end + 3
            spans.append((i, end))
            i = end
            continue
        # ブロックコメント /* ... */
        if text.startswith("/*", i):
            end = text.find("*/", i + 2)
            end = n if end == -1 else end + 2
            spans.append((i, end))
            i = end
            continue
        # 行コメント // ...
        if allow_line_comment and text.startswith("//", i):
            prev = text[i - 1] if i > 0 else "\n"
            if prev in " \t\n\r;({[,":
                end = text.find("\n", i + 2)
                end = n if end == -1 else end
                spans.append((i, end))
                i = end
                continue
        if ch in "\"'`":
            in_quote = ch
        i += 1

    return spans


def _collect_ignores_and_mask(
    text: str, ext: str, line_index: LineIndex
) -> Tuple[str, Dict[int, Set[str]], Set[str]]:
    """コメントから抑制ディレクティブを抽出し、コメントと <script> を空白化したテキストを返す。"""
    spans = _find_comment_spans(text, ext)
    lines = text.split("\n")
    line_ignores: Dict[int, Set[str]] = {}
    file_ignores: Set[str] = set()

    # コメントを空白化した配列を作成
    buf = list(text)
    for s, e in spans:
        for k in range(s, e):
            if buf[k] != "\n":
                buf[k] = " "
    non_comment_lines = "".join(buf).split("\n")

    for s, e in spans:
        comment_text = text[s:e]
        m = IGNORE_DIRECTIVE_RE.search(comment_text)
        if not m:
            continue
        is_file_wide = bool(m.group("file"))
        rules = {r.strip().upper() for r in re.split(r"[\s,]+", m.group(2)) if r.strip()}
        if not rules:
            continue
        if is_file_wide:
            file_ignores.update(rules)
            continue

        start_line = line_index.line_of(s)
        end_line = line_index.line_of(max(s, e - 1))
        # UI011 はファイル単位のルールなので、コメント位置に関わらずファイル全体へ適用
        if "UI011" in rules:
            file_ignores.add("UI011")

        # 同一行にコメント以外のコードがある場合はその行のみ、単独コメント行なら次の非空行へ適用
        has_code_on_same_line = any(
            bool(non_comment_lines[ln - 1].strip())
            for ln in range(start_line, min(end_line, len(non_comment_lines)) + 1)
        )
        if has_code_on_same_line:
            for ln in range(start_line, end_line + 1):
                line_ignores.setdefault(ln, set()).update(rules)
        else:
            nxt = end_line + 1
            while nxt <= len(lines) and not non_comment_lines[nxt - 1].strip():
                nxt += 1
            if nxt <= len(lines):
                line_ignores.setdefault(nxt, set()).update(rules)

    masked = "".join(buf)
    if ext in {".html", ".htm", ".vue", ".svelte"}:
        masked = re.sub(
            r"<script\b[^>]*>.*?</script>",
            lambda m: _mask_preserving_newlines(m.group(0)),
            masked,
            flags=re.DOTALL | re.IGNORECASE,
        )
    return masked, line_ignores, file_ignores


def _iter_tags(markup: str, ext: str) -> List[TagToken]:
    """波括弧の深さと引用符（テンプレートリテラル内 ${} 含む）を追跡してタグを走査する。"""
    tokens: List[TagToken] = []
    n = len(markup)
    i = 0
    is_jsx = ext in {".jsx", ".tsx"}

    while i < n:
        if markup[i] != "<":
            i += 1
            continue
        start = i
        j = i + 1
        if j >= n:
            break

        is_close = False
        if markup[j] == "/":
            is_close = True
            j += 1
        elif markup[j] in "!?":
            # <!doctype ...> 等をスキップ
            end_decl = markup.find(">", j)
            i = n if end_decl == -1 else end_decl + 1
            continue

        if j >= n or not markup[j].isalpha():
            i += 1
            continue

        # TSX/JSX で直前が識別子文字なら TS ジェネリクス (useRef<Dialog>(null) 等) とみなす
        if is_jsx and not is_close and start > 0:
            prev_ch = markup[start - 1]
            if prev_ch.isalnum() or prev_ch in "_$)":
                i += 1
                continue

        name_start = j
        while j < n and (markup[j].isalnum() or markup[j] in "._:-"):
            j += 1
        name_orig = markup[name_start:j]

        # 閉じタグ </Name>
        if is_close:
            while j < n and markup[j] in " \t\r\n":
                j += 1
            if j < n and markup[j] == ">":
                tokens.append(
                    TagToken(
                        is_close=True,
                        name_orig=name_orig,
                        name_low=name_orig.lower(),
                        attrs="",
                        is_self=False,
                        start=start,
                        end=j + 1,
                    )
                )
                i = j + 1
                continue
            i += 1
            continue

        # 開始タグ名の直後は空白、/、> のいずれかでなければならない
        if j < n and markup[j] not in " \t\r\n/>":
            i += 1
            continue

        # 属性領域を走査（引用符・テンプレートリテラル・波括弧の深さを追跡）
        attrs_start = j
        brace_depth = 0
        quote: Optional[str] = None
        template_brace_stack: List[int] = []
        found_end = -1

        while j < n:
            ch = markup[j]
            if quote is not None:
                if ch == "\\" and j + 1 < n:
                    j += 2
                    continue
                if quote == "`" and ch == "$" and j + 1 < n and markup[j + 1] == "{":
                    template_brace_stack.append(brace_depth)
                    brace_depth += 1
                    quote = None
                    j += 2
                    continue
                if ch == quote:
                    quote = None
                j += 1
                continue

            if ch in "\"'`":
                quote = ch
                j += 1
                continue
            if ch == "{":
                brace_depth += 1
                j += 1
                continue
            if ch == "}":
                if brace_depth > 0:
                    brace_depth -= 1
                    if template_brace_stack and brace_depth == template_brace_stack[-1]:
                        template_brace_stack.pop()
                        quote = "`"
                j += 1
                continue
            if ch == ">" and brace_depth == 0:
                found_end = j
                break
            j += 1

        if found_end == -1:
            i += 1
            continue

        raw_attrs = markup[attrs_start:found_end]
        stripped_attrs = raw_attrs.rstrip()
        explicit_self = stripped_attrs.endswith("/")
        if explicit_self:
            raw_attrs = stripped_attrs[:-1]

        # Void 判定は小文字の HTML タグのみ（React の <Link>, <Input>, <Col> は void にしない）
        is_void_html = (not is_jsx) and (name_orig == name_orig.lower()) and (name_orig in VOID_HTML_TAGS)
        is_self = explicit_self or is_void_html

        tokens.append(
            TagToken(
                is_close=False,
                name_orig=name_orig,
                name_low=name_orig.lower(),
                attrs=raw_attrs,
                is_self=is_self,
                start=start,
                end=found_end + 1,
            )
        )
        i = found_end + 1

    return tokens


def _extract_string_literals(expr: str) -> List[str]:
    """JS/JSX 式の中から文字列リテラルおよびテンプレートリテラルの静的断片をすべて抽出する。"""
    parts: List[str] = []
    n = len(expr)
    i = 0
    while i < n:
        ch = expr[i]
        if ch in "\"'":
            q = ch
            i += 1
            buf: List[str] = []
            while i < n and expr[i] != q:
                if expr[i] == "\\" and i + 1 < n:
                    buf.append(expr[i + 1])
                    i += 2
                    continue
                buf.append(expr[i])
                i += 1
            parts.append("".join(buf))
            i += 1
            continue
        if ch == "`":
            i += 1
            buf = []
            while i < n and expr[i] != "`":
                if expr[i] == "\\" and i + 1 < n:
                    buf.append(expr[i + 1])
                    i += 2
                    continue
                if expr[i] == "$" and i + 1 < n and expr[i + 1] == "{":
                    parts.append("".join(buf))
                    buf = []
                    # ${ ... } を深さ追跡でスキップ（中の文字列リテラルも拾う）
                    i += 2
                    depth = 1
                    sub_start = i
                    while i < n and depth > 0:
                        if expr[i] == "{":
                            depth += 1
                        elif expr[i] == "}":
                            depth -= 1
                        i += 1
                    parts.extend(_extract_string_literals(expr[sub_start : i - 1]))
                    continue
                buf.append(expr[i])
                i += 1
            parts.append("".join(buf))
            i += 1
            continue
        i += 1
    return [p for p in parts if p.strip()]


def _extract_attr(attrs: str, *names: str) -> str:
    """属性値を抽出する。JSX 式 {...}（cn/clsx/条件式含む）内の文字列リテラルも結合して返す。"""
    n = len(attrs)
    for name in names:
        for m in re.finditer(rf"(?:^|\s){re.escape(name)}\s*=\s*", attrs):
            idx = m.end()
            if idx >= n:
                continue
            ch = attrs[idx]
            if ch in "\"'":
                end = idx + 1
                while end < n and attrs[end] != ch:
                    if attrs[end] == "\\" and end + 1 < n:
                        end += 2
                        continue
                    end += 1
                return attrs[idx + 1 : end]
            if ch == "{":
                depth = 1
                end = idx + 1
                q: Optional[str] = None
                while end < n and depth > 0:
                    c = attrs[end]
                    if q:
                        if c == "\\" and end + 1 < n:
                            end += 2
                            continue
                        if c == q:
                            q = None
                    else:
                        if c in "\"'`":
                            q = c
                        elif c == "{":
                            depth += 1
                        elif c == "}":
                            depth -= 1
                    end += 1
                expr = attrs[idx + 1 : end - 1].strip()
                if expr in {"true", "false"}:
                    return expr
                lits = _extract_string_literals(expr)
                return " ".join(lits)
    return ""


def _strip_tags_and_exprs(inner: str) -> Tuple[str, bool]:
    """子要素の <code>/<pre>・HTML/JSX タグを除いた後に、テキスト部分の静的文言と式の有無を返す。"""
    no_code = re.sub(r"<(code|pre)\b[^>]*>.*?</\1>", " ", inner, flags=re.DOTALL | re.IGNORECASE)
    # 開始・終了タグを属性ごと除去（子コンポーネントの size={16} 等に惑わされないように先にタグを剥がす）
    no_tags = _remove_tags(no_code)
    has_expr = bool(re.search(r"\{[^{}\n]+\}", no_tags))
    no_expr = re.sub(r"\{[^{}\n]*\}", " ", no_tags)
    text = html_lib.unescape(re.sub(r"\s+", " ", no_expr)).strip()
    return text, has_expr


def _remove_tags(text: str) -> str:
    """タグ区間を空白に置換する。"""
    tokens = _iter_tags(text, ".tsx")
    if not tokens:
        return text
    out: List[str] = []
    last = 0
    for tok in tokens:
        out.append(text[last : tok.start])
        out.append(" ")
        last = tok.end
    out.append(text[last:])
    return "".join(out)


def _parse_rgb_from_color(color_expr: str) -> Optional[Tuple[int, int, int]]:
    """色文字列から (r, g, b) を抽出する。判定不能なら None。"""
    low = color_expr.strip().lower()
    # hex (#rgb, #rgba, #rrggbb, #rrggbbaa)
    hex_m = re.search(r"#([0-9a-f]{3,8})\b", low)
    if hex_m:
        h = hex_m.group(1)
        if len(h) in (3, 4):
            return int(h[0] * 2, 16), int(h[1] * 2, 16), int(h[2] * 2, 16)
        if len(h) in (6, 8):
            return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    # rgb(r, g, b) / rgba(r, g, b, a) / rgb(r g b / a)
    rgb_m = re.search(r"rgba?\(\s*(\d+)[\s,]+(\d+)[\s,]+(\d+)", low)
    if rgb_m:
        return int(rgb_m.group(1)), int(rgb_m.group(2)), int(rgb_m.group(3))
    return None


def _is_chromatic_css_color(color_expr: str) -> bool:
    """有彩色と判定できる場合のみ True を返す。無彩色や var(...) 等の判定不能時は False。"""
    low = color_expr.strip().lower()
    if re.search(r"\b(?:transparent|currentcolor|inherit|initial|unset|none|black|white|gray|grey|silver)\b", low):
        return False
    if "var(" in low:
        return False

    rgb = _parse_rgb_from_color(low)
    if rgb is not None:
        r, g, b = rgb
        return max(r, g, b) - min(r, g, b) >= 24

    # hsl(h s% l% / a) or hsla(h, s%, l%, a)
    hsl_m = re.search(r"hsla?\(\s*[\d.]+(?:deg|rad|turn)?[\s,]+([\d.]+)%", low)
    if hsl_m:
        return float(hsl_m.group(1)) >= 12.0

    # 明示的な有彩色キーワード
    if re.search(
        r"\b(?:red|blue|green|cyan|aqua|magenta|fuchsia|purple|indigo|violet|orange|amber|yellow|lime|teal|pink|crimson|coral|gold|navy|royalblue|deepskyblue)\b",
        low,
    ):
        return True
    return False


def _is_dark_css_color(color_expr: str) -> bool:
    """相対輝度が低い濃色背景かどうかを判定する。"""
    low = color_expr.strip().lower()
    if re.search(r"\bblack\b", low):
        return True
    rgb = _parse_rgb_from_color(low)
    if rgb is None:
        return False
    r, g, b = rgb
    luminance = 0.2126 * r + 0.7152 * g + 0.0722 * b
    return luminance < 60.0


def _split_top_level_commas(text: str) -> List[str]:
    parts: List[str] = []
    depth = 0
    start = 0
    for i, ch in enumerate(text):
        if ch == "(":
            depth += 1
        elif ch == ")" and depth > 0:
            depth -= 1
        elif ch == "," and depth == 0:
            parts.append(text[start:i])
            start = i + 1
    parts.append(text[start:])
    return parts


def _iter_css_gradients(body: str) -> List[Tuple[int, str]]:
    """括弧の深さを追跡して linear-gradient(...) / radial-gradient(...) の (pos, args) を返す。"""
    results: List[Tuple[int, str]] = []
    for m in re.finditer(r"\b(?:linear|radial)-gradient\s*\(", body, re.IGNORECASE):
        depth = 1
        i = m.end()
        while i < len(body) and depth > 0:
            if body[i] == "(":
                depth += 1
            elif body[i] == ")":
                depth -= 1
            i += 1
        results.append((m.start(), body[m.end() : i - 1]))
    return results


def _is_px_at_least(val_str: str, unit: str, min_px: float) -> bool:
    val = float(val_str)
    px = val * 16.0 if unit.lower() == "rem" else val
    return px >= min_px


def _is_print_only_media(prelude: str) -> bool:
    """@media 条件が印刷専用（not print や screen, print は除外しない）か判定する。"""
    cond = re.sub(r"^@media\b", "", prelude, flags=re.IGNORECASE).strip().lower()
    parts = [p.strip() for p in cond.split(",") if p.strip()]
    if not parts:
        return False
    for p in parts:
        if p.startswith("not "):
            return False
        if not re.match(r"^(?:only\s+)?print(?:\s+and\b|$)", p):
            return False
    return True


def _parse_css_rules(css_text: str, base_offset: int) -> List[Tuple[str, int, str, int]]:
    """CSS/SCSS を波括弧スタックで走査し、(combined_selector, sel_offset, own_decls, decl_base_offset) を返す。"""
    rules: List[Tuple[str, int, str, int]] = []
    n = len(css_text)
    i = 0
    # スタック要素: (selector, sel_offset, is_print_media, is_at_wrapper, decl_chars, first_decl_offset)
    stack: List[Tuple[str, int, bool, bool, List[Tuple[int, str]], Optional[int]]] = []
    buf_start = 0

    while i < n:
        ch = css_text[i]
        if ch == "{":
            header = css_text[buf_start:i].strip()
            # ヘッダ開始の正確なオフセット（先頭空白飛ばし）
            h_off = buf_start + (len(css_text[buf_start:i]) - len(css_text[buf_start:i].lstrip()))
            parent_print = any(s[2] for s in stack)
            is_at = header.startswith("@")
            is_print = parent_print or (header.lower().startswith("@media") and _is_print_only_media(header))
            if is_at:
                combined_sel = stack[-1][0] if stack else ""
            else:
                parent_sel = stack[-1][0] if stack else ""
                combined_sel = f"{parent_sel} {header}".strip() if parent_sel else header
            stack.append((combined_sel, h_off, is_print, is_at, [], None))
            buf_start = i + 1
            i += 1
            continue

        if ch == "}":
            if stack:
                tail = css_text[buf_start:i]
                sel, sel_off, is_print, is_at, chunks, _ = stack.pop()
                if tail.strip():
                    chunks.append((buf_start, tail))
                if not is_print and (not is_at) and chunks:
                    # 各宣言チャンクのオフセットを保ったまま1つの文字列へ再構成する代わりにチャンクごとに登録
                    for c_off, c_text in chunks:
                        rules.append((sel, sel_off, c_text, base_offset + c_off))
            buf_start = i + 1
            i += 1
            continue

        if ch == ";" and stack:
            chunk = css_text[buf_start : i + 1]
            if chunk.strip():
                stack[-1][4].append((buf_start, chunk))
            buf_start = i + 1
            i += 1
            continue

        i += 1

    return rules


def _check_css_declarations(
    selector: str,
    sel_line: int,
    body: str,
    body_start: int,
    line_index: LineIndex,
    path_str: str,
    findings: List[Finding],
    font_sizes: Set[float],
    collect_sizes: bool,
    ext: str,
    has_scrollbar_style_in_file: bool,
    selector_ignores: Optional[Dict[int, Set[str]]] = None,
    line_ignores: Optional[Dict[int, Set[str]]] = None,
) -> None:
    sel_low = selector.lower()
    is_pseudo = "::before" in sel_low or "::after" in sel_low or ":before" in sel_low or ":after" in sel_low
    is_blockquote = "blockquote" in sel_low
    is_skeleton = "skeleton" in sel_low or "shimmer" in sel_low or "mask" in sel_low

    # セレクタ直前に書かれた抑制コメントをブロック内の各宣言行にも伝播
    if selector_ignores is not None and line_ignores is not None:
        sel_rules = line_ignores.get(sel_line)
        if sel_rules:
            selector_ignores[sel_line] = sel_rules

    def _emit(offset_in_body: int, rule_id: str, severity: str, message: str) -> None:
        ln = line_index.line_of(body_start + offset_in_body)
        if line_ignores is not None and rule_id in line_ignores.get(sel_line, set()):
            return
        findings.append(Finding(path=path_str, line=ln, rule_id=rule_id, severity=severity, message=message))

    # UI001: CSS border-left >= 3px solid 有彩色（順不同: `4px solid red` / `solid 4px red` 両対応）
    if not is_blockquote:
        for m in CSS_LEFT_BORDER_RE.finditer(body):
            val_expr = m.group(1)
            if "solid" not in val_expr.lower():
                continue
            wm = re.search(r"(\d+(?:\.\d+)?)(px|rem)\b", val_expr, re.IGNORECASE)
            if not wm or not _is_px_at_least(wm.group(1), wm.group(2), 3.0):
                continue
            if is_pseudo and "transparent" in body.lower():
                continue
            if _is_chromatic_css_color(val_expr):
                _emit(
                    m.start(),
                    "UI001",
                    "ERROR",
                    f"左端に太い色線 ({wm.group(1)}{wm.group(2)} solid) があります。意味のない装飾なら削ってください",
                )

    # UI006: CSS 文字グラデ・ネオン発光・装飾グラデ
    for m in CSS_TEXT_CLIP_RE.finditer(body):
        _emit(
            m.start(),
            "UI006",
            "ERROR",
            "文字グラデーション (background-clip: text) は避け、単色と太さで階層を作ってください",
        )
    for m in CSS_BOX_SHADOW_RE.finditer(body):
        for layer in _split_top_level_commas(m.group(1)):
            glow_m = re.search(r"(?:^|\s)0(?:px)?\s+0(?:px)?\s+(\d+(?:\.\d+)?)px\b", layer)
            if glow_m and float(glow_m.group(1)) >= 12.0 and _is_chromatic_css_color(layer):
                _emit(
                    m.start(),
                    "UI006",
                    "ERROR",
                    "有彩色の発光シャドウ (box-shadow) があります。意味のない発光は削ってください",
                )
                break
    if not is_skeleton:
        for g_pos, g_args in _iter_css_gradients(body):
            stops = _split_top_level_commas(g_args)
            if any("transparent" in s.lower() for s in stops) and len(stops) <= 3:
                # 透明への単色フェード（Hero 暗幕・スクロール端フェード）は除外
                non_trans = [s for s in stops if "transparent" not in s.lower() and not re.match(r"^\s*(?:to\s+|\d+deg)", s.strip(), re.I)]
                if all(not _is_chromatic_css_color(s) for s in non_trans):
                    continue
            _emit(
                g_pos,
                "UI006",
                "WARN",
                "装飾グラデーションがあります。意味のない背景グラデーションは削ってください",
            )

    # UI011: font-size 収集
    if collect_sizes:
        for m in CSS_FONT_SIZE_RE.finditer(body):
            val, unit = float(m.group(1)), m.group(2).lower()
            px = round(val * 16.0 if unit in {"rem", "em"} else val, 1)
            font_sizes.add(px)

    # UI012: :hover / :active でのレイアウトシフト（子孫要素 .menu:hover .dropdown は除外）
    last_compound = sel_low.split()[-1] if sel_low.split() else ""
    if ":hover" in last_compound or ":active" in last_compound:
        for m in CSS_SHIFT_PROP_RE.finditer(body):
            prop = m.group(0).rstrip(":").strip()
            _emit(
                m.start(),
                "UI012",
                "ERROR",
                f"ホバー/アクティブ時に {prop} を変更すると位置ずれが起きます。色や背景で表現してください",
            )

    # UI013: 単体 HTML の同一 CSS ブロック内に濃色背景＋overflow-y があり、スクロールバー未調整
    if ext in {".html", ".htm"} and not has_scrollbar_style_in_file:
        sm = SCROLL_Y_RE.search(body)
        if sm:
            bg_m = CSS_BG_COLOR_RE.search(body)
            if bg_m and _is_dark_css_color(bg_m.group(1)):
                _emit(
                    sm.start(),
                    "UI013",
                    "WARN",
                    "濃色背景の内側スクロールで scrollbar-width / color-scheme が未調整です。スクロールバーが浮いて見えないよう整えてください",
                )


def _check_css_region(
    css_text: str,
    base_offset: int,
    line_index: LineIndex,
    path_str: str,
    findings: List[Finding],
    font_sizes: Set[float],
    collect_sizes: bool,
    ext: str,
    has_scrollbar_style_in_file: bool,
    line_ignores: Dict[int, Set[str]],
) -> None:
    rules = _parse_css_rules(css_text, base_offset)
    # 同一セレクタの複数チャンクをまとめる（UI013 の同一ブロック判定と CSS 三角形の transparent 判定のため）
    grouped: Dict[Tuple[str, int], List[Tuple[str, int]]] = {}
    for sel, sel_off, body, body_off in rules:
        grouped.setdefault((sel, sel_off), []).append((body, body_off))

    for (sel, sel_off), chunks in grouped.items():
        sel_line = line_index.line_of(base_offset + sel_off)
        combined_body = "\n".join(c[0] for c in chunks)
        # UI001 の CSS 三角形除外と UI013 の同一ブロック判定をチャンク跨ぎでも効かせるため、
        # ブロック単位の情報を渡す
        block_has_transparent = "transparent" in combined_body.lower()
        block_has_dark_bg = any(
            _is_dark_css_color(bm.group(1)) for bm in CSS_BG_COLOR_RE.finditer(combined_body)
        )
        block_has_scroll = bool(SCROLL_Y_RE.search(combined_body))

        for body, body_off in chunks:
            _check_css_declarations(
                selector=sel,
                sel_line=sel_line,
                body=body,
                body_start=body_off,
                line_index=line_index,
                path_str=path_str,
                findings=findings,
                font_sizes=font_sizes,
                collect_sizes=collect_sizes,
                ext=ext,
                has_scrollbar_style_in_file=has_scrollbar_style_in_file or (block_has_dark_bg and block_has_scroll),
                line_ignores=line_ignores,
            )
            # CSS 三角形が別チャンクに transparent を持つ場合は、上で出た UI001 を取り消す
            if block_has_transparent and ("::before" in sel.lower() or "::after" in sel.lower() or ":before" in sel.lower() or ":after" in sel.lower()):
                start_ln = line_index.line_of(body_off)
                end_ln = line_index.line_of(body_off + len(body))
                findings[:] = [
                    f for f in findings
                    if not (f.rule_id == "UI001" and start_ln <= f.line <= end_ln)
                ]

        if ext in {".html", ".htm"} and not has_scrollbar_style_in_file and block_has_dark_bg and block_has_scroll:
            if "UI013" not in line_ignores.get(sel_line, set()):
                for body, body_off in chunks:
                    sm = SCROLL_Y_RE.search(body)
                    if sm:
                        findings.append(
                            Finding(
                                path=path_str,
                                line=line_index.line_of(body_off + sm.start()),
                                rule_id="UI013",
                                severity="WARN",
                                message="濃色背景の内側スクロールで scrollbar-width / color-scheme が未調整です。スクロールバーが浮いて見えないよう整えてください",
                            )
                        )
                        break


def _is_modal_root(name_orig: str, name_low: str, role: str) -> bool:
    if role in {"dialog", "alertdialog"}:
        return True
    if name_low in MODAL_ROOT_NAMES:
        return True
    if MODAL_SUFFIX_RE.search(name_orig) and not MODAL_SUBPART_RE.search(name_orig):
        return True
    return False


def _srgb_relative_luminance(rgb: Tuple[int, int, int]) -> float:
    channels: List[float] = []
    for c in rgb:
        v = c / 255.0
        channels.append(v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4)
    return 0.2126 * channels[0] + 0.7152 * channels[1] + 0.0722 * channels[2]


def _wcag_contrast_ratio(c1: Tuple[int, int, int], c2: Tuple[int, int, int]) -> float:
    l1 = _srgb_relative_luminance(c1)
    l2 = _srgb_relative_luminance(c2)
    hi, lo = (l1, l2) if l1 >= l2 else (l2, l1)
    return (hi + 0.05) / (lo + 0.05)


def _parse_opaque_srgb(color_expr: str) -> Optional[Tuple[int, int, int]]:
    """不透明な sRGB 色 (#RGB, #RRGGBB, rgb(...), black, white) を (r, g, b) に変換する。半透明や未知形式は None。"""
    s = color_expr.strip().lower()
    if s == "white":
        return (255, 255, 255)
    if s == "black":
        return (0, 0, 0)
    hm = re.fullmatch(r"#([0-9a-f]{3}|[0-9a-f]{4}|[0-9a-f]{6}|[0-9a-f]{8})", s)
    if hm:
        h = hm.group(1)
        if len(h) == 3:
            return int(h[0] * 2, 16), int(h[1] * 2, 16), int(h[2] * 2, 16)
        if len(h) == 4:
            if h[3] != "f":
                return None
            return int(h[0] * 2, 16), int(h[1] * 2, 16), int(h[2] * 2, 16)
        if len(h) == 6:
            return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
        if len(h) == 8:
            if h[6:8] != "ff":
                return None
            return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    rm = re.fullmatch(
        r"rgba?\(\s*(\d{1,3})\s*(?:,\s*|\s+)(\d{1,3})\s*(?:,\s*|\s+)(\d{1,3})(?:\s*(?:,|/)\s*([0-9.]+%?))?\s*\)",
        s,
    )
    if rm:
        r, g, b = int(rm.group(1)), int(rm.group(2)), int(rm.group(3))
        if max(r, g, b) > 255:
            return None
        alpha_raw = rm.group(4)
        if alpha_raw is not None:
            alpha = float(alpha_raw[:-1]) / 100.0 if alpha_raw.endswith("%") else float(alpha_raw)
            if alpha < 0.999:
                return None
        return (r, g, b)
    return None


def _strip_yaml_inline_comment(raw_val: str) -> Tuple[str, str]:
    """YAML の値部分から引用符外の '# ...' コメントを分離し、(value_part, comment_part) を返す。"""
    q: Optional[str] = None
    escaped = False
    for idx, ch in enumerate(raw_val):
        if q is not None:
            if escaped:
                escaped = False
            elif q == '"' and ch == "\\":
                escaped = True
            elif ch == q:
                q = None
            continue
        if ch in ("'", '"'):
            q = ch
            continue
        if ch == "#" and (idx == 0 or raw_val[idx - 1] in " \t"):
            return raw_val[:idx].rstrip(), raw_val[idx:]
    return raw_val.rstrip(), ""


def _unquote_yaml_scalar(val: str) -> Optional[str]:
    """YAML 単一行スカラーから引用符を外す。引用符が閉じていなければ None を返す。"""
    s = val.strip()
    if not s:
        return ""
    if s[0] == "'":
        if len(s) < 2 or not s.endswith("'"):
            return None
        return s[1:-1].replace("''", "'")
    if s[0] == '"':
        if len(s) < 2 or not s.endswith('"'):
            return None
        return re.sub(r"\\(.)", lambda m: {"n": "\n", "t": "\t"}.get(m.group(1), m.group(1)), s[1:-1])
    return s


def _extract_design_md_yaml_blocks(
    lines: Sequence[str],
) -> Tuple[List[List[Tuple[int, str]]], bool]:
    """DESIGN.md から YAML フロントマターと ```yaml コードブロックを ((line_no, line_text) リスト) として抽出する。

    戻り値: (blocks, unclosed_frontmatter)
    """
    blocks: List[List[Tuple[int, str]]] = []
    idx = 0
    n = len(lines)

    if n > 0 and lines[0].strip() == "---":
        fm_block: List[Tuple[int, str]] = []
        closed = False
        idx = 1
        while idx < n:
            if lines[idx].strip() == "---":
                closed = True
                idx += 1
                break
            fm_block.append((idx + 1, lines[idx]))
            idx += 1
        if not closed:
            return [], True
        blocks.append(fm_block)

    fence_char: Optional[str] = None
    fence_len = 0
    capture_yaml = False
    cur_block: List[Tuple[int, str]] = []

    while idx < n:
        line = lines[idx]
        m = DESIGN_FENCE_RE.match(line)
        if fence_char is None:
            if m:
                marker = m.group(1)
                lang = (m.group(3) or "").lower()
                fence_char = marker[0]
                fence_len = len(marker)
                capture_yaml = lang in {"yaml", "yml"}
                cur_block = []
        else:
            if m and m.group(1)[0] == fence_char and len(m.group(1)) >= fence_len and not m.group(3):
                if capture_yaml:
                    blocks.append(cur_block)
                fence_char = None
                fence_len = 0
                capture_yaml = False
                cur_block = []
            elif capture_yaml:
                cur_block.append((idx + 1, line))
        idx += 1

    return blocks, False


def _design_block_top_keys(block: Sequence[Tuple[int, str]]) -> Set[str]:
    """YAML ブロックのインデントなしキーを集める。"""
    return {m.group(2) for _, line in block for m in [DESIGN_KV_RE.match(line.rstrip())] if m}


def _check_design_md(
    raw: str,
    line_index: LineIndex,
    path_str: str,
    global_ignores: Set[str],
) -> List[Finding]:
    """DESIGN.md の YAML トークン構造・参照 (UI014)、間隔スケール混在 (UI015)、WCAG コントラスト (UI016) を検査する。"""
    findings: List[Finding] = []
    line_ignores: Dict[int, Set[str]] = {}
    file_ignores: Set[str] = set(global_ignores)
    lines = raw.splitlines()

    # HTML コメント内の抑制ディレクティブを収集
    for m in re.finditer(r"<!--(.*?)-->", raw, flags=re.DOTALL):
        im = IGNORE_DIRECTIVE_RE.search(m.group(1))
        if not im:
            continue
        rules = {r.strip().upper() for r in re.split(r"[\s,]+", im.group(2)) if r.strip()}
        if im.group("file"):
            file_ignores.update(rules)
        else:
            end_ln = line_index.line_of(max(m.start(), m.end() - 1))
            nxt = end_ln + 1
            while nxt <= len(lines) and not lines[nxt - 1].strip():
                nxt += 1
            if nxt <= len(lines):
                line_ignores.setdefault(nxt, set()).update(rules)

    blocks, unclosed_fm = _extract_design_md_yaml_blocks(lines)
    # トークン定義と無関係な yaml コードブロック (CI 設定例など) は検査しない。フロントマターは常に検査する
    has_frontmatter = bool(lines) and lines[0].strip() == "---"
    blocks = [
        b
        for i, b in enumerate(blocks)
        if (i == 0 and has_frontmatter) or _design_block_top_keys(b) & DESIGN_TOKEN_GROUPS
    ]
    if unclosed_fm:
        findings.append(
            Finding(
                path=path_str,
                line=1,
                rule_id="UI014",
                severity="ERROR",
                message="DESIGN.md の YAML フロントマターが '---' で閉じられていません",
            )
        )
    elif not blocks:
        findings.append(
            Finding(
                path=path_str,
                line=1,
                rule_id="UI014",
                severity="ERROR",
                message="DESIGN.md に YAML フロントマターまたは yaml コードブロックのトークン定義がありません",
            )
        )

    leaf_tokens: Dict[Tuple[str, ...], Tuple[str, int]] = {}
    group_paths: Set[Tuple[str, ...]] = set()
    seen_top_keys: Set[str] = set()

    for block in blocks:
        stack: List[Tuple[int, str]] = []
        pending_ignores: Set[str] = set()
        # リスト要素・ブロックスカラーの配下 (この値より深いインデント) はトークンではないため読み飛ばす
        skip_deeper_than: Optional[int] = None
        # 直前の値つきキーのインデント。これより深い非キー行は複数行スカラーの続き
        last_leaf_indent: Optional[int] = None

        for ln, line in block:
            stripped = line.strip()
            if not stripped:
                continue

            leading_ws = line[: len(line) - len(line.lstrip())]
            if skip_deeper_than is not None:
                if len(leading_ws) > skip_deeper_than:
                    continue
                skip_deeper_than = None
            if "\t" in leading_ws:
                findings.append(
                    Finding(
                        path=path_str,
                        line=ln,
                        rule_id="UI014",
                        severity="ERROR",
                        message="YAML のインデントにタブ文字は使えません。半角スペースで揃えてください",
                    )
                )
                continue

            if stripped.startswith("#"):
                im = IGNORE_DIRECTIVE_RE.search(stripped)
                if im:
                    rules = {r.strip().upper() for r in re.split(r"[\s,]+", im.group(2)) if r.strip()}
                    if im.group("file"):
                        file_ignores.update(rules)
                    else:
                        pending_ignores.update(rules)
                continue

            if pending_ignores:
                line_ignores.setdefault(ln, set()).update(pending_ignores)
                pending_ignores.clear()

            # 引用符なしの #RRGGBB は YAML でコメント扱いになり値が消えるため先に検出
            if DESIGN_UNQUOTED_HEX_RE.match(line):
                findings.append(
                    Finding(
                        path=path_str,
                        line=ln,
                        rule_id="UI014",
                        severity="ERROR",
                        message="YAML で '#' から始まる色コードはコメント扱いになります。引用符で囲んでください (例: \"#18181B\")",
                    )
                )
                continue

            indent = len(leading_ws)
            content = line[indent:]

            # リスト要素 (- item) は親グループ配下の要素としてスキップ
            if content == "-" or content.startswith("- "):
                skip_deeper_than = indent
                _, comment_part = _strip_yaml_inline_comment(content)
                if comment_part:
                    im = IGNORE_DIRECTIVE_RE.search(comment_part)
                    if im:
                        rules = {r.strip().upper() for r in re.split(r"[\s,]+", im.group(2)) if r.strip()}
                        if im.group("file"):
                            file_ignores.update(rules)
                        else:
                            line_ignores.setdefault(ln, set()).update(rules)
                continue

            km = DESIGN_KV_RE.match(content)
            if not km:
                if last_leaf_indent is not None and indent > last_leaf_indent:
                    continue
                findings.append(
                    Finding(
                        path=path_str,
                        line=ln,
                        rule_id="UI014",
                        severity="ERROR",
                        message=f"YAML トークン行を解釈できません: {content}",
                    )
                )
                continue

            key = km.group(2)
            raw_after = km.group(3) or ""
            val_part, comment_part = _strip_yaml_inline_comment(raw_after)
            if comment_part:
                im = IGNORE_DIRECTIVE_RE.search(comment_part)
                if im:
                    rules = {r.strip().upper() for r in re.split(r"[\s,]+", im.group(2)) if r.strip()}
                    if im.group("file"):
                        file_ignores.update(rules)
                    else:
                        line_ignores.setdefault(ln, set()).update(rules)

            while stack and stack[-1][0] >= indent:
                stack.pop()

            cur_path = tuple(k for _, k in stack) + (key,)
            if len(cur_path) == 1:
                if key in seen_top_keys:
                    findings.append(
                        Finding(
                            path=path_str,
                            line=ln,
                            rule_id="UI014",
                            severity="ERROR",
                            message=f"トップレベルキー '{key}' が重複定義されています",
                        )
                    )
                seen_top_keys.add(key)

            last_leaf_indent = indent if val_part else None
            if DESIGN_BLOCK_SCALAR_RE.match(val_part):
                skip_deeper_than = indent

            if not val_part:
                if cur_path in leaf_tokens:
                    findings.append(
                        Finding(
                            path=path_str,
                            line=ln,
                            rule_id="UI014",
                            severity="ERROR",
                            message=f"トークンパス '{'.'.join(cur_path)}' が重複定義されています",
                        )
                    )
                stack.append((indent, key))
                group_paths.add(cur_path)
                continue

            unquoted = _unquote_yaml_scalar(val_part)
            if unquoted is None:
                findings.append(
                    Finding(
                        path=path_str,
                        line=ln,
                        rule_id="UI014",
                        severity="ERROR",
                        message=f"YAML の引用符が閉じていません: {val_part}",
                    )
                )
                continue

            if cur_path in leaf_tokens or cur_path in group_paths:
                findings.append(
                    Finding(
                        path=path_str,
                        line=ln,
                        rule_id="UI014",
                        severity="ERROR",
                        message=f"トークンパス '{'.'.join(cur_path)}' が重複定義されています",
                    )
                )
                continue

            for depth_idx in range(1, len(cur_path)):
                group_paths.add(cur_path[:depth_idx])
            leaf_tokens[cur_path] = (unquoted, ln)

            if DESIGN_PLACEHOLDER_ANGLE_RE.search(unquoted) or unquoted.strip().upper() in DESIGN_PLACEHOLDER_VALUES:
                findings.append(
                    Finding(
                        path=path_str,
                        line=ln,
                        rule_id="UI014",
                        severity="ERROR",
                        message=f"未確定のプレースホルダー値 '{unquoted}' が残っています",
                    )
                )

    if blocks and not (seen_top_keys & DESIGN_TOKEN_GROUPS):
        findings.append(
            Finding(
                path=path_str,
                line=1,
                rule_id="UI014",
                severity="ERROR",
                message="DESIGN.md にトークン群 (colors / typography / spacing / rounded / motion / components) が定義されていません",
            )
        )

    def _resolve_scalar(path_key: Tuple[str, ...]) -> Optional[str]:
        cur = path_key
        seen: Set[Tuple[str, ...]] = set()
        while cur in leaf_tokens:
            if cur in seen:
                return None
            seen.add(cur)
            v = leaf_tokens[cur][0].strip()
            rm = re.fullmatch(r"\{([^{}\s]+)\}", v)
            if not rm:
                return v
            cur = tuple(rm.group(1).split("."))
        return None

    # UI014: {path.to.token} 参照整合・循環検査
    for path_key, (val_str, ln) in leaf_tokens.items():
        for rm in DESIGN_REF_RE.finditer(val_str):
            ref_str = rm.group(1)
            target = tuple(ref_str.split("."))
            if target not in leaf_tokens and target not in group_paths:
                findings.append(
                    Finding(
                        path=path_str,
                        line=ln,
                        rule_id="UI014",
                        severity="ERROR",
                        message=f"未定義のトークン参照 '{{{ref_str}}}' があります",
                    )
                )
                continue
            if target in group_paths and target not in leaf_tokens:
                if not (path_key[0] == "components" and target[0] == "typography" and len(target) >= 2):
                    findings.append(
                        Finding(
                            path=path_str,
                            line=ln,
                            rule_id="UI014",
                            severity="ERROR",
                            message=f"トークン参照 '{{{ref_str}}}' がプリミティブ値ではなくグループを指しています",
                        )
                    )
                continue
            # 循環参照検査
            cur = target
            seen_chain = {path_key}
            while cur in leaf_tokens:
                if cur in seen_chain:
                    findings.append(
                        Finding(
                            path=path_str,
                            line=ln,
                            rule_id="UI014",
                            severity="ERROR",
                            message=f"トークン参照 '{{{ref_str}}}' が循環しています",
                        )
                    )
                    break
                seen_chain.add(cur)
                nxt_m = re.fullmatch(r"\{([^{}\s]+)\}", leaf_tokens[cur][0].strip())
                if not nxt_m:
                    break
                cur = tuple(nxt_m.group(1).split("."))

    # UI015: spacing スケール混在検査 (4px / 8px グリッド基準)
    for path_key, (val_str, ln) in leaf_tokens.items():
        if path_key[0] != "spacing":
            continue
        resolved = _resolve_scalar(path_key)
        if resolved is None:
            continue
        # 単位なしの数値は列数・比率を表すため対象外 (DESIGN.md 仕様)
        dm = re.fullmatch(r"(\d+(?:\.\d+)?)(px|rem)", resolved.strip(), flags=re.IGNORECASE)
        if not dm:
            continue
        num = float(dm.group(1))
        unit = dm.group(2).lower()
        px = num * 16.0 if unit == "rem" else num
        if px < 8.0:
            on_scale = any(abs(px - allowed) < 1e-4 for allowed in (0.0, 1.0, 2.0, 4.0, 6.0))
        else:
            on_scale = abs(px - round(px)) < 1e-4 and int(round(px)) % 4 == 0
        if not on_scale:
            token_label = ".".join(path_key[1:])
            findings.append(
                Finding(
                    path=path_str,
                    line=ln,
                    rule_id="UI015",
                    severity="WARN",
                    message=f"spacing トークン '{token_label}' ({val_str}) が 4px/8px スケールから外れています。スペーシングスケールを混在させないでください",
                )
            )

    def _resolve_rgb(raw_color: str) -> Optional[Tuple[int, int, int]]:
        s = raw_color.strip()
        rm = re.fullmatch(r"\{([^{}\s]+)\}", s)
        if rm:
            resolved = _resolve_scalar(tuple(rm.group(1).split(".")))
            if resolved is None:
                return None
            s = resolved
        return _parse_opaque_srgb(s)

    def _is_large_component_text(comp_prefix: Tuple[str, ...]) -> bool:
        font_size_str: Optional[str] = None
        font_weight_val = 400
        if comp_prefix + ("fontSize",) in leaf_tokens:
            font_size_str = _resolve_scalar(comp_prefix + ("fontSize",))
        if comp_prefix + ("fontWeight",) in leaf_tokens:
            fw = _resolve_scalar(comp_prefix + ("fontWeight",))
            if fw and fw.isdigit():
                font_weight_val = int(fw)
        if font_size_str is None and comp_prefix + ("typography",) in leaf_tokens:
            typo_ref = leaf_tokens[comp_prefix + ("typography",)][0].strip()
            tm = re.fullmatch(r"\{([^{}\s]+)\}", typo_ref)
            if tm:
                typo_prefix = tuple(tm.group(1).split("."))
                if typo_prefix + ("fontSize",) in leaf_tokens:
                    font_size_str = _resolve_scalar(typo_prefix + ("fontSize",))
                if typo_prefix + ("fontWeight",) in leaf_tokens:
                    fw = _resolve_scalar(typo_prefix + ("fontWeight",))
                    if fw and fw.isdigit():
                        font_weight_val = int(fw)
        if not font_size_str:
            return False
        sm = re.fullmatch(r"(\d+(?:\.\d+)?)(px|rem)", font_size_str.strip(), flags=re.IGNORECASE)
        if not sm:
            return False
        px = float(sm.group(1)) * (16.0 if sm.group(2).lower() == "rem" else 1.0)
        return px >= 24.0 or (px >= 18.66 and font_weight_val >= 700)

    # UI016: components の backgroundColor x textColor コントラスト検査
    comp_prefixes = {
        path_key[:-1]
        for path_key in leaf_tokens
        if len(path_key) >= 3 and path_key[0] == "components"
    }
    for comp_prefix in sorted(comp_prefixes):
        bg_entry = leaf_tokens.get(comp_prefix + ("backgroundColor",))
        fg_entry = leaf_tokens.get(comp_prefix + ("textColor",))
        if not bg_entry or not fg_entry:
            continue
        bg_rgb = _resolve_rgb(bg_entry[0])
        fg_rgb = _resolve_rgb(fg_entry[0])
        if bg_rgb is None or fg_rgb is None:
            continue
        threshold = 3.0 if _is_large_component_text(comp_prefix) else 4.5
        ratio = _wcag_contrast_ratio(bg_rgb, fg_rgb)
        if ratio + 1e-6 < threshold:
            comp_name = ".".join(comp_prefix[1:])
            findings.append(
                Finding(
                    path=path_str,
                    line=fg_entry[1],
                    rule_id="UI016",
                    severity="ERROR",
                    message=f"コンポーネント '{comp_name}' の文字色と背景色のコントラスト比が {ratio:.2f}:1 です（WCAG AA 基準 {threshold:.1f}:1 以上が必要）",
                )
            )

    # UI016: colors スコープ内の基本背景 x 基本文字色コントラスト検査
    color_scopes = {
        path_key[:-1]
        for path_key in leaf_tokens
        if len(path_key) >= 2 and path_key[0] == "colors"
    }
    bg_candidates = ("background", "neutral-bg")
    fg_candidates = (
        "foreground",
        "text",
        "text-primary",
        "on-background",
        "foreground-muted",
        "text-secondary",
        "text-muted",
    )
    for scope in sorted(color_scopes):
        bg_name = next((b for b in bg_candidates if scope + (b,) in leaf_tokens), None)
        if bg_name is None:
            continue
        bg_rgb = _resolve_rgb(leaf_tokens[scope + (bg_name,)][0])
        if bg_rgb is None:
            continue
        for fg_name in fg_candidates:
            fg_entry = leaf_tokens.get(scope + (fg_name,))
            if not fg_entry:
                continue
            fg_rgb = _resolve_rgb(fg_entry[0])
            if fg_rgb is None:
                continue
            ratio = _wcag_contrast_ratio(bg_rgb, fg_rgb)
            if ratio + 1e-6 < 4.5:
                prefix_str = ".".join(scope[1:] + (fg_name,))
                bg_str = ".".join(scope[1:] + (bg_name,))
                findings.append(
                    Finding(
                        path=path_str,
                        line=fg_entry[1],
                        rule_id="UI016",
                        severity="ERROR",
                        message=f"カラー '{prefix_str}' と背景 '{bg_str}' のコントラスト比が {ratio:.2f}:1 です（WCAG AA 基準 4.5:1 以上が必要）",
                    )
                )

    filtered = [
        f
        for f in findings
        if f.rule_id not in file_ignores and f.rule_id not in line_ignores.get(f.line, set())
    ]
    filtered.sort(key=lambda x: (x.line, x.rule_id, x.message))
    return filtered


def check_file(
    path: Path,
    max_font_sizes: int = 5,
    ignore_rules: Optional[Set[str]] = None,
) -> List[Finding]:
    """単一ファイルを検査し、Finding リストを返す。"""
    raw = path.read_text(encoding="utf-8-sig")
    ext = path.suffix.lower()
    path_str = str(path)
    line_index = LineIndex(raw)
    global_ignores = {r.upper() for r in (ignore_rules or set())}
    if ext == ".md":
        return _check_design_md(raw, line_index, path_str, global_ignores)
    masked, line_ignores, file_ignores = _collect_ignores_and_mask(raw, ext, line_index)
    all_file_ignores = global_ignores | file_ignores

    findings: List[Finding] = []
    font_sizes: Set[float] = set()
    collect_sizes = not bool(TOKEN_FILE_RE.match(path.name))
    has_scrollbar_style_in_file = bool(SCROLLBAR_STYLE_RE.search(masked))

    # 1. CSS / SCSS ファイル本体、または HTML/Vue/Svelte 内の <style> ブロック
    if ext in STYLE_EXTS:
        _check_css_region(
            masked, 0, line_index, path_str, findings, font_sizes, collect_sizes, ext, has_scrollbar_style_in_file, line_ignores
        )
    else:
        for sm in re.finditer(r"<style\b[^>]*>(.*?)</style>", masked, re.DOTALL | re.IGNORECASE):
            _check_css_region(
                sm.group(1),
                sm.start(1),
                line_index,
                path_str,
                findings,
                font_sizes,
                collect_sizes,
                ext,
                has_scrollbar_style_in_file,
                line_ignores,
            )

        markup = re.sub(
            r"<style\b[^>]*>.*?</style>",
            lambda m: _mask_preserving_newlines(m.group(0)),
            masked,
            flags=re.DOTALL | re.IGNORECASE,
        )
        _check_markup(
            markup,
            line_index,
            ext,
            path_str,
            findings,
            font_sizes,
            collect_sizes,
            has_scrollbar_style_in_file,
            line_ignores,
        )

    # UI011: ファイル単位の文字サイズ段階数
    if collect_sizes and len(font_sizes) > max_font_sizes:
        sizes_str = ", ".join(f"{s:g}px" for s in sorted(font_sizes))
        findings.append(
            Finding(
                path=path_str,
                line=1,
                rule_id="UI011",
                severity="WARN",
                message=f"文字サイズが {len(font_sizes)} 段階あります（上限 {max_font_sizes}: {sizes_str}）。役割ごとに 3〜4 段階へ揃えてください",
            )
        )

    # インライン抑制とグローバル・ファイル単位抑制を適用
    filtered: List[Finding] = []
    for f in findings:
        if f.rule_id in all_file_ignores:
            continue
        if f.rule_id in line_ignores.get(f.line, set()):
            continue
        filtered.append(f)

    filtered.sort(key=lambda x: (x.line, x.rule_id, x.message))
    return filtered


def _check_markup(
    markup: str,
    line_index: LineIndex,
    ext: str,
    path_str: str,
    findings: List[Finding],
    font_sizes: Set[float],
    collect_sizes: bool,
    has_scrollbar_style_in_file: bool,
    line_ignores: Dict[int, Set[str]],
) -> None:
    # スタック: (name_low, start_pos, open_end_pos, attrs, is_modal_root, is_live, is_code)
    stack: List[Tuple[str, int, int, str, bool, bool, bool]] = []
    # 親ごとの直前兄弟要素: depth -> (name_low, attrs, text, has_expr, line)
    last_closed_by_depth: Dict[int, Tuple[str, str, str, bool, int]] = {}
    # <code>/<pre> の区間（UI003/UI007 のテキスト検査から除外するため）
    code_ranges: List[Tuple[int, int]] = []

    tokens = _iter_tags(markup, ext)

    for tok in tokens:
        line = line_index.line_of(tok.start)
        in_code = any(item[6] for item in stack)
        in_live = any(item[5] for item in stack)

        if tok.is_close:
            for i in range(len(stack) - 1, -1, -1):
                if stack[i][0] == tok.name_low:
                    open_name, open_pos, open_end, open_attrs, _, _, open_is_code = stack[i]
                    stack = stack[:i]
                    # 閉じた要素より深い階層の直前兄弟記録をクリア（別親の兄弟誤認防止）
                    for d in [k for k in last_closed_by_depth if k > len(stack)]:
                        del last_closed_by_depth[d]
                    if open_is_code:
                        code_ranges.append((open_pos, tok.end))
                    inner = markup[open_end : tok.start]
                    open_line = line_index.line_of(open_pos)
                    if not open_is_code and not any(item[6] for item in stack):
                        _check_element_content(
                            open_name,
                            open_attrs,
                            inner,
                            open_line,
                            path_str,
                            findings,
                        )
                    static_text, has_expr = _strip_tags_and_exprs(inner)
                    last_closed_by_depth[len(stack)] = (open_name, open_attrs, static_text, has_expr, open_line)
                    break
            continue

        # <code>/<pre> 内部の開始タグは検査せずスタック追跡だけ行う
        is_code_self = tok.name_low in {"code", "pre"}
        if in_code:
            if not tok.is_self:
                stack.append((tok.name_low, tok.start, tok.end, tok.attrs, False, False, is_code_self))
            continue

        cls = _extract_attr(tok.attrs, "className", "class")
        style = _extract_attr(tok.attrs, "style")
        role = _extract_attr(tok.attrs, "role").lower()
        is_live_self = _extract_attr(tok.attrs, "data-live").lower() == "true"
        is_modal = _is_modal_root(tok.name_orig, tok.name_low, role)

        # UI005: モーダル内の別モーダル入れ子
        if is_modal and any(item[4] for item in stack):
            findings.append(
                Finding(
                    path=path_str,
                    line=line,
                    rule_id="UI005",
                    severity="ERROR",
                    message=f"モーダルの中に別のモーダル (<{tok.name_orig}>) を重ねています。インライン確認や画面遷移に置き換えてください",
                )
            )

        # UI001: Tailwind 太い左端色線
        if tok.name_low != "blockquote" and role != "tree":
            tw_l = TW_THICK_LEFT_BORDER_RE.search(cls)
            if tw_l:
                thick_ok = True
                if tw_l.group(1) and tw_l.group(2):
                    thick_ok = _is_px_at_least(tw_l.group(1), tw_l.group(2), 3.0)
                if thick_ok and TW_CHROMATIC_BORDER_RE.search(cls):
                    findings.append(
                        Finding(
                            path=path_str,
                            line=line,
                            rule_id="UI001",
                            severity="ERROR",
                            message="カード左端に意味のない太い色線 (border-l-4 等) があります。余白と最小限の細線に置き換えてください",
                        )
                    )

        # HTML インライン style="..." に共通 CSS 検査 (UI001 / UI006 / UI011 / UI013) を適用
        if style:
            _check_css_declarations(
                selector=tok.name_low,
                sel_line=line,
                body=style,
                body_start=tok.start,
                line_index=line_index,
                path_str=path_str,
                findings=findings,
                font_sizes=font_sizes,
                collect_sizes=collect_sizes,
                ext=ext,
                has_scrollbar_style_in_file=has_scrollbar_style_in_file,
                line_ignores=line_ignores,
            )

        # UI004: <input type="submit"|"button" value="OK">
        if tok.name_low == "input":
            itype = _extract_attr(tok.attrs, "type").lower()
            if itype in {"submit", "button"}:
                val = _extract_attr(tok.attrs, "value").strip()
                aria = _extract_attr(tok.attrs, "aria-label").strip()
                if val.lower() in VAGUE_BUTTON_LABELS and (not aria or aria.lower() in VAGUE_BUTTON_LABELS):
                    findings.append(
                        Finding(
                            path=path_str,
                            line=line,
                            rule_id="UI004",
                            severity="ERROR",
                            message=f"ボタン文言「{val}」が曖昧です。押すと何が起きるか具体的に書いてください",
                        )
                    )

        # UI006: Tailwind 文字グラデ・ネオン発光影・装飾グラデ
        if "bg-clip-text" in cls and ("text-transparent" in cls or "bg-gradient-" in cls or "bg-linear-" in cls):
            findings.append(
                Finding(
                    path=path_str,
                    line=line,
                    rule_id="UI006",
                    severity="ERROR",
                    message="文字グラデーション (bg-clip-text) は避け、単色と太さで階層を作ってください",
                )
            )
        if TW_GLOW_SHADOW_RE.search(cls):
            findings.append(
                Finding(
                    path=path_str,
                    line=line,
                    rule_id="UI006",
                    severity="ERROR",
                    message="有彩色の発光シャドウ (shadow-*-500 等) があります。意味のない発光は削ってください",
                )
            )
        if TW_BG_GRADIENT_RE.search(cls) and "bg-clip-text" not in cls:
            is_fade_only = ("to-transparent" in cls or "from-transparent" in cls) and not re.search(
                r"from-(?:cyan|indigo|purple|violet|pink|fuchsia|blue|emerald|amber|orange|red|rose)-",
                cls,
            )
            if not is_fade_only and "skeleton" not in cls.lower():
                findings.append(
                    Finding(
                        path=path_str,
                        line=line,
                        rule_id="UI006",
                        severity="WARN",
                        message="背景グラデーション (bg-gradient-to-*) があります。意味のない装飾グラデーションは削ってください",
                    )
                )

        # UI008: 見出し直上の装飾小ラベル（アイブロウ）
        if tok.name_low in {"h1", "h2", "h3"}:
            prev = last_closed_by_depth.get(len(stack))
            if prev:
                p_name, p_attrs, p_text, p_has_expr, p_line = prev
                if p_name not in {"nav", "time"} and not p_has_expr and p_text and len(p_text) <= 30:
                    p_cls = _extract_attr(p_attrs, "className", "class")
                    is_eyebrow = bool(EYEBROW_CLASS_RE.search(p_cls))
                    is_upper_tracked = ("uppercase" in p_cls) and ("tracking-wid" in p_cls)
                    is_zero_num = bool(ZERO_PAD_NUM_RE.match(p_text))
                    if is_eyebrow or is_upper_tracked or is_zero_num:
                        findings.append(
                            Finding(
                                path=path_str,
                                line=p_line,
                                rule_id="UI008",
                                severity="WARN",
                                message=f"見出し直上に装飾小ラベル「{p_text}」があります。見出しだけで意味が伝わるなら削ってください",
                            )
                        )

        # UI009: 点滅有彩色ドット
        if not (in_live or is_live_self):
            if TW_PULSE_RE.search(cls) and "rounded-full" in cls and TW_CHROMATIC_BG_RE.search(cls):
                findings.append(
                    Finding(
                        path=path_str,
                        line=line,
                        rule_id="UI009",
                        severity="WARN",
                        message="点滅する有彩色ドットがあります。本当にライブ進行中でないなら外してください（正当な場合は data-live=\"true\" を付与）",
                    )
                )

        # UI011: Tailwind 文字サイズ収集
        if collect_sizes and cls:
            for fm in TW_FONT_SIZE_RE.finditer(cls):
                token = fm.group(1)
                if token in TW_FONT_SIZE_MAP:
                    font_sizes.add(TW_FONT_SIZE_MAP[token])
                elif fm.group(2) and fm.group(3):
                    val = float(fm.group(2))
                    px = round(val * 16.0 if fm.group(3) == "rem" else val, 1)
                    font_sizes.add(px)

        # UI012: Tailwind ホバー・アクティブ時のレイアウトシフト
        if cls and TW_SHIFT_RE.search(cls):
            findings.append(
                Finding(
                    path=path_str,
                    line=line,
                    rule_id="UI012",
                    severity="ERROR",
                    message="hover/active 時に font-weight・border-width・padding を変更すると位置ずれが起きます。色や背景で表現してください",
                )
            )

        # UI013: 単体 HTML の同一要素に濃色クラス＋overflow-y がありスクロールバー未調整
        if ext in {".html", ".htm"} and not has_scrollbar_style_in_file:
            if cls and TW_DARK_BG_RE.search(cls) and SCROLL_Y_RE.search(cls):
                findings.append(
                    Finding(
                        path=path_str,
                        line=line,
                        rule_id="UI013",
                        severity="WARN",
                        message="濃色背景の内側スクロールで scrollbar-width / color-scheme が未調整です。スクロールバーが浮いて見えないよう整えてください",
                    )
                )

        if not tok.is_self:
            # 新しい親を開くので、さらに深い階層の直前兄弟記録をクリア
            for d in [k for k in last_closed_by_depth if k > len(stack)]:
                del last_closed_by_depth[d]
            stack.append((tok.name_low, tok.start, tok.end, tok.attrs, is_modal, is_live_self, is_code_self))
        else:
            last_closed_by_depth[len(stack)] = (tok.name_low, tok.attrs, "", False, line)

    # UI003 / UI007: 全体のテキスト（<code>/<pre>・タグ除外）に対するスキャン
    _check_free_text(markup, tokens, code_ranges, line_index, path_str, findings)


def _check_element_content(
    tag_low: str,
    attrs: str,
    inner: str,
    line: int,
    path_str: str,
    findings: List[Finding],
) -> None:
    text, has_expr = _strip_tags_and_exprs(inner)
    if not text:
        return
    cls = _extract_attr(attrs, "className", "class")
    role = _extract_attr(attrs, "role").lower()

    # 子要素に別の UI 部品または icon/badge 等がある場合は末端側で報告するため二重報告を防ぐ
    has_child_ui = bool(
        re.search(
            r"<(?:button|a|link|h[1-6]|label|summary)\b|class(?:Name)?\s*=\s*[\"'][^\"']*\b(?:icon|badge|nav|tab|heading|title)\b",
            inner,
            re.IGNORECASE,
        )
    )
    is_ui_target = (
        (tag_low in UI_EMOJI_TAGS)
        or (role in {"tab", "menuitem"})
        or bool(UI_EMOJI_CLASS_RE.search(cls))
    )
    if is_ui_target and not has_child_ui and EMOJI_RE.search(text):
        findings.append(
            Finding(
                path=path_str,
                line=line,
                rule_id="UI002",
                severity="ERROR",
                message=f"UI 部品 (<{tag_low}>) に絵文字アイコンが使われています。統一テイストのアイコンセットに揃えてください",
            )
        )

    # UI004: 曖昧な単独ボタン文言
    if tag_low == "button" and not has_expr:
        aria = _extract_attr(attrs, "aria-label").strip()
        if text.lower() in VAGUE_BUTTON_LABELS and (not aria or aria.lower() in VAGUE_BUTTON_LABELS):
            findings.append(
                Finding(
                    path=path_str,
                    line=line,
                    rule_id="UI004",
                    severity="ERROR",
                    message=f"ボタン文言「{text}」が曖昧です。押すと何が起きるか具体的に書いてください",
                )
            )

    # UI010: 通常状態への色バッジ（操作ボタン <button> は除外）
    if tag_low != "button" and not has_expr and not has_child_ui:
        is_badge = (
            tag_low in {"badge", "chip"}
            or bool(BADGE_CLASS_RE.search(cls))
            or ("rounded-full" in cls and bool(TW_BADGE_BG_RE.search(cls)))
        )
        if is_badge and text.lower() in NORMAL_BADGE_LABELS:
            findings.append(
                Finding(
                    path=path_str,
                    line=line,
                    rule_id="UI010",
                    severity="WARN",
                    message=f"通常状態「{text}」に色バッジが使われています。バッジは遅延・失敗などの例外状態だけに絞ってください",
                )
            )


def _check_free_text(
    markup: str,
    tokens: Sequence[TagToken],
    code_ranges: Sequence[Tuple[int, int]],
    line_index: LineIndex,
    path_str: str,
    findings: List[Finding],
) -> None:
    """<code>/<pre> とタグ区間を空白化したテキストから UI003 / UI007 を検出する。"""
    buf = list(markup)
    for s, e in code_ranges:
        for k in range(s, min(e, len(buf))):
            if buf[k] != "\n":
                buf[k] = " "
    for tok in tokens:
        for k in range(tok.start, min(tok.end, len(buf))):
            if buf[k] != "\n":
                buf[k] = " "
    cleaned = "".join(buf)

    # UI003: 飾り記号
    for m in DECOR_SYMBOL_RE.finditer(cleaned):
        sym = m.group(0)
        if sym in {"§", "&sect;"}:
            # 条文・節番号参照 (§3, §3.2, 第12条 §12 等) は除外
            after = cleaned[m.end() : min(len(cleaned), m.end() + 8)]
            if re.match(r"^\s*\d", after):
                continue
            ctx = cleaned[max(0, m.start() - 24) : min(len(cleaned), m.end() + 24)]
            if LEGAL_SECTION_RE.search(ctx):
                continue
        findings.append(
            Finding(
                path=path_str,
                line=line_index.line_of(m.start()),
                rule_id="UI003",
                severity="ERROR",
                message=f"見慣れない飾り記号「{sym}」が使われています。装飾目的の記号は削ってください",
            )
        )

    # UI007: 根拠なき誇張数字・固定統計
    for pat, label in UNSUPPORTED_NUM_PATTERNS:
        for m in pat.finditer(cleaned):
            findings.append(
                Finding(
                    path=path_str,
                    line=line_index.line_of(m.start()),
                    rule_id="UI007",
                    severity="WARN",
                    message=f"{label}「{m.group(0)}」があります。根拠や実データがない数字は削ってください",
                )
            )


def _is_design_md_candidate(path: Path) -> bool:
    """ディレクトリ走査時に DESIGN.md が UI トークン定義を含むか判定する。

    DESIGN.md は一般の設計書にも使われる名前なので、フロントマターや yaml ブロックの有無だけでは対象にしない。
    """
    try:
        lines = path.read_text(encoding="utf-8-sig").splitlines()
    except (OSError, UnicodeError):
        return False
    blocks, unclosed_fm = _extract_design_md_yaml_blocks(lines)
    if unclosed_fm:
        blocks = [list(enumerate(lines, start=1))]
    return any(_design_block_top_keys(b) & DESIGN_VISUAL_GROUPS for b in blocks)


def iter_target_files(paths: Sequence[Path], include_tests: bool = False) -> Tuple[List[Path], List[str]]:
    """指定パスから検査対象ファイルを収集する。os.walk() で起点より下の除外ディレクトリのみ枝刈りする。"""
    files: List[Path] = []
    errors: List[str] = []
    seen: Set[Path] = set()

    for p in paths:
        if not p.exists():
            errors.append(f"対象が見つかりません: {p}")
            continue
        if p.is_file():
            resolved = p.resolve()
            if resolved not in seen:
                seen.add(resolved)
                files.append(p)
            continue
        for dirpath, dirnames, filenames in os.walk(p):
            dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS)
            base = Path(dirpath)
            for fname in sorted(filenames):
                child = base / fname
                if fname == "DESIGN.md":
                    if not _is_design_md_candidate(child):
                        continue
                elif child.suffix.lower() not in TARGET_EXTS:
                    continue
                if fname.endswith(".min.css"):
                    continue
                if not include_tests and TEST_FILE_RE.search(fname):
                    continue
                resolved = child.resolve()
                if resolved not in seen:
                    seen.add(resolved)
                    files.append(child)
    return files, errors


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="AI っぽい UI の装飾・曖昧文言・レイアウトシフトおよび DESIGN.md のトークン整合を静的検査する"
    )
    parser.add_argument("paths", nargs="+", help="検査対象のファイル（HTML/CSS/JSX/TSX/Vue/Svelte/DESIGN.md）またはディレクトリ")
    parser.add_argument(
        "--strict",
        action="store_true",
        help="WARN が 1 件以上ある場合も終了コード 1 を返す",
    )
    parser.add_argument(
        "--format",
        choices=("text", "json"),
        default="text",
        help="出力形式 (既定: text)",
    )
    parser.add_argument(
        "--ignore",
        default="",
        help="無視するルール ID をカンマ区切りで指定 (例: UI008,UI011)",
    )
    parser.add_argument(
        "--mode",
        choices=("operate", "persuade", "read"),
        default=None,
        help="画面モードに応じた基準を適用 (operate: 文字サイズ上限 4, read: 5, persuade: 6)",
    )
    parser.add_argument(
        "--max-font-sizes",
        type=int,
        default=None,
        help="UI011 で許容する 1 ファイル内の文字サイズ段階数上限 (未指定時は --mode または既定 5)",
    )
    parser.add_argument(
        "--include-tests",
        action="store_true",
        help="ディレクトリ走査時に *.test.* / *.spec.* / *.stories.* も検査対象に含める",
    )
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)

    ignore_rules = {r.strip().upper() for r in args.ignore.split(",") if r.strip()}
    unknown_rules = sorted(ignore_rules - ALL_RULE_IDS)
    if unknown_rules:
        print(f"ERROR: 未知のルール ID が --ignore に指定されました: {', '.join(unknown_rules)}", file=sys.stderr)
        return 2

    max_font_sizes = (
        args.max_font_sizes
        if args.max_font_sizes is not None
        else MODE_MAX_FONT_SIZES.get(args.mode or "", 5)
    )

    files, path_errors = iter_target_files([Path(p) for p in args.paths], include_tests=args.include_tests)
    if path_errors:
        for err in path_errors:
            print(f"ERROR: {err}", file=sys.stderr)
        return 2
    if not files:
        print("ERROR: 検査対象ファイルが見つかりませんでした", file=sys.stderr)
        return 2

    all_findings: List[Finding] = []
    for f in files:
        try:
            all_findings.extend(
                check_file(f, max_font_sizes=max_font_sizes, ignore_rules=ignore_rules)
            )
        except (OSError, UnicodeError) as exc:
            print(f"ERROR: 読み取りまたは文字コード解釈に失敗しました ({f}): {exc}", file=sys.stderr)
            return 2

    errors = [x for x in all_findings if x.severity == "ERROR"]
    warns = [x for x in all_findings if x.severity == "WARN"]

    if args.format == "json":
        payload = {
            "files": len(files),
            "errors": len(errors),
            "warnings": len(warns),
            "findings": [asdict(x) for x in all_findings],
        }
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        for item in all_findings:
            print(
                f"{item.severity} [{item.rule_id}] {item.path}:{item.line}: {item.message}",
                file=sys.stderr,
            )
        if not errors and (not args.strict or not warns):
            print(f"OK: UI checks passed ({len(files)} files, ERROR: 0, WARN: {len(warns)})")
        else:
            print(
                f"NG: UI checks failed ({len(files)} files, ERROR: {len(errors)}, WARN: {len(warns)})",
                file=sys.stderr,
            )

    if errors:
        return 1
    if args.strict and warns:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
