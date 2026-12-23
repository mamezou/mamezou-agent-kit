"""プラグインのマニフェストと SKILL.md の整合性検査。実行: python3 -m pytest tests

Python 3.9 以上 (Path.is_relative_to を使う) と pytest が要る。
リポジトリ内のファイルだけを読む。ネットワークには接続しない (接続しようとしたら失敗させる)。

検査すること:

- plugins/*/.claude-plugin/plugin.json が JSON として読め、name・version・description を持つ。
  name はディレクトリ名と同じで、version は SemVer 形式。commands・agents・skills・hooks などに
  書いたパスはプラグインの中に実在する
- 各プラグインに、直下の SKILL.md、skills/*/SKILL.md、agents/*.md、commands/*.md、hooks/hooks.json、
  .mcp.json のどれかが1つ以上ある。assets/ のひな形は数えない
- plugin.json の license、各プラグインの LICENSE、リポジトリ直下と各プラグイン直下の README.md の
  「ライセンス」節が、リポジトリ直下の LICENSE と同じ Apache-2.0 を示す。
  README.md のどこにも Apache-2.0 以外のライセンス名 (MIT、BSD、GPL など) が無い
- plugins/ 配下の SKILL.md のフロントマターに name と description があり、name が親ディレクトリ名と同じ。
  プラグイン直下の tests/ 配下の fixture は対象外。skills/ 配下の各ディレクトリに SKILL.md がある。
  license・version・metadata.license・metadata.version を書いた場合は plugin.json の値と一致する
- .claude-plugin/marketplace.json の source が plugins/ 配下の実在するプラグインを指し、name が
  plugin.json と一致する。version や license を書いた場合は plugin.json と一致する。metadata.version を
  書いた場合は SemVer 形式。plugins/ 配下のプラグインはすべて marketplace に載っている
- hooks/hooks.json と plugin.json の hooks (インライン定義か JSON ファイルのパス) の command が参照する
  ${CLAUDE_PLUGIN_ROOT}/…・"${CLAUDE_PLUGIN_ROOT}"/…・$CLAUDE_PLUGIN_ROOT/… が実在する

検出できないこと:

- 版は各プラグインの plugin.json にしか書いていない。marketplace.json・README・SKILL.md に版の記載がなく、
  CHANGELOG もないため、version の上げ忘れは検出できない。検査するのは SemVer 形式かどうかだけ
- フロントマターは YAML ライブラリを使わずに読む。対応する書式は parse_frontmatter の docstring のとおり。
  複数行にわたる引用符の値と、フロー形式の [a, b] や {a: b} は解釈せず、文字列のまま読む
- ライセンス名の検査は、リポジトリ直下と各プラグイン直下の README.md だけを見る。
  SKILL.md の本文や references/ などの文書は見ない
- hook の command は ${CLAUDE_PLUGIN_ROOT} から始まるパスだけを確かめる。相対パスやほかの変数のパスは見ない。
  シェルのコメントを区別しないため、コメントの中の参照も確かめる
"""

from pathlib import Path
import json
import re
import shlex
import socket

import pytest


ROOT = Path(__file__).resolve().parents[1]
PLUGINS_DIR = ROOT / "plugins"
MARKETPLACE = ROOT / ".claude-plugin" / "marketplace.json"
ROOT_LICENSE = ROOT / "LICENSE"

PLUGINS = sorted(p for p in PLUGINS_DIR.iterdir() if p.is_dir()) if PLUGINS_DIR.is_dir() else []
PLUGIN_IDS = [p.name for p in PLUGINS]

REQUIRED_KEYS = ("name", "version", "description")

# https://semver.org/ の正規表現。\d は Unicode の数字にも当たるため [0-9] で書く。
SEMVER = re.compile(
    r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)"
    r"(?:-((?:0|[1-9][0-9]*|[0-9]*[a-zA-Z-][0-9a-zA-Z-]*)"
    r"(?:\.(?:0|[1-9][0-9]*|[0-9]*[a-zA-Z-][0-9a-zA-Z-]*))*))?"
    r"(?:\+([0-9a-zA-Z-]+(?:\.[0-9a-zA-Z-]+)*))?"
)

# plugin.json でパスを書ける項目。文字列か文字列の配列のときだけ実体を確かめる。
PATH_KEYS = ("commands", "agents", "skills", "hooks", "mcpServers", "outputStyles", "lspServers")

# プラグインの構成要素。プラグインごとに1つ以上あることを確かめる。
# assets/ のひな形 (pptx-design の slide-polish) は配布物の素材なので数えない。
COMPONENT_GLOBS = (
    "SKILL.md", "skills/*/SKILL.md", "agents/*.md", "commands/*.md", "hooks/hooks.json", ".mcp.json",
)

