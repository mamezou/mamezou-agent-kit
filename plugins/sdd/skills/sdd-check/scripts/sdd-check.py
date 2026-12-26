#!/usr/bin/env python3
"""仕様駆動開発 (SDD) の文書横断トレーサビリティ・数値整合・Spec Drift 検査。

複数の Markdown 仕様書と任意の docs/sdd.json (またはディレクトリ自動検出)、および
--code / --diff 指定時のソースコード・テストコード・Git 差分を読み、次の4層を検査する。
Python 3.9 以上の標準ライブラリだけで動き、ネットワークには接続しない。
Skill は単独でコピーして使うため、ほかのスキルのスクリプトを import しない。

1. 横断 ID 実在・失効検査:
   REQ / AC / NFR / ADR / CMP / FLW / TBL / STM / API / SIG / AL / SLO /
   TR / TT / ENV / DAT / CR / RSK / SC / PC / OB / (脅威モデルがあるときの対策 M 等)
   の参照切れ・不正範囲表記と、現役の仕様から廃止・却下・置き換え済み ID への参照を [NG] で出す。
2. ティア別カバレッジ & 未確認ゲート:
   lite / standard / enterprise ごとの必須文書、REQ → 設計 (対象外を除く)、
   REQ/AC → タスク (全体または差分スコープ)、Enterprise での必須 REQ → テスト範囲 TR、
   必須 NFR-PRF → PC/SLO、予定・追加対策 M → REQ/設計/タスク の漏れを出す。
   未解決の未確認事項 (Q-xxx)・ブロッカー (B-xxx)・ADR 未確認を横断集計し、
   --release 時は 1 件でもあれば [NG] にする。
3. 単位正規化つき数値逆転検査:
   SLO・負荷試験合格基準 (PC)・カットオーバー計画が上流 NFR-* を根拠参照している箇所で、
   同一指標・同一集計軸で下流基準が上流目標より緩い場合 (未満→以下 の緩和を含む) を [NG]、
   指標軸が異なるか自動抽出できない場合を [要確認] で出す。
4. コード・テスト同期 (--code / --code-all / --diff / --staged):
   完了タスク (activeTasks が空または --code-all 時は全有効 AC) の自動検証対象 AC-* が
   テストコード内に出現するか、コード/テスト内の仕様 ID タグが実在・有効か、
   契約境界パスの Git 変更に対応する仕様書の更新があるかを検査する。

使い方:
  sdd-check.py [<docsディレクトリまたはsdd.json>] [--tier auto|lite|standard|enterprise]
               [--code] [--code-all] [--diff [BASE_REF]] [--staged] [--release]
               [--allow-spec-unchanged] [--project-root <dir>]
終了コード: 0 は違反なし、1 は [NG] あり、2 は引数または設定ファイルの誤り
"""
import argparse
from collections import defaultdict, namedtuple
from decimal import Decimal, InvalidOperation
import fnmatch
import functools
import html
import json
import os
from pathlib import Path, PurePosixPath
import re
import subprocess
import sys
import unicodedata


TIERS = ("lite", "standard", "enterprise")
DOC_KINDS = (
    "requirements", "nfr", "design", "data", "api", "adr",
    "threatModel", "observability", "systemTest", "performanceTest",
    "cutover", "runbook", "tasks",
)
TIER_REQUIRED_DOCS = {
    "lite": ("requirements", "design", "tasks"),
    "standard": ("requirements", "nfr", "design", "tasks"),
    "enterprise": (
        "requirements", "nfr", "design", "data", "adr",
        "threatModel", "observability", "tasks", "systemTest", "runbook",
    ),
}

FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")
# 長い空白行でもバックトラックしない O(n) 見出しパターン
HEADING = re.compile(r"^(#{1,6})[ \t]+(.*)$")
NUMBERING = re.compile(r"^[0-9]+(?:\.[0-9]+)*[.．、]?[ \t]*")
SEPARATOR_CELL = re.compile(r"^:?-+:?$")
# 直前の連続バックスラッシュが偶数個の `|` のみをセル区切りとする
CELL_DELIMITER = re.compile(r"(?<!\\)(?:\\\\)*\|")

STD_PREFIXES = (
    "REQ", "CMP", "FLW", "TBL", "STM", "API",
    "SIG", "AL", "SLO", "TR", "TT", "ENV", "DAT", "CR", "RSK",
    "SC", "PC", "OB",
)
GLOBAL_ID_RE = re.compile(
    r"(?<![A-Za-z0-9_-])("
    r"AC-[0-9]{3}-[0-9]{2}"
    r"|NFR-[A-Z]{3}-[0-9]{3}"
    r"|ADR-[0-9]{4}"
    r"|(?:" + "|".join(STD_PREFIXES) + r")-[0-9]{3}"
    r")(?![A-Za-z0-9_-])"
)
# cutover-plan の時点表記「T-30分」「T-14日」「T-2時間」を脅威 ID「T-30」と誤認しないよう直後の時間単位を除外
THREAT_ALL_RE = re.compile(
    r"(?<![A-Za-z0-9_-])([ABFTM]-[0-9]{2,3})(?![A-Za-z0-9_-]|[ \t]*(?:日|時間|分|秒|週))"
)
THREAT_MITIGATION_RE = re.compile(r"(?<![A-Za-z0-9_-])(M-[0-9]{2,3})(?![A-Za-z0-9_-])")
CODE_TAG_RE = re.compile(
    r"(?<![A-Za-z0-9_-])(REQ-[0-9]{3}|AC-[0-9]{3}-[0-9]{2}|API-[0-9]{3}|TBL-[0-9]{3})(?![A-Za-z0-9_-])"
)

NON_RANGE_UNIT_AHEAD = r"(?![A-Za-z0-9_-]|[ \t]*(?:件|個|回|人|名|台|行|列|章|節|ページ|日|時間|分|秒|ミリ秒|ms|%|％|円|倍|番))"
RANGE_RE = re.compile(
    r"(?<![A-Za-z0-9_-])(?P<prefix>NFR-[A-Z]{3}|ADR|" + "|".join(STD_PREFIXES) + r")-(?P<first>[0-9]{3,4})"
    r"[ \t]*(?P<sep>から|[~〜‐‑–—-])[ \t]*(?:(?P<p2>NFR-[A-Z]{3}|ADR|" + "|".join(STD_PREFIXES) + r")-)?(?P<last>[0-9]{3,4})"
    + NON_RANGE_UNIT_AHEAD
)
AC_RANGE_RE = re.compile(
    r"(?<![A-Za-z0-9_-])AC-(?P<req1>[0-9]{3})-(?P<first>[0-9]{2})"
    r"[ \t]*(?:から|[~〜‐‑–—-])[ \t]*(?:AC-(?P<req2>[0-9]{3})-)?(?P<last>[0-9]{2})"
    + NON_RANGE_UNIT_AHEAD
)

UNRESOLVED_INLINE = re.compile(r"未確認[ \u3000]*[(（](Q-[0-9]{3})[)）]")
QUESTION_OR_BLOCKER_ID = re.compile(r"([QB])-[0-9]{3}")
LOCAL_TABLE_ID = re.compile(r"(?:[QBR]|RSK)-[0-9]{3}")
CLOSED_STATES = ("解決済み", "解消済み", "確認済み", "完了", "受容", "なし")
INACTIVE_STATUSES = ("廃止", "却下", "置き換え済み")
UNDECIDED_REASON_RE = re.compile(
    r"^(?:該当なし|なし|無し|未定|未設定|未記入|未確認|調整中|検討中|確認中|保留|TBD|TODO|N/A|[-ー—–―?.・]+)$",
    re.IGNORECASE,
)

AUTO_VERIFY_RE = re.compile(r"自動テスト|単体テスト|統合テスト|結合テスト|E2E", re.IGNORECASE)
MANUAL_VERIFY_RE = re.compile(r"手動確認|手動|目視確認|負荷試験")

DEFAULT_SOURCE_GLOBS = ("src/**", "app/**", "lib/**", "cmd/**", "internal/**", "pkg/**")
DEFAULT_TEST_GLOBS = ("tests/**", "test/**", "**/*_test.*", "**/*.test.*", "**/*.spec.*")
NON_TEST_DATA_EXTS = {
    ".json", ".md", ".txt", ".yaml", ".yml", ".csv", ".tsv",
    ".toml", ".ini", ".cfg", ".lock", ".snap", ".png", ".jpg", ".svg",
}
IGNORED_DIRS = {".git", "node_modules", "__pycache__", ".venv", "venv", ".pytest_cache", "dist", "build"}
DEFAULT_BASE_CANDIDATES = ("origin/main", "origin/master", "main", "master")

Definition = namedtuple("Definition", "id kind doc_path line status meta")
Metric = namedtuple("Metric", "axis agg value bound strict raw")
Table = namedtuple("Table", "line section header rows")


def clean_heading_text(raw):
    s = raw.rstrip(" \t")
    idx = len(s)
    while idx > 0 and s[idx - 1] == "#":
        idx -= 1
    if idx == 0:
        return ""
    if idx < len(s) and s[idx - 1] in (" ", "\t"):
        s = s[:idx].rstrip(" \t")
    return s


def normalized(value):
    text = re.sub(r"(?i)<br[ \t]*/?>", "、", html.unescape(value))
    text = unicodedata.normalize("NFKC", text).replace("**", "").replace("`", "")
    return re.sub(r"[ \t]+", " ", text).strip()


def cells(row):
    """表の行をセル一覧に分割する。`\\|` はリテラル `|`、`\\\\|` は `\\` + 区切りとして扱う。"""
    s = row.strip()
    if s.startswith("|"):
        s = s[1:]
    if s.endswith("|"):
        bs = len(s) - 1 - len(s[:-1].rstrip("\\"))
        if bs % 2 == 0:
            s = s[:-1]
    parts = []
    start = 0
    for m in CELL_DELIMITER.finditer(s):
        bar_pos = m.end() - 1
        parts.append(s[start:bar_pos])
        start = m.end()
    parts.append(s[start:])
    return [re.sub(r"\\([\\|])", r"\1", c.strip()) for c in parts]


def expand_ids_with_errors(text, include_all_threat=False, include_mitigation=False, defined_threats=(), local_ids=()):
    """文中の全域 ID と範囲表記を展開し、(ID一覧, 範囲エラー一覧) を返す。"""
    norm = unicodedata.normalize("NFKC", text)
    found = list(GLOBAL_ID_RE.findall(norm))
    errors = []

    if include_all_threat:
        for tid in THREAT_ALL_RE.findall(norm):
            if tid not in local_ids:
                found.append(tid)
    elif include_mitigation:
        for mid in THREAT_MITIGATION_RE.findall(norm):
            if mid not in local_ids:
                found.append(mid)
        if defined_threats:
            for tid in THREAT_ALL_RE.findall(norm):
                if tid in defined_threats and tid not in local_ids:
                    found.append(tid)

    for m in AC_RANGE_RE.finditer(norm):
        req1 = m.group("req1")
        req2 = m.group("req2") or req1
        first_s, last_s = m.group("first"), m.group("last")
        first, last = int(first_s), int(last_s)
        if req1 != req2:
            errors.append(f"AC の範囲表記「{m.group(0)}」は親要件番号が一致していません")
        elif first > last:
            errors.append(f"範囲表記「{m.group(0)}」の開始番号が終了番号より大きくなっています")
        else:
            for num in range(first, last + 1):
                found.append(f"AC-{req1}-{num:02d}")

    for m in RANGE_RE.finditer(norm):
        prefix = m.group("prefix")
        p2 = m.group("p2")
        if p2 and p2 != prefix:
            continue
        # ハイフン単体区切り「AC-001-01」を REQ 等と誤認しないよう保護
        if m.group("sep") == "-" and not p2 and prefix == "AC":
            continue
        first_s, last_s = m.group("first"), m.group("last")
        if len(first_s) != len(last_s):
            if p2 == prefix:
                errors.append(f"範囲表記「{m.group(0)}」の桁数が一致していません")
            continue
        first, last = int(first_s), int(last_s)
        if first > last:
            errors.append(f"範囲表記「{m.group(0)}」の開始番号が終了番号より大きくなっています")
        elif (last - first) > 200:
            errors.append(f"範囲表記「{m.group(0)}」の展開件数が 200 件を超えています")
        else:
            width = len(first_s)
            for num in range(first, last + 1):
                found.append(f"{prefix}-{num:0{width}d}")

    return list(dict.fromkeys(found)), errors


