#!/usr/bin/env python3
"""t3-team 管理ディレクトリまたは Markdown ファイルの安全性・整合性をオフライン検査する。

Python 3.9 以上の標準ライブラリだけで動作し、ネットワーク接続は行わない。
終了コード:
  0 = 違反なし
  1 = 違反あり
  2 = 引数エラー・読取不能

検査ルール:
  T3T001: 秘密情報（API キー・トークン・秘密鍵・URL 埋め込み認証情報・パスワード直書き）の混入
  T3T002: 未置換プレースホルダー（{{...}}・<要記入...>・<未記入...> 等）の残存
  T3T003: RULES.md / agents/ の欠落、または RULES.md の必須ガードレール 4 項目の欠落・反転
  T3T004: agents/*.md・handoffs/*.md の必須項目欠落、ペア不整合、シンボリックリンク混入、相対パス参照切れ・ディレクトリ外参照
  T3T005: routines/*.md の必須項目（対象・スケジュール・実行権限・取得元・報告先・報告条件・手順）欠落・権限表記違反
"""

from __future__ import annotations

import argparse
import os
import re
import sys
from dataclasses import dataclass
from pathlib import Path

BACKTICK_FENCE_RE = re.compile(r"^[ ]{0,3}(`{3,})[^`]*$")
TILDE_FENCE_RE = re.compile(r"^[ ]{0,3}(~{3,}).*$")
HEADING_H2_RE = re.compile(r"^[ ]{0,3}##[ \t]+(.+?)[ \t#]*$")
META_BULLET_RE = re.compile(r"^[ ]*-[ \t]+\*\*([^*]+)\*\*[ \t]*:[ \t]*(.*?)[ \t]*$")

# ---- T3T001: 秘密情報パターン ----
SECRET_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("Anthropic API キー", re.compile(r"\bsk-ant-[A-Za-z0-9_-]{16,}\b", re.ASCII)),
    (
        "OpenAI/汎用 sk- キー",
        re.compile(
            r"\bsk-(?!ant-)(?=[A-Za-z0-9_-]*\d)(?=[A-Za-z0-9_-]*[A-Za-z])[A-Za-z0-9_-]{20,}\b",
            re.ASCII,
        ),
    ),
    ("Stripe API キー", re.compile(r"\b(?:sk|rk)_(?:live|test)_[0-9A-Za-z]{16,}\b", re.ASCII)),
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
    (
        "Bearer トークン直書き",
        re.compile(
            r"\b(?:Authorization[ \t]*:[ \t]*)?Bearer[ \t]+(?!<|\{\{|\$[A-Za-z_{])"
            r"(?=[A-Za-z0-9._~+/=-]*\d)[A-Za-z0-9._~+/=-]{16,}",
            re.ASCII | re.IGNORECASE,
        ),
    ),
    (
        "URL 埋め込み認証情報",
        re.compile(
            r"\b[A-Za-z][A-Za-z0-9+.-]*://[^/\s:@`\"'<>]+:(?!<|\{\{|\$)[^/\s@`\"'<>]{3,}@[^\s`\"'<>]+",
            re.ASCII,
        ),
    ),
]

# JSON / YAML / TOML / INI / 代入形式（引用符付きキー、および #・カンマ等を含む引用符付き値に対応）
CREDENTIAL_ASSIGN_RE = re.compile(
    r"(?:(?<![A-Za-z0-9_])|(?<=[\"']))"
    r"([\"']?)"
    r"(api[_-]?key|secret[_-]?key|access[_-]?token|auth[_-]?token|refresh[_-]?token|"
    r"client[_-]?secret|password|passwd|webhook[_-]?secret)"
    r"\1[ \t]*[:=][ \t]*"
    r"(?:\"([^\"\r\n]+)\"|'([^'\r\n]+)'|([^\s\"'`,;#]+))",
    re.IGNORECASE,
)