FRONTMATTER = re.compile(r"\A---[ \t]*\r?\n(.*?)\r?\n---[ \t]*(?:\r?\n|\Z)", re.DOTALL)
FRONTMATTER_KEY = re.compile(r"([A-Za-z0-9_][A-Za-z0-9_.-]*):(?:[ \t]+(.*?))?[ \t]*")
BLOCK_SCALAR = re.compile(r"[>|](?:[1-9]?[+-]?|[+-][1-9])")
# 引用符で囲まない値の中の「: 」と末尾の「:」。YAML ではキーの区切りと読まれ、読み込みに失敗する。
PLAIN_COLON = re.compile(r":(?:[ \t]|\Z)")

# README.md のライセンスの節と、そこに書くライセンス名。
README_LICENSE_TITLES = ("ライセンス", "License", "LICENSE")
APACHE_2 = re.compile(r"Apache(?:-2\.0|[ \t]+License,?[ \t]+(?:Version[ \t]+)?2\.0)(?!\.?[0-9])")
# Apache-2.0 以外のライセンス名。日本語に続く「MITライセンス」も拾うため、前後は英数字だけで区切る。
OTHER_LICENSE = re.compile(
    r"(?<![A-Za-z0-9])(MIT|ISC|BSD|L?GPL|AGPL|MPL|EPL|Unlicense|CC0|CC-BY)(?![A-Za-z0-9])"
)
FENCE = re.compile(r"[ ]{0,3}(`{3,}|~{3,})")
HEADING = re.compile(r"[ ]{0,3}(#{1,6})[ \t]+(.*?)[ \t#]*")

# hooks.json の command から ${CLAUDE_PLUGIN_ROOT}/… と $CLAUDE_PLUGIN_ROOT/… を取り出す。
# パスは空白、シェルの区切り記号 (; & | < > ( ))、引用符、` の手前までとする。
PLUGIN_ROOT_REF = re.compile(
    r"\$(?:\{CLAUDE_PLUGIN_ROOT\}|CLAUDE_PLUGIN_ROOT(?![A-Za-z0-9_]))/([^\s;&|<>()`'\"]+)"
)


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    """検査中のネットワーク接続を禁止する。"""

    def refuse(*args, **kwargs):
        raise AssertionError("このテストはネットワークに接続してはならない")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket.socket, "connect_ex", refuse)
    monkeypatch.setattr(socket, "create_connection", refuse)
    monkeypatch.setattr(socket, "getaddrinfo", refuse)


def load_json(path):
    """JSON を読む。同じキーが2回あるものも壊れたマニフェストとして扱う。"""

    def no_duplicates(pairs):
        keys = [k for k, _ in pairs]
        duplicated = sorted({k for k in keys if keys.count(k) > 1})
        if duplicated:
            raise ValueError(f"{path}: キーが重複しています: {duplicated}")
        return dict(pairs)

    return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=no_duplicates)


def manifest_path(plugin):
    return plugin / ".claude-plugin" / "plugin.json"


def load_manifest(plugin):
    path = manifest_path(plugin)
    assert path.is_file(), f"{path.relative_to(ROOT)} がありません"
    data = load_json(path)
    assert isinstance(data, dict), f"{path.relative_to(ROOT)} の最上位がオブジェクトではありません"
    return data


def parse_frontmatter(text):
    """SKILL.md 先頭の YAML フロントマターを読む。

    argument-hint の `[--project <dir>]` のように、YAML として厳密には解釈が変わる値を
    書く Skill があるため、YAML ライブラリには頼らず、次の書式だけを読む。

    - `キー: 値`。値は文字列のまま返す。'…' と "…" は引用符を外す。
      引用符の外の ` #` 以降と、`#` で始まる行はコメントとして捨てる
    - 字下げした継続行と `>` のブロックは空白で、`|` のブロックは改行でつなぐ
    - 値の無いキーの次行からの `- 項目` (字下げの有無を問わない) は文字列の配列にする
    - 値の無いキーの次行から字下げした `キー: 値` は入れ子の辞書にする (metadata など)

    次の場合は ValueError にする: フロントマターが無い、同じ階層でキーが重複する、
    キーとして読めない行や字下げの合わない行がある、タブで字下げしている、引用符が同じ行で閉じていない、
    引用符で囲まない値 (継続行と配列の項目を含む) に「: 」があるか、値が「:」で終わる。
    最後の場合は、厳密な YAML パーサーで読み込みに失敗するため、値を引用符で囲む。
    """
    m = FRONTMATTER.match(text)
    if not m:
        raise ValueError("先頭に --- で囲んだフロントマターがありません")
    lines = m.group(1).splitlines()
    for line in lines:
        if line.strip() and "\t" in line[: len(line) - len(line.lstrip())]:
            raise ValueError(f"タブで字下げした行があります: {line!r}")
    fields, i = _parse_mapping(lines, 0, 0)
    i = _skip_blank(lines, i)
    if i < len(lines):
        raise ValueError(f"字下げが合わない行があります: {lines[i]!r}")
    return fields


