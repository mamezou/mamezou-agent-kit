#!/usr/bin/env python3
"""全 AI コーディングエージェントの設定・履歴保存先・保持期間を読み取り専用で収集する。

Python 3.9 以上の標準ライブラリだけでオフライン動作する (Linux / macOS / Windows 対応)。
認証ファイル (.credentials.json / oauth_creds.json / auth.json / hosts.json /
~/.copilot/config.json 等) の中身は一切読まず、存在とサイズのみ記録する。
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import platform
import re
import sys
from pathlib import Path
from typing import Any

try:
    import tomllib  # Python 3.11+
except ImportError:  # pragma: no cover - Python 3.9/3.10 fallback
    tomllib = None

# 絶対に中身を読まないファイル名パターン (シンボリックリンク解決先も対象)
SENSITIVE_NAME_RE = re.compile(
    r"(credential|oauth|token|secret|auth|apikey|api_key|keychain|cookie|session-key|private|^hosts\.json$|^apps\.json$)",
    re.IGNORECASE,
)

# 保持期間関連として抽出を許可する厳密キー (フルキー名、大文字小文字無視)
# unit: "days" (数値=日数), "duration" ("30d"/"24h"/"26w"等), "bool", "enum", "info" (合否判定には使わない参考値)
ALLOWED_RETENTION_KEYS: dict[str, str] = {
    "cleanupperioddays": "days",
    "retentiondays": "days",
    "historyretentiondays": "days",
    "maxdays": "days",
    "keepdays": "days",
    "history.max_days": "days",
    "history.retention_days": "days",
    "history.keep_days": "days",
    "session.retention_days": "days",
    "general.sessionretention.maxage": "duration",
    "sessionretention.maxage": "duration",
    "general.sessionretention.enabled": "bool",
    "sessionretention.enabled": "bool",
    "general.sessionretention.maxcount": "info",
    "sessionretention.maxcount": "info",
    "history.persistence": "enum",
    "history.max_bytes": "info",
}

# 文字列値として出力を許可する安全な列挙値・期間表記のみ
ALLOWED_ENUM_VALUES = {"save-all", "none", "all", "disabled", "enabled", "auto", "off", "on"}
DURATION_RE = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*([hdwm])\s*$", re.IGNORECASE)

# 走査対象外のセクション (環境変数・MCP 定義・巨大キャッシュ等)
IGNORED_JSON_SECTIONS = {
    "env",
    "mcpServers",
    "cachedFeatureFlags",
    "cachedGrowthBookFeatures",
    "cachedUsageUtilization",
    "cachedStatsigGates",
    "projects",
}

DEFAULT_MAX_FILES_PER_DIR = 5000


def _safe_lstat(path: Path) -> tuple[os.stat_result | None, str | None]:
    try:
        return path.lstat(), None
    except OSError as exc:
        return None, exc.__class__.__name__


def _safe_stat(path: Path) -> tuple[os.stat_result | None, str | None]:
    try:
        return path.stat(), None
    except OSError as exc:
        return None, exc.__class__.__name__


def _safe_exists(path: Path) -> tuple[bool, str | None]:
    try:
        return path.exists(), None
    except OSError as exc:
        return False, exc.__class__.__name__


def _safe_is_symlink(path: Path) -> bool:
    try:
        return path.is_symlink()
    except OSError:
        return False


def _is_sensitive_path(
    path: Path,
    explicit_sensitive: bool = False,
    sensitive_paths: set[Path] | None = None,
) -> bool:
    if explicit_sensitive or SENSITIVE_NAME_RE.search(path.name):
        return True
    if sensitive_paths:
        try:
            if path.resolve(strict=False) in sensitive_paths:
                return True
        except OSError:
            return True
    if _safe_is_symlink(path):
        try:
            resolved = path.resolve(strict=False)
            if SENSITIVE_NAME_RE.search(resolved.name):
                return True
            if sensitive_paths and resolved in sensitive_paths:
                return True
        except OSError:
            return True
    return False


def _agent_specs(home: Path, appdata: Path | None, local_appdata: Path | None) -> list[dict[str, Any]]:
    """既知の主要 AI コーディングエージェントの標準配置パス一覧を返す。"""
    specs: list[dict[str, Any]] = [
        {
            "id": "claude-code",
            "name": "Claude Code",
            "roots": [home / ".claude"],
            "config_files": [
                {"path": home / ".claude" / "settings.json", "sensitive": False},
                {"path": home / ".claude" / "settings.local.json", "sensitive": False},
                {"path": home / ".claude" / "CLAUDE.md", "sensitive": False},
                {"path": home / ".claude.json", "sensitive": False},
            ],
            "history_paths": [
                home / ".claude" / "history.jsonl",
                home / ".claude" / "projects",
                home / ".claude" / "file-history",
                home / ".claude" / "session-env",
            ],
            "recommended_retention_note": "settings.json の cleanupPeriodDays を 180 以上に設定 (未設定時は既定30日程度で削除される場合あり)",
        },
        {
            "id": "antigravity",
            "name": "Google Antigravity (AGY)",
            "roots": [home / ".gemini" / "antigravity-cli", home / ".gemini" / "config"],
            "config_files": [
                {"path": home / ".gemini" / "config" / "config.json", "sensitive": False},
                {"path": home / ".gemini" / "config" / "hooks.json", "sensitive": False},
                {"path": home / ".gemini" / "config" / "mcp_config.json", "sensitive": False},
                {"path": home / ".gemini" / "config" / "AGENTS.md", "sensitive": False},
            ],
            "history_paths": [
                home / ".gemini" / "antigravity-cli" / "brain",
                home / ".gemini" / "antigravity-cli" / "conversations",
            ],
            "recommended_retention_note": "brain / conversations の自動削除設定有無とディスク容量を確認 (最低180日保持を目標)",
        },
        {
            "id": "gemini-cli",
            "name": "Gemini CLI",
            # ~/.gemini は Antigravity と共有されるため固有ファイル・ディレクトリのみで検出する
            "roots": [],
            "config_files": [
                {"path": home / ".gemini" / "settings.json", "sensitive": False},
                {"path": home / ".gemini" / "GEMINI.md", "sensitive": False},
            ],
            "history_paths": [
                home / ".gemini" / "tmp",
                home / ".gemini" / "history",
            ],
            "recommended_retention_note": "settings.json の general.sessionRetention (enabled / maxAge) を確認し 180d 以上または削除無効にする",
        },
        {
            "id": "codex",
            "name": "OpenAI Codex",
            "roots": [home / ".codex"],
            "config_files": [
                {"path": home / ".codex" / "config.toml", "sensitive": False},
                {"path": home / ".codex" / "config.json", "sensitive": False},
                {"path": home / ".codex" / "AGENTS.md", "sensitive": False},
            ],
            "history_paths": [
                home / ".codex" / "sessions",
                home / ".codex" / "history.jsonl",
                home / ".codex" / "log",
            ],
            "recommended_retention_note": "config.toml の history.persistence / retention 系設定と sessions の残存期間を確認",
        },
        {
            "id": "opencode",
            "name": "OpenCode",
            "roots": [
                home / ".config" / "opencode",
                home / ".local" / "share" / "opencode",
            ],
            "config_files": [
                {"path": home / ".config" / "opencode" / "opencode.json", "sensitive": False},
                {"path": home / ".config" / "opencode" / "opencode.jsonc", "sensitive": False},
                {"path": home / ".config" / "opencode" / "config.json", "sensitive": False},
            ],
            "history_paths": [
                home / ".local" / "share" / "opencode",
            ],
            "recommended_retention_note": "セッション保存ディレクトリと自動整理設定を確認",
        },
        {
            "id": "shared-agents",
            "name": "Shared Agent Skills (.agents)",
            "roots": [home / ".agents"],
            "config_files": [
                {"path": home / ".agents" / "AGENTS.md", "sensitive": False},
            ],
            "history_paths": [
                home / ".agents" / "skills",
            ],
            "recommended_retention_note": "共通 AGENTS.md と skills の肥大化・重複を棚卸し対象にする",
        },
        {
            "id": "t3-code",
            "name": "T3 Code",
            "roots": [home / ".t3"],
            "config_files": [
                {"path": home / ".t3" / "config.json", "sensitive": False},
            ],
            "history_paths": [
                home / ".t3" / "scratch",
                home / ".t3" / "sessions",
            ],
            "recommended_retention_note": "scratch / sessions の保持期間と不要スクラッチ容量を確認",
        },
        {
            "id": "orca",
            "name": "Orca",
            "roots": [home / ".orca", home / ".config" / "orca"],
            "config_files": [
                {"path": home / ".orca" / "config.json", "sensitive": False},
                {"path": home / ".config" / "orca" / "config.json", "sensitive": False},
            ],
            "history_paths": [
                home / ".orca" / "logs",
                home / ".orca" / "worktrees",
            ],
            "recommended_retention_note": "ログ保持期間と放置 worktree の有無を確認",
        },
        {
            "id": "github-copilot",
            "name": "GitHub Copilot",
            "roots": [home / ".copilot", home / ".config" / "github-copilot"],
            "config_files": [
                # 平文トークンや oauth_token を保持し得るため中身は読まず存在とサイズのみ確認
                {"path": home / ".copilot" / "config.json", "sensitive": True},
                {"path": home / ".config" / "github-copilot" / "hosts.json", "sensitive": True},
                {"path": home / ".config" / "github-copilot" / "apps.json", "sensitive": True},
            ],
            "history_paths": [
                home / ".copilot" / "logs",
                home / ".copilot" / "session-state",
            ],
            "recommended_retention_note": "logs / session-state の保持期間を確認 (config.json / hosts.json は認証情報保護のため非読取)",
        },
        {
            "id": "cursor",
            "name": "Cursor",
            "roots": [home / ".cursor"],
            "config_files": [
                {"path": home / ".cursor" / "cli-config.json", "sensitive": False},
                {"path": home / ".cursor" / "mcp.json", "sensitive": False},
            ],
            "history_paths": [
                home / ".cursor" / "chats",
                home / ".cursor" / "projects",
            ],
            "recommended_retention_note": "chats / projects および OS 固有の AppData/Application Support の履歴保持を確認",
        },
    ]

    # OS 固有 (Windows AppData / macOS Library) の追加パス
    extra_cursor_roots: list[Path] = []
    extra_cursor_histories: list[Path] = []
    extra_claude_roots: list[Path] = []
    if appdata:
        cursor_user = appdata / "Cursor" / "User"
        extra_cursor_roots.append(cursor_user)
        extra_cursor_histories.extend([cursor_user / "workspaceStorage", cursor_user / "globalStorage"])
        extra_claude_roots.append(appdata / "Claude")
    if local_appdata:
        extra_cursor_roots.append(local_appdata / "Programs" / "cursor")
    mac_support = home / "Library" / "Application Support"
    mac_exists, _ = _safe_exists(mac_support)
    if mac_exists:
        mac_cursor_user = mac_support / "Cursor" / "User"
        extra_cursor_roots.append(mac_cursor_user)
        extra_cursor_histories.extend([mac_cursor_user / "workspaceStorage", mac_cursor_user / "globalStorage"])
        extra_claude_roots.append(mac_support / "Claude")

    for spec in specs:
        if spec["id"] == "cursor":
            spec["roots"].extend(extra_cursor_roots)
            spec["history_paths"].extend(extra_cursor_histories)
        elif spec["id"] == "claude-code":
            spec["roots"].extend(extra_claude_roots)

    return specs


def _format_path(path: Path, home: Path, mask_home: bool) -> str:
    if not mask_home:
        return str(path)
    try:
        rel = path.relative_to(home)
        return "~/" + rel.as_posix() if str(rel) != "." else "~"
    except ValueError:
        return str(path)


def _strip_jsonc(text: str) -> str:
    """文字列リテラルを壊さずに JSONC の //, /* */ コメントと末尾カンマを除去する。"""
    out: list[str] = []
    i = 0
    n = len(text)
    in_string = False
    escaped = False

    while i < n:
        ch = text[i]
        if in_string:
            out.append(ch)
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                in_string = False
            i += 1
            continue

        if ch == '"':
            in_string = True
            out.append(ch)
            i += 1
        elif ch == "/" and i + 1 < n and text[i + 1] == "/":
            i += 2
            while i < n and text[i] not in ("\r", "\n"):
                i += 1
        elif ch == "/" and i + 1 < n and text[i + 1] == "*":
            i += 2
            while i + 1 < n and not (text[i] == "*" and text[i + 1] == "/"):
                i += 1
            i = min(i + 2, n)
        else:
            out.append(ch)
            i += 1

    # 文字列外の末尾カンマ (, ] や , }) を除去
    cleaned = "".join(out)
    result: list[str] = []
    in_string = False
    escaped = False
    i = 0
    n = len(cleaned)
    while i < n:
        ch = cleaned[i]
        if in_string:
            result.append(ch)
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                in_string = False
            i += 1
            continue
        if ch == '"':
            in_string = True
            result.append(ch)
            i += 1
            continue
        if ch == ",":
            j = i + 1
            while j < n and cleaned[j] in " \t\r\n":
                j += 1
            if j < n and cleaned[j] in "}]":
                i += 1
                continue
        result.append(ch)
        i += 1
    return "".join(result)