def expand_ids(text, include_all_threat=False, include_mitigation=False, defined_threats=(), local_ids=()):
    ids, _ = expand_ids_with_errors(
        text,
        include_all_threat=include_all_threat,
        include_mitigation=include_mitigation,
        defined_threats=defined_threats,
        local_ids=local_ids,
    )
    return ids


def _strip_dot_slash(path_str):
    s = path_str.strip()
    while s.startswith("./"):
        s = s[2:]
    return s.rstrip("/")


@functools.lru_cache(maxsize=8192)
def _match_parts(parts_p, parts_r):
    pi, ri = 0, 0
    np, nr = len(parts_p), len(parts_r)
    while pi < np:
        tok = parts_p[pi]
        if tok == "**":
            while pi + 1 < np and parts_p[pi + 1] == "**":
                pi += 1
            if pi + 1 == np:
                return True
            for k in range(ri, nr + 1):
                if _match_parts(parts_p[pi + 1:], parts_r[k:]):
                    return True
            return False
        if ri >= nr or not fnmatch.fnmatchcase(parts_r[ri], tok):
            return False
        pi += 1
        ri += 1
    return ri == nr


def match_glob(rel_posix, pattern):
    """`**` を任意位置・複数個で扱えるメモ化済み POSIX 相対パス glob マッチ。"""
    pat = _strip_dot_slash(pattern)
    rel = _strip_dot_slash(rel_posix)
    if not pat or not rel:
        return pat == rel
    return _match_parts(tuple(pat.split("/")), tuple(rel.split("/")))


def is_manual_only_verify(text):
    norm = normalized(text)
    if not norm:
        return False
    return bool(MANUAL_VERIFY_RE.search(norm)) and not bool(AUTO_VERIFY_RE.search(norm))


# ---- 数値指標の抽出と比較 ----

TIME_UNITS = {
    "ミリ秒": Decimal("0.001"),
    "ms": Decimal("0.001"),
    "秒": Decimal("1"),
    "分": Decimal("60"),
    "時間": Decimal("3600"),
}

NUM_TOKEN = r"(?<![0-9,])(?:[0-9]{1,3}(?:,[0-9]{3})+|[0-9]+)(?:\.[0-9]+)?(?![0-9])"
CLAUSE_SPLIT_RE = re.compile(r"[。、，；;\n/／]+")

TIME_BOUND_RE = re.compile(
    rf"(?P<val>{NUM_TOKEN})[ \t]*(?P<unit>ミリ秒|ms|秒|分|時間)[ \t]*(?P<dir>以内|以下|未満)"
)
PCT_PREFIX_RE = re.compile(
    r"(?:(?P<pct>99\.9|99|95|90|50)(?:\.0+)?[ \t]*(?:パーセンタイル|%タイル)|(?<![A-Za-z])p(?P<pnum>99\.9|99|95|90|50)(?![0-9]))",
    re.IGNORECASE,
)
AGG_PREFIX_RE = re.compile(r"(?P<agg>平均|中央値|最大)")

SLI_LATENCY_RE = re.compile(rf"(?P<val>{NUM_TOKEN})[ \t]*(?P<unit>ミリ秒|ms|秒)[ \t]*(?:以内|以下|未満)に完了")
PCT_TARGET_RE = re.compile(rf"(?P<val>{NUM_TOKEN})[ \t]*%[ \t]*(?P<dir>以上|超|以下|以内|未満)")
AVAIL_RE = re.compile(rf"稼働率[^。、,\n]{{0,16}}?(?P<val>{NUM_TOKEN})[ \t]*%[ \t]*(?P<dir>以上|超)")
ERROR_RATE_RE = re.compile(
    rf"(?:エラー率|5xx[^。、,\n]{{0,10}}?率)[^。、,\n]{{0,16}}?(?P<val>{NUM_TOKEN})[ \t]*%[ \t]*(?P<dir>未満|以下|以内)"
)
THROUGHPUT_RPS_RE = re.compile(
    rf"(?P<val>{NUM_TOKEN})[ \t]*(?:リクエスト/秒|req/s|rps|RPS)[ \t]*(?P<dir>以上|超)"
)
THROUGHPUT_HOURLY_RE = re.compile(
    rf"1[ \t]*時間に[ \t]*(?P<val>{NUM_TOKEN})[ \t]*リクエスト"
)
RTO_RE = re.compile(rf"RTO[ \t:：]*(?P<val>{NUM_TOKEN})[ \t]*(?P<unit>秒|分|時間)[ \t]*(?P<dir>以内|以下|未満)")
RPO_RE = re.compile(rf"RPO[ \t:：]*(?P<val>{NUM_TOKEN})[ \t]*(?P<unit>秒|分|時間)[ \t]*(?P<dir>以内|以下|未満)?")
MIG_WINDOW_RE = re.compile(
    rf"(?:切り替え(?:の作業)?|停止(?:時間|の枠)?|計画停止)[^。、,\n]{{0,16}}?(?P<val>{NUM_TOKEN})[ \t]*(?P<unit>分|時間)[ \t]*(?P<dir>以内|以下|未満)"
)
ROLLBACK_WINDOW_RE = re.compile(
    rf"切り戻し[^。、,\n]{{0,16}}?(?P<val>{NUM_TOKEN})[ \t]*(?P<unit>分|時間)[ \t]*(?P<dir>以内|以下|未満)"
)

KNOWN_PERCENTILES = {
    Decimal("50"): "p50",
    Decimal("90"): "p90",
    Decimal("95"): "p95",
    Decimal("99"): "p99",
    Decimal("99.9"): "p99.9",
}


def _dec(raw):
    clean = raw.replace(",", "")
    if len(clean.replace(".", "")) > 18:
        return None
    try:
        return Decimal(clean)
    except InvalidOperation:
        return None


def extract_metrics(text, sli_text="", category_hint=""):
    """セルや文から Metric(axis, agg, value, bound, strict, raw) の一覧を抽出する。"""
    norm = normalized(text)
    sli_norm = normalized(sli_text) if sli_text else ""
    metrics = []

    for m in RTO_RE.finditer(norm):
        v = _dec(m.group("val"))
        if v is not None:
            strict = m.group("dir") == "未満"
            metrics.append(Metric("rto_sec", "max", v * TIME_UNITS[m.group("unit")], "upper", strict, m.group(0)))
    for m in RPO_RE.finditer(norm):
        v = _dec(m.group("val"))
        if v is not None:
            strict = (m.group("dir") or "") == "未満"
            metrics.append(Metric("rpo_sec", "max", v * TIME_UNITS[m.group("unit")], "upper", strict, m.group(0)))

    for m in AVAIL_RE.finditer(norm):
        v = _dec(m.group("val"))
        if v is not None:
            strict = m.group("dir") == "超"
            metrics.append(Metric("availability_pct", "ratio", v, "lower", strict, m.group(0)))

    for m in ERROR_RATE_RE.finditer(norm):
        v = _dec(m.group("val"))
        if v is not None:
            strict = m.group("dir") == "未満"
            metrics.append(Metric("error_rate_pct", "ratio", v, "upper", strict, m.group(0)))

    # SLO 表のように SLI 列と目標値列に分かれている形
    if sli_norm:
        sli_lat = SLI_LATENCY_RE.search(sli_norm)
        pct_m = PCT_TARGET_RE.search(norm)
        if sli_lat and pct_m and pct_m.group("dir") in ("以上", "超"):
            pct_dec = _dec(pct_m.group("val"))
            v = _dec(sli_lat.group("val"))
            agg = KNOWN_PERCENTILES.get(pct_dec) if pct_dec is not None else None
            if v is not None and agg:
                sec = v * TIME_UNITS[sli_lat.group("unit")]
                metrics.append(Metric("latency_sec", agg, sec, "upper", False, f"{sli_lat.group(0)} ({pct_m.group(0)})"))
        elif pct_m and pct_m.group("dir") in ("以上", "超") and not sli_lat:
            # 「正常に応答した件数 ÷ 全応答件数」「成功率」など比率型の可用性・成功率 SLI 全般に対応
            if any(k in sli_norm for k in ("÷", "/", "率", "割合", "成功", "正常", "5xx")):
                v = _dec(pct_m.group("val"))
                if v is not None:
                    metrics.append(
                        Metric("availability_pct", "ratio", v, "lower", pct_m.group("dir") == "超", pct_m.group(0))
                    )

    for m in MIG_WINDOW_RE.finditer(norm):
        v = _dec(m.group("val"))
        if v is not None:
            strict = m.group("dir") == "未満"
            metrics.append(Metric("migration_sec", "max", v * TIME_UNITS[m.group("unit")], "upper", strict, m.group(0)))
    for m in ROLLBACK_WINDOW_RE.finditer(norm):
        v = _dec(m.group("val"))
        if v is not None:
            strict = m.group("dir") == "未満"
            metrics.append(Metric("rollback_sec", "max", v * TIME_UNITS[m.group("unit")], "upper", strict, m.group(0)))

    # 句単位で時間上限を先に探し、同じ句の直前部分からパーセンタイルや平均を取得する
    cleaned_for_lat = RTO_RE.sub("", RPO_RE.sub("", MIG_WINDOW_RE.sub("", ROLLBACK_WINDOW_RE.sub("", norm))))
    for clause in CLAUSE_SPLIT_RE.split(cleaned_for_lat):
        prev_end = 0
        for m in TIME_BOUND_RE.finditer(clause):
            v = _dec(m.group("val"))
            if v is None:
                prev_end = m.end()
                continue
            prefix_seg = clause[prev_end:m.start()]
            prev_end = m.end()
            pm = list(PCT_PREFIX_RE.finditer(prefix_seg))
            am = list(AGG_PREFIX_RE.finditer(prefix_seg))
            if pm:
                p_str = pm[-1].group("pct") or pm[-1].group("pnum")
                agg = KNOWN_PERCENTILES.get(_dec(p_str), f"p{p_str}")
            elif am:
                agg = {"平均": "avg", "中央値": "p50", "最大": "max"}[am[-1].group("agg")]
            else:
                agg = "plain"
            if category_hint == "MIG" and agg == "plain":
                continue
            sec = v * TIME_UNITS[m.group("unit")]
            strict = m.group("dir") == "未満"
            raw_disp = (prefix_seg.strip() + " " + m.group(0).strip()).strip()
            metrics.append(Metric("latency_sec", agg, sec, "upper", strict, raw_disp))

    for m in THROUGHPUT_RPS_RE.finditer(norm):
        v = _dec(m.group("val"))
        if v is not None:
            strict = m.group("dir") == "超"
            metrics.append(Metric("throughput_rps", "rate", v, "lower", strict, m.group(0)))
    for m in THROUGHPUT_HOURLY_RE.finditer(norm):
        v = _dec(m.group("val"))
        if v is not None:
            rps = (v / Decimal("3600")).quantize(Decimal("0.01"))
            metrics.append(Metric("throughput_rps", "rate", rps, "lower", False, m.group(0)))

    return metrics