def _indent(line):
    return len(line) - len(line.lstrip(" "))


def _skip_blank(lines, i):
    """空行とコメントだけの行を飛ばす。"""
    while i < len(lines) and (not lines[i].strip() or lines[i].lstrip().startswith("#")):
        i += 1
    return i


def _is_item(text):
    return text == "-" or text.startswith("- ")


def _strip_comment(text):
    """引用符で囲まない値から、行頭か空白の直後の # 以降を除く。"""
    return re.split(r"(?:^|[ \t])#", text.strip(), maxsplit=1)[0].rstrip()


def _plain(text):
    """引用符で囲まない値を読む。YAML でキーの区切りと読まれる「: 」と末尾の「:」は拒否する。"""
    value = _strip_comment(text)
    if PLAIN_COLON.search(value):
        raise ValueError(
            f"引用符で囲まない値に「: 」があるか、値が「:」で終わっています。値を引用符で囲んでください: {value!r}"
        )
    return value


def _scalar(raw):
    """1行に収まる値を読む。"""
    raw = raw.strip()
    if raw[:1] == "'":
        m = re.fullmatch(r"'((?:[^']|'')*)'[ \t]*(?:#.*)?", raw)
        if not m:
            raise ValueError(f"引用符が同じ行で閉じていない値があります: {raw!r}")
        return m.group(1).replace("''", "'")
    if raw[:1] == '"':
        m = re.fullmatch(r'"((?:[^"\\]|\\.)*)"[ \t]*(?:#.*)?', raw)
        if not m:
            raise ValueError(f"引用符が同じ行で閉じていない値があります: {raw!r}")
        return re.sub(
            r"\\(.)", lambda e: {"n": "\n", "t": "\t"}.get(e.group(1), e.group(1)), m.group(1)
        )
    return _plain(raw)


def _continue_plain(lines, i, indent, value):
    """引用符の無い値に、字下げした継続行を空白でつなぐ。"""
    while True:
        j = _skip_blank(lines, i)
        if j >= len(lines) or _indent(lines[j]) <= indent:
            return value, i
        value = f"{value} {_plain(lines[j])}".strip()
        i = j + 1


def _block_scalar(lines, i, indent, style):
    body = []
    while i < len(lines) and (not lines[i].strip() or _indent(lines[i]) > indent):
        body.append(lines[i].strip())
        i += 1
    if style == "|":
        return "\n".join(body).strip("\n"), i
    return " ".join(part for part in body if part), i


def _sequence(lines, i, indent):
    items = []
    while True:
        i = _skip_blank(lines, i)
        if i >= len(lines) or _indent(lines[i]) != indent or not _is_item(lines[i][indent:]):
            return items, i
        raw = lines[i][indent + 1:].strip()
        items.append(_scalar(raw) if raw else "")
        i += 1


def _parse_mapping(lines, i, indent):
    fields = {}
    while True:
        i = _skip_blank(lines, i)
        if i >= len(lines) or _indent(lines[i]) < indent:
            return fields, i
        line = lines[i]
        if _indent(line) > indent:
            raise ValueError(f"字下げが合わない行があります: {line!r}")
        km = FRONTMATTER_KEY.fullmatch(line[indent:])
        if not km:
            raise ValueError(f"キーとして読めない行があります: {line!r}")
        key, raw = km.group(1), km.group(2) or ""
        if key in fields:
            raise ValueError(f"キー {key} が重複しています")
        i += 1
        if raw[:1] in ("'", '"'):
            fields[key] = _scalar(raw)
            continue
        value = _plain(raw)
        if BLOCK_SCALAR.fullmatch(value):
            fields[key], i = _block_scalar(lines, i, indent, value[0])
        elif value:
            fields[key], i = _continue_plain(lines, i, indent, value)
        else:
            j = _skip_blank(lines, i)
            child = _indent(lines[j]) if j < len(lines) else -1
            if child >= indent and _is_item(lines[j][child:]):
                fields[key], i = _sequence(lines, j, child)
            elif child > indent and FRONTMATTER_KEY.fullmatch(lines[j][child:]):
                fields[key], i = _parse_mapping(lines, j, child)
            elif child > indent:
                fields[key], i = _continue_plain(lines, i, indent, "")
            else:
                fields[key] = ""


def skill_files(plugins_dir=PLUGINS_DIR):
    """plugins/ 配下の SKILL.md を返す。プラグイン直下の tests/ 配下の fixture は対象にしない。

    プラグイン直下 (architecture-diagram、pptx-design)、skills/<Skill>/ (docs-tools、harness-ja)、
    assets/ のひな形 (pptx-design の slide-polish) のどれも、name は親ディレクトリ名と一致させる。
    skills/tests/SKILL.md のように、プラグイン直下でない tests/ の SKILL.md は対象にする。
    """
    if not plugins_dir.is_dir():
        return []
    return sorted(
        path for path in plugins_dir.rglob("SKILL.md")
        if path.relative_to(plugins_dir).parts[1:2] != ("tests",)
    )