def _sanitize_allowed_value(val: Any, kind: str) -> tuple[bool, Any]:
    """許可リストの型に合う安全な値だけを返す (秘密情報文字列の混入を遮断)。"""
    if kind == "bool":
        if isinstance(val, bool):
            return True, val
        if isinstance(val, str) and val.lower() in ("true", "false"):
            return True, val.lower() == "true"
        return False, None
    if kind in ("days", "info"):
        if isinstance(val, bool):
            return False, None
        if isinstance(val, (int, float)):
            return True, val
        if isinstance(val, str):
            norm = val.replace("_", "").strip()
            if re.fullmatch(r"\d+", norm):
                return True, int(norm)
        return False, None
    if kind == "duration":
        if isinstance(val, (int, float)) and not isinstance(val, bool):
            return True, val
        if isinstance(val, str) and DURATION_RE.match(val):
            return True, val.strip()
        return False, None
    if kind == "enum":
        if isinstance(val, str) and val.strip().lower() in ALLOWED_ENUM_VALUES:
            return True, val.strip().lower()
        return False, None
    return False, None


def _extract_retention_from_mapping(data: Any, prefix: str = "") -> dict[str, Any]:
    """JSON/TOML 辞書から許可リストに合致する保持期間設定のみを安全に抽出する。"""
    found: dict[str, Any] = {}
    if not isinstance(data, dict):
        return found
    for k, v in data.items():
        key_str = str(k)
        if not prefix and key_str in IGNORED_JSON_SECTIONS:
            continue
        if key_str in ("env", "mcpServers"):
            continue
        full_key = f"{prefix}.{key_str}" if prefix else key_str
        norm_key = full_key.lower()
        if isinstance(v, dict):
            found.update(_extract_retention_from_mapping(v, full_key))
        elif norm_key in ALLOWED_RETENTION_KEYS:
            ok, safe_val = _sanitize_allowed_value(v, ALLOWED_RETENTION_KEYS[norm_key])
            if ok:
                found[full_key] = safe_val
    return found


