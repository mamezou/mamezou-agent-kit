"""ui_check.py の回帰テスト。実行: python3 -m pytest plugins/ui-design/tests"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import socket
import sys

import pytest

PLUGIN_ROOT = Path(__file__).resolve().parents[1]
SCRIPT_PATH = PLUGIN_ROOT / "scripts" / "ui_check.py"
FIXTURES = Path(__file__).resolve().parent / "fixtures"

_spec = importlib.util.spec_from_file_location("ui_check", SCRIPT_PATH)
assert _spec and _spec.loader
ui_check = importlib.util.module_from_spec(_spec)
sys.modules["ui_check"] = ui_check
_spec.loader.exec_module(ui_check)


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    """検査中のネットワーク接続を禁止する。"""

    def refuse(*args, **kwargs):
        raise AssertionError("このテストはネットワークに接続してはならない")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket.socket, "connect_ex", refuse)
    monkeypatch.setattr(socket, "create_connection", refuse)
    monkeypatch.setattr(socket, "getaddrinfo", refuse)


def _write(tmp_path: Path, name: str, content: str) -> Path:
    p = tmp_path / name
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(content, encoding="utf-8")
    return p


def _rule_ids(findings):
    return {f.rule_id for f in findings}


# ---- 総合フィクスチャ ----


def test_clean_fixtures_pass_strict():
    for fname in ("clean_admin.tsx", "clean_page.html"):
        findings = ui_check.check_file(FIXTURES / fname)
        assert findings == [], f"{fname} に誤検知があります: {findings}"
        assert ui_check.main(["--strict", str(FIXTURES / fname)]) == 0


def test_slop_dashboard_detects_expected_rules_and_lines():
    findings = ui_check.check_file(FIXTURES / "slop_dashboard.tsx")
    by_rule = {f.rule_id: f for f in findings}
    assert {"UI001", "UI002", "UI004", "UI005", "UI007", "UI009", "UI010", "UI012"} <= set(by_rule)
    assert by_rule["UI002"].line == 7
    assert by_rule["UI001"].line == 10
    assert by_rule["UI012"].line == 16
    assert by_rule["UI005"].line == 20
    assert ui_check.main([str(FIXTURES / "slop_dashboard.tsx")]) == 1


def test_slop_landing_detects_expected_rules():
    findings = ui_check.check_file(FIXTURES / "slop_landing.html")
    ids = _rule_ids(findings)
    assert {"UI003", "UI006", "UI007", "UI008", "UI011", "UI013"} <= ids
    assert ui_check.main([str(FIXTURES / "slop_landing.html")]) == 1


# ---- JSX / TSX / Vue / Svelte / SCSS パーサー強化の回帰テスト ----


def test_jsx_nested_braces_and_shadcn_cn(tmp_path):
    tsx = _write(
        tmp_path,
        "Shadcn.tsx",
        """export function Demo({ open, setOpen, reset, save, className }: any) {
  return (
    <Dialog open={open} onOpenChange={(v) => { if (!v) reset(); setOpen(v); }}>
      <DialogContent className={cn("border-l-4 border-indigo-500", className)}>
        <button style={{ color: "red" }} onClick={async () => { await save(); }}>OK</button>
        <AlertDialog><AlertDialogContent>x</AlertDialogContent></AlertDialog>
      </DialogContent>
    </Dialog>
  );
}
""",
    )
    ids = _rule_ids(ui_check.check_file(tsx))
    assert {"UI001", "UI004", "UI005"} <= ids


def test_jsx_template_literal_class_and_data_live_stack(tmp_path):
    tsx = _write(
        tmp_path,
        "Live.tsx",
        """export function Live({ x }: { x: string }) {
  return (
    <div data-live={true}>
      <div style={{ padding: 4 }} className={`flex ${x}`}>
        <span className="h-2 w-2 rounded-full bg-green-500 animate-ping" />
      </div>
    </div>
  );
}
""",
    )
    assert ui_check.check_file(tsx) == []


def test_jsx_link_component_not_void_and_ts_generics(tmp_path):
    tsx = _write(
        tmp_path,
        "Nav.tsx",
        """export function Nav() {
  const ref = useRef<Dialog>(null);
  const items: Array<Code> = [];
  return (
    <div>
      <Link href="/">🚀 ホーム</Link>
      <Modal open={true}><button>変更を保存する</button></Modal>
    </div>
  );
}
""",
    )
    findings = ui_check.check_file(tsx)
    assert _rule_ids(findings) == {"UI002"}
    assert findings[0].line == 6


def test_jsx_icon_child_inside_vague_button(tmp_path):
    tsx = _write(tmp_path, "Btn.tsx", "<button><Check size={16} /> OK</button>")
    assert "UI004" in _rule_ids(ui_check.check_file(tsx))


def test_vue_and_svelte_script_masked(tmp_path):
    vue = _write(
        tmp_path,
        "Comp.vue",
        """<script setup lang="ts">