SKILLS = skill_files()
SKILL_IDS = [str(path.parent.relative_to(PLUGINS_DIR)) for path in SKILLS]
SKILL_DIRS = sorted(
    skill for plugin in PLUGINS if (plugin / "skills").is_dir()
    for skill in (plugin / "skills").iterdir() if skill.is_dir()
)


def normalized(text):
    """行末の空白と末尾の空行の違いを無視して比べる。"""
    return "\n".join(line.rstrip() for line in text.splitlines()).strip("\n")


def license_spdx(text):
    """LICENSE の本文から SPDX 識別子を判定する。判定できなければ None。"""
    head = " ".join(text.split()[:8])
    if head.startswith("Apache License Version 2.0"):
        return "Apache-2.0"
    return None


ROOT_LICENSE_TEXT = ROOT_LICENSE.read_text(encoding="utf-8") if ROOT_LICENSE.is_file() else ""
ROOT_SPDX = license_spdx(ROOT_LICENSE_TEXT)


def test_plugins_exist():
    assert PLUGINS, f"{PLUGINS_DIR.relative_to(ROOT)} にプラグインがありません"
    assert SKILLS, "SKILL.md が1つも見つかりません"


def plugin_components(plugin, manifest):
    """プラグインが提供する Skill・エージェント・コマンド・hook などを返す。"""
    found = [
        str(path.relative_to(plugin))
        for pattern in COMPONENT_GLOBS
        for path in sorted(plugin.glob(pattern))
        if path.is_file()
    ]
    for key in PATH_KEYS:
        value = manifest.get(key)
        if isinstance(value, dict) and value:
            found.append(f"plugin.json の {key}")
        elif isinstance(value, (str, list)):
            rels = [value] if isinstance(value, str) else [v for v in value if isinstance(v, str)]
            found += [f"plugin.json の {key}: {rel}" for rel in rels if (plugin / rel).exists()]
    return found


@pytest.mark.parametrize("plugin", PLUGINS, ids=PLUGIN_IDS)
def test_plugin_has_components(plugin):
    """プラグインごとに、直下の SKILL.md、skills/*/SKILL.md、hooks/hooks.json などが1つ以上ある。"""
    assert plugin_components(plugin, load_manifest(plugin)), (
        f"{plugin.name}: SKILL.md・skills/*/SKILL.md・agents/*.md・commands/*.md・"
        "hooks/hooks.json・.mcp.json のどれもありません"
    )


# ---- マニフェスト (plugin.json) ----


@pytest.mark.parametrize("plugin", PLUGINS, ids=PLUGIN_IDS)
def test_manifest_has_required_keys(plugin):
    data = load_manifest(plugin)
    for key in REQUIRED_KEYS:
        assert key in data, f"{plugin.name}: plugin.json に {key} がありません"
        assert isinstance(data[key], str) and data[key].strip(), (
            f"{plugin.name}: plugin.json の {key} が空か文字列ではありません"
        )


@pytest.mark.parametrize("plugin", PLUGINS, ids=PLUGIN_IDS)
def test_manifest_name_matches_directory(plugin):
    assert load_manifest(plugin).get("name") == plugin.name


@pytest.mark.parametrize("plugin", PLUGINS, ids=PLUGIN_IDS)
def test_manifest_version_is_semver(plugin):
    version = load_manifest(plugin).get("version")
    assert isinstance(version, str) and SEMVER.fullmatch(version), (
        f"{plugin.name}: version {version!r} が SemVer (MAJOR.MINOR.PATCH) ではありません"
    )


@pytest.mark.parametrize("plugin", PLUGINS, ids=PLUGIN_IDS)
def test_manifest_paths_exist(plugin):
    data = load_manifest(plugin)
    for key in PATH_KEYS:
        value = data.get(key)
        paths = [value] if isinstance(value, str) else value if isinstance(value, list) else []
        for rel in paths:
            if not isinstance(rel, str):
                continue
            target = (plugin / rel).resolve()
            assert target.is_relative_to(plugin.resolve()), (
                f"{plugin.name}: plugin.json の {key} {rel!r} がプラグインの外を指しています"
            )
            assert target.exists(), f"{plugin.name}: plugin.json の {key} {rel!r} がありません"