def _parse_toml_scalar(raw_val: str) -> Any:
    raw_val = raw_val.strip()
    if raw_val.startswith(('"', "'")):
        quote = raw_val[0]
        m = re.match(rf"{quote}((?:\\.|[^{quote}])*){quote}", raw_val)
        return m.group(1) if m else raw_val.strip(quote)
    token = raw_val.split("#", 1)[0].strip()
    low = token.lower()
    if low == "true":
        return True
    if low == "false":
        return False
    if re.fullmatch(r"\d+(?:_\d+)*", token):
        return int(token.replace("_", ""))
    return token


def _parse_toml_inline_table(inner: str) -> dict[str, Any]:
    tbl: dict[str, Any] = {}
    for item in inner.split(","):
        item = item.strip()
        if not item or "=" not in item:
            continue
        k, v = [p.strip() for p in item.split("=", 1)]
        tbl[k.strip("\"'")] = _parse_toml_scalar(v)
    return tbl


def _parse_toml_fallback(text: str) -> dict[str, Any]:
    """Python 3.9/3.10 用の簡易 TOML パーサ (インラインコメント・アンダースコア数値・インラインテーブル対応)。"""
    root: dict[str, Any] = {}
    current = root
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("["):
            header = line.split("#", 1)[0].strip()
            if header.startswith("[") and header.endswith("]"):
                sec_name = header.strip("[]").strip()
                current = root
                for part in sec_name.split("."):
                    part = part.strip().strip("\"'")
                    if not part:
                        continue
                    nxt = current.get(part)
                    if nxt is None:
                        nxt = {}
                        current[part] = nxt
                    elif not isinstance(nxt, dict):
                        raise ValueError(f"invalid TOML table override at {sec_name!r}")
                    current = nxt
            continue
        if "=" not in line:
            continue
        key, raw_val = [part.strip() for part in line.split("=", 1)]
        key = key.strip("\"'")
        no_comment = raw_val.split("#", 1)[0].strip()
        if no_comment.startswith("{") and no_comment.endswith("}"):
            val: Any = _parse_toml_inline_table(no_comment[1:-1])
        else:
            val = _parse_toml_scalar(raw_val)
        current[key] = val
    return root