def is_metric_looser(um, dm):
    """下流指標 dm が上流指標 um より緩い (違反) かどうかを判定する。"""
    if um.bound == "upper":
        if dm.value > um.value:
            return True
        if dm.value == um.value and um.strict and not dm.strict:
            return True
    elif um.bound == "lower":
        if dm.value < um.value:
            return True
        if dm.value == um.value and um.strict and not dm.strict:
            return True
    return False


# ---- Markdown 文書パーサー ----

class ParsedDoc:
    def __init__(self, path, rel_path, forced_kind=None):
        self.path = path
        self.rel = rel_path
        self.lines = path.read_text(encoding="utf-8-sig").split("\n")
        self.in_code = []
        self.headings = []        # (line_idx, level, clean_title, raw_title)
        self.tables = []          # [Table(line, section_H2, header, [(line_idx, values)])]
        self.malformed_tables = []  # [(line_idx, message)]
        self.metadata = {}        # {項目: (line_idx, 内容)}
        self.local_ids = set()    # 文書ローカル ID (Q-001, R-001, B-001 等)
        self._scan()
        self.detected_kind = self._detect_kind()
        self.kind = forced_kind or self.detected_kind

    def _scan(self):
        fence = None
        current_h2 = ""
        rows = []
        table_h2 = ""
        for i, line in enumerate(self.lines):
            m = FENCE.match(line)
            if fence is None:
                if m:
                    if rows:
                        self._flush_table(rows, table_h2)
                        rows = []
                    fence = m.group(1)
                    self.in_code.append(True)
                    continue
                self.in_code.append(False)
                h = HEADING.match(line)
                if h:
                    if rows:
                        self._flush_table(rows, table_h2)
                        rows = []
                    raw_t = normalized(clean_heading_text(h.group(2)))
                    clean_t = NUMBERING.sub("", raw_t).strip()
                    lv = len(h.group(1))
                    if lv == 2:
                        current_h2 = clean_t
                    self.headings.append((i, lv, clean_t, raw_t))
                    continue
                if line.strip().startswith("|"):
                    if not rows:
                        table_h2 = current_h2
                    rows.append((i, cells(line)))
                elif rows:
                    self._flush_table(rows, table_h2)
                    rows = []
            else:
                self.in_code.append(True)
                if m and m.group(1)[0] == fence[0] and len(m.group(1)) >= len(fence) and not m.group(2).strip():
                    fence = None
        if rows:
            self._flush_table(rows, table_h2)

        first_h2 = next((i for i, lv, _, _ in self.headings if lv == 2), len(self.lines))
        for t in self.tables:
            if t.line < first_h2 and {"項目", "内容"} <= set(t.header):
                for row_line, vals in t.rows:
                    d = dict(zip(t.header, vals))
                    if d.get("項目"):
                        self.metadata[d["項目"]] = (row_line, d.get("内容", ""))

    def _flush_table(self, rows, section_h2):
        if len(rows) < 2 or not all(SEPARATOR_CELL.match(c) for c in rows[1][1]):
            return
        if len(rows[1][1]) != len(rows[0][1]):
            self.malformed_tables.append(
                (rows[1][0], f"表の区切り行の列数 ({len(rows[1][1])}) が見出しの列数 ({len(rows[0][1])}) と一致していません")
            )
            return
        header = [re.sub(r"\s", "", normalized(c)) for c in rows[0][1]]
        body = [(idx, [normalized(c) for c in vals]) for idx, vals in rows[2:]]
        self.tables.append(Table(rows[0][0], section_h2, header, body))

    def _detect_kind(self):
        h1 = next((raw for _, lv, _, raw in self.headings if lv == 1), "")
        h2s = {title for _, lv, title, _ in self.headings if lv == 2}
        if re.match(r"ADR-[0-9]{4}[:：]", h1):
            return "adr"
        if "機能要件一覧" in h2s and "受け入れ条件" in h2s:
            return "requirements"
        if {"可用性", "性能・拡張性"} <= h2s:
            return "nfr"
        if "エンティティ・テーブル一覧" in h2s and "テーブル詳細定義" in h2s:
            return "data"
        if "コンポーネント構成" in h2s or "コンポーネントと責務境界" in h2s:
            return "design"
        if "エンドポイント一覧" in h2s and "リクエスト/レスポンス定義" in h2s:
            return "api"
        if "保護資産" in h2s and "脅威一覧" in h2s:
            return "threatModel"
        if "監視シグナル" in h2s and "SLOとエラーバジェット" in h2s:
            return "observability"
        if "テスト範囲" in h2s and "入退場基準" in h2s:
            return "systemTest"
        if "負荷モデル" in h2s and "合格基準" in h2s:
            return "performanceTest"
        if "Go/No-Go 判定基準" in h2s and "切り戻し手順" in h2s:
            return "cutover"
        if "監視ポイント" in h2s and "初動対応" in h2s and "復旧手順" in h2s:
            return "runbook"
        if "タスク一覧" in h2s and "タスク詳細と完了条件" in h2s:
            return "tasks"
        return None


def validate_manifest_schema(manifest):
    """sdd.json の型を厳密に検査し、不正なら ValueError を送出する。"""
    if "tier" in manifest and manifest["tier"] is not None:
        if manifest["tier"] not in TIERS:
            raise ValueError(f"sdd.json の tier が不正です: {manifest['tier']!r}")
    specs = manifest.get("specs")
    if specs is not None:
        if not isinstance(specs, dict):
            raise ValueError("sdd.json の specs がオブジェクトではありません")
        for key, val in specs.items():
            if val is None:
                continue
            if key == "adrDir":
                if not isinstance(val, str):
                    raise ValueError("sdd.json の specs.adrDir が文字列ではありません")
            elif isinstance(val, str):
                continue
            elif isinstance(val, list) and all(isinstance(x, str) and x.strip() for x in val):
                continue
            else:
                raise ValueError(f"sdd.json の specs.{key} は文字列または空でない文字列の配列にしてください")

    if "activeTasks" in manifest and manifest["activeTasks"] is not None:
        at = manifest["activeTasks"]
        if not (isinstance(at, str) or (isinstance(at, list) and all(isinstance(x, str) and x.strip() for x in at))):
            raise ValueError("sdd.json の activeTasks は文字列または空でない文字列の配列にしてください")

    cs = manifest.get("codeSync")
    if cs is not None:
        if not isinstance(cs, dict):
            raise ValueError("sdd.json の codeSync がオブジェクトではありません")
        for gkey in ("sourceGlobs", "testGlobs"):
            if gkey in cs and cs[gkey] is not None:
                gv = cs[gkey]
                if not (isinstance(gv, list) and all(isinstance(x, str) and x.strip() for x in gv)):
                    raise ValueError(f"sdd.json の codeSync.{gkey} は文字列の配列にしてください")
        if "generalCodeSeverity" in cs and cs["generalCodeSeverity"] not in ("warn", "error"):
            raise ValueError("sdd.json の codeSync.generalCodeSeverity は 'warn' または 'error' にしてください")
        if "contractBoundaries" in cs and cs["contractBoundaries"] is not None:
            cb = cs["contractBoundaries"]
            if not isinstance(cb, list):
                raise ValueError("sdd.json の codeSync.contractBoundaries は配列にしてください")
            for item in cb:
                if not isinstance(item, dict):
                    raise ValueError("sdd.json の contractBoundaries の要素がオブジェクトではありません")
                if not isinstance(item.get("codeGlob"), str) or not item["codeGlob"].strip():
                    raise ValueError("sdd.json の contractBoundaries.codeGlob は空でない文字列にしてください")
                rs = item.get("requiredSpecs")
                if not (isinstance(rs, str) or (isinstance(rs, list) and rs and all(isinstance(x, str) and x.strip() for x in rs))):
                    raise ValueError("sdd.json の contractBoundaries.requiredSpecs は文字列または文字列の配列にしてください")
                if "severity" in item and item["severity"] not in ("warn", "error"):
                    raise ValueError("sdd.json の contractBoundaries.severity は 'warn' または 'error' にしてください")