def plugin_root_paths(command):
    """hook の command から、${CLAUDE_PLUGIN_ROOT} からの相対パスを取り出す。

    シェルと同じく引用符を外し、空白と ; && | などで語に分け、
    各語の中の ${CLAUDE_PLUGIN_ROOT}/… と $CLAUDE_PLUGIN_ROOT/… を拾う。
    シェルの # は語頭でだけコメントになるが、shlex は語の途中の # でも行の残りを捨てるため、
    コメントの扱いを切る。そのため本物のコメントの中の参照も拾う。
    引用符が閉じていなければ ValueError にする。
    """
    lexer = shlex.shlex(command, posix=True, punctuation_chars=True)
    lexer.whitespace_split = True
    lexer.commenters = ""
    return [rel for token in lexer for rel in PLUGIN_ROOT_REF.findall(token)]


def hook_sources(plugin, manifest):
    """hook の定義を (表示名, 中身) の組で返す。

    hooks/hooks.json と、plugin.json の hooks に書いたインライン定義と JSON ファイルを対象にする。
    パスが実在しないかプラグインの外を指すものは test_manifest_paths_exist が見るので、ここでは飛ばす。
    """
    root = plugin.resolve()
    value = manifest.get("hooks")
    sources = []
    if isinstance(value, dict):
        sources.append(("plugin.json の hooks", value))
    rels = ["hooks/hooks.json"]
    if isinstance(value, str):
        rels.append(value)
    elif isinstance(value, list):
        rels += [v for v in value if isinstance(v, str)]
    seen = set()
    for rel in rels:
        path = (plugin / rel).resolve()
        if path in seen or not path.is_file() or not path.is_relative_to(root):
            continue
        seen.add(path)
        sources.append((path.relative_to(root).as_posix(), load_json(path)))
    return sources


def hook_commands(node):
    """hook の定義から command の文字列をすべて取り出す。"""
    if isinstance(node, dict):
        own = [node["command"]] if isinstance(node.get("command"), str) else []
        return own + [c for child in node.values() for c in hook_commands(child)]
    if isinstance(node, list):
        return [c for child in node for c in hook_commands(child)]
    return []


@pytest.mark.parametrize("plugin", PLUGINS, ids=PLUGIN_IDS)
def test_hook_commands_exist(plugin):
    """hooks/hooks.json と plugin.json の hooks の command が参照する ${CLAUDE_PLUGIN_ROOT}/… が実在する。"""
    sources = hook_sources(plugin, load_manifest(plugin))
    if not sources:
        pytest.skip("hooks/hooks.json も plugin.json の hooks もありません")
    for label, definition in sources:
        commands = hook_commands(definition)
        assert commands, f"{plugin.name}: {label} に command がありません"
        for command in commands:
            try:
                rels = plugin_root_paths(command)
            except ValueError as e:
                pytest.fail(f"{plugin.name}: {label} の command {command!r} を読めません: {e}")
            for rel in rels:
                target = (plugin / rel).resolve()
                assert target.is_relative_to(plugin.resolve()), (
                    f"{plugin.name}: {label} の {rel} がプラグインの外を指しています"
                )
                assert target.exists(), f"{plugin.name}: {label} の {rel} がありません"


# ---- ライセンス ----


def test_root_license_is_apache():
    assert ROOT_LICENSE.is_file(), "リポジトリ直下に LICENSE がありません"
    assert ROOT_SPDX == "Apache-2.0", "リポジトリ直下の LICENSE が Apache License 2.0 ではありません"


@pytest.mark.parametrize("plugin", PLUGINS, ids=PLUGIN_IDS)
def test_manifest_license_matches_root(plugin):
    value = load_manifest(plugin).get("license")
    assert value == ROOT_SPDX, (
        f"{plugin.name}: plugin.json の license {value!r} がリポジトリ直下の {ROOT_SPDX} と違います"
    )


@pytest.mark.parametrize("plugin", PLUGINS, ids=PLUGIN_IDS)
def test_license_file_matches_root(plugin):
    path = plugin / "LICENSE"
    assert path.is_file(), f"{plugin.name}: LICENSE がありません"
    text = path.read_text(encoding="utf-8")
    assert license_spdx(text) == ROOT_SPDX, f"{plugin.name}: LICENSE が {ROOT_SPDX} ではありません"
    assert normalized(text) == normalized(ROOT_LICENSE_TEXT), (
        f"{plugin.name}: LICENSE の本文がリポジトリ直下の LICENSE と違います"
    )


def markdown_section(text, titles):
    """Markdown の見出しが titles のどれかに当たる最初の節の本文を返す。無ければ None。

    節は次の同じか上の階層の見出しの手前まで。コードブロックの中の # の行は見出しとみなさない。
    """
    fence = None
    level = None
    body = []
    for line in text.splitlines():
        heading = None
        if fence is None:
            opened = FENCE.match(line)
            if opened:
                fence = opened.group(1)
            else:
                heading = HEADING.fullmatch(line)
        elif re.fullmatch(rf"[ ]{{0,3}}{re.escape(fence[0])}{{{len(fence)},}}[ \t]*", line):
            fence = None
        if level is not None:
            if heading and len(heading.group(1)) <= level:
                break
            body.append(line)
        elif heading and heading.group(2) in titles:
            level = len(heading.group(1))
    return None if level is None else "\n".join(body)