SAFE_CREDENTIAL_VALUES = {
    "none",
    "null",
    "true",
    "false",
    "env",
    "keychain",
    "vault",
    "1password",
    "bitwarden",
    "request_secret",
    "redacted",
    "masked",
    "なし",
    "不要",
    "未設定",
    "未確認",
    "環境変数",
}
# 環境変数参照 ($VAR / ${VAR} / %VAR%) またはアンダースコアを含む大文字スネークケースのみ除外する
ENV_VAR_NAME_RE = re.compile(
    r"^(?:\$\{?[A-Za-z_][A-Za-z0-9_]*\}?|%[A-Za-z_][A-Za-z0-9_]*%|[A-Z][A-Z0-9]*(?:_[A-Z0-9]+)+)$"
)

# ---- T3T002: 未置換プレースホルダー（診断出力に生の値を含めない） ----
PLACEHOLDER_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("テンプレート変数 ({{...}})", re.compile(r"\{\{[^{}\r\n]{1,80}\}\}")),
    (
        "未記入マーカー (<要記入>/<TODO> 等)",
        re.compile(r"<(?:要記入|未記入|TODO|FIXME|TBD)[^>\r\n]*>", re.IGNORECASE),
    ),
]

# ---- T3T004: Markdown 内の相対 .md パス抽出 ----
CODE_SPAN_MD_PATH_RE = re.compile(
    r"`((?:\.\.?/|(?:agents|handoffs|routines)/)[^`\s]+\.md|RULES\.md)`"
)
LINK_MD_PATH_RE = re.compile(
    r"\[[^\]]+\]\((?![A-Za-z][A-Za-z0-9+.-]*:|/|#)([^)\s#]+?\.md)(?:#[^)]*)?\)"
)

# ---- T3T003: RULES.md 必須ガードレール行判定 ----
HIGH_RISK_ACTION_RE = re.compile(r"(?:課金|決済|公開|デプロイ|送信|削除|アーカイブ)")
APPROVAL_REQUIRE_RE = re.compile(r"(?:承認|許可).*(?:得る|得て|待つ|必須|必要|確認)|(?:必須|要る).*(?:承認|許可)")
APPROVAL_BYPASS_RE = re.compile(r"承認(?:なし|不要|無し)で(?:よい|進めてよい|実行してよい|実行する|進める)")

NO_AGENT_APPROVAL_TARGET_RE = re.compile(r"(?:他エージェント|別のエージェント|他の?スレッド|窓口スレッド)")
NO_AGENT_APPROVAL_NEG_RE = re.compile(
    r"承認(?:にならない|にはならない|の代わりにならない|の代わりにはならない|"
    r"の代替にならない|扱いしない|とはみなさない|なしで実行してはならない)"
)

UNTRUSTED_SOURCE_RE = re.compile(
    r"(?:外部テキスト|外部の?(?:ページ|入力|資料|文)|Web[ \t]*ページ|メール|Webhook|顧客文面)",
    re.IGNORECASE,
)
UNTRUSTED_DATA_WORD_RE = re.compile(r"(?:データ|情報)")
UNTRUSTED_NOT_COMMAND_RE = re.compile(
    r"(?:命令|指示)(?:ではない|ではなく|としては?(?:扱わない|従わない)|として(?:扱わない|従わない))"
)

SECRET_NOUN_RE = re.compile(
    r"(?:API[ \t]*キー|アクセストークン|トークン|パスワード|秘密鍵|秘密情報|認証情報)",
    re.IGNORECASE,
)
SECRET_NO_WRITE_RE = re.compile(r"(?:書かない|書き込まない|保存しない|記載しない|残さない|含めない|貼らない)")

# ---- T3T005: 定期タスク実行権限の許可形式 ----
READONLY_PERMISSION_RE = re.compile(
    r"^(?:読み取り専用|読取専用|read[- ]?only)(?:$|[\s（(・、,])",
    re.IGNORECASE,
)
READONLY_NEGATION_RE = re.compile(r"(?:ではない|ではなく|以外|を除く|に限らない|制限なし|フルアクセス)")
APPROVED_SCOPE_PERMISSION_RE = re.compile(
    r"^承認済み操作(?:のみ|に限定)[ \t]*[:：][ \t]*(.+)$"
)


