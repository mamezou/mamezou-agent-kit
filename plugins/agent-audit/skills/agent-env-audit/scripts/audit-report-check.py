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
FENCE_RE = re.compile(r"^[ ]{0,3}(`{3,}|~{3,})")

# 秘密情報の典型パターン (レポートへの誤混入を検知)
SECRET_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("OpenAI/汎用 sk- キー", re.compile(r"\bsk-[A-Za-z0-9_-]{20,}\b")),
    ("Anthropic API キー", re.compile(r"\bsk-ant-[A-Za-z0-9_-]{16,}\b")),
    ("GitHub トークン", re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}\b")),
    ("GitHub Fine-Grained PAT", re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}\b")),
    ("AWS Access Key ID", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("Google API Key", re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b")),
    ("秘密鍵ブロック", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----")),
]

# ローカル絶対パス (共有・統合レポートに個人ユーザー名が漏れるのを防ぐ)
LOCAL_ABS_PATH_RE = re.compile(
    r"(?:/home/[A-Za-z0-9._-]+/|/Users/[A-Za-z0-9._-]+/|[A-Za-z]:\\Users\\[A-Za-z0-9._-]+\\)"
)

# 必須セクション判定キーワード (H2 見出しに含まれること)
REQUIRED_SECTIONS: list[tuple[str, re.Pattern[str]]] = [
    ("環境または対象情報", re.compile(r"(環境情報|対象情報)")),
    ("確認済み範囲と未確認事項", re.compile(r"(確認済み|確認範囲|未確認)")),
    ("棚卸しサマリーまたは内訳", re.compile(r"(サマリー|棚卸し|内訳|仕分け)")),
    ("承認ゲート・次アクション", re.compile(r"(承認|アクション|推奨|PR\s*方針|優先)")),
]


def check_report(text: str, *, allow_local_paths: bool = False) -> list[str]:
    violations: list[str] = []
    headings: list[str] = []
    in_fence = False
    fence_char = ""

    for lineno, line in enumerate(text.splitlines(), start=1):
        fm = FENCE_RE.match(line)
        if fm:
            marker = fm.group(1)[0]
            if not in_fence:
                in_fence = True
                fence_char = marker
            elif marker == fence_char:
                in_fence = False
                fence_char = ""
            continue

        if not in_fence:
            hm = HEADING_RE.match(line)
            if hm:
                headings.append(hm.group(1).strip())

        # 秘密情報はコードブロック内外を問わず検査する
        for label, pat in SECRET_PATTERNS:
            if pat.search(line):
                violations.append(f"L{lineno}: 秘密情報パターン ({label}) が含まれています")

        if not allow_local_paths and LOCAL_ABS_PATH_RE.search(line):
            violations.append(
                f"L{lineno}: ローカル絶対パス (ユーザー名含む) が残っています。`~/` 等に正規化してください"
            )

    for section_label, pat in REQUIRED_SECTIONS:
        if not any(pat.search(h) for h in headings):
            violations.append(f"必須の H2 見出し ({section_label}) が見つかりません")

    return violations


def main(argv: list[str] | None = None) -> int:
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

    if not args.report.is_file():
        print(f"error: file not found: {args.report}", file=sys.stderr)
        return 2

    try:
        text = args.report.read_text(encoding="utf-8")
    except OSError as exc:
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