def _parse_toml_text(text: str) -> dict[str, Any]:
    if tomllib is not None:
        return tomllib.loads(text)
    return _parse_toml_fallback(text)


def _inspect_config_file(
    path: Path,
    home: Path,
    mask_home: bool,
    *,
    explicit_sensitive: bool = False,
    sensitive_paths: set[Path] | None = None,
) -> dict[str, Any]:
    exists, exist_err = _safe_exists(path)
    lstat_res, lstat_err = _safe_lstat(path)
    is_link = _safe_is_symlink(path)
    access_err = exist_err or (lstat_err if lstat_err == "PermissionError" else None)

    entry: dict[str, Any] = {
        "path": _format_path(path, home, mask_home),
        "exists": exists or (lstat_res is not None) or (access_err is not None),
        "is_symlink": is_link,
        "size_bytes": None,
        "retention_settings": {},
        "status": "missing",
    }
    if access_err:
        entry["status"] = f"unreadable ({access_err})"
        return entry
    if not exists:
        if is_link and lstat_res is not None:
            entry["status"] = "broken_symlink"
        return entry

    st, stat_err = _safe_stat(path)
    if stat_err or st is None:
        entry["status"] = f"unreadable ({stat_err or 'OSError'})"
        return entry
    entry["size_bytes"] = st.st_size

    if _is_sensitive_path(
        path, explicit_sensitive=explicit_sensitive, sensitive_paths=sensitive_paths
    ):
        entry["status"] = "skipped_sensitive"
        return entry

    suffix = path.suffix.lower()
    if suffix not in (".json", ".jsonc", ".toml", ".md", ".yaml", ".yml"):
        entry["status"] = "present"
        return entry

    if suffix in (".json", ".jsonc", ".toml"):
        try:
            text = path.read_text(encoding="utf-8-sig", errors="replace")
            if not text.strip():
                entry["status"] = "empty"
                return entry
            if suffix in (".json", ".jsonc"):
                parsed = json.loads(_strip_jsonc(text))
            else:
                parsed = _parse_toml_text(text)
            entry["retention_settings"] = _extract_retention_from_mapping(parsed)
            entry["status"] = "inspected"
        except (OSError, ValueError) as exc:
            entry["status"] = f"parse_error ({exc.__class__.__name__})"
    else:
        entry["status"] = "present"
    return entry