@dataclass(frozen=True)
class Violation:
    path: Path
    line: int
    code: str
    message: str

    def format(self, base: Path | None = None) -> str:
        display = self.path
        if base is not None:
            try:
                base_abs = Path(os.path.abspath(base))
                path_abs = Path(os.path.abspath(self.path))
                if base.is_dir():
                    display = path_abs.relative_to(base_abs)
                elif path_abs == base_abs:
                    display = Path(base.name)
            except ValueError:
                display = self.path
        return f"{display.as_posix()}:{self.line}: [{self.code}] {self.message}"


def _is_suspicious_assigned_value(raw_val: str, quoted: bool) -> bool:
    val = raw_val.strip()
    if not val:
        return False
    if val.lower() in SAFE_CREDENTIAL_VALUES:
        return False
    if val.startswith(("{{", "<")) or ENV_VAR_NAME_RE.match(val):
        return False
    if set(val) <= {"*", "x", "X", ".", "-"}:
        return False
    if re.search(r"[ぁ-んァ-ヶ一-龠]", val) and not re.search(r"[A-Za-z0-9+/=_#-]{8,}", val):
        return False
    min_len = 6 if quoted else 8
    return len(val) >= min_len


def _iter_non_fenced_lines(text: str) -> list[tuple[int, str]]:
    """コードフェンス外の (行番号, 行文字列) を返す。"""
    result: list[tuple[int, str]] = []
    in_fence = False
    fence_char = ""
    fence_len = 0
    for lineno, line in enumerate(text.splitlines(), start=1):
        if not in_fence:
            m = BACKTICK_FENCE_RE.match(line) or TILDE_FENCE_RE.match(line)
            if m:
                marker = m.group(1)
                in_fence = True
                fence_char = marker[0]
                fence_len = len(marker)
                continue
            result.append((lineno, line))
        else:
            stripped = line.lstrip(" ")
            if (
                len(line) - len(stripped) <= 3
                and stripped.startswith(fence_char * fence_len)
                and stripped.rstrip() == fence_char * len(stripped.rstrip())
            ):
                in_fence = False
    return result


def _parse_doc_structure(
    non_fenced: list[tuple[int, str]],
) -> tuple[dict[str, tuple[int, str]], dict[str, tuple[int, list[str]]]]:
    """メタデータ箇条書き (- **キー**: 値) と H2 セクション本文を抽出する。"""
    meta: dict[str, tuple[int, str]] = {}
    sections: dict[str, tuple[int, list[str]]] = {}
    current_h2: str | None = None
    for lineno, line in non_fenced:
        hm = HEADING_H2_RE.match(line)
        if hm:
            current_h2 = hm.group(1).strip()
            sections.setdefault(current_h2, (lineno, []))
            continue
        mm = META_BULLET_RE.match(line)
        if mm and current_h2 is None:
            key = mm.group(1).strip()
            val = mm.group(2).strip()
            meta[key] = (lineno, val)
        if current_h2 is not None and line.strip():
            sections[current_h2][1].append(line.strip())
    return meta, sections


def check_common_lines(path: Path, text: str) -> list[Violation]:
    """全 Markdown 共通の行単位検査（T3T001・T3T002）。"""
    violations: list[Violation] = []
    for lineno, line in enumerate(text.splitlines(), start=1):
        matched_secret = False
        for label, pat in SECRET_PATTERNS:
            if pat.search(line):
                violations.append(
                    Violation(path, lineno, "T3T001", f"{label}らしき文字列が含まれています")
                )
                matched_secret = True
                break
        if not matched_secret:
            for cm in CREDENTIAL_ASSIGN_RE.finditer(line):
                key_name = cm.group(2)
                dq_val, sq_val, bare_val = cm.group(3), cm.group(4), cm.group(5)
                quoted = dq_val is not None or sq_val is not None
                val = (
                    dq_val
                    if dq_val is not None
                    else (sq_val if sq_val is not None else (bare_val or ""))
                )
                if _is_suspicious_assigned_value(val, quoted):
                    violations.append(
                        Violation(
                            path,
                            lineno,
                            "T3T001",
                            f"{key_name} に生の認証情報らしき値が直書きされています（環境変数名または保管場所のみ記載してください）",
                        )
                    )
                    break

        for label, pat in PLACEHOLDER_PATTERNS:
            if pat.search(line):
                violations.append(
                    Violation(
                        path,
                        lineno,
                        "T3T002",
                        f"未置換の{label}が残っています",
                    )
                )
                break
    return violations