const demo = "<button>OK</button>"; // ✦ 利用者1万人
</script>
<template>
  <button>送信</button>
</template>
""",
    )
    findings = ui_check.check_file(vue)
    assert [(f.rule_id, f.line) for f in findings] == [("UI004", 5)]

    svelte = _write(
        tmp_path,
        "Comp.svelte",
        """<script>
const sample = "利用者1万人 <button>OK</button>";
</script>
<button on:click={() => { doWork(); }}>実行</button>
""",
    )
    s_findings = ui_check.check_file(svelte)
    assert [(f.rule_id, f.line) for f in s_findings] == [("UI004", 4)]


def test_scss_nested_blocks_and_media_print(tmp_path):
    scss = _write(
        tmp_path,
        "card.scss",
        """.card {
  border-left: 4px solid #3b82f6;
  &:hover {
    padding: 8px;
  }
}
@media print {
  .print-only { border-left: 6px solid red; }
}
@media screen, print {
  .both { border-left: 6px solid red; }
}
""",
    )
    findings = ui_check.check_file(scss)
    by_line = [(f.rule_id, f.line) for f in findings]
    assert ("UI001", 2) in by_line
    assert ("UI012", 4) in by_line
    assert ("UI001", 11) in by_line
    assert ("UI001", 8) not in by_line


def test_inline_html_style_checks_ui006_and_ui011(tmp_path):
    html = _write(
        tmp_path,
        "inline.html",
        '<h1 style="background-clip: text; box-shadow: 0 0 24px red">Hi</h1>',
    )
    ui006 = [f for f in ui_check.check_file(html) if f.rule_id == "UI006"]
    assert len(ui006) == 2


# ---- ルール別境界値・偽陽性テスト ----


def test_ui001_left_border_boundaries(tmp_path):
    bad = _write(tmp_path, "bad.tsx", '<div className="border-l-4 border-l-blue-500 p-4">x</div>')
    ok_2px = _write(tmp_path, "ok2.tsx", '<a className="border-l-2 border-indigo-500 px-3">nav</a>')
    ok_quote = _write(tmp_path, "quote.tsx", '<blockquote className="border-l-4 border-indigo-500 pl-3">q</blockquote>')
    ok_var = _write(tmp_path, "var.css", ".box { border-left: 4px solid var(--border); }")
    assert "UI001" in _rule_ids(ui_check.check_file(bad))
    assert "UI001" not in _rule_ids(ui_check.check_file(ok_2px))
    assert "UI001" not in _rule_ids(ui_check.check_file(ok_quote))
    assert "UI001" not in _rule_ids(ui_check.check_file(ok_var))


def test_ui002_emoji_in_ui_vs_body_and_no_duplicate(tmp_path):
    bad = _write(tmp_path, "bad.tsx", "<button>⚙️ 設定</button>")
    nested = _write(tmp_path, "nested.tsx", '<button><span className="icon">🚀</span>追加</button>')
    ok_body = _write(tmp_path, "ok.html", "<article><p>リリース完了 🎉</p></article>")
    ok_code = _write(tmp_path, "code.html", '<h1><code>🚀</code></h1><pre><code><input type="submit" value="OK"></code></pre>')
    assert "UI002" in _rule_ids(ui_check.check_file(bad))
    assert len([f for f in ui_check.check_file(nested) if f.rule_id == "UI002"]) == 1
    assert "UI002" not in _rule_ids(ui_check.check_file(ok_body))
    assert ui_check.check_file(ok_code) == []


def test_ui003_decor_symbols_vs_section_ref(tmp_path):
    bad = _write(tmp_path, "bad.html", "<h2>§ プラン</h2>")
    ok_sec = _write(tmp_path, "ok.html", "<p>第12条 §12 および §3.2 を参照</p>")
    assert "UI003" in _rule_ids(ui_check.check_file(bad))
    assert "UI003" not in _rule_ids(ui_check.check_file(ok_sec))


def test_ui004_vague_vs_specific_buttons(tmp_path):
    bad = _write(tmp_path, "bad.html", '<button>送信</button><input type="submit" value="OK">')
    ok = _write(tmp_path, "ok.html", "<button>招待を送信</button><button>キャンセル</button>")
    assert len([f for f in ui_check.check_file(bad) if f.rule_id == "UI004"]) == 2
    assert "UI004" not in _rule_ids(ui_check.check_file(ok))


def test_ui005_nested_vs_sibling_modals(tmp_path):
    bad = _write(tmp_path, "bad.tsx", "<Dialog><DialogContent><DeleteConfirmDialog>x</DeleteConfirmDialog></DialogContent></Dialog>")
    ok = _write(tmp_path, "ok.tsx", "<div><Modal>A</Modal><Modal>B</Modal></div>")
    assert "UI005" in _rule_ids(ui_check.check_file(bad))
    assert "UI005" not in _rule_ids(ui_check.check_file(ok))


def test_ui006_modern_css_colors_and_layered_shadows(tmp_path):
    ok_css = _write(
        tmp_path,
        "ok.css",
        """