def _inspect_history_path(
    path: Path, home: Path, mask_home: bool, max_files: int
) -> dict[str, Any]:
    exists, exist_err = _safe_exists(path)
    info: dict[str, Any] = {
        "path": _format_path(path, home, mask_home),
        "exists": exists or (exist_err is not None),
        "kind": "missing",
        "file_count": 0,
        "total_bytes": 0,
        "oldest_mtime": None,
        "newest_mtime": None,
        "span_days": None,
        "truncated": False,
        "errors": 0,
    }
    if exist_err:
        info["kind"] = f"unreadable ({exist_err})"
        info["errors"] = 1
        return info
    if not exists:
        return info

    try:
        is_file = path.is_file()
    except OSError as exc:
        info["kind"] = f"unreadable ({exc.__class__.__name__})"
        info["errors"] = 1
        return info

    if is_file:
        info["kind"] = "file"
        st, stat_err = _safe_stat(path)
        if stat_err or st is None:
            info["errors"] = 1
            return info
        info["file_count"] = 1
        info["total_bytes"] = st.st_size
        ts = dt.datetime.fromtimestamp(st.st_mtime, tz=dt.timezone.utc).isoformat()
        info["oldest_mtime"] = ts
        info["newest_mtime"] = ts
        info["span_days"] = 0.0
        return info

    info["kind"] = "dir"
    oldest: float | None = None
    newest: float | None = None
    count = 0
    total_bytes = 0
    errors = 0
    truncated = False

    def _on_walk_error(_exc: OSError) -> None:
        nonlocal errors
        errors += 1

    try:
        for root, _dirs, files in os.walk(path, followlinks=False, onerror=_on_walk_error):
            for fname in files:
                if count >= max_files:
                    truncated = True
                    break
                fpath = Path(root) / fname
                st, stat_err = _safe_stat(fpath)
                if stat_err or st is None:
                    errors += 1
                    continue
                count += 1
                total_bytes += st.st_size
                if oldest is None or st.st_mtime < oldest:
                    oldest = st.st_mtime
                if newest is None or st.st_mtime > newest:
                    newest = st.st_mtime
            if truncated:
                break
    except OSError:
        errors += 1

    info["file_count"] = count
    info["total_bytes"] = total_bytes
    info["truncated"] = truncated
    info["errors"] = errors
    if oldest is not None and newest is not None:
        info["oldest_mtime"] = dt.datetime.fromtimestamp(oldest, tz=dt.timezone.utc).isoformat()
        info["newest_mtime"] = dt.datetime.fromtimestamp(newest, tz=dt.timezone.utc).isoformat()
        info["span_days"] = round((newest - oldest) / 86400.0, 1)
    return info