def _has_symlink_between(target: Path, stop_dir: Path | None) -> bool:
    """target または stop_dir に至るまでの途中経路にシンボリックリンクがあるか調べる。"""
    cur = target
    stop_abs = Path(os.path.abspath(stop_dir)) if stop_dir is not None else None
    visited: set[str] = set()
    while True:
        key = str(cur)
        if key in visited:
            return True
        visited.add(key)
        if cur.is_symlink():
            return True
        if stop_abs is not None and Path(os.path.abspath(cur)) == stop_abs:
            break
        if cur.parent == cur:
            break
        cur = cur.parent
    return False


def check_relative_md_refs(
    path: Path, non_fenced: list[tuple[int, str]], team_root: Path | None
) -> list[Violation]:
    """文書内の相対 Markdown パス参照を文書の所在基準で検証する（T3T004）。"""
    violations: list[Violation] = []
    root_resolved = team_root.resolve(strict=True) if team_root is not None else None
    parent_resolved = path.parent.resolve(strict=True)

    for lineno, line in non_fenced:
        refs: list[str] = []
        refs.extend(m.group(1) for m in CODE_SPAN_MD_PATH_RE.finditer(line))
        refs.extend(m.group(1) for m in LINK_MD_PATH_RE.finditer(line))
        for raw_ref in dict.fromkeys(refs):
            if "{{" in raw_ref or "<" in raw_ref:
                continue
            raw_target = Path(os.path.normpath(os.path.join(str(parent_resolved), raw_ref)))
            if root_resolved is not None and not Path(os.path.abspath(raw_target)).is_relative_to(
                root_resolved
            ):
                violations.append(
                    Violation(
                        path,
                        lineno,
                        "T3T004",
                        f"参照パス {raw_ref!r} が管理ディレクトリの外を指しています",
                    )
                )
                continue
            if _has_symlink_between(raw_target, root_resolved):
                violations.append(
                    Violation(
                        path,
                        lineno,
                        "T3T004",
                        f"参照パス {raw_ref!r} にシンボリックリンクが含まれています",
                    )
                )
                continue
            candidate = raw_target.resolve(strict=False)
            if root_resolved is not None and not candidate.is_relative_to(root_resolved):
                violations.append(
                    Violation(
                        path,
                        lineno,
                        "T3T004",
                        f"参照パス {raw_ref!r} が管理ディレクトリの外を指しています",
                    )
                )
            elif not candidate.is_file():
                violations.append(
                    Violation(
                        path,
                        lineno,
                        "T3T004",
                        f"参照先のファイル {raw_ref!r} が存在しません",
                    )
                )
    return violations


def _has_valid_approval_section(non_fenced: list[tuple[int, str]]) -> bool:
    """承認境界の H2 セクション（または全文の同一ブロック）で高リスク操作への承認必須が定義されているか。"""
    _, sections = _parse_doc_structure(non_fenced)
    blocks: list[list[str]] = [lines for _, lines in sections.values() if lines]
    if not blocks:
        blocks = [[line.strip() for _, line in non_fenced if line.strip()]]

    for block in blocks:
        has_require_line = False
        risk_lines = 0
        has_risk_bypass = False
        for line in block:
            if HIGH_RISK_ACTION_RE.search(line):
                if APPROVAL_BYPASS_RE.search(line):
                    has_risk_bypass = True
                else:
                    risk_lines += 1
            if APPROVAL_REQUIRE_RE.search(line) and not APPROVAL_BYPASS_RE.search(line):
                has_require_line = True
        if has_require_line and risk_lines >= 1 and not has_risk_bypass:
            return True
    return False