.a { box-shadow: 0 0 24px rgb(0 0 0 / 20%); }
.b { box-shadow: 0 0 24px #00000040; }
.c { box-shadow: 0 0 24px hsl(0 0% 0% / 0.2); }
.d { background: linear-gradient(to top, rgba(0, 0, 0, 0.6), transparent); }
""",
    )
    bad_css = _write(
        tmp_path,
        "bad.css",
        ".glow { box-shadow: 0 0 24px rgba(0, 220, 255, 0.8), 0 1px 2px black; }",
    )
    assert ui_check.check_file(ok_css) == []
    assert "UI006" in _rule_ids(ui_check.check_file(bad_css))


def test_ui007_static_vs_dynamic_and_reversed_order(tmp_path):
    bad = _write(tmp_path, "bad.tsx", "<p>先月比 +24%・利用者1万人</p>")
    ok = _write(tmp_path, "ok.tsx", "<p>{stats.userCount}人が利用中</p>")
    assert len([f for f in ui_check.check_file(bad) if f.rule_id == "UI007"]) == 2
    assert "UI007" not in _rule_ids(ui_check.check_file(ok))


def test_ui008_does_not_cross_parent_boundary(tmp_path):
    html = _write(
        tmp_path,
        "parent.html",
        """<header><span class="uppercase tracking-widest text-xs">ACME</span></header>
<main><h1>ダッシュボード</h1></main>
""",
    )
    assert "UI008" not in _rule_ids(ui_check.check_file(html))


def test_ui009_live_dot_sky_and_data_live(tmp_path):
    bad = _write(tmp_path, "bad.tsx", '<span className="h-2 w-2 rounded-full bg-sky-500 animate-ping" />')
    ok_live = _write(
        tmp_path,
        "ok.tsx",
        '<div data-live="true"><span className="h-2 w-2 rounded-full bg-green-500 animate-ping" /></div>',
    )
    ok_skel = _write(tmp_path, "skel.tsx", '<div className="h-4 w-4 rounded-full bg-neutral-200 animate-pulse" />')
    assert "UI009" in _rule_ids(ui_check.check_file(bad))
    assert "UI009" not in _rule_ids(ui_check.check_file(ok_live))
    assert "UI009" not in _rule_ids(ui_check.check_file(ok_skel))


def test_ui010_normal_vs_exception_badge(tmp_path):
    bad = _write(tmp_path, "bad.tsx", "<Badge>有効</Badge>")
    ok_exc = _write(tmp_path, "ok.tsx", '<span className="rounded-full bg-amber-100 px-2">遅延</span>')
    ok_btn = _write(tmp_path, "btn.tsx", '<button className="rounded-full bg-green-100 px-2">有効</button>')
    assert "UI010" in _rule_ids(ui_check.check_file(bad))
    assert "UI010" not in _rule_ids(ui_check.check_file(ok_exc))
    assert "UI010" not in _rule_ids(ui_check.check_file(ok_btn))


def test_ui011_font_size_limit_and_token_exclusion(tmp_path):
    six = _write(tmp_path, "page.tsx", '<div className="text-xs text-sm text-base text-lg text-xl text-2xl">x</div>')
    five = _write(tmp_path, "ok.tsx", '<div className="text-xs text-sm text-base text-lg text-xl">x</div>')
    tokens = _write(
        tmp_path,
        "_variables.scss",
        ".a{font-size:10px}.b{font-size:12px}.c{font-size:14px}.d{font-size:16px}.e{font-size:20px}.f{font-size:24px}",
    )
    assert "UI011" in _rule_ids(ui_check.check_file(six))
    assert "UI011" not in _rule_ids(ui_check.check_file(five))
    assert "UI011" not in _rule_ids(ui_check.check_file(tokens))


def test_ui012_hover_shift_and_descendant_exclusion(tmp_path):
    bad_css = _write(tmp_path, "a.css", ".btn:hover { font-weight: 700; }")
    ok_css = _write(
        tmp_path,
        "b.css",
        ".menu:hover .dropdown { padding: 8px; } .btn:hover { scroll-padding: 8px; background-color: #f3f4f6; }",
    )
    assert "UI012" in _rule_ids(ui_check.check_file(bad_css))
    assert "UI012" not in _rule_ids(ui_check.check_file(ok_css))


def test_ui013_same_element_or_block_only(tmp_path):
    bad_html = _write(tmp_path, "a.html", '<div class="bg-slate-900 overflow-y-auto">x</div>')
    ok_separate = _write(
        tmp_path,
        "sep.html",
        '<button class="bg-neutral-900 text-white">作成する</button><div class="overflow-y-auto">一覧</div>',
    )
    ok_blue = _write(
        tmp_path,
        "blue.html",
        '<style>.pane { background: #2563eb; overflow-y: auto; }</style><div class="pane">x</div>',
    )
    tsx_same = _write(tmp_path, "a.tsx", '<div className="bg-slate-900 overflow-y-auto">x</div>')
    assert "UI013" in _rule_ids(ui_check.check_file(bad_html))
    assert "UI013" not in _rule_ids(ui_check.check_file(ok_separate))
    assert "UI013" not in _rule_ids(ui_check.check_file(ok_blue))
    assert "UI013" not in _rule_ids(ui_check.check_file(tsx_same))


# ---- CLI オプション・インライン抑制スコープ・文字コード・ディレクトリ除外 ----


def test_inline_ignore_does_not_leak_to_next_line_and_supports_css_selector(tmp_path):
    html = _write(
        tmp_path,
        "leak.html",
        """<button>OK</button> <!-- ui-check-ignore: UI004 -->
<button>送信</button>
""",
    )
    findings = ui_check.check_file(html)
    assert [(f.rule_id, f.line) for f in findings] == [("UI004", 2)]

    css = _write(
        tmp_path,
        "sel.css",
        """/* ui-check-ignore: UI001 */
.card {
  border-left: 4px solid red;
}
""",
    )
    assert ui_check.check_file(css) == []

    body_text = _write(tmp_path, "plain.html", "<p>ui-check-ignore: UI004</p>\n<button>OK</button>")
    assert "UI004" in _rule_ids(ui_check.check_file(body_text))


def test_cli_strict_ignore_unknown_rule_and_json(tmp_path, capsys):
    warn_only = _write(tmp_path, "warn.tsx", "<p>利用者1万人突破</p>")
    assert ui_check.main([str(warn_only)]) == 0
    assert ui_check.main(["--strict", str(warn_only)]) == 1
    assert ui_check.main(["--strict", "--ignore", "UI007", str(warn_only)]) == 0
    assert ui_check.main(["--ignore", "UI999", str(warn_only)]) == 2

    capsys.readouterr()
    rc = ui_check.main(["--format", "json", str(warn_only)])
    assert rc == 0
    data = json.loads(capsys.readouterr().out)
    assert data["errors"] == 0
    assert data["warnings"] == 1
    assert data["findings"][0]["rule_id"] == "UI007"


def test_cli_non_utf8_and_missing_path_return_2(tmp_path):
    sjis = tmp_path / "sjis.html"
    sjis.write_bytes("<h1>日本語</h1>".encode("shift_jis"))
    assert ui_check.main([str(sjis)]) == 2
    assert ui_check.main([str(tmp_path / "does_not_exist.tsx")]) == 2


def test_directory_scan_allows_ancestor_named_build_and_skips_child_dirs(tmp_path):
    proj = tmp_path / "build" / "my-app"
    _write(proj, "src/App.tsx", "<main><button>変更を保存する</button></main>")
    _write(proj, "node_modules/pkg/index.tsx", "<button>OK</button>")
    _write(proj, "src/App.test.tsx", "<button>OK</button>")
    assert ui_check.main(["--strict", str(proj)]) == 0
    assert ui_check.main(["--strict", "--include-tests", str(proj)]) == 1