class SddChecker:
    def __init__(
        self,
        project_root,
        tier="auto",
        manifest=None,
        manifest_dir=None,
        release=False,
        allow_spec_unchanged=False,
        code_all=False,
        staged=False,
    ):
        self.project_root = project_root.resolve()
        self.tier = tier
        self.manifest = manifest or {}
        self.manifest_dir = manifest_dir.resolve() if manifest_dir else self.project_root
        self.release = release
        self.allow_spec_unchanged = allow_spec_unchanged
        self.code_all = code_all
        self.staged = staged
        self.has_manifest = bool(manifest)
        self.explicit_empty_active_tasks = (
            isinstance(manifest, dict)
            and "activeTasks" in manifest
            and manifest["activeTasks"] == []
        )
        self.docs = []
        self.defs = {}           # id -> Definition
        self.def_lines = set()   # (doc.rel, line_idx, id)
        self.detail_heading_lines = set()  # (doc.rel, line_idx, id)
        self.task_defs = {}      # (doc.rel, task_id) -> Definition
        self.problems = []       # (rel, line_or_None, msg)
        self.warnings = []       # (rel, line_or_None, msg)
        self.unresolved = []     # (rel, line_or_None, msg)
        self.has_threat_model = False
        self.defined_threat_ids = frozenset()

    def ng(self, rel, line, msg):
        self.problems.append((rel, line, msg))

    def warn(self, rel, line, msg):
        self.warnings.append((rel, line, msg))

    def open_item(self, rel, line, msg):
        self.unresolved.append((rel, line, msg))

    def rel_of(self, path):
        try:
            return path.resolve().relative_to(self.project_root).as_posix()
        except ValueError:
            return path.as_posix()

    def load_from_manifest(self, manifest_path):
        validate_manifest_schema(self.manifest)
        base = manifest_path.resolve().parent
        self.manifest_dir = base
        specs = self.manifest.get("specs") or {}
        for kind in DOC_KINDS:
            if kind == "tasks":
                continue
            entries = specs.get(kind) or []
            if isinstance(entries, str):
                entries = [entries]
            for rel in entries:
                p = self._resolve_doc_path(base, rel)
                if not p.is_file():
                    self.ng(self.rel_of(manifest_path), None, f"sdd.json の {kind} に指定されたファイルがありません: {rel}")
                    continue
                doc = ParsedDoc(p, self.rel_of(p), forced_kind=kind)
                if doc.detected_kind != kind:
                    self.ng(
                        doc.rel, None,
                        f"sdd.json の {kind} に指定されていますが、{kind} 仕様書の必須見出し構成が見つかりません",
                    )
                self.docs.append(doc)

        adr_dir = specs.get("adrDir")
        if isinstance(adr_dir, str) and adr_dir.strip():
            d = self._resolve_doc_path(base, adr_dir)
            if d.is_dir():
                for p in sorted(d.glob("*.md")):
                    if re.match(r"[0-9]{4}-", p.name):
                        doc = ParsedDoc(p, self.rel_of(p), forced_kind="adr")
                        if doc.detected_kind != "adr":
                            self.ng(doc.rel, None, "ADR の題 (# ADR-NNNN: ...) が見つかりません")
                        self.docs.append(doc)
            else:
                self.ng(self.rel_of(manifest_path), None, f"sdd.json の adrDir が見つかりません: {adr_dir}")

        active_tasks = self.manifest.get("activeTasks") or []
        if isinstance(active_tasks, str):
            active_tasks = [active_tasks]
        for rel in active_tasks:
            p = self._resolve_doc_path(base, rel)
            if not p.is_file():
                self.ng(self.rel_of(manifest_path), None, f"sdd.json の activeTasks に指定されたファイルがありません: {rel}")
                continue
            doc = ParsedDoc(p, self.rel_of(p), forced_kind="tasks")
            if doc.detected_kind != "tasks":
                self.ng(doc.rel, None, "sdd.json の activeTasks に指定されていますが、タスク計画書の必須見出し構成が見つかりません")
            self.docs.append(doc)

    def _resolve_doc_path(self, manifest_dir, raw_rel):
        cand_root = (self.project_root / raw_rel).resolve()
        if cand_root.exists():
            return cand_root
        cand_local = (manifest_dir / raw_rel).resolve()
        if cand_local.exists():
            return cand_local
        # 存在しないか glob の場合でも、manifest_dir 配下に対応する親があればそちらを優先
        if manifest_dir != self.project_root and not raw_rel.startswith("docs/"):
            cand_parent = (manifest_dir / raw_rel.split("*")[0]).parent
            if cand_parent.exists():
                return (manifest_dir / raw_rel).resolve()
        return cand_root

    def _normalize_spec_pattern(self, raw_spec):
        """contractBoundaries.requiredSpecs のパスを project_root 基準の POSIX パスへ正規化する。"""
        if "*" in raw_spec or "?" in raw_spec:
            patterns = [_strip_dot_slash(raw_spec)]
            if self.manifest_dir != self.project_root:
                try:
                    mdir_rel = self.manifest_dir.relative_to(self.project_root).as_posix()
                    patterns.append(f"{mdir_rel}/{_strip_dot_slash(raw_spec)}")
                except ValueError:
                    pass
            return patterns
        resolved = self._resolve_doc_path(self.manifest_dir, raw_spec)
        return [self.rel_of(resolved)]

    def load_from_directory(self, docs_dir):
        for root, dirs, files in os.walk(docs_dir):
            dirs[:] = sorted(d for d in dirs if d not in IGNORED_DIRS and d != "archive")
            for fname in sorted(files):
                if not fname.endswith(".md") or fname.upper() in ("README.MD", "INDEX.MD"):
                    continue
                p = Path(root) / fname
                doc = ParsedDoc(p, self.rel_of(p))
                if doc.kind:
                    self.docs.append(doc)

    def resolve_tier(self):
        if self.tier != "auto":
            return self.tier
        m_tier = self.manifest.get("tier")
        if m_tier in TIERS:
            self.tier = m_tier
            return self.tier
        # マニフェスト無しの自動判定では、上位ティアの必須文書が一式揃っているときだけ昇格する
        kinds = {d.kind for d in self.docs if d.kind}
        ent_req = set(TIER_REQUIRED_DOCS["enterprise"]) - {"tasks"}
        std_req = set(TIER_REQUIRED_DOCS["standard"]) - {"tasks"}
        if ent_req <= kinds:
            self.tier = "enterprise"
        elif std_req <= kinds:
            self.tier = "standard"
        else:
            self.tier = "lite"
        return self.tier

    # ---- Layer 1: ID 収集と参照実在・失効チェック ----

    def register_def(self, id_val, kind, doc, line, status="有効", meta=None):
        if not id_val:
            return
        self.def_lines.add((doc.rel, line, id_val))
        if id_val in self.defs:
            prev = self.defs[id_val]
            self.ng(doc.rel, line, f"ID「{id_val}」が {prev.doc_path}:{prev.line + 1}行目 と重複して定義されています")
            return
        self.defs[id_val] = Definition(id_val, kind, doc.rel, line, status, meta or {})

    def collect_definitions(self):
        self.has_threat_model = any(d.kind == "threatModel" for d in self.docs)
        for doc in self.docs:
            for line_idx, msg in doc.malformed_tables:
                self.ng(doc.rel, line_idx, msg)
            if doc.kind == "requirements":
                self._collect_requirements(doc)
            elif doc.kind == "nfr":
                self._collect_nfr(doc)
            elif doc.kind == "adr":
                self._collect_adr(doc)
            elif doc.kind == "design":
                self._collect_design(doc)
            elif doc.kind == "data":
                self._collect_data(doc)
            elif doc.kind == "api":
                self._collect_api(doc)
            elif doc.kind == "threatModel":
                self._collect_threat_model(doc)
            elif doc.kind == "observability":
                self._collect_observability(doc)
            elif doc.kind == "systemTest":
                self._collect_system_test(doc)
            elif doc.kind == "performanceTest":
                self._collect_performance_test(doc)
            elif doc.kind == "tasks":
                self._collect_tasks(doc)
            self._collect_detail_headings(doc)
            self._collect_open_questions(doc)
        self.defined_threat_ids = frozenset(
            k for k, d in self.defs.items() if d.kind in ("A", "B", "F", "T", "M")
        )

    def _collect_detail_headings(self, doc):
        for line_idx, lv, clean_t, _ in doc.headings:
            if lv >= 3:
                m = re.match(r"(API-[0-9]{3}|TBL-[0-9]{3}|TASK-[0-9]{3})(?![A-Za-z0-9_-])", clean_t)
                if m:
                    self.detail_heading_lines.add((doc.rel, line_idx, m.group(1)))

    def _collect_requirements(self, doc):
        for t in doc.tables:
            if "要件ID" in t.header and "要件" in t.header:
                for line, vals in t.rows:
                    row = dict(zip(t.header, vals))
                    rid = row.get("要件ID", "")
                    if re.fullmatch(r"REQ-[0-9]{3}", rid):
                        st = row.get("状態", "有効") or "有効"
                        self.register_def(rid, "REQ", doc, line, status=st, meta=row)
            elif "条件ID" in t.header and "対象要件ID" in t.header:
                for line, vals in t.rows:
                    row = dict(zip(t.header, vals))
                    acid = row.get("条件ID", "")
                    if re.fullmatch(r"AC-[0-9]{3}-[0-9]{2}", acid):
                        parent = row.get("対象要件ID", "")
                        parent_def = self.defs.get(parent)
                        st = parent_def.status if parent_def else "有効"
                        self.register_def(acid, "AC", doc, line, status=st, meta=row)

    def _collect_nfr(self, doc):
        for t in doc.tables:
            if "要件ID" in t.header and "目標値" in t.header:
                for line, vals in t.rows:
                    row = dict(zip(t.header, vals))
                    nid = row.get("要件ID", "")
                    m = re.fullmatch(r"NFR-([A-Z]{3})-[0-9]{3}", nid)
                    if m:
                        cat = m.group(1)
                        metrics = extract_metrics(
                            row.get("目標値", "") + "、" + row.get("測定条件", ""),
                            category_hint=cat,
                        )
                        meta = dict(row)
                        meta["_metrics"] = metrics
                        self.register_def(nid, "NFR", doc, line, status="有効", meta=meta)

    def _collect_adr(self, doc):
        h1_idx, h1_raw = next(((i, raw) for i, lv, _, raw in doc.headings if lv == 1), (0, ""))
        m = re.match(r"(ADR-[0-9]{4})[:：]", h1_raw)
        if not m:
            return
        aid = m.group(1)
        status = None
        supersedes_ids = set()
        first_h2 = next((i for i, lv, _, _ in doc.headings if lv == 2), len(doc.lines))
        for i in range(h1_idx + 1, first_h2):
            if doc.in_code[i]:
                continue
            line = normalized(doc.lines[i])
            sm = re.match(r"[-*][ \t]*ステータス[ \t]*[:：][ \t]*(.+)", line)
            if sm:
                if status is not None:
                    self.ng(doc.rel, i, f"{aid} に「ステータス」が複数回書かれています")
                status = sm.group(1).strip()
            sup_m = re.match(r"[-*][ \t]*置き換える[ \t]*ADR[ \t]*[:：][ \t]*(.+)", line)
            if sup_m:
                supersedes_ids.update(re.findall(r"ADR-[0-9]{4}", sup_m.group(1)))
            if re.match(r"[-*][ \t]*未確認[ \t]*[:：]", line):
                self.open_item(doc.rel, i, f"{aid} に未確認の判断項目があります")
        if status is None:
            self.ng(doc.rel, h1_idx, f"{aid} に「- ステータス:」の記載がありません")
            status = "提案"
        for i in range(first_h2, len(doc.lines)):
            if not doc.in_code[i]:
                line = normalized(doc.lines[i])
                if re.match(r"[-*][ \t]*未確認[ \t]*[:：]", line):
                    self.open_item(doc.rel, i, f"{aid}: {line.lstrip('-* ').strip()}")
        for t in doc.tables:
            if "区分" in t.header:
                for line, vals in t.rows:
                    row = dict(zip(t.header, vals))
                    if row.get("区分") == "未確認":
                        desc = row.get("内容") or row.get("項目") or ""
                        self.open_item(doc.rel, line, f"{aid} の前提に未確認事項があります: {desc}")
        self.register_def(aid, "ADR", doc, h1_idx, status=status, meta={"status": status, "supersedes": supersedes_ids})

    def _collect_design(self, doc):
        for t in doc.tables:
            if "コンポーネントID" in t.header:
                for line, vals in t.rows:
                    row = dict(zip(t.header, vals))
                    cid = row.get("コンポーネントID", "")
                    if re.fullmatch(r"CMP-[0-9]{3}", cid):
                        self.register_def(cid, "CMP", doc, line, status="有効", meta=row)
            elif "フローID" in t.header:
                for line, vals in t.rows:
                    row = dict(zip(t.header, vals))
                    fid = row.get("フローID", "")
                    if re.fullmatch(r"FLW-[0-9]{3}", fid):
                        self.register_def(fid, "FLW", doc, line, status="有効", meta=row)

    def _collect_data(self, doc):
        for t in doc.tables:
            if "テーブルID" in t.header:
                for line, vals in t.rows:
                    row = dict(zip(t.header, vals))
                    tid = row.get("テーブルID", "")
                    if re.fullmatch(r"TBL-[0-9]{3}", tid):
                        st = row.get("状態", "有効") or "有効"
                        self.register_def(tid, "TBL", doc, line, status=st, meta=row)
            elif "遷移ID" in t.header:
                for line, vals in t.rows:
                    row = dict(zip(t.header, vals))
                    sid = row.get("遷移ID", "")
                    if re.fullmatch(r"STM-[0-9]{3}", sid):
                        self.register_def(sid, "STM", doc, line, status="有効", meta=row)

    def _collect_api(self, doc):
        for t in doc.tables:
            if "操作ID" in t.header and "メソッド" in t.header and "パス" in t.header:
                for line, vals in t.rows:
                    row = dict(zip(t.header, vals))
                    oid = row.get("操作ID", "")
                    if re.fullmatch(r"API-[0-9]{3}", oid):
                        self.register_def(oid, "API", doc, line, status="有効", meta=row)

    def _collect_threat_model(self, doc):
        more_threats = set()
        for t in doc.tables:
            if "残存リスク" in t.header and "判断" in t.header:
                tcol = "脅威ID" if "脅威ID" in t.header else "ID"
                for _, vals in t.rows:
                    row = dict(zip(t.header, vals))
                    if row.get("判断") == "追加対策" and row.get(tcol):
                        more_threats.add(row[tcol])
            elif "区分" in t.header and "根拠・確認方法" in t.header:
                for line, vals in t.rows:
                    row = dict(zip(t.header, vals))
                    if row.get("区分") == "未確認":
                        self.open_item(doc.rel, line, f"脅威モデルの前提に未確認事項があります: {row.get('内容', '')}")
        for t in doc.tables:
            if "ID" not in t.header:
                continue
            for line, vals in t.rows:
                row = dict(zip(t.header, vals))
                tid = row.get("ID", "")
                if re.fullmatch(r"[ABFTM]-[0-9]{2,3}", tid):
                    prefix = tid.split("-")[0]
                    meta = dict(row)
                    if prefix == "M":
                        targets = set(THREAT_ALL_RE.findall(row.get("対象の脅威", "")))
                        meta["_requires_impl"] = bool(targets & more_threats) or row.get("状態") in ("対応中", "予定")
                    self.register_def(tid, prefix, doc, line, status="有効", meta=meta)

    def _collect_observability(self, doc):
        col_map = (("シグナルID", "SIG"), ("アラートID", "AL"), ("SLOID", "SLO"))
        for t in doc.tables:
            for col, kind in col_map:
                if col in t.header:
                    for line, vals in t.rows:
                        row = dict(zip(t.header, vals))
                        oid = row.get(col, "")
                        if re.fullmatch(rf"{kind}-[0-9]{{3}}", oid):
                            meta = dict(row)
                            if kind == "SLO":
                                meta["_metrics"] = extract_metrics(row.get("目標値", ""), sli_text=row.get("SLI", ""))
                            self.register_def(oid, kind, doc, line, status="有効", meta=meta)

    def _collect_system_test(self, doc):
        col_map = (
            ("範囲ID", "TR"), ("種別ID", "TT"), ("環境ID", "ENV"),
            ("データID", "DAT"), ("基準ID", "CR"), ("番号", "RSK"),
        )
        for t in doc.tables:
            for col, kind in col_map:
                if col in t.header:
                    for line, vals in t.rows:
                        row = dict(zip(t.header, vals))
                        sid = row.get(col, "")
                        if re.fullmatch(rf"{kind}-[0-9]{{3}}", sid):
                            self.register_def(sid, kind, doc, line, status="有効", meta=row)

    def _collect_performance_test(self, doc):
        col_map = (("シナリオID", "SC"), ("基準ID", "PC"), ("観測ID", "OB"))
        for t in doc.tables:
            for col, kind in col_map:
                if col in t.header:
                    for line, vals in t.rows:
                        row = dict(zip(t.header, vals))
                        pid = row.get(col, "")
                        if re.fullmatch(rf"{kind}-[0-9]{{3}}", pid):
                            meta = dict(row)
                            if kind == "PC":
                                combined = "、".join([
                                    row.get("応答時間", ""),
                                    row.get("スループット", ""),
                                    f"エラー率 {row.get('エラー率', '')}" if row.get("エラー率") else "",
                                ])
                                meta["_metrics"] = extract_metrics(combined)
                            self.register_def(pid, kind, doc, line, status="有効", meta=meta)

    def _collect_tasks(self, doc):
        for t in doc.tables:
            if "タスクID" in t.header and "状態" in t.header:
                for line, vals in t.rows:
                    row = dict(zip(t.header, vals))
                    tid = row.get("タスクID", "")
                    if re.fullmatch(r"TASK-[0-9]{3}", tid):
                        self.task_defs[(doc.rel, tid)] = Definition(
                            tid, "TASK", doc.rel, line, row.get("状態", ""), row
                        )

    def _collect_open_questions(self, doc):
        reported_ids = set()
        for t in doc.tables:
            id_col = next((c for c in ("確認番号", "番号") if c in t.header), None)
            if not id_col:
                continue
            for line, vals in t.rows:
                row = dict(zip(t.header, vals))
                lid = row.get(id_col, "")
                if LOCAL_TABLE_ID.fullmatch(lid) and doc.kind != "systemTest":
                    doc.local_ids.add(lid)
                elif QUESTION_OR_BLOCKER_ID.fullmatch(lid):
                    doc.local_ids.add(lid)
                if "状態" not in t.header:
                    continue
                m = QUESTION_OR_BLOCKER_ID.fullmatch(lid)
                if not m:
                    continue
                st = row.get("状態", "")
                if not st.startswith(CLOSED_STATES):
                    reported_ids.add(lid)
                    label = "ブロッカー" if m.group(1) == "B" or row.get("種別") == "ブロッカー" else "確認事項"
                    desc = row.get("確認すること") or row.get("内容") or ""
                    self.open_item(doc.rel, line, f"未解決の{label}「{lid}」({st}): {desc}")
        for i, line in enumerate(doc.lines):
            if doc.in_code[i]:
                continue
            for m in UNRESOLVED_INLINE.finditer(line):
                qid = m.group(1)
                doc.local_ids.add(qid)
                if qid not in reported_ids:
                    reported_ids.add(qid)
                    self.open_item(doc.rel, i, f"未確認の欄 ({qid}) が残っています")

    def check_references(self):
        """文書間および同一文書内の ID 参照切れ・不正範囲表記・失効 ID の現役参照を検査する。"""
        adr_defs_by_rel = {d.doc_path: d for d in self.defs.values() if d.kind == "ADR"}
        for doc in self.docs:
            doc_is_adr = doc.kind == "adr"
            own_adr = adr_defs_by_rel.get(doc.rel)
            own_adr_inactive = bool(own_adr and own_adr.status in INACTIVE_STATUSES)
            in_threat_doc = doc.kind == "threatModel"
            current_h2 = ""
            for i, line in enumerate(doc.lines):
                if doc.in_code[i]:
                    continue
                h = HEADING.match(line)
                if h and len(h.group(1)) == 2:
                    current_h2 = NUMBERING.sub("", normalized(clean_heading_text(h.group(2)))).strip()

                refs, range_errors = expand_ids_with_errors(
                    line,
                    include_all_threat=in_threat_doc,
                    include_mitigation=(self.has_threat_model and not in_threat_doc),
                    defined_threats=self.defined_threat_ids if self.has_threat_model else (),
                    local_ids=doc.local_ids,
                )
                for rerr in range_errors:
                    self.ng(doc.rel, i, rerr)

                for ref in refs:
                    if (doc.rel, i, ref) in self.def_lines:
                        continue
                    if (doc.rel, i, ref) in self.detail_heading_lines:
                        continue
                    if ref not in self.defs:
                        self.ng(doc.rel, i, f"存在しない ID「{ref}」を参照しています")
                        continue
                    target = self.defs[ref]
                    if target.status in INACTIVE_STATUSES:
                        if self._is_allowed_inactive_reference(doc, i, line, current_h2, doc_is_adr, own_adr_inactive, target):
                            continue
                        self.ng(
                            doc.rel, i,
                            f"失効した ID「{ref}」(状態: {target.status}、定義: {target.doc_path}) を現役の仕様が参照しています",
                        )
                    elif self.release and target.kind == "ADR" and target.status == "提案":
                        if doc_is_adr and target.doc_path == doc.rel:
                            continue
                        if not own_adr_inactive:
                            self.ng(
                                doc.rel, i,
                                f"リリース判定ゲート違反: 未承認の ADR「{ref}」(ステータス: 提案) を参照しています",
                            )

    def _is_allowed_inactive_reference(self, doc, line_idx, raw_line, current_h2, doc_is_adr, own_adr_inactive, target):
        # 失効済みの ADR 自身の記述は履歴として許容する
        if doc_is_adr and own_adr_inactive:
            return True
        # その ADR を直接置き換える後継 ADR が旧 ADR との差分・移行影響を説明する記述、および ADR の「背景」章は合法
        if doc_is_adr and target.kind == "ADR":
            own_adr = next((d for d in self.defs.values() if d.kind == "ADR" and d.doc_path == doc.rel), None)
            if own_adr and target.id in (own_adr.meta.get("supersedes") or set()):
                return True
            norm_line = normalized(raw_line)
            if current_h2 == "" and re.match(r"[-*][ \t]*(?:置き換える[ \t]*ADR|置き換え先)[ \t]*[:：]", norm_line):
                return True
            if current_h2 == "背景":
                return True
        # 廃止された REQ に紐づく廃止 AC の対象要件ID列、および未確認事項の過去履歴行は許容
        if target.doc_path == doc.rel and target.kind == "REQ":
            for (drel, dline, did) in self.def_lines:
                if drel == doc.rel and dline == line_idx and did in self.defs and self.defs[did].status in INACTIVE_STATUSES:
                    return True
        return False

    # ---- Layer 2: ティア別カバレッジと未確認ゲート ----

    def check_coverage(self):
        tier = self.resolve_tier()
        present_kinds = {d.kind for d in self.docs if d.kind}
        for req_kind in TIER_REQUIRED_DOCS[tier]:
            if req_kind == "tasks" and self.explicit_empty_active_tasks:
                continue
            if req_kind not in present_kinds:
                self.ng(None, None, f"ティア「{tier}」で必須の文書種別「{req_kind}」が見つかりません")

        active_reqs = {k: v for k, v in self.defs.items() if v.kind == "REQ" and v.status == "有効"}
        active_acs = {
            k: v for k, v in self.defs.items()
            if v.kind == "AC" and v.status == "有効"
            and v.meta.get("対象要件ID") in active_reqs
        }

        # 1) REQ → 設計系文書 (design / data / api) カバレッジ (対象外・未確認事項を除く)
        design_refs = self._active_coverage_refs(("design", "data", "api"))
        if "design" in present_kinds:
            for rid, d in sorted(active_reqs.items()):
                if rid not in design_refs:
                    self.ng(d.doc_path, d.line, f"有効な機能要件「{rid}」がどの設計書 (design / data / api の対象範囲) からも参照されていません")

        # 2) REQ / AC → tasks カバレッジ (スコープ宣言対応)
        task_docs = [d for d in self.docs if d.kind == "tasks"]
        if task_docs:
            self._check_task_coverage(task_docs, active_reqs, active_acs)

        # 3) Enterprise ティアの追加カバレッジ (対象外範囲への記載では成立させない)
        if tier == "enterprise":
            if "systemTest" in present_kinds:
                test_refs = self._table_section_refs("systemTest", ("テスト範囲",))
                for rid, d in sorted(active_reqs.items()):
                    if d.meta.get("優先度") == "必須" and rid not in test_refs:
                        self.ng(d.doc_path, d.line, f"必須の機能要件「{rid}」がシステムテスト計画書の「テスト範囲」で参照されていません")
            if "performanceTest" in present_kinds or "observability" in present_kinds:
                perf_refs = self._active_coverage_refs(("performanceTest", "observability"))
                for nid, d in sorted(self.defs.items()):
                    if d.kind == "NFR" and nid.startswith("NFR-PRF-") and d.meta.get("優先度") == "必須":
                        if nid not in perf_refs:
                            self.ng(
                                d.doc_path, d.line,
                                f"必須の性能要件「{nid}」が監視・SLO設計書または性能・負荷試験計画書の対象範囲・基準から参照されていません",
                            )
            if "threatModel" in present_kinds:
                impl_refs = self._active_coverage_refs(
                    ("requirements", "design", "data", "api", "tasks"),
                    include_mitigation=True,
                )
                for mid, d in sorted(self.defs.items()):
                    if d.kind == "M" and d.meta.get("_requires_impl") and mid not in impl_refs:
                        self.ng(
                            d.doc_path, d.line,
                            f"脅威モデルの対策「{mid}」(状態: {d.meta.get('状態', '')}) が要件・設計・タスクのいずれからも参照されていません",
                        )

        # 4) リリースゲート時の未確認・未解決ブロッカーゼロ検査
        if self.release:
            for rel, line, msg in self.unresolved:
                self.ng(rel, line, f"リリース判定ゲート違反: {msg}")

    def _active_coverage_refs(self, kinds, include_mitigation=False):
        """「対象外」「未確認事項」「ブロッカー」の節・行・箇条書きを除いた有効領域から参照 ID を集める。"""
        excluded_h2 = ("対象外", "対象外範囲", "未確認事項", "リスクと未確認事項", "ブロッカー・未確認事項")
        refs = set()
        for doc in self.docs:
            if doc.kind not in kinds:
                continue
            excluded_table_lines = set()
            for t in doc.tables:
                if t.section in excluded_h2:
                    for rline, _ in t.rows:
                        excluded_table_lines.add(rline)
                elif "区分" in t.header:
                    for rline, vals in t.rows:
                        row = dict(zip(t.header, vals))
                        if row.get("区分", "").startswith("対象外"):
                            excluded_table_lines.add(rline)

            current_h2 = ""
            in_out_of_scope_list = False
            for i, line in enumerate(doc.lines):
                if doc.in_code[i] or i in excluded_table_lines:
                    continue
                h = HEADING.match(line)
                if h:
                    in_out_of_scope_list = False
                    if len(h.group(1)) == 2:
                        current_h2 = NUMBERING.sub("", normalized(clean_heading_text(h.group(2)))).strip()
                    continue
                if current_h2 in excluded_h2:
                    continue
                s = normalized(line)
                if re.match(r"対象外[ \t]*[:：]", s):
                    in_out_of_scope_list = True
                    continue
                if in_out_of_scope_list:
                    if not s:
                        continue
                    if re.match(r"(?:[-*+]|[0-9]+[.)])[ \t]*", line.lstrip()):
                        continue
                    in_out_of_scope_list = False
                refs.update(
                    expand_ids(
                        line,
                        include_mitigation=include_mitigation,
                        defined_threats=self.defined_threat_ids if include_mitigation else (),
                        local_ids=doc.local_ids,
                    )
                )
        return refs

    def _table_section_refs(self, kind, allowed_h2s):
        refs = set()
        for doc in self.docs:
            if doc.kind != kind:
                continue
            for t in doc.tables:
                if t.section not in allowed_h2s:
                    continue
                for _, vals in t.rows:
                    row = dict(zip(t.header, vals))
                    if row.get("区分", "").startswith("対象外"):
                        continue
                    for v in vals:
                        refs.update(expand_ids(v, local_ids=doc.local_ids))
        return refs

    def _assigned_ids_for_doc(self, doc_rel=None):
        assigned = set()
        for (drel, _), tdef in self.task_defs.items():
            if doc_rel is not None and drel != doc_rel:
                continue
            cell = tdef.meta.get("対応要件・条件ID", "")
            assigned.update(expand_ids(cell))
        return assigned

    def _check_task_coverage(self, task_docs, active_reqs, active_acs):
        all_assigned = self._assigned_ids_for_doc(None)
        for doc in task_docs:
            doc_assigned = self._assigned_ids_for_doc(doc.rel)
            scope_line, scope_raw = doc.metadata.get("対象スコープ", (None, "全体"))
            scope = scope_raw.strip() or "全体"
            if scope == "仕様変更なし":
                r_line, reason = doc.metadata.get("仕様変更なし理由", (scope_line, ""))
                if not reason.strip() or UNDECIDED_REASON_RE.match(reason.strip()):
                    self.ng(
                        doc.rel, r_line,
                        "対象スコープが「仕様変更なし」ですが、「仕様変更なし理由」に具体的な理由が記入されていません",
                    )
                continue

            if scope == "全体":
                target_reqs = set(active_reqs.keys())
                target_acs_direct = set()
                assigned_pool = all_assigned
            else:
                scope_ids, scope_errs = expand_ids_with_errors(scope, local_ids=doc.local_ids)
                for serr in scope_errs:
                    self.ng(doc.rel, scope_line, serr)
                target_reqs = {r for r in scope_ids if r.startswith("REQ-")}
                target_acs_direct = {a for a in scope_ids if a.startswith("AC-")}
                if not target_reqs and not target_acs_direct:
                    self.ng(
                        doc.rel, scope_line,
                        f"対象スコープ「{scope}」が不正です。「全体」、「仕様変更なし」、または対象の REQ-xxx / AC-xxx-xx を指定してください",
                    )
                    continue
                assigned_pool = doc_assigned
                for r in sorted(target_reqs):
                    if r not in self.defs:
                        self.ng(doc.rel, scope_line, f"対象スコープに存在しない要件ID「{r}」が指定されています")
                    elif self.defs[r].status in INACTIVE_STATUSES:
                        self.ng(doc.rel, scope_line, f"対象スコープに廃止された要件ID「{r}」が指定されています")
                for a in sorted(target_acs_direct):
                    if a not in self.defs:
                        self.ng(doc.rel, scope_line, f"対象スコープに存在しない条件ID「{a}」が指定されています")
                    elif self.defs[a].status in INACTIVE_STATUSES:
                        self.ng(doc.rel, scope_line, f"対象スコープに廃止された条件ID「{a}」が指定されています")
                    elif a in active_acs and a not in assigned_pool:
                        self.ng(doc.rel, scope_line, f"対象スコープの受け入れ条件「{a}」がどのタスクにも割り当てられていません")

            for rid in sorted(target_reqs & set(active_reqs.keys())):
                child_acs = sorted(k for k, v in active_acs.items() if v.meta.get("対象要件ID") == rid)
                if child_acs:
                    for acid in child_acs:
                        if acid not in assigned_pool:
                            self.ng(
                                doc.rel, scope_line,
                                f"対象スコープの要件「{rid}」の受け入れ条件「{acid}」がどのタスクにも割り当てられていません",
                            )
                elif rid not in assigned_pool:
                    self.ng(doc.rel, scope_line, f"対象スコープの要件「{rid}」がどのタスクにも割り当てられていません")

    # ---- Layer 3: 単位正規化つき数値逆転検査 ----

    def check_numeric_consistency(self):
        for doc in self.docs:
            if doc.kind == "observability":
                self._check_downstream_table_metrics(doc, "SLO")
            elif doc.kind == "performanceTest":
                self._check_downstream_table_metrics(doc, "PC")
            elif doc.kind == "cutover":
                self._check_cutover_metrics(doc)

    def _check_downstream_table_metrics(self, doc, kind):
        row_checked_nfrs = set()
        for did, ddef in sorted(self.defs.items()):
            if ddef.kind != kind or ddef.doc_path != doc.rel:
                continue
            row_text = " ".join(str(v) for k, v in ddef.meta.items() if not k.startswith("_"))
            nfr_refs = [r for r in expand_ids(row_text) if r.startswith("NFR-") and r in self.defs]
            if not nfr_refs:
                continue
            row_checked_nfrs.update(nfr_refs)
            down_metrics = ddef.meta.get("_metrics") or []
            for nid in nfr_refs:
                self._compare_metric_sets(doc.rel, ddef.line, did, down_metrics, nid, self.defs[nid].meta.get("_metrics") or [])

        if kind == "PC":
            sec_h2 = "合格基準"
            in_sec = False
            for i, line in enumerate(doc.lines):
                if doc.in_code[i]:
                    continue
                h = HEADING.match(line)
                if h and len(h.group(1)) == 2:
                    in_sec = NUMBERING.sub("", normalized(clean_heading_text(h.group(2)))).strip() == sec_h2
                    continue
                if not in_sec or line.strip().startswith("|"):
                    continue
                nfrs = [r for r in expand_ids(line) if r.startswith("NFR-") and r in self.defs and r not in row_checked_nfrs]
                if not nfrs:
                    continue
                pc_defs = [d for d in self.defs.values() if d.kind == "PC" and d.doc_path == doc.rel]
                self._compare_section_envelope(doc.rel, i, pc_defs, nfrs)

    def _compare_metric_sets(self, rel, line, down_id, down_metrics, nfr_id, up_metrics):
        if not up_metrics or not down_metrics:
            self.warn(
                rel, line,
                f"{down_id} が {nfr_id} を参照していますが、比較可能な数値指標を自動抽出できないため目視で確認してください",
            )
            return

        up_by_axis = defaultdict(list)
        down_by_axis = defaultdict(list)
        for m in up_metrics:
            up_by_axis[m.axis].append(m)
        for m in down_metrics:
            down_by_axis[m.axis].append(m)

        common_axes = set(up_by_axis.keys()) & set(down_by_axis.keys())
        if not common_axes:
            up_desc = " / ".join(m.raw for m in up_metrics)
            down_desc = " / ".join(m.raw for m in down_metrics)
            self.warn(
                rel, line,
                f"{down_id} ({down_desc}) と {nfr_id} ({up_desc}) は指標の種類が異なるため、数値の整合を目視で確認してください",
            )
            return

        for axis in sorted(common_axes):
            ups = up_by_axis[axis]
            downs = down_by_axis[axis]
            up_aggs = defaultdict(list)
            down_aggs = defaultdict(list)
            for m in ups:
                up_aggs[m.agg].append(m)
            for m in downs:
                down_aggs[m.agg].append(m)

            shared_aggs = set(up_aggs.keys()) & set(down_aggs.keys())
            if not shared_aggs:
                up_desc = " / ".join(m.raw for m in ups)
                down_desc = " / ".join(m.raw for m in downs)
                self.warn(
                    rel, line,
                    f"{down_id} ({down_desc}) と {nfr_id} ({up_desc}) は集計方法が異なるため、数値の整合を目視で確認してください",
                )
                continue

            for agg in sorted(shared_aggs):
                u_list = up_aggs[agg]
                d_list = down_aggs[agg]
                if len(u_list) == 1 and len(d_list) == 1:
                    um, dm = u_list[0], d_list[0]
                    if is_metric_looser(um, dm):
                        verb = "緩くなっています" if um.bound == "upper" else "下回っています"
                        self.ng(
                            rel, line,
                            f"{down_id} の基準「{dm.raw}」が、根拠にした {nfr_id} の目標値「{um.raw}」より{verb}",
                        )
                else:
                    # 1セルに複数操作の指標がある場合は包絡比較で明確な逸脱のみ NG にし、内訳は要確認を出す
                    bound = u_list[0].bound
                    if bound == "upper":
                        worst_u = max(u_list, key=lambda m: (m.value, not m.strict))
                        worst_d = max(d_list, key=lambda m: (m.value, not m.strict))
                        best_u = min(u_list, key=lambda m: (m.value, not m.strict))
                        best_d = min(d_list, key=lambda m: (m.value, not m.strict))
                    else:
                        worst_u = min(u_list, key=lambda m: (m.value, m.strict))
                        worst_d = min(d_list, key=lambda m: (m.value, m.strict))
                        best_u = max(u_list, key=lambda m: (m.value, m.strict))
                        best_d = max(d_list, key=lambda m: (m.value, m.strict))
                    if is_metric_looser(worst_u, worst_d):
                        verb = "緩くなっています" if bound == "upper" else "下回っています"
                        self.ng(
                            rel, line,
                            f"{down_id} の基準「{worst_d.raw}」が、根拠にした {nfr_id} の目標値「{worst_u.raw}」より{verb}",
                        )
                    elif is_metric_looser(best_u, best_d):
                        verb = "緩くなっています" if bound == "upper" else "下回っています"
                        self.ng(
                            rel, line,
                            f"{down_id} の基準「{best_d.raw}」が、根拠にした {nfr_id} の目標値「{best_u.raw}」より{verb}",
                        )
                    else:
                        self.warn(
                            rel, line,
                            f"{down_id} と {nfr_id} に同種の指標が複数あるため、操作ごとの対応を目視で確認してください",
                        )

            # 一部の集計軸だけ一致し、別の集計軸が一致しなかった場合も要確認を残す
            unmatched_up = set(up_aggs.keys()) - shared_aggs
            unmatched_down = set(down_aggs.keys()) - shared_aggs
            if unmatched_up or unmatched_down:
                self.warn(
                    rel, line,
                    f"{down_id} と {nfr_id} に集計方法が対応しない指標が含まれるため目視で確認してください",
                )

    def _compare_section_envelope(self, rel, line, pc_defs, nfr_ids):
        for axis in ("latency_sec", "error_rate_pct", "throughput_rps"):
            ups = [
                m for nid in nfr_ids for m in (self.defs[nid].meta.get("_metrics") or [])
                if m.axis == axis
            ]
            downs = [
                (d.id, d.line, m) for d in pc_defs for m in (d.meta.get("_metrics") or [])
                if m.axis == axis
            ]
            if not ups or not downs:
                continue
            for pid, pline, dm in downs:
                same_agg_ups = [m for m in ups if m.agg == dm.agg]
                if same_agg_ups:
                    if dm.bound == "upper":
                        ceil_up = max(same_agg_ups, key=lambda m: (m.value, not m.strict))
                        if is_metric_looser(ceil_up, dm):
                            self.ng(
                                rel, pline,
                                f"{pid} の基準「{dm.raw}」が、根拠にした性能要件 ({'、'.join(nfr_ids)}) の目標値「{ceil_up.raw}」より緩くなっています",
                            )
                    else:
                        floor_up = min(same_agg_ups, key=lambda m: (m.value, m.strict))
                        if is_metric_looser(floor_up, dm):
                            self.ng(
                                rel, pline,
                                f"{pid} の基準「{dm.raw}」が、根拠にした性能要件 ({'、'.join(nfr_ids)}) の目標値「{floor_up.raw}」を下回っています",
                            )
                else:
                    self.warn(
                        rel, pline,
                        f"{pid} ({dm.raw}) と性能要件 ({'、'.join(nfr_ids)}) の集計方法が異なるため目視で確認してください",
                    )

    def _check_cutover_metrics(self, doc):
        for i, line in enumerate(doc.lines):
            if doc.in_code[i]:
                continue
            nfrs = [r for r in expand_ids(line) if r.startswith("NFR-MIG-") and r in self.defs]
            if not nfrs:
                continue
            down_metrics = extract_metrics(line)
            for nid in nfrs:
                if down_metrics:
                    self._compare_metric_sets(
                        doc.rel, i, "カットオーバー計画", down_metrics, nid, self.defs[nid].meta.get("_metrics") or []
                    )

    # ---- Layer 4: コード・テスト同期 (--code / --code-all / --diff / --staged) ----

    def _git_toplevel_and_prefix(self):
        res = subprocess.run(
            ["git", "-C", str(self.project_root), "rev-parse", "--show-toplevel"],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
        )
        if res.returncode != 0:
            return None, ""
        top = Path(res.stdout.strip()).resolve()
        try:
            sub = self.project_root.relative_to(top).as_posix()
        except ValueError:
            sub = ""
        prefix = "" if sub in ("", ".") else sub + "/"
        return top, prefix

    def _iter_repo_files(self, globs, exclude_non_test_data=False):
        """IGNORED_DIRS を走査前に枝刈りして globs に一致するファイル一覧を返す。"""
        if self.staged:
            top, prefix = self._git_toplevel_and_prefix()
            if top is not None:
                return self._iter_staged_index_files(top, prefix, globs, exclude_non_test_data)

        matched = []
        for root, dirs, files in os.walk(self.project_root):
            dirs[:] = sorted(d for d in dirs if d not in IGNORED_DIRS)
            for fname in sorted(files):
                p = Path(root) / fname
                rel_posix = p.relative_to(self.project_root).as_posix()
                if self._matches_code_globs(rel_posix, p.suffix.lower(), globs, exclude_non_test_data):
                    matched.append((p, rel_posix, None))
        return matched

    def _iter_staged_index_files(self, git_top, prefix, globs, exclude_non_test_data):
        res = subprocess.run(
            ["git", "-C", str(git_top), "ls-files", "-z"],
            capture_output=True, text=False,
        )
        if res.returncode != 0:
            return []
        matched = []
        for raw in res.stdout.split(b"\0"):
            if not raw:
                continue
            git_rel = raw.decode("utf-8", errors="replace")
            if prefix:
                if not git_rel.startswith(prefix):
                    continue
                rel_posix = git_rel[len(prefix):]
            else:
                rel_posix = git_rel
            parts = rel_posix.split("/")
            if any(part in IGNORED_DIRS for part in parts):
                continue
            ext = PurePosixPath(rel_posix).suffix.lower()
            if self._matches_code_globs(rel_posix, ext, globs, exclude_non_test_data):
                matched.append((git_top / git_rel, rel_posix, git_rel))
        return matched

    @staticmethod
    def _matches_code_globs(rel_posix, ext, globs, exclude_non_test_data):
        for g in globs:
            if not match_glob(rel_posix, g):
                continue
            if exclude_non_test_data and ext in NON_TEST_DATA_EXTS:
                # ユーザーが明示的に `**/*.snap` のように拡張子を指定していない汎用ワイルドカードなら除外
                if not g.lower().endswith(ext):
                    continue
            return True
        return False

    def _read_repo_file_lines(self, git_top, disk_path, git_rel):
        if self.staged and git_top is not None and git_rel is not None:
            res = subprocess.run(
                ["git", "-C", str(git_top), "show", f":{git_rel}"],
                capture_output=True, text=True, encoding="utf-8", errors="replace",
            )
            if res.returncode == 0:
                return res.stdout.splitlines()
            return []
        try:
            return disk_path.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            return []

    def check_code_traceability(self):
        validate_manifest_schema(self.manifest)
        code_cfg = self.manifest.get("codeSync") or {}
        src_globs = tuple(code_cfg.get("sourceGlobs") or DEFAULT_SOURCE_GLOBS)
        test_globs = tuple(code_cfg.get("testGlobs") or DEFAULT_TEST_GLOBS)
        git_top, _ = self._git_toplevel_and_prefix() if self.staged else (None, "")

        test_files = self._iter_repo_files(test_globs, exclude_non_test_data=True)
        test_set = {rel for _, rel, _ in test_files}
        src_files = [
            item for item in self._iter_repo_files(src_globs, exclude_non_test_data=True)
            if item[1] not in test_set
        ]

        seen_in_tests = set()
        for p, rel, git_rel in test_files:
            for idx, line in enumerate(self._read_repo_file_lines(git_top, p, git_rel)):
                for tag in CODE_TAG_RE.findall(line):
                    seen_in_tests.add(tag)
                    self._check_code_tag_alive(rel, idx, tag)

        for p, rel, git_rel in src_files:
            for idx, line in enumerate(self._read_repo_file_lines(git_top, p, git_rel)):
                for tag in CODE_TAG_RE.findall(line):
                    self._check_code_tag_alive(rel, idx, tag)

        # 1) 全有効 AC 検査モード (--code-all または activeTasks が明示的に空配列の完了後状態)
        if self.code_all or self.explicit_empty_active_tasks:
            for acid, ac_def in sorted(self.defs.items()):
                if ac_def.kind != "AC" or ac_def.status in INACTIVE_STATUSES:
                    continue
                parent = self.defs.get(ac_def.meta.get("対象要件ID", ""))
                if parent and parent.status in INACTIVE_STATUSES:
                    continue
                if is_manual_only_verify(ac_def.meta.get("検証方法", "")):
                    continue
                if acid not in seen_in_tests:
                    self.ng(
                        ac_def.doc_path, ac_def.line,
                        f"有効な受け入れ条件「{acid}」に対応するテスト証跡 (テストコード内の {acid} タグ) が見つかりません",
                    )

        # 2) アクティブタスク内の完了タスクに対する AC 証跡検査
        for (_, _), tdef in sorted(self.task_defs.items()):
            if tdef.status != "完了":
                continue
            raw_ids = expand_ids(tdef.meta.get("対応要件・条件ID", ""))
            direct_acs = [x for x in raw_ids if x.startswith("AC-")]
            covered_reqs_by_direct_ac = {
                self.defs[a].meta.get("対象要件ID")
                for a in direct_acs if a in self.defs
            }
            target_acs = list(direct_acs)
            # REQ-001 と AC-002-01 が混在して書かれていても、REQ-001 の子 AC を漏れなく展開する
            for rid in (x for x in raw_ids if x.startswith("REQ-")):
                if rid not in covered_reqs_by_direct_ac:
                    target_acs.extend(
                        k for k, v in sorted(self.defs.items())
                        if v.kind == "AC" and v.status == "有効" and v.meta.get("対象要件ID") == rid
                    )
            for acid in dict.fromkeys(target_acs):
                ac_def = self.defs.get(acid)
                if not ac_def or ac_def.status in INACTIVE_STATUSES:
                    continue
                if is_manual_only_verify(ac_def.meta.get("検証方法", "")):
                    continue
                if acid not in seen_in_tests:
                    self.ng(
                        tdef.doc_path, tdef.line,
                        f"完了タスク「{tdef.id}」の受け入れ条件「{acid}」に対応するテスト証跡 (テストコード内の {acid} タグ) が見つかりません",
                    )

    def _check_code_tag_alive(self, rel, line, tag):
        if tag not in self.defs:
            self.ng(rel, line, f"コードまたはテストが仕様書に存在しない ID「{tag}」を参照しています")
        elif self.defs[tag].status in INACTIVE_STATUSES:
            self.ng(
                rel, line,
                f"コードまたはテストが失効した仕様 ID「{tag}」(状態: {self.defs[tag].status}) を参照したままです",
            )

    def check_git_diff_drift(self, base_ref=None):
        validate_manifest_schema(self.manifest)
        if self.allow_spec_unchanged:
            return
        changed = self._collect_git_changed_files(base_ref)
        if changed is None or not changed:
            return

        code_cfg = self.manifest.get("codeSync") or {}
        boundaries = code_cfg.get("contractBoundaries") or []
        src_globs = tuple(code_cfg.get("sourceGlobs") or DEFAULT_SOURCE_GLOBS)
        general_sev = code_cfg.get("generalCodeSeverity", "warn")
        general_exempt_by_task = self._is_all_tasks_spec_unchanged()

        known_spec_rels = {d.rel for d in self.docs}
        any_spec_changed = any(f in known_spec_rels or (f.startswith("docs/") and f.endswith(".md")) for f in changed)

        # 契約境界 (contractBoundaries) は「対象スコープ: 仕様変更なし」では免除されない (--allow-spec-unchanged のみ免除)
        for rule in boundaries:
            cglob = rule.get("codeGlob", "")
            raw_specs = rule.get("requiredSpecs") or []
            if isinstance(raw_specs, str):
                raw_specs = [raw_specs]
            sev = rule.get("severity", "error")
            if not cglob or not raw_specs:
                continue
            hit_files = [f for f in sorted(changed) if match_glob(f, cglob)]
            if not hit_files:
                continue
            norm_patterns = [pat for rs in raw_specs for pat in self._normalize_spec_pattern(rs)]
            spec_updated = any(
                any(f == pat or match_glob(f, pat) for f in changed)
                for pat in norm_patterns
            )
            if not spec_updated:
                msg = (
                    f"契約境界のファイル「{hit_files[0]}」が変更されていますが、"
                    f"対応する正本仕様書 ({'、'.join(norm_patterns)}) が更新されていません"
                )
                if sev == "error":
                    self.ng(hit_files[0], None, msg)
                else:
                    self.warn(hit_files[0], None, msg)

        if general_exempt_by_task:
            return

        changed_src = [f for f in sorted(changed) if any(match_glob(f, g) for g in src_globs)]
        if changed_src and not any_spec_changed:
            msg = (
                f"実装コード「{changed_src[0]}」ほか {len(changed_src)} ファイルが変更されていますが、"
                "仕様書・タスクに変更がありません (内部リファクタリングの場合は対象スコープ「仕様変更なし」または --allow-spec-unchanged で免除できます)"
            )
            if general_sev == "error":
                self.ng(changed_src[0], None, msg)
            else:
                self.warn(changed_src[0], None, msg)

    def _is_all_tasks_spec_unchanged(self):
        task_docs = [d for d in self.docs if d.kind == "tasks"]
        if not task_docs:
            return False
        for doc in task_docs:
            _, scope = doc.metadata.get("対象スコープ", (None, ""))
            _, reason = doc.metadata.get("仕様変更なし理由", (None, ""))
            if scope.strip() != "仕様変更なし":
                return False
            if not reason.strip() or UNDECIDED_REASON_RE.match(reason.strip()):
                return False
        return True

    def _collect_git_changed_files(self, base_ref):
        git_top, prefix = self._git_toplevel_and_prefix()
        if git_top is None:
            self.warn(None, None, "Git 管理下のディレクトリではないため --diff 検査をスキップしました")
            return None

        def _git_nul(*args):
            res = subprocess.run(
                ["git", "-C", str(git_top), *args],
                capture_output=True, text=False,
            )
            if res.returncode != 0:
                return res.returncode, []
            paths = []
            for raw in res.stdout.split(b"\0"):
                if not raw:
                    continue
                p = raw.decode("utf-8", errors="replace")
                if prefix:
                    if not p.startswith(prefix):
                        continue
                    p = p[len(prefix):]
                if p:
                    paths.append(p)
            return 0, paths

        def _has_commit(rev):
            res = subprocess.run(
                ["git", "-C", str(git_top), "rev-parse", "--verify", "--quiet", f"{rev}^{{commit}}"],
                capture_output=True, text=True,
            )
            return res.returncode == 0, res.stdout.strip()

        has_head, head_sha = _has_commit("HEAD")
        files = set()

        # 1) 明示 BASE_REF またはフィーチャーブランチ上の自動ベースブランチ検出
        resolved_base = None
        if base_ref and base_ref != "auto":
            ok, _ = _has_commit(base_ref)
            if not ok:
                self.ng(None, None, f"Git 差分の基準「{base_ref}」をコミットとして解決できません")
                return None
            resolved_base = base_ref
        elif has_head:
            resolved_base = self._auto_detect_base_branch(git_top, head_sha)

        if resolved_base and has_head:
            rc, out = _git_nul("diff", "-z", "--name-only", f"{resolved_base}...HEAD")
            if rc != 0:
                rc, out = _git_nul("diff", "-z", "--name-only", resolved_base, "HEAD")
            if rc == 0:
                files.update(out)

        # 2) --staged 時はステージ済みインデックス差分のみを合算 (未ステージ仕様書による偽装通過を防ぐ)
        _, cached = _git_nul("diff", "-z", "--name-only", "--cached")
        files.update(cached)
        if self.staged:
            return files

        # 3) 通常時は未ステージ差分と未追跡ファイルも合算 (日本語ファイル名も -z でそのまま取得)
        if has_head:
            _, wt = _git_nul("diff", "-z", "--name-only", "HEAD")
            files.update(wt)
        else:
            _, wt = _git_nul("diff", "-z", "--name-only")
            files.update(wt)
        _, untracked = _git_nul("ls-files", "-z", "--others", "--exclude-standard")
        files.update(untracked)
        return files

    @staticmethod
    def _auto_detect_base_branch(git_top, head_sha):
        candidates = []
        sym = subprocess.run(
            ["git", "-C", str(git_top), "symbolic-ref", "--quiet", "--short", "refs/remotes/origin/HEAD"],
            capture_output=True, text=True,
        )
        if sym.returncode == 0 and sym.stdout.strip():
            candidates.append(sym.stdout.strip())
        candidates.extend(DEFAULT_BASE_CANDIDATES)
        seen = set()
        for cand in candidates:
            if cand in seen:
                continue
            seen.add(cand)
            ver = subprocess.run(
                ["git", "-C", str(git_top), "rev-parse", "--verify", "--quiet", f"{cand}^{{commit}}"],
                capture_output=True, text=True,
            )
            if ver.returncode != 0:
                continue
            cand_sha = ver.stdout.strip()
            if cand_sha == head_sha:
                return None
            mb = subprocess.run(
                ["git", "-C", str(git_top), "merge-base", cand_sha, head_sha],
                capture_output=True, text=True,
            )
            if mb.returncode == 0 and mb.stdout.strip():
                return cand
        return None