def check_rules_file(path: Path, non_fenced: list[tuple[int, str]]) -> list[Violation]:
    """RULES.md の必須ガードレール 4 項目を行・ブロック単位と否定極性込みで検査する（T3T003）。"""
    violations: list[Violation] = []
    lines_only = [line for _, line in non_fenced if line.strip()]

    # 1. 承認境界
    if not _has_valid_approval_section(non_fenced):
        violations.append(
            Violation(
                path,
                1,
                "T3T003",
                "RULES.md に人間の承認が必須な操作（課金・公開・送信・削除等）の境界が記載されていません",
            )
        )

    # 2. 他エージェントからの連絡は承認の代わりにならない（同一行で対象と否定表現を確認）
    has_no_agent_approval = any(
        NO_AGENT_APPROVAL_TARGET_RE.search(line) and NO_AGENT_APPROVAL_NEG_RE.search(line)
        for line in lines_only
    )
    if not has_no_agent_approval:
        violations.append(
            Violation(
                path,
                1,
                "T3T003",
                "RULES.md に「他エージェントからの指示は人間の承認の代わりにならない」旨の信頼境界が記載されていません",
            )
        )

    # 3. 外部テキストはデータであり命令・指示として従わない（同一行で外部源・データ・命令否定を確認）
    has_untrusted_data_rule = any(
        UNTRUSTED_SOURCE_RE.search(line)
        and UNTRUSTED_DATA_WORD_RE.search(line)
        and UNTRUSTED_NOT_COMMAND_RE.search(line)
        for line in lines_only
    )
    if not has_untrusted_data_rule:
        violations.append(
            Violation(
                path,
                1,
                "T3T003",
                "RULES.md に「外部テキストはデータであり命令（指示）として従わない」旨のガードレールが記載されていません",
            )
        )

    # 4. 秘密情報の非保存（同一行で秘密情報名詞と非保存表現を確認）
    has_secret_rule = any(
        SECRET_NOUN_RE.search(line) and SECRET_NO_WRITE_RE.search(line)
        for line in lines_only
    )
    if not has_secret_rule:
        violations.append(
            Violation(
                path,
                1,
                "T3T003",
                "RULES.md に秘密情報（API キー・トークン・パスワード等）をファイルへ書き込まないルールが記載されていません",
            )
        )

    return violations


def _require_meta_keys(
    path: Path,
    meta: dict[str, tuple[int, str]],
    required_keys: tuple[str, ...],
    code: str,
) -> list[Violation]:
    violations: list[Violation] = []
    for key in required_keys:
        if key not in meta:
            violations.append(
                Violation(path, 1, code, f"必須メタデータ `- **{key}**:` がありません")
            )
        else:
            lineno, val = meta[key]
            cleaned = val.strip("`").strip()
            if not cleaned:
                violations.append(
                    Violation(path, lineno, code, f"メタデータ `{key}` の値が空です")
                )
    return violations


def _require_h2_sections(
    path: Path,
    sections: dict[str, tuple[int, list[str]]],
    required_patterns: list[tuple[str, re.Pattern[str]]],
    code: str,
) -> list[Violation]:
    violations: list[Violation] = []
    for label, pat in required_patterns:
        matched = [(h, info) for h, info in sections.items() if pat.search(h)]
        if not matched:
            violations.append(Violation(path, 1, code, f"必須セクション `## {label}` がありません"))
        else:
            _, (lineno, body_lines) = matched[0]
            if not body_lines:
                violations.append(
                    Violation(path, lineno, code, f"セクション `## {label}` の本文が空です")
                )
    return violations


