#!/usr/bin/env python3
"""全 AI コーディングエージェントの設定・履歴保存先・保持期間を読み取り専用で収集する。

Python 3.9 以上の標準ライブラリだけでオフライン動作する (Linux / macOS / Windows 対応)。
認証ファイル (.credentials.json / oauth_creds.json / auth.json 等) の中身は一切読まない。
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

# 絶対に中身を読まないファイル名パターン (存在とサイズのみ記録する)
SENSITIVE_NAME_RE = re.compile(
    r"(credential|oauth|token|secret|auth|apikey|api_key|keychain|cookie|session-key|private)",
    re.IGNORECASE,
)

# 設定ファイルから抜き出す保持期間・クリーンアップ関連キー (kettle 等の誤爆を避ける)
RETENTION_KEY_RE = re.compile(
    r"(cleanup|retention|history|prune|expire|max.?days|(?:^|[._-])ttl(?:$|[._-])|Ttl|keep.?days|transcript)",
    re.IGNORECASE,
)

# 巨大なキャッシュ/機能フラグ領域 (保持期間設定ではないため走査対象外)
IGNORED_JSON_SECTIONS = {
    "cachedFeatureFlags",
    "cachedGrowthBookFeatures",
    "cachedUsageUtilization",
    "cachedStatsigGates",
    "projects",
}

# 設定ファイル内の値として秘密情報らしきものをマスクするキー
SECRET_KEY_RE = re.compile(
    r"(token|secret|password|passwd|api.?key|auth|credential|bearer|cookie)",
    re.IGNORECASE,
)

# スキャン対象ファイル数の安全上限 (巨大ホームでの暴走防止)
DEFAULT_MAX_FILES_PER_DIR = 5000


def _agent_specs(home: Path, appdata: Path | None, local_appdata: Path | None) -> list[dict[str, Any]]:
    """既知の主要 AI コーディングエージェントの標準配置パス一覧を返す。"""
    specs: list[dict[str, Any]] = [
        {
            "id": "claude-code",
            "name": "Claude Code",
            "roots": [home / ".claude"],
            "config_files": [
                home / ".claude" / "settings.json",
                home / ".claude" / "settings.local.json",
                home / ".claude" / "CLAUDE.md",
                home / ".claude.json",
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
                home / ".gemini" / "config" / "config.json",
                home / ".gemini" / "config" / "hooks.json",
                home / ".gemini" / "config" / "mcp_config.json",
                home / ".gemini" / "config" / "AGENTS.md",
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
            "roots": [home / ".gemini"],
            "config_files": [
                home / ".gemini" / "settings.json",
                home / ".gemini" / "GEMINI.md",
            ],
            "history_paths": [
                home / ".gemini" / "tmp",
                home / ".gemini" / "history",
            ],
            "recommended_retention_note": "settings.json の session / history 保持設定と tmp 配下の残存期間を確認",
        },
        {
            "id": "codex",
            "name": "OpenAI Codex",
            "roots": [home / ".codex"],
            "config_files": [
                home / ".codex" / "config.toml",
                home / ".codex" / "config.json",
                home / ".codex" / "AGENTS.md",
            ],
            "history_paths": [
                home / ".codex" / "sessions",
                home / ".codex" / "history.jsonl",
                home / ".codex" / "log",
            ],
            "recommended_retention_note": "config.toml の history.persistence / retention 系設定を確認し最低180日保持にする",
        },
        {
            "id": "opencode",
            "name": "OpenCode",
            "roots": [
                home / ".config" / "opencode",
                home / ".local" / "share" / "opencode",
            ],
            "config_files": [
                home / ".config" / "opencode" / "opencode.json",
                home / ".config" / "opencode" / "config.json",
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
                home / ".agents" / "AGENTS.md",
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
                home / ".t3" / "config.json",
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
                home / ".orca" / "config.json",
                home / ".config" / "orca" / "config.json",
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
                home / ".copilot" / "config.json",
                home / ".config" / "github-copilot" / "hosts.json",
            ],
            "history_paths": [
                home / ".copilot" / "logs",
                home / ".copilot" / "session-state",
            ],
            "recommended_retention_note": "logs / session-state の保持期間を確認",
        },
        {
            "id": "cursor",
            "name": "Cursor",
            "roots": [home / ".cursor"],
            "config_files": [
                home / ".cursor" / "cli-config.json",
                home / ".cursor" / "mcp.json",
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
    extra_claude_roots: list[Path] = []
    if appdata:
        extra_cursor_roots.append(appdata / "Cursor" / "User")
        extra_claude_roots.append(appdata / "Claude")
    if local_appdata:
        extra_cursor_roots.append(local_appdata / "Programs" / "cursor")
    mac_support = home / "Library" / "Application Support"
    if mac_support.is_dir():
        extra_cursor_roots.append(mac_support / "Cursor" / "User")
        extra_claude_roots.append(mac_support / "Claude")

    for spec in specs:
        if spec["id"] == "cursor" and extra_cursor_roots:
            spec["roots"].extend(extra_cursor_roots)
        elif spec["id"] == "claude-code" and extra_claude_roots:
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


def _extract_retention_from_json(data: Any, prefix: str = "") -> dict[str, Any]:
    found: dict[str, Any] = {}
    if isinstance(data, dict):
        for k, v in data.items():
            if not prefix and str(k) in IGNORED_JSON_SECTIONS:
                continue
            full_key = f"{prefix}.{k}" if prefix else str(k)
            if SECRET_KEY_RE.search(str(k)):
                continue
            if RETENTION_KEY_RE.search(str(k)) and not isinstance(v, (dict, list)):
                found[full_key] = v
            elif isinstance(v, dict):
                found.update(_extract_retention_from_json(v, full_key))
    return found


def _extract_retention_from_toml_text(text: str) -> dict[str, Any]:
    """標準ライブラリだけで TOML 内の簡易 key = value 行から保持設定キーを抜く。"""
    found: dict[str, Any] = {}
    section = ""
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("[") and line.endswith("]"):
            section = line.strip("[]").strip()
            continue
        if "=" not in line:
            continue
        key, val = [part.strip() for part in line.split("=", 1)]
        full_key = f"{section}.{key}" if section else key
        if SECRET_KEY_RE.search(full_key):
            continue
        if RETENTION_KEY_RE.search(full_key):
            cleaned = val.split("#", 1)[0].strip().strip("\"'")
            found[full_key] = cleaned
    return found


def _inspect_config_file(path: Path, home: Path, mask_home: bool) -> dict[str, Any]:
    entry: dict[str, Any] = {
        "path": _format_path(path, home, mask_home),
        "exists": path.exists(),
        "is_symlink": path.is_symlink(),
        "size_bytes": None,
        "retention_settings": {},
        "status": "missing",
    }
    if not path.exists():
        return entry
    try:
        st = path.stat()
        entry["size_bytes"] = st.st_size
    except OSError as exc:
        entry["status"] = f"unreadable ({exc.__class__.__name__})"
        return entry

    if SENSITIVE_NAME_RE.search(path.name):
        entry["status"] = "skipped_sensitive"
        return entry

    if path.suffix.lower() not in (".json", ".toml", ".md", ".yaml", ".yml"):
        entry["status"] = "present"
        return entry

    if path.suffix.lower() in (".json", ".toml"):
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
            if not text.strip():
                entry["status"] = "empty"
                return entry
            if path.suffix.lower() == ".json":
                parsed = json.loads(text)
                entry["retention_settings"] = _extract_retention_from_json(parsed)
            else:
                entry["retention_settings"] = _extract_retention_from_toml_text(text)
            entry["status"] = "inspected"
        except (OSError, json.JSONDecodeError) as exc:
            entry["status"] = f"parse_error ({exc.__class__.__name__})"
    else:
        entry["status"] = "present"
    return entry


def _inspect_history_path(
    path: Path, home: Path, mask_home: bool, max_files: int
) -> dict[str, Any]:
    info: dict[str, Any] = {
        "path": _format_path(path, home, mask_home),
        "exists": path.exists(),
        "kind": "missing",
        "file_count": 0,
        "total_bytes": 0,
        "oldest_mtime": None,
        "newest_mtime": None,
        "span_days": None,
        "truncated": False,
        "errors": 0,
    }
    if not path.exists():
        return info

    if path.is_file():
        info["kind"] = "file"
        try:
            st = path.stat()
            info["file_count"] = 1
            info["total_bytes"] = st.st_size
            ts = dt.datetime.fromtimestamp(st.st_mtime, tz=dt.timezone.utc).isoformat()
            info["oldest_mtime"] = ts
            info["newest_mtime"] = ts
            info["span_days"] = 0
        except OSError:
            info["errors"] = 1
        return info

    info["kind"] = "dir"
    oldest: float | None = None
    newest: float | None = None
    count = 0
    total_bytes = 0
    errors = 0
    truncated = False

    for root, _dirs, files in os.walk(path, followlinks=False):
        for fname in files:
            if count >= max_files:
                truncated = True
                break
            fpath = Path(root) / fname
            try:
                st = fpath.stat()
                count += 1
                total_bytes += st.st_size
                if oldest is None or st.st_mtime < oldest:
                    oldest = st.st_mtime
                if newest is None or st.st_mtime > newest:
                    newest = st.st_mtime
            except OSError:
                errors += 1
        if truncated:
            break

    info["file_count"] = count
    info["total_bytes"] = total_bytes
    info["truncated"] = truncated
    info["errors"] = errors
    if oldest is not None and newest is not None:
        info["oldest_mtime"] = dt.datetime.fromtimestamp(oldest, tz=dt.timezone.utc).isoformat()
        info["newest_mtime"] = dt.datetime.fromtimestamp(newest, tz=dt.timezone.utc).isoformat()
        info["span_days"] = round((newest - oldest) / 86400.0, 1)
    return info


def _evaluate_retention(
    config_entries: list[dict[str, Any]], history_entries: list[dict[str, Any]], target_days: int
) -> str:
    """180日保持の観点で簡易判定を返す (断定せず設定有無を明示)。"""
    found_values: list[int] = []
    for cfg in config_entries:
        for k, v in cfg.get("retention_settings", {}).items():
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                found_values.append(int(v))
            elif isinstance(v, str) and v.isdigit():
                found_values.append(int(v))
    if found_values:
        if any(v >= target_days for v in found_values):
            return f"ok_configured (>= {target_days}d)"
        return f"below_target (configured={found_values}, target={target_days}d)"

    existing_hist = [h for h in history_entries if h["exists"] and h["file_count"] > 0]
    if not existing_hist:
        return "not_detected_or_no_history"
    max_span = max((h["span_days"] or 0) for h in existing_hist)
    return f"unset_in_config (observed_span={max_span}d, verify_default)"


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
    agents: list[dict[str, Any]] = []
    for spec in specs:
        existing_roots = [
            _format_path(r, home, mask_home) for r in spec["roots"] if r.exists()
        ]
        configs = [_inspect_config_file(p, home, mask_home) for p in spec["config_files"]]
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
        max_span = max((h["span_days"] or 0.0 for h in a["histories"]), default=0.0)
        hist_str = f"{hist_files} ({_human_size(hist_bytes)})" if a["histories"] else "-"
        span_str = f"{max_span} 日" if a["histories"] else "-"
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
                trunc = " [走査上限到達]" if h["truncated"] else ""
                lines.append(
                    f"  - `{h['path']}` ({h['kind']}, {h['file_count']} files, {_human_size(h['total_bytes'])}, span={h['span_days']}d){trunc}"
                )
        lines.append(f"- 確認メモ: {a['recommended_retention_note']}")
        lines.append("")

    return "\n".join(lines).rstrip() + "\n"


def main(argv: list[str] | None = None) -> int:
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
    if not home.is_dir():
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
