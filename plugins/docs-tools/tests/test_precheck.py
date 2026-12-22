"""オフラインの回帰検査。実行: python3 -m pytest plugins/docs-tools/tests"""

from pathlib import Path
import re
import subprocess

import pytest


TESTS = Path(__file__).resolve().parent
PRECHECK = TESTS.parent / "skills/draft-precheck/scripts/precheck.sh"

# 入力 fixture と期待結果を分離する。見出しの削除も回帰として扱う。
SECTIONS = """内部パス断片
絶対パス
ローカル拡張子の素出し
文脈依存度の高い英単語 (要文脈確認)
組版記号 § ¶ ‡ †
外部 AI 言及
指示語の出現行
括弧の中身
同じ括弧の中身が3回以上 (回数 中身)
3回以上の長い識別子
60字超の文
読点が2つ以上の文 (括弧の中の読点は数えない)
1行に2文以上を詰めた行
予告の文 (次のとおり / 次の〜がある / 以下に示す)
同じ文末が3文以上続く箇所
「〜は、」で始まる文が3文以上続く箇所
物や事柄を主語にしがちな文末 (発生する / 決まる / 変わる)
矮小化表現 (するだけ / だけです / のみです)
指摘された語 (走り続け / シードする / 移し先 / 書き戻 / ハマった / 差し替えられ / にあたります / 目立ちます)
数を予告する前置き (注意点が3つある / 3つの点が / 6つの手順で)
未確認の印""".splitlines()

EXPECTED = {
    pattern: {section: ["なし"] for section in SECTIONS}
    for pattern in ("japanese", "code", "table", "url", "math")
}


def run(*args):
    result = subprocess.run(
        args, cwd=TESTS, capture_output=True, text=True, encoding="utf-8",
        timeout=120,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    return result


@pytest.mark.parametrize("pattern", EXPECTED)
def test_valid_document(pattern):
    fixture = TESTS / "fixtures" / f"precheck-valid-{pattern}.md"
    result = run("bash", str(PRECHECK), str(fixture))
    # 正常文書の precheck は標準エラーにも診断を出さない。
    assert result.stderr == "", result.stderr
    output = result.stdout
    sections = {}
    current = None
    headers = {f"[{section}]": section for section in (*SECTIONS, "バイト数")}
    for line in output.splitlines():
        # 検出結果に角括弧があっても、既知の見出しと完全一致する行だけを区切りにする。
        if line in headers:
            current = headers[line]
            assert current not in sections, output
            sections[current] = []
        elif line.strip():
            assert current is not None, output
            sections[current].append(line.strip())
    # バイト数は診断ではなく統計。空文書を検査してしまう回帰も防ぐ。
    expected = {**EXPECTED[pattern], "バイト数": [str(fixture.stat().st_size)]}
    assert sections == expected, output


def test_existing_detection_suite():
    """既存の異常検出・構成検査を pytest からも実行する。"""
    # 既存スイートの警告・診断は許容し、終了コードと集計で成否を確認する。
    result = run("bash", str(TESTS / "run.sh"))
    output = result.stdout
    # run.sh の最終行は「PASS 件数 / FAIL 件数」。検査が実行され、失敗が0件か確認する。
    assert re.fullmatch(r"PASS [1-9][0-9]* / FAIL 0", output.splitlines()[-1]), output