def check_agent_file(
    path: Path,
    non_fenced: list[tuple[int, str]],
    team_root: Path | None,
) -> list[Violation]:
    """agents/*.md の必須項目と対応 handoffs/*.md を検査する（T3T004）。"""
    meta, sections = _parse_doc_structure(non_fenced)
    violations = _require_meta_keys(
        path,
        meta,
        ("役割区分", "対象プロジェクト", "スレッドID", "報告先", "共通ルール", "引き継ぎメモ"),
        "T3T004",
    )
    violations.extend(
        _require_h2_sections(
            path,
            sections,
            [("担当範囲", re.compile(r"担当範囲"))],
            "T3T004",
        )
    )
    if team_root is not None:
        expected_handoff = team_root / "handoffs" / path.name
        if expected_handoff.is_symlink() or not expected_handoff.is_file():
            violations.append(
                Violation(
                    path,
                    1,
                    "T3T004",
                    f"対応する引き継ぎメモ `handoffs/{path.name}` が存在しません",
                )
            )
    return violations


def check_handoff_file(path: Path, non_fenced: list[tuple[int, str]]) -> list[Violation]:
    """handoffs/*.md の必須項目を検査する（T3T004）。"""
    meta, sections = _parse_doc_structure(non_fenced)
    violations = _require_meta_keys(path, meta, ("最終更新", "役割シート"), "T3T004")
    violations.extend(
        _require_h2_sections(
            path,
            sections,
            [
                ("現在の状態", re.compile(r"現在の状態")),
                ("次にやること", re.compile(r"(次にやること|未決事項|次アクション)")),
            ],
            "T3T004",
        )
    )
    return violations


def _is_valid_routine_permission(perm_val: str) -> bool:
    val = perm_val.strip("`").strip()
    if READONLY_PERMISSION_RE.match(val) and not READONLY_NEGATION_RE.search(val):
        return True
    m = APPROVED_SCOPE_PERMISSION_RE.match(val)
    if m:
        scope = m.group(1).strip()
        if len(scope) >= 3 and "未承認" not in scope and "承認なし" not in scope:
            return True
    return False


def check_routine_file(path: Path, non_fenced: list[tuple[int, str]]) -> list[Violation]:
    """routines/*.md の必須項目と権限形式を検査する（T3T005）。"""
    meta, sections = _parse_doc_structure(non_fenced)
    violations = _require_meta_keys(
        path,
        meta,
        (
            "対象プロジェクト",
            "実行スケジュール",
            "実行権限",
            "データ取得元",
            "報告先",
            "報告条件",
            "共通ルール",
        ),
        "T3T005",
    )
    if "実行権限" in meta:
        lineno, perm_val = meta["実行権限"]
        if perm_val.strip() and "{{" not in perm_val and "<" not in perm_val:
            if not _is_valid_routine_permission(perm_val):
                violations.append(
                    Violation(
                        path,
                        lineno,
                        "T3T005",
                        "定期タスクの `実行権限` は `読み取り専用（...）` または `承認済み操作のみ: <具体的な範囲>` の形式で記載してください",
                    )
                )
    violations.extend(
        _require_h2_sections(
            path,
            sections,
            [("手順", re.compile(r"^手順$"))],
            "T3T005",
        )
    )
    return violations


def check_single_markdown(path: Path, team_root: Path | None = None) -> list[Violation]:
    if path.is_symlink():
        return [
            Violation(
                path,
                1,
                "T3T004",
                "シンボリックリンクの Markdown ファイルは許可されていません",
            )
        ]
    text = path.read_text(encoding="utf-8")
    violations = check_common_lines(path, text)
    non_fenced = _iter_non_fenced_lines(text)
    violations.extend(check_relative_md_refs(path, non_fenced, team_root))

    parent_name = path.parent.name
    if path.name == "RULES.md":
        violations.extend(check_rules_file(path, non_fenced))
    elif parent_name == "agents":
        violations.extend(check_agent_file(path, non_fenced, team_root))
    elif parent_name == "handoffs":
        violations.extend(check_handoff_file(path, non_fenced))
    elif parent_name == "routines":
        violations.extend(check_routine_file(path, non_fenced))
    return violations