README_FILES = [ROOT / "README.md", *(plugin / "README.md" for plugin in PLUGINS)]


@pytest.mark.parametrize("readme", README_FILES, ids=[str(p.relative_to(ROOT)) for p in README_FILES])
def test_readme_license(readme):
    """README.md の「ライセンス」節が Apache-2.0 を示し、ほかのライセンス名がどこにも無い。

    ライセンスの一括変更で、README に古いライセンス名が残るのを見つける。
    """
    rel = readme.relative_to(ROOT)
    assert readme.is_file(), f"{rel} がありません"
    text = readme.read_text(encoding="utf-8")
    section = markdown_section(text, README_LICENSE_TITLES)
    assert section is not None, f"{rel} に「ライセンス」の見出しがありません"
    assert APACHE_2.search(section), (
        f"{rel} の「ライセンス」節に Apache-2.0 か Apache License 2.0 の記載がありません"
    )
    others = sorted(set(OTHER_LICENSE.findall(text)))
    assert not others, f"{rel} に Apache-2.0 以外のライセンス名があります: {others}"


# ---- SKILL.md ----


@pytest.mark.parametrize(
    "skill_dir", SKILL_DIRS, ids=[str(p.relative_to(PLUGINS_DIR)) for p in SKILL_DIRS]
)
def test_skill_dir_has_skill_md(skill_dir):
    assert (skill_dir / "SKILL.md").is_file(), f"{skill_dir.relative_to(ROOT)} に SKILL.md がありません"


def read_skill_frontmatter(skill_md):
    try:
        return parse_frontmatter(skill_md.read_text(encoding="utf-8"))
    except ValueError as e:
        pytest.fail(f"{skill_md.relative_to(ROOT)}: {e}")


@pytest.mark.parametrize("skill_md", SKILLS, ids=SKILL_IDS)
def test_skill_frontmatter(skill_md):
    rel = skill_md.relative_to(ROOT)
    dirname = skill_md.parent.name
    fields = read_skill_frontmatter(skill_md)
    for key in ("name", "description"):
        value = fields.get(key)
        assert isinstance(value, str) and value.strip(), (
            f"{rel}: フロントマターに {key} が無いか、文字列ではありません"
        )
    assert fields["name"] == dirname, (
        f"{rel}: name {fields['name']!r} がディレクトリ名 {dirname!r} と違います"
    )


@pytest.mark.parametrize("skill_md", SKILLS, ids=SKILL_IDS)
def test_skill_frontmatter_matches_manifest(skill_md):
    """SKILL.md に license・version (metadata の下を含む) があれば、属するプラグインの plugin.json と同じ。

    ライセンスの一括変更や版の更新で、SKILL.md 側に古い値が残るのを見つける。
    """
    rel = skill_md.relative_to(ROOT)
    plugin = PLUGINS_DIR / skill_md.relative_to(PLUGINS_DIR).parts[0]
    manifest = load_manifest(plugin)
    fields = read_skill_frontmatter(skill_md)
    metadata = fields.get("metadata") if isinstance(fields.get("metadata"), dict) else {}
    for key in ("license", "version"):
        for label, value in ((key, fields.get(key)), (f"metadata.{key}", metadata.get(key))):
            if value is None:
                continue
            assert value == manifest.get(key), (
                f"{rel}: {label} {value!r} が {plugin.name} の plugin.json の {key} "
                f"{manifest.get(key)!r} と違います"
            )


# ---- marketplace 定義 ----


@pytest.fixture(scope="module")
def marketplace():
    assert MARKETPLACE.is_file(), f"{MARKETPLACE.relative_to(ROOT)} がありません"
    data = load_json(MARKETPLACE)
    assert isinstance(data, dict)
    assert isinstance(data.get("name"), str) and data["name"].strip()
    assert isinstance(data.get("plugins"), list) and data["plugins"]
    return data


def test_marketplace_names_are_unique(marketplace):
    names = [entry.get("name") for entry in marketplace["plugins"]]
    assert len(names) == len(set(names)), f"marketplace.json の name が重複しています: {names}"


def test_marketplace_lists_every_plugin(marketplace):
    sources = {
        (ROOT / entry["source"]).resolve()
        for entry in marketplace["plugins"]
        if isinstance(entry.get("source"), str)
    }
    missing = [p.name for p in PLUGINS if p.resolve() not in sources]
    assert not missing, f"marketplace.json に載っていないプラグインがあります: {missing}"