def _to_days(val: Any, kind: str) -> float | None:
    if kind == "days":
        if isinstance(val, (int, float)) and not isinstance(val, bool):
            return float(val)
        return None
    if kind == "duration":
        if isinstance(val, (int, float)) and not isinstance(val, bool):
            return float(val)
        if isinstance(val, str):
            m = DURATION_RE.match(val)
            if not m:
                return None
            num = float(m.group(1))
            unit = m.group(2).lower()
            mult = {"h": 1.0 / 24.0, "d": 1.0, "w": 7.0, "m": 30.0}[unit]
            return round(num * mult, 1)
    return None


def _evaluate_retention(
    config_entries: list[dict[str, Any]], history_entries: list[dict[str, Any]], target_days: int
) -> str:
    """日数を表す許可キーのみで 180 日保持を判定する (複数時は最小値で安全側判定)。"""
    configured_days: list[float] = []
    retention_disabled = False

    for cfg in config_entries:
        settings = cfg.get("retention_settings", {})
        enabled_flags: dict[str, bool] = {}
        for k, v in settings.items():
            norm = k.lower()
            if norm.endswith(".enabled") and isinstance(v, bool):
                enabled_flags[norm.rsplit(".", 1)[0]] = v
                if v is False:
                    retention_disabled = True
        for k, v in settings.items():
            norm = k.lower()
            kind = ALLOWED_RETENTION_KEYS.get(norm)
            if kind in ("days", "duration"):
                parent = norm.rsplit(".", 1)[0] if "." in norm else ""
                if parent and enabled_flags.get(parent) is False:
                    continue
                days = _to_days(v, kind)
                if days is not None:
                    configured_days.append(days)

    any_truncated = any(h.get("truncated") for h in history_entries if h.get("exists"))
    any_cfg_err = any(
        c.get("exists") and (str(c.get("status", "")).startswith(("parse_error", "unreadable")))
        for c in config_entries
    )
    any_hist_err = any(h.get("exists") and h.get("errors", 0) > 0 for h in history_entries)

    notes: list[str] = []
    if any_truncated:
        notes.append("truncated_lower_bound")
    if any_cfg_err:
        notes.append("config_error")
    if any_hist_err:
        notes.append("history_read_error")
    extra = f", {', '.join(notes)}" if notes else ""

    if configured_days:
        min_days = min(configured_days)
        if min_days >= target_days:
            return f"ok_configured (min={min_days:g}d >= {target_days}d{extra})"
        return f"below_target (min={min_days:g}d < {target_days}d{extra})"

    if retention_disabled:
        return f"auto_cleanup_disabled_in_config ({', '.join(notes)})" if notes else "auto_cleanup_disabled_in_config"

    existing_hist = [h for h in history_entries if h["exists"] and h["file_count"] > 0]
    if not existing_hist:
        if any_cfg_err or any_hist_err:
            return f"unverifiable ({', '.join(notes)})"
        return "not_detected_or_no_history"
    max_span = max((h["span_days"] or 0.0) for h in existing_hist)
    if any_truncated:
        return f"unset_in_config (observed_span>={max_span}d{extra}, verify_default)"
    return f"unset_in_config (observed_span={max_span}d{extra}, verify_default)"