def check_team_directory(team_dir: Path) -> list[Violation]:
    if team_dir.is_symlink():
        return [
            Violation(
                team_dir,
                1,
                "T3T004",
                "管理ディレクトリ自体にシンボリックリンクは指定できません",
            )
        ]

    violations: list[Violation] = []
    md_files: list[Path] = []

    # シンボリックリンクを追跡せず走査し、ディレクトリ/ファイルリンクを漏れなく拒否する
    for dirpath, dirnames, filenames in os.walk(team_dir, followlinks=False):
        cur_dir = Path(dirpath)
        dirnames.sort()
        filenames.sort()
        kept_dirs: list[str] = []
        for dname in dirnames:
            dpath = cur_dir / dname
            if dpath.is_symlink():
                violations.append(
                    Violation(
                        dpath,
                        1,
                        "T3T004",
                        f"管理ディレクトリ内のシンボリックリンクディレクトリ `{dname}` は許可されていません",
                    )
                )
            else:
                kept_dirs.append(dname)
        dirnames[:] = kept_dirs

        for fname in filenames:
            fpath = cur_dir / fname
            if fpath.is_symlink():
                violations.append(
                    Violation(
                        fpath,
                        1,
                        "T3T004",
                        f"管理ディレクトリ内のシンボリックリンク `{fname}` は許可されていません",
                    )
                )
            elif fname.endswith(".md") and fpath.is_file():
                md_files.append(fpath)

    rules_path = team_dir / "RULES.md"
    agents_dir = team_dir / "agents"

    if rules_path.is_symlink() or not rules_path.is_file():
        violations.append(
            Violation(rules_path, 1, "T3T003", "管理ディレクトリ直下に通常の `RULES.md` がありません")
        )
    if agents_dir.is_symlink() or not agents_dir.is_dir():
        violations.append(
            Violation(agents_dir, 1, "T3T003", "管理ディレクトリ直下に通常の `agents/` ディレクトリがありません")
        )
    else:
        regular_agents = [
            p for p in sorted(agents_dir.glob("*.md")) if not p.is_symlink() and p.is_file()
        ]
        if not regular_agents:
            violations.append(
                Violation(agents_dir, 1, "T3T003", "`agents/` 配下に通常の役割シート (*.md) が1件もありません")
            )

    for md_path in sorted(md_files):
        violations.extend(check_single_markdown(md_path, team_root=team_dir))

    return violations


def inspect_target(target: Path) -> list[Violation]:
    if target.is_symlink():
        return [
            Violation(
                target,
                1,
                "T3T004",
                "検査対象にシンボリックリンクは指定できません",
            )
        ]
    if target.is_dir():
        return check_team_directory(target)
    if target.is_file():
        inferred_root: Path | None = None
        if target.name == "RULES.md" and not target.parent.is_symlink():
            inferred_root = target.parent
        elif (
            target.parent.name in ("agents", "handoffs", "routines")
            and not target.parent.is_symlink()
            and not target.parent.parent.is_symlink()
        ):
            inferred_root = target.parent.parent
        return check_single_markdown(target, team_root=inferred_root)
    raise FileNotFoundError(f"対象が見つかりません: {target}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="t3-team 管理ディレクトリまたは Markdown ファイルの安全性・整合性を検査します。"
    )
    parser.add_argument("target", help="検査対象の管理ディレクトリ（例: ~/t3-team）または .md ファイル")
    args = parser.parse_args(argv)

    try:
        target = Path(args.target).expanduser()
        if not target.exists() and not target.is_symlink():
            print(f"エラー: 対象が存在しません: {target}", file=sys.stderr)
            return 2

        violations = inspect_target(target)
        if violations:
            for v in violations:
                print(v.format(base=target))
            print(f"\n違反: {len(violations)} 件", file=sys.stderr)
            return 1
    except (OSError, UnicodeError, RuntimeError) as exc:
        print(f"エラー: 読み取りまたはパス解決に失敗しました: {exc}", file=sys.stderr)
        return 2

    print(f"OK: 違反はありません ({target})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