def test_marketplace_metadata_version(marketplace):
    version = (marketplace.get("metadata") or {}).get("version")
    if version is None:
        pytest.skip("marketplace.json に metadata.version がありません")
    assert isinstance(version, str) and SEMVER.fullmatch(version)


def test_marketplace_entries_match_plugins(marketplace):
    for entry in marketplace["plugins"]:
        name = entry.get("name")
        source = entry.get("source")
        assert isinstance(source, str) and source.startswith("./"), (
            f"marketplace.json の {name}: source {source!r} がリポジトリ内の相対パスではありません"
        )
        plugin = (ROOT / source).resolve()
        assert plugin.is_relative_to(PLUGINS_DIR.resolve()), (
            f"marketplace.json の {name}: source {source!r} が plugins/ の外を指しています"
        )
        assert manifest_path(plugin).is_file(), (
            f"marketplace.json の {name}: {source}/.claude-plugin/plugin.json がありません"
        )
        manifest = load_manifest(plugin)
        assert name == manifest.get("name"), (
            f"marketplace.json の name {name!r} が {source} の plugin.json の name "
            f"{manifest.get('name')!r} と違います"
        )
        for key in ("version", "license"):
            if key in entry:
                assert entry[key] == manifest.get(key), (
                    f"marketplace.json の {name}: {key} {entry[key]!r} が plugin.json の "
                    f"{manifest.get(key)!r} と違います"
                )


# ---- 検査に使う関数そのもの ----


def fm(body):
    return parse_frontmatter(f"---\n{body}\n---\n本文\n")


@pytest.mark.parametrize(
    "body, expected",
    [
        ("name: foo\ndescription: 説明", {"name": "foo", "description": "説明"}),
        ("name: foo # 注記\ndescription: a#b", {"name": "foo", "description": "a#b"}),
        ("name: 'it''s' # 注記\ndescription: \"a \\\"b\\\"\"", {"name": "it's", "description": 'a "b"'}),
        ("name: foo\n# コメント\n\ndescription: d", {"name": "foo", "description": "d"}),
        ("description: 1行目\n  2行目", {"description": "1行目 2行目"}),
        ("description:\n  1行目\n  2行目", {"description": "1行目 2行目"}),
        ("description: >\n  1行目\n  2行目\nname: x", {"description": "1行目 2行目", "name": "x"}),
        ("description: |-\n  1行目\n  2行目", {"description": "1行目\n2行目"}),
        ("allowed-tools:\n- Read\n- Grep # 注記\nname: x", {"allowed-tools": ["Read", "Grep"], "name": "x"}),
        ("allowed-tools:\n  - Read\n  - 'Bash(ls:*)'", {"allowed-tools": ["Read", "Bash(ls:*)"]}),
        (
            "name: x\nmetadata:\n  version: 0.2.1\n  license: MIT\nlicense: Apache-2.0",
            {"name": "x", "metadata": {"version": "0.2.1", "license": "MIT"}, "license": "Apache-2.0"},
        ),
        ("argument-hint: [--project <dir>] [--days N] <語>...", {"argument-hint": "[--project <dir>] [--days N] <語>..."}),
        ("allowed-tools: Bash(${CLAUDE_SKILL_DIR}/scripts/x.sh *)", {"allowed-tools": "Bash(${CLAUDE_SKILL_DIR}/scripts/x.sh *)"}),
        ("name:\ndescription: d", {"name": "", "description": "d"}),
        ("description: 'Use when: foo'", {"description": "Use when: foo"}),
        ("description: a:b http://x/y # c: d", {"description": "a:b http://x/y"}),
    ],
)
def test_parse_frontmatter_reads(body, expected):
    assert fm(body) == expected


@pytest.mark.parametrize(
    "text, message",
    [
        ("name: foo\n", "フロントマターがありません"),
        ("---\nname: a\nname: b\n---\n", "キー name が重複"),
        ("---\nname: a\n読めない行\n---\n", "キーとして読めない行"),
        ("---\nname: a\n- b\n---\n", "キーとして読めない行"),
        ("---\nmetadata:\n  a: 1\n b: 2\n---\n", "字下げが合わない行"),
        ("---\nname: \"a\"\n  b\n---\n", "字下げが合わない行"),
        ("---\nmetadata:\n\tversion: 1.0.0\n---\n", "タブで字下げ"),
        ("---\nname: \"a\n---\n", "引用符が同じ行で閉じていない"),
        ("---\ndescription: Use when: foo\n---\n", "引用符で囲まない値に「: 」"),
        ("---\ndescription: foo:\n---\n", "引用符で囲まない値に「: 」"),
        ("---\ndescription: a\n  b: c\n---\n", "引用符で囲まない値に「: 」"),
        ("---\nallowed-tools:\n- a: b\n---\n", "引用符で囲まない値に「: 」"),
    ],
)
def test_parse_frontmatter_rejects(text, message):
    with pytest.raises(ValueError, match=message):
        parse_frontmatter(text)