def build_parser():
    parser = argparse.ArgumentParser(description="SDD 仕様横断トレーサビリティ・Spec Drift 検査")
    parser.add_argument(
        "target", nargs="?", default=None,
        help="docs/sdd.json または仕様書ディレクトリ (省略時は docs/sdd.json、無ければ docs)",
    )
    parser.add_argument("--tier", choices=("auto", *TIERS), default="auto", help="検査ティア")
    parser.add_argument("--code", action="store_true", help="テストコードの AC タグ証跡とコード内仕様 ID を検査する")
    parser.add_argument(
        "--code-all", action="store_true",
        help="完了タスク分だけでなく、全有効 AC (自動検証対象) のテストコード証跡を検査する",
    )
    parser.add_argument(
        "--diff", nargs="?", const="auto", default=None, metavar="BASE_REF",
        help="Git 差分と契約境界仕様書の更新漏れを検査する (省略時はベースブランチ自動検出 + 作業ツリー)",
    )
    parser.add_argument(
        "--staged", action="store_true",
        help="git commit 前のインデックス検査用: 未ステージや未追跡の仕様書・テストを合格根拠に含めない",
    )
    parser.add_argument("--release", action="store_true", help="未解決の未確認事項・ブロッカーや提案中 ADR の参照を NG にする")
    parser.add_argument("--allow-spec-unchanged", action="store_true", help="契約境界の内部整理等のため --diff の仕様未更新を明示許容する")
    parser.add_argument("--project-root", type=Path, default=None, help="プロジェクトルート (省略時は自動推定)")
    return parser


