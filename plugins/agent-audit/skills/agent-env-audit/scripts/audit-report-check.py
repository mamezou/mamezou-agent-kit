#!/usr/bin/env python3
"""棚卸し監査レポート (Markdown) の必須章・未確認記載・秘密情報/ローカル絶対パス漏れを検査する。

Python 3.9 以上の標準ライブラリだけでオフライン動作する。
終了コード: 0 = 違反なし, 1 = 違反あり, 2 = 引数エラー・読取不能。
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

HEADING_RE = re.compile(r"^[ ]{0,3}##[ \t]+(.+?)[ \t#]*$")
BACKTICK_FENCE_OPEN_RE = re.compile(r"^[ ]{0,3}(`{3,})[^`]*$")
TILDE_FENCE_OPEN_RE = re.compile(r"^[ ]{0,3}(~{3,}).*$")

# 秘密情報の典型パターン (re.ASCII で日本語隣接も検出し、具体的なプレフィックスを先に判定)
SECRET_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("Anthropic API キー", re.compile(r"\bsk-ant-[A-Za-z0-9_-]{16,}\b", re.ASCII)),
    (
        "OpenAI/汎用 sk- キー",
        re.compile(
            r"\bsk-(?!ant-)(?=[A-Za-z0-9_-]*\d)(?=[A-Za-z0-9_-]*[A-Za-z])[A-Za-z0-9_-]{20,}\b",
            re.ASCII,
        ),
    ),
    ("GitHub トークン", re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}\b", re.ASCII)),
    ("GitHub Fine-Grained PAT", re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}\b", re.ASCII)),
    ("AWS Access Key ID", re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b", re.ASCII)),
    ("Google API Key", re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b", re.ASCII)),
    ("Slack トークン", re.compile(r"\bxox[baprs]-[0-9A-Za-z-]{10,}\b", re.ASCII)),
    (
        "JWT トークン",
        re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b", re.ASCII),
    ),
    ("秘密鍵ブロック", re.compile(r"-----BEGIN (?:[A-Z0-9 ]+ )?PRIVATE KEY-----", re.ASCII)),
]

# Web URL と数値 ID のみの REST API 例を絶対パス誤検知から除外するためのマスク
URL_RE = re.compile(r"https?://[^\s`\"'<>)\]]+")
HTTP_USERS_API_RE = re.compile(
    r"\b(?:GET|POST|PUT|PATCH|DELETE|HEAD|OPTIONS)[ \t]+/Users/[0-9]+(?:/[^\s`\"'<>)\]]*)?"
)

# ローカル絶対パス (POSIX / WSL / file:// / Windows \・\\・/ / Claude プロジェクト履歴ディレクトリ名)
POSIX_ABS_PATH_RE = re.compile(
    r"(?<![A-Za-z0-9_.])(?:/home/|/Users/|/mnt/[A-Za-z]/Users/)[^\s/\\`\"'<>|,:;()\[\]]+(?=/|[\s`\"'<>|,:;()\[\]]|$)"
)
WIN_ABS_PATH_RE = re.compile(
    r"(?<![A-Za-z0-9_])[A-Za-z]:(?:\\\\|\\|/)Users(?:\\\\|\\|/)[^\\/`\"'<>|\r\n,:;()\[\]]+",
    re.IGNORECASE,
)
CLAUDE_PROJECT_SLUG_RE = re.compile(
    r"(?<![A-Za-z0-9-])-(?:home|Users)-[A-Za-z0-9._-]+-[A-Za-z0-9._-]+"
)

# 必須セクション判定キーワード (異なる H2 見出しで 1 対 1 に満たすこと)
REQUIRED_SECTIONS: list[tuple[str, re.Pattern[str]]] = [
    ("環境または対象情報", re.compile(r"(環境情報|対象情報)")),
    ("確認済み範囲と未確認事項", re.compile(r"(確認済み|確認範囲|未確認)")),
    ("棚卸しサマリーまたは内訳", re.compile(r"(サマリー|棚卸し|内訳|仕分け)")),
    ("承認ゲート・次アクション", re.compile(r"(承認|アクション|推奨|PR\s*方針|優先|真っ先に見るべき)")),
]


def _match_required_sections(headings: list[str]) -> list[str]:
    """各必須章が異なる H2 見出しに対応付けられるかを 2 部マッチングで検証する。"""
    edges: list[list[int]] = []
    for _label, pat in REQUIRED_SECTIONS:
        edges.append([idx for idx, h in enumerate(headings) if pat.search(h)])

    matched_heading_to_sec: dict[int, int] = {}

    def _dfs(sec_idx: int, visited: set[int]) -> bool:
        for h_idx in edges[sec_idx]:
            if h_idx in visited:
                continue
            visited.add(h_idx)
            if h_idx not in matched_heading_to_sec or _dfs(matched_heading_to_sec[h_idx], visited):
                matched_heading_to_sec[h_idx] = sec_idx
                return True
        return False

    matched_secs: set[int] = set()
    for sec_idx in range(len(REQUIRED_SECTIONS)):
        if _dfs(sec_idx, set()):
            matched_secs.add(sec_idx)

    return [
        REQUIRED_SECTIONS[i][0]
        for i in range(len(REQUIRED_SECTIONS))
        if i not in matched_secs
    ]


def _has_local_abs_path(line: str) -> bool:
    sanitized = URL_RE.sub(" ", line)
    sanitized = HTTP_USERS_API_RE.sub(" ", sanitized)
    return bool(
        POSIX_ABS_PATH_RE.search(sanitized)
        or WIN_ABS_PATH_RE.search(sanitized)
        or CLAUDE_PROJECT_SLUG_RE.search(sanitized)
    )


def check_report(text: str, *, allow_local_paths: bool = False) -> list[str]:
    violations: list[str] = []
    headings: list[str] = []
    in_fence = False
    fence_char = ""
    fence_len = 0

    for lineno, line in enumerate(text.splitlines(), start=1):
        if not in_fence:
            fm = BACKTICK_FENCE_OPEN_RE.match(line) or TILDE_FENCE_OPEN_RE.match(line)
            if fm:
                marker = fm.group(1)
                in_fence = True
                fence_char = marker[0]
                fence_len = len(marker)
                continue
            hm = HEADING_RE.match(line)
            if hm:
                headings.append(hm.group(1).strip())
        else:
            close_re = re.compile(rf"^[ ]{{0,3}}{re.escape(fence_char)}{{{fence_len},}}[ \t]*$")
            if close_re.match(line):
                in_fence = False
                fence_char = ""
                fence_len = 0
                continue

        # 秘密情報はコードブロック内外を問わず検査する (重複マッチ防止のため行内で検出済み区間を除外)
        masked_line = line
        for label, pat in SECRET_PATTERNS:
            if pat.search(masked_line):
                violations.append(f"L{lineno}: 秘密情報パターン ({label}) が含まれています")
                masked_line = pat.sub(" ", masked_line)

        if not allow_local_paths and _has_local_abs_path(line):
            violations.append(
                f"L{lineno}: ローカル絶対パス (ユーザー名含む) が残っています。`~/` 等に正規化してください"
            )

    for missing_label in _match_required_sections(headings):
        violations.append(f"必須の H2 見出し ({missing_label}) が独立した見出しとして見つかりません")

    return violations


def _configure_utf8_stdio() -> None:
    for stream in (sys.stdout, sys.stderr):
        reconf = getattr(stream, "reconfigure", None)
        if callable(reconf):
            try:
                reconf(encoding="utf-8", errors="replace")
            except OSError:
                pass


def main(argv: list[str] | None = None) -> int:
    _configure_utf8_stdio()
    parser = argparse.ArgumentParser(
        description="棚卸し監査レポート (Markdown) の必須章と機密・絶対パス漏れを検査する"
    )
    parser.add_argument("report", type=Path, help="検査対象の Markdown レポートパス")
    parser.add_argument(
        "--allow-local-paths",
        action="store_true",
        help="ローカル絶対パス (/home/<user>/ や C:\\Users\\<user>\\) を許容する",
    )
    args = parser.parse_args(argv)

    try:
        is_file = args.report.is_file()
    except OSError as exc:
        print(f"error: failed to access {args.report}: {exc}", file=sys.stderr)
        return 2

    if not is_file:
        print(f"error: file not found: {args.report}", file=sys.stderr)
        return 2

    try:
        text = args.report.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError) as exc:
        print(f"error: failed to read {args.report}: {exc}", file=sys.stderr)
        return 2

    violations = check_report(text, allow_local_paths=args.allow_local_paths)
    if violations:
        for v in violations:
            print(f"[NG] {v}")
        return 1

    print(f"[OK] {args.report} (違反 0 件)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