def collect_environment(
    home: Path,
    *,
    mask_home: bool = True,
    target_days: int = 180,
    max_files: int = DEFAULT_MAX_FILES_PER_DIR,
    appdata: Path | None = None,
    local_appdata: Path | None = None,
) -> dict[str, Any]:
    specs = _agent_specs(home, appdata, local_appdata)
    sensitive_paths: set[Path] = set()
    for spec in specs:
        for c in spec["config_files"]:
            if c.get("sensitive"):
                try:
                    sensitive_paths.add(c["path"].resolve(strict=False))
                except OSError:
                    pass

    agents: list[dict[str, Any]] = []
    for spec in specs:
        existing_roots: list[str] = []
        for r in spec["roots"]:
            r_exists, r_err = _safe_exists(r)
            if r_exists or r_err:
                label = _format_path(r, home, mask_home)
                if r_err:
                    label = f"{label} [unreadable: {r_err}]"
                existing_roots.append(label)

        configs = [
            _inspect_config_file(
                c["path"],
                home,
                mask_home,
                explicit_sensitive=bool(c.get("sensitive")),
                sensitive_paths=sensitive_paths,
            )
            for c in spec["config_files"]
        ]
        histories = [
            _inspect_history_path(p, home, mask_home, max_files)
            for p in spec["history_paths"]
        ]
        detected = bool(existing_roots) or any(c["exists"] for c in configs) or any(
            h["exists"] for h in histories
        )
        agents.append(
            {
                "id": spec["id"],
                "name": spec["name"],
                "detected": detected,
                "existing_roots": existing_roots,
                "configs": [c for c in configs if c["exists"]],
                "missing_configs": [c["path"] for c in configs if not c["exists"]],
                "histories": [h for h in histories if h["exists"]],
                "retention_assessment": _evaluate_retention(configs, histories, target_days),
                "recommended_retention_note": spec["recommended_retention_note"],
            }
        )

    return {
        "collected_at_utc": dt.datetime.now(tz=dt.timezone.utc).isoformat(),
        "os": platform.system(),
        "os_release": platform.release(),
        "python_version": platform.python_version(),
        "home_masked": mask_home,
        "target_retention_days": target_days,
        "agents": agents,
    }


def _human_size(num_bytes: int) -> str:
    size = float(num_bytes)
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024.0 or unit == "GB":
            return f"{size:.1f} {unit}" if unit != "B" else f"{int(size)} B"
        size /= 1024.0
    return f"{num_bytes} B"