@pytest.mark.parametrize(
    "command, expected",
    [
        ('bash "${CLAUDE_PLUGIN_ROOT}/hooks/a.sh" Stop', ["hooks/a.sh"]),
        ('bash "${CLAUDE_PLUGIN_ROOT}"/hooks/a.sh', ["hooks/a.sh"]),
        ("$CLAUDE_PLUGIN_ROOT/hooks/a.sh", ["hooks/a.sh"]),
        ("${CLAUDE_PLUGIN_ROOT}/hooks/a.sh; $CLAUDE_PLUGIN_ROOT/hooks/b.sh", ["hooks/a.sh", "hooks/b.sh"]),
        ("${CLAUDE_PLUGIN_ROOT}/hooks/a.sh&&echo ok|cat", ["hooks/a.sh"]),
        ('bash -c "cd ${CLAUDE_PLUGIN_ROOT}/hooks && ./a.sh"', ["hooks"]),
        ("$CLAUDE_PLUGIN_ROOT_X/a.sh ${CLAUDE_PLUGIN_ROOT}", []),
        ("x=${y#z}; ${CLAUDE_PLUGIN_ROOT}/hooks/missing.sh", ["hooks/missing.sh"]),
        ("bash ${CLAUDE_PLUGIN_ROOT}/hooks/a.sh # ${CLAUDE_PLUGIN_ROOT}/hooks/b.sh", ["hooks/a.sh", "hooks/b.sh"]),
    ],
)
def test_plugin_root_paths(command, expected):
    assert plugin_root_paths(command) == expected


def test_plugin_root_paths_rejects_unclosed_quote():
    with pytest.raises(ValueError):
        plugin_root_paths('bash "${CLAUDE_PLUGIN_ROOT}/hooks/a.sh')


def test_hook_sources_reads_manifest_hooks(tmp_path):
    (tmp_path / "hooks").mkdir()
    (tmp_path / "hooks" / "hooks.json").write_text('{"hooks": {"Stop": [{"command": "a"}]}}', encoding="utf-8")
    (tmp_path / "extra.json").write_text('{"command": "b"}', encoding="utf-8")
    inline = {"Stop": [{"hooks": [{"command": "c"}]}]}
    assert [(label, hook_commands(d)) for label, d in hook_sources(tmp_path, {"hooks": inline})] == [
        ("plugin.json の hooks", ["c"]),
        ("hooks/hooks.json", ["a"]),
    ]
    assert [label for label, _ in hook_sources(tmp_path, {"hooks": ["./extra.json", "hooks/hooks.json"]})] == [
        "hooks/hooks.json",
        "extra.json",
    ]
    assert hook_sources(tmp_path / "hooks", {"hooks": "../extra.json"}) == []


def test_skill_files_skips_only_plugin_tests(tmp_path):
    for rel in ("p/SKILL.md", "p/tests/fixtures/x/SKILL.md", "p/skills/tests/SKILL.md", "p/skills/a/SKILL.md"):
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_text("", encoding="utf-8")
    assert [p.relative_to(tmp_path).as_posix() for p in skill_files(tmp_path)] == [
        "p/SKILL.md",
        "p/skills/a/SKILL.md",
        "p/skills/tests/SKILL.md",
    ]


@pytest.mark.parametrize(
    "text, expected",
    [
        ("# T\n\n## ライセンス\n\nApache-2.0\n", "\nApache-2.0"),
        ("## ライセンス\nA\n### 補足\nB\n## 次\nC\n", "A\n### 補足\nB"),
        ("```sh\n## ライセンス\n```\n## 次\nC\n", None),
        ("## ライセンス\n```\n## コード\n```\nA\n# 次\n", "```\n## コード\n```\nA"),
        ("## License\nApache License 2.0\n", "Apache License 2.0"),
        ("## 使い方\nA\n", None),
    ],
)
def test_markdown_section(text, expected):
    assert markdown_section(text, README_LICENSE_TITLES) == expected


@pytest.mark.parametrize(
    "text, expected",
    [
        ("Apache-2.0", []),
        ("MIT", ["MIT"]),
        ("MITライセンス、GPL-3.0、BSD-3-Clause", ["MIT", "GPL", "BSD"]),
        ("SUBMIT と LIMIT と REPL", []),
    ],
)
def test_other_license_names(text, expected):
    assert OTHER_LICENSE.findall(text) == expected


@pytest.mark.parametrize(
    "text, found",
    [
        ("Apache-2.0", True),
        ("Apache License 2.0。`LICENSE` を参照。", True),
        ("Apache License, Version 2.0", True),
        ("Apache-2.01", False),
        ("Apache License 1.1", False),
    ],
)
def test_apache_2_notation(text, found):
    assert bool(APACHE_2.search(text)) == found