def infer_project_root(target_path):
    """遠い祖先の docs/ を誤認しないよう、直近の .git を優先し、無ければ docs の親を使う。"""
    resolved = target_path.resolve()
    base = resolved.parent if resolved.is_file() else resolved
    for parent in (base, *base.parents):
        if (parent / ".git").exists():
            # モノレポサブディレクトリ `services/foo/docs/sdd.json` の場合は `services/foo` を基準にする
            if base.name == "docs" and base.parent != parent:
                return base.parent
            return parent
    if base.name == "docs":
        return base.parent
    return base


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.target is None:
        target = Path("docs/sdd.json") if Path("docs/sdd.json").is_file() else Path("docs")
    else:
        target = Path(args.target)

    if not target.exists():
        print(f"検査対象が見つかりません: {target}", file=sys.stderr)
        return 2

    project_root = args.project_root.resolve() if args.project_root else infer_project_root(target)
    manifest = {}
    manifest_dir = None
    if target.is_file():
        manifest_dir = target.resolve().parent
        try:
            manifest = json.loads(target.read_text(encoding="utf-8-sig"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as e:
            print(f"マニフェストを読めません: {target} ({e})", file=sys.stderr)
            return 2
        if not isinstance(manifest, dict):
            print(f"マニフェストの最上位が JSON オブジェクトではありません: {target}", file=sys.stderr)
            return 2
        try:
            validate_manifest_schema(manifest)
        except ValueError as e:
            print(f"マニフェストの形式エラー: {e}", file=sys.stderr)
            return 2

    checker = SddChecker(
        project_root=project_root,
        tier=args.tier,
        manifest=manifest,
        manifest_dir=manifest_dir,
        release=args.release,
        allow_spec_unchanged=args.allow_spec_unchanged,
        code_all=args.code_all,
        staged=args.staged,
    )
    try:
        if target.is_file():
            checker.load_from_manifest(target)
        else:
            checker.load_from_directory(target)
    except (OSError, UnicodeDecodeError, ValueError) as e:
        print(f"仕様書の読み込みに失敗しました: {e}", file=sys.stderr)
        return 2

    if not checker.docs and not checker.problems:
        print(f"検査できる SDD 仕様書が見つかりません: {target}", file=sys.stderr)
        return 2

    tier = checker.resolve_tier()
    checker.collect_definitions()
    checker.check_references()
    checker.check_coverage()
    checker.check_numeric_consistency()
    if args.code or args.code_all:
        checker.check_code_traceability()
    if args.diff is not None or args.staged:
        checker.check_git_diff_drift(args.diff)

    def _fmt(kind_tag, items):
        for rel, line, msg in items:
            if rel and line is not None:
                print(f"[{kind_tag}] {rel}:{line + 1}行目: {msg}")
            elif rel:
                print(f"[{kind_tag}] {rel}: {msg}")
            else:
                print(f"[{kind_tag}] {msg}")

    print(f"横断検査: {target} (ティア: {tier})")
    _fmt("NG", checker.problems)
    _fmt("要確認", checker.warnings)
    _fmt("未確認", checker.unresolved)
    total_defs = len(checker.defs) + len(checker.task_defs)
    print(
        f"文書: {len(checker.docs)}本、定義ID: {total_defs}件、"
        f"要確認: {len(checker.warnings)}件、未確認: {len(checker.unresolved)}件"
    )
    print(f"NG: {len(checker.problems)}件")
    return 1 if checker.problems else 0


if __name__ == "__main__":
    sys.exit(main())