def render_markdown(report: dict[str, Any]) -> str:
    lines: list[str] = [
        "# AI エージェント環境 機械収集サマリー",
        "",
        f"- 収集日時 (UTC): {report['collected_at_utc']}",
        f"- OS: {report['os']} ({report['os_release']})",
        f"- 目標履歴保持日数: {report['target_retention_days']} 日",
        f"- ホームパス正規化: {'有効 (~)' if report['home_masked'] else '無効'}",
        "",
        "## 検出された AI エージェント一覧",
        "",
        "| エージェント | 検出 | 設定ファイル数 | 履歴ファイル数 (合計サイズ) | 観測期間 (最大) | 保持期間判定 |",
        "|---|:---:|---:|---:|---:|---|",
    ]

    for a in report["agents"]:
        status = "検出" if a["detected"] else "未検出"
        cfg_count = len(a["configs"])
        hist_files = sum(h["file_count"] for h in a["histories"])
        hist_bytes = sum(h["total_bytes"] for h in a["histories"])
        any_trunc = any(h.get("truncated") for h in a["histories"])
        max_span = max((h["span_days"] or 0.0 for h in a["histories"]), default=0.0)
        if a["histories"]:
            plus = "+" if any_trunc else ""
            hist_str = f"{hist_files}{plus} ({_human_size(hist_bytes)}{plus})"
            span_str = f"{max_span} 日以上 (上限到達・下限値)" if any_trunc else f"{max_span} 日"
        else:
            hist_str = "-"
            span_str = "-"
        lines.append(
            f"| {a['name']} | {status} | {cfg_count} | {hist_str} | {span_str} | `{a['retention_assessment']}` |"
        )

    lines.extend(["", "## 検出エージェント詳細", ""])
    for a in report["agents"]:
        if not a["detected"]:
            continue
        lines.append(f"### {a['name']} (`{a['id']}`)")
        if a["configs"]:
            lines.append("- 設定ファイル:")
            for c in a["configs"]:
                ret = c["retention_settings"]
                ret_txt = f" / 保持関連キー: `{json.dumps(ret, ensure_ascii=False)}`" if ret else ""
                lines.append(f"  - `{c['path']}` ({c['status']}, {c['size_bytes']} B){ret_txt}")
        if a["histories"]:
            lines.append("- 履歴・ログ保存先:")
            for h in a["histories"]:
                trunc = " [走査上限到達・下限値]" if h["truncated"] else ""
                err = f" [読取エラー {h['errors']} 件]" if h["errors"] else ""
                lines.append(
                    f"  - `{h['path']}` ({h['kind']}, {h['file_count']} files, {_human_size(h['total_bytes'])}, span={h['span_days']}d){trunc}{err}"
                )
        lines.append(f"- 確認メモ: {a['recommended_retention_note']}")
        lines.append("")

    return "\n".join(lines).rstrip() + "\n"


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
        description="全 AI コーディングエージェントの設定と履歴保持状態を読み取り専用で収集する"
    )
    parser.add_argument(
        "--root",
        type=Path,
        default=None,
        help="ホームディレクトリの代替パス (テストや別ホーム調査用)",
    )
    parser.add_argument(
        "--target-days",
        type=int,
        default=180,
        help="目標の履歴保持日数 (既定: 180)",
    )
    parser.add_argument(
        "--max-files",
        type=int,
        default=DEFAULT_MAX_FILES_PER_DIR,
        help=f"1 ディレクトリあたりの走査上限ファイル数 (既定: {DEFAULT_MAX_FILES_PER_DIR})",
    )
    parser.add_argument(
        "--no-mask-home",
        action="store_true",
        help="ホームディレクトリを ~ に置換せず絶対パスのまま出力する",
    )
    fmt = parser.add_mutually_exclusive_group()
    fmt.add_argument("--json", action="store_true", help="JSON 形式で出力する")
    fmt.add_argument("--markdown", action="store_true", help="Markdown 形式で出力する (既定)")

    args = parser.parse_args(argv)
    home = args.root.expanduser().resolve() if args.root else Path.home().resolve()
    is_dir = False
    try:
        is_dir = home.is_dir()
    except OSError:
        is_dir = False
    if not is_dir:
        print(f"error: directory not found: {home}", file=sys.stderr)
        return 2

    appdata = Path(os.environ["APPDATA"]) if (not args.root and os.environ.get("APPDATA")) else None
    local_appdata = (
        Path(os.environ["LOCALAPPDATA"])
        if (not args.root and os.environ.get("LOCALAPPDATA"))
        else None
    )

    report = collect_environment(
        home,
        mask_home=not args.no_mask_home,
        target_days=args.target_days,
        max_files=args.max_files,
        appdata=appdata,
        local_appdata=local_appdata,
    )

    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(render_markdown(report))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
