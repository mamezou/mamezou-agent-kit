#!/bin/bash
# docs-tools の同梱スクリプトの検査。
# tests/fixtures/precheck-sample.md を precheck.sh に通し、節ごとの出力を期待値と比べる。
# tests/fixtures/transcripts/ の会話の記録を一時ディレクトリへ写し、session-recall.sh と
# code-origin.sh の出力を期待値と比べる。
# skills/doc-structure/samples/ の見本を outline-check.py に通し、当たりの件数を期待値と比べる。
# skills/adr-writer/samples/ の見本と、それを壊したものを adr-check.py に通し、終了コードと一覧を見る。
# skills/write-postmortem/ の完成サンプルとテンプレート、tests/fixtures/postmortem-bad.md、完成サンプルを
# 1か所ずつ壊した文書と、誤検知しやすい文を足した文書を postmortem-check.py に通し、終了コードと違反の文言を期待値と比べる。
# skills/runbook-writer/ の完成サンプルとテンプレート、tests/fixtures/runbook-bad.md、完成サンプルを壊した文書を
# runbook-check.py に通し、必須の章と表、未記入の印、説明文の消し忘れの検査を確かめる。ヒアドキュメント、
# リダイレクト、比較式、型の引数、矢印、HTML 要素を足した文書が合格し、その近くの本物の置き換え印は出ることも確かめる。
# skills/threat-model-writer/ の記入済みサンプル2種とテンプレート、tests/fixtures/threat-model-bad.md を
# threat-model-check.py に通し、終了コードと主な違反の文言を確かめる。細かい検査は test_threat_model_check.py にある。
# skills/nfr-writer/ の記入済みサンプルとテンプレート、tests/fixtures/nfr-bad.md を nfr-check.py に通し、
# 終了コードと、行番号の付いた違反の文言を確かめる。
# skills/cutover-plan/ の記入済みサンプルとテンプレート、tests/fixtures/cutover-bad.md、記入済みサンプルから必須の章や
# 切り戻し手順の定義 (章、判断期限、判断者、手順の表) を壊した文書と、未記入の印を足した文書を cutover-check.py に通し、
# サンプルが合格し、壊した文書が終了コード 1 で不合格になることを確かめる。
# skills/observability-design/ の記入済みサンプルとテンプレート、tests/fixtures/observability-bad.md、記入済みサンプルから
# 必須の章・アラート条件の数値と単位・通知先を壊した文書と、未記入の印を足した文書を observability-check.py に通し、
# サンプルが合格し、壊した文書が終了コード 1 で不合格になることを確かめる。ID の桁の境界、評価期間の書き方、
# GB のような単位、分けた表、「未定」の書き方、式の閾値、N 回中 M 回も確かめ、細かい組み合わせは test_observability_check.py で見る。
# skills/performance-test-plan/ の記入済みサンプルとテンプレート、tests/fixtures/performance-test-bad.md、記入済みサンプルから
# 必須の章・想定同時利用者数・シナリオ比率・合格基準の数値を壊した文書と、未記入の印を足した文書を
# performance-test-check.py に通す。分けた表、「未定」の書き方、中断の条件、合格判定、ID の参照切れ、合格の向きと範囲、開放型、
# リスクなし、実務で使う単位の表記も確かめ、細かい組み合わせは test_performance_test_check.py で見る。
# skills/api-design-writer/ の完成サンプルとテンプレート、tests/fixtures/api-design-bad.md、完成サンプルから詳細定義・
# エラーコードの定義・ステータス・認可・ロール・パスパラメーター・ページング・冪等性の方針を壊した文書を api-design-check.py に通し、終了コードと違反の文言を確かめる。
# 分けた表と「未定」の細かい組み合わせは test_api_design_check.py で見る。
# skills/system-test-plan/ の記入済みサンプルとテンプレート、tests/fixtures/system-test-bad.md、記入済みサンプルから
# 必須の章・空欄・入退場基準の定量性・テストケース件数の整合・障害管理の数値・テスト期間と日程の両端・ID の参照を壊した文書と、
# 未記入の印を足した文書を system-test-check.py に通す。細かい組み合わせは test_system_test_check.py で見る。
# skills/database-design-writer/ の記入済みサンプルとテンプレート、tests/fixtures/database-design-bad.md、記入済みサンプルから
# マイグレーションの見出し語・使用インデックス・保持方針を壊した文書を database-design-check.py に通す。
# 細かい組み合わせは test_database_design_check.py で見る。
# 末尾に PASS / FAIL 件数を出し、FAIL が 1 件でもあれば exit 1。
#
# 使い方: bash tests/run.sh   (リポジトリ内のどのディレクトリからでも実行できる)

set -uo pipefail

SCRIPT_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
ROOT=$(cd "$SCRIPT_DIR/.." && pwd)
PRECHECK="$ROOT/skills/draft-precheck/scripts/precheck.sh"
SAMPLE="$SCRIPT_DIR/fixtures/precheck-sample.md"

for f in "$PRECHECK" "$SAMPLE"; do
  if [[ ! -f "$f" ]]; then
    echo "ファイルが見つかりません: $f" >&2
    exit 1
  fi
done

pass=0
fail=0

if ! out=$(bash "$PRECHECK" "$SAMPLE"); then
  echo "precheck.sh が失敗しました: $SAMPLE" >&2
  exit 1
fi

# 見出し [名前] の次の行から、次の見出しの前までを返す
section_of() {
  awk -v name="[$1]" '$0 == name { on = 1; next } /^\[/ { on = 0 } on' <<< "$out"
}

# check <説明> <has|not> <節の名前> <固定文字列>
# 節の見出しが出力にないときは、has でも not でも FAIL にする
check() {
  local desc="$1" want="$2" body got=not
  if ! grep -qxF -- "[$3]" <<< "$out"; then
    fail=$((fail + 1))
    echo "FAIL $desc (節「$3」が出力にない)"
    return
  fi
  body=$(section_of "$3")
  if grep -qF -- "$4" <<< "$body"; then
    got=has
  fi
  if [[ "$got" == "$want" ]]; then
    pass=$((pass + 1))
    echo "PASS $desc"
  else
    fail=$((fail + 1))
    echo "FAIL $desc (節「$3」に「$4」が$([[ "$got" == has ]] && echo ある || echo ない))"
  fi
}

PAREN="同じ括弧の中身が3回以上 (回数 中身)"
COMMA="読点が2つ以上の文 (括弧の中の読点は数えない)"
PACKED="1行に2文以上を詰めた行"

check "PA-1 3回出る括弧を回数つきで出す (表のセルの1回を含む)" has "$PAREN" "3 受付窓口"
check "PA-2 2回の括弧は出さない" not "$PAREN" "施設担当"
check "PA-3 1回の括弧は出さない" not "$PAREN" "投影機"
check "PA-4 全角と半角の括弧を同じものとして数える" has "$PAREN" "3 支払担当"

check "CM-1 読点3つの文を出す" has "$COMMA" "5:読点3: 申請者は、利用日の3日前までに"
check "CM-2 括弧の中の読点を数えない (外が2つ)" has "$COMMA" "7:読点2: 会議室には、"
check "CM-3 括弧の外の読点が1つの文は出さない" not "$COMMA" "型番A"
check "CM-4 読点のない文は出さない" not "$COMMA" "前日までに予約を確定する"
check "CM-5 「。」で終わらない箇条書きの項目は出さない" not "$COMMA" "筆記用具"
check "CM-6 表の行は出さない" not "$COMMA" "応接室"
check "CM-7 コードブロックの中は出さない" not "$COMMA" "コードブロック"

check "PK-1 句点の後に次の文が続く1行2文を出す" has "$PACKED" "3:総務部(受付窓口)は、予約の申請を受け付ける。"
check "PK-2 1行1文の行は出さない" not "$PACKED" "前日までに予約を確定する"

# 空のファイルでも正常に終わる
empty=$(mktemp)
if bash "$PRECHECK" "$empty" > /dev/null; then
  pass=$((pass + 1))
  echo "PASS EX-1 空のファイルで正常に終わる"
else
  fail=$((fail + 1))
  echo "FAIL EX-1 空のファイルで正常に終わる"
fi
rm -f "$empty"

# --slides: 1通の文面として数える項目を出さず、題材しだいの項目に「(スライド: 要確認)」を付ける。
# 指定なしの出力は上の検査で見ている
normal_out="$out"
out=$(bash "$PRECHECK" --slides "$SAMPLE")
sl_has() { if grep -qxF -- "[$2]" <<< "$out"; then pass=$((pass + 1)); echo "PASS $1"; else fail=$((fail + 1)); echo "FAIL $1 (節「$2」が出力にない)"; fi; }
sl_not() { if grep -qF -- "[$2" <<< "$out"; then fail=$((fail + 1)); echo "FAIL $1 (節「$2」が出力にある)"; else pass=$((pass + 1)); echo "PASS $1"; fi; }
sl_not "SL-1 スライドではバイト数を出さない" "バイト数"
sl_not "SL-1b スライドでは1行2文以上の検査を出さない" "1行に2文以上を詰めた行"
sl_not "SL-2 スライドでは同じ括弧の中身の回数を出さない" "同じ括弧の中身が3回以上"
sl_not "SL-3 スライドでは長い識別子の回数を出さない" "3回以上の長い識別子"
sl_has "SL-4 スライドでは外部 AI 言及を要確認として出す" "外部 AI 言及 (スライド: 要確認)"
sl_has "SL-5 スライドでは内部パス断片を要確認として出す" "内部パス断片 (スライド: 要確認)"
check "SL-6 スライドでも読点の検査は同じ" has "$COMMA" "5:読点3: 申請者は、利用日の3日前までに"
out="$normal_out"
if grep -qxF "[バイト数]" <<< "$out" && grep -qxF "[外部 AI 言及]" <<< "$out"; then
  pass=$((pass + 1)); echo "PASS SL-7 指定なしの見出しは変わらない"
else
  fail=$((fail + 1)); echo "FAIL SL-7 指定なしの見出しは変わらない"
fi

# ---- session-recall.sh と code-origin.sh ----
# 会話の記録の置き場を一時ディレクトリに作り、CLAUDE_CONFIG_DIR で指す。記録の中の @HOME@ は
# 置き場のパスに、@NOW@ は今の時刻に置き換える
RECALL="$ROOT/skills/session-recall/scripts/session-recall.sh"
ORIGIN="$ROOT/skills/draft-precheck/scripts/code-origin.sh"
FIX="$SCRIPT_DIR/fixtures/transcripts"
for f in "$RECALL" "$ORIGIN" "$FIX/projects/-work-proj-a/sess-a1.jsonl"; do
  if [[ ! -f "$f" ]]; then
    echo "ファイルが見つかりません: $f" >&2
    exit 1
  fi
done

work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
home="$work/claude"
mkdir -p "$home"
cp -R "$FIX/projects" "$home/"
now=$(date -u +%Y-%m-%dT%H:%M:%S.000Z)
find "$home" -name '*.jsonl' -exec sed -i -e "s|@HOME@|$home|g" -e "s|@NOW@|$now|g" {} +
transcript="$home/projects/-work-proj-a/sess-a1.jsonl"

# expect <説明> <has|not> <固定文字列> <出力>
expect() {
  local desc="$1" want="$2" got=not
  if grep -qF -- "$3" <<< "$4"; then
    got=has
  fi
  if [[ "$got" == "$want" ]]; then
    pass=$((pass + 1))
    echo "PASS $desc"
  else
    fail=$((fail + 1))
    echo "FAIL $desc (「$3」が$([[ "$got" == has ]] && echo ある || echo ない))"
  fi
}

# expect_rc <説明> <期待する終了コード> <実際の終了コード>
expect_rc() {
  if [[ "$2" == "$3" ]]; then
    pass=$((pass + 1))
    echo "PASS $1"
  else
    fail=$((fail + 1))
    echo "FAIL $1 (終了コード $3。期待は $2)"
  fi
}

recall() {
  CLAUDE_CONFIG_DIR="$home" bash "$RECALL" --project /work/proj-a "$@" 2>&1
}
NOHIT="一致する記録はありません"

out=$(recall MARKER-USER)
expect "RC-1 依頼者の入力を出す" has "依頼者の入力" "$out"
expect "RC-2 ほかの案件の置き場の記録を読まない" not "proj-b-ng" "$out"

out=$(recall MARKER-SHARED)
expect "RC-3 cwd が案件の下の行を出す" has "proj-a-ok" "$out"
expect "RC-4 cwd が案件のサブディレクトリの行を出す" has "proj-a-sub-ok" "$out"
expect "RC-5 cwd が名前の前方だけ同じディレクトリの行を出さない" not "proj-ab-ng" "$out"
expect "RC-6 cwd が案件の外の行を出さない" not "other-ng" "$out"
expect "RC-7 新しい順に出す" has "proj-a-sub-ok" "$(awk '/^\[1\]/ { on = 1 } /^\[2\]/ { on = 0 } on' <<< "$out")"

out=$(recall MARKER-ARRAY)
expect "RC-8 配列形式のツールの結果を読む" has "ツールの結果 (Read)" "$out"
expect "RC-9 配列形式のツールの結果の本文を出す" has "total_errors = 42" "$out"

out=$(recall MARKER-SAVED)
expect "RC-10 Full output saved to の別ファイルを読む" has "saved-body-line" "$out"
expect "RC-11 別ファイルの保存先を出す" has "全文の保存先:" "$out"
expect "RC-12 置き場の外を指す別ファイルを読まない" has "$NOHIT" "$(recall MARKER-OUTSIDE)"

out=$(recall MARKER-SECRET)
expect "RC-13 名前で分かる値を伏せ字にする" has "password=***" "$out"
# 架空の AWS アクセスキーは、秘密情報の検査に誤って当たらないよう2つに分けて書き、ここでつなぐ
fake_aws_key="AKIA""ABCDEFGHIJKLMNOP"
for secret in Hunter2pass abcdefghijklmnop123 "$fake_aws_key" S3cretPw 'abc123def==' MIIEpkeymaterial; do
  expect "RC-14 秘匿値を出さない ($secret)" not "$secret" "$out"
done

out=$(recall MARKER-SUB)
expect "RC-15 サブエージェントの記録を読む" has "のサブエージェント sub1" "$out"
expect "RC-16 サブエージェントへの依頼文を依頼者の入力にしない" has "$NOHIT" "$(recall MARKER-PROMPT)"

out=$(recall MARKER-FOLLOW)
expect "RC-17 Claude の応答の直後の依頼者の入力を出す" has "result-row-77" "$out"

expect "RC-18 --kind で種類を絞る" has "$NOHIT" "$(recall --kind assistant MARKER-USER)"
for word in MARKER-META MARKER-LOCAL MARKER-THINK MARKER-BLOB MARKER-REMINDER; do
  expect "RC-19 依頼者の入力・応答・ツールでない記録を出さない ($word)" has "$NOHIT" "$(recall "$word")"
done
expect "RC-20 origin のない古い形式の入力を依頼者の入力として出す" has "依頼者の入力" "$(recall MARKER-OLD)"
expect "RC-21 --days で日数を絞る" has "一致: 1 件" "$(recall --days 1 MARKER)"

CLAUDE_CONFIG_DIR="$home" bash "$RECALL" --project /work/proj-a > /dev/null 2>&1
expect_rc "RC-22 語がないときは 2 で終わる" 2 $?

draft="$work/slack-test-restart-20261020.txt"
cp "$FIX/slack-test-restart-20261020.txt" "$draft"
origin() {
  CLAUDE_CONFIG_DIR="$home" bash "$ORIGIN" "$@" 2>&1
}
out=$(origin "$draft" "$transcript")
# 文面の <行番号> の行の判定 (次の行番号の行・見出し・空行の前まで)
origin_of() {
  awk -v head="$1: " 'index($0, head) == 1 { on = 1; next } /^[0-9]+: |^\[|^$/ { on = 0 } on' <<< "$out"
}
expect "CO-1 依頼者の入力に出た行" has "依頼者の入力" "$(origin_of 6)"
expect "CO-2 成功したコマンドに出た行" has "成功したコマンド Bash" "$(origin_of 7)"
expect "CO-3 配列形式のツールの結果に出た行" has "ツールの結果 Read" "$(origin_of 8)"
expect "CO-4 失敗したコマンドにだけ出た行" has "失敗したコマンドかエラーの結果にはある" "$(origin_of 9)"
expect "CO-5 Claude の応答にだけ出た行" has "Claude の応答" "$(origin_of 10)"
expect "CO-6 どこにも出ていない行" has "どこにも出ていない" "$(origin_of 11)"
expect "CO-7 文面への書き込みは数えない" has "どこにも出ていない" "$(origin_of 12)"
expect "CO-8 文面を作り始めた後の記録に印を付ける" has "文面を作り始めた後" "$(origin_of 13)"
expect "CO-9 文面を作る前の記録には印を付けない" not "文面を作り始めた後" "$(origin_of 6)"
expect "CO-10 短い行は判定しない" has "短い行のため判定しない" "$(origin_of 14)"
expect "CO-11 どこにも出ていない行の一覧" has "どこにも出ていない行: 11, 12" "$out"
expect "CO-12 失敗したコマンドにだけ出ている行の一覧" has "失敗したコマンドかエラーの結果にだけ出ている行: 9" "$out"
expect "CO-13 Claude の応答にだけ出ている行の一覧" has "Claude の応答にだけ出ている行: 10" "$out"

origin "$work/missing.txt" > /dev/null
expect_rc "CO-14 下書きがなくても 0 で終わる" 0 $?
printf 'コードのない文面です。\n' > "$work/plain.txt"
expect "CO-15 コードブロックのない文面" has "コードブロックはありません" "$(origin "$work/plain.txt" "$transcript")"

# 会話の記録を省くと、今のディレクトリの置き場で最後に書かれた記録を使う
proj="$work/work/proj-c"
mkdir -p "$proj"
store="$home/projects/$(sed 's/[^A-Za-z0-9]/-/g' <<< "$proj")"
mkdir -p "$store"
cp "$transcript" "$store/sess-c1.jsonl"
expect "CO-16 記録を省くと今のディレクトリの最新の記録を使う" has "$store/sess-c1.jsonl" "$(cd "$proj" && origin "$draft")"

# --- outline-check.py ---
OUTLINE="$ROOT/skills/doc-structure/scripts/outline-check.py"
SAMPLES="$ROOT/skills/doc-structure/samples"
out=$(python3 "$OUTLINE" "$SAMPLES/decision-before.md" --type decision 2>&1)
expect_rc "OC-1 当たりがあっても 0 で終わる" 0 $?
expect "OC-2 直す前の見本は当たりが 11 件" has "当たり: 11件" "$out"
out=$(python3 "$OUTLINE" "$SAMPLES/decision-after.md" --type decision 2>&1)
expect "OC-3 直した後の見本は当たりが 0 件" has "当たり: 0件" "$out"
python3 "$OUTLINE" "$work/no-such-file.md" --type decision > /dev/null 2>&1
expect_rc "OC-4 資料がなくても 0 で終わる" 0 $?
python3 "$OUTLINE" "$SAMPLES/decision-after.md" --type unknown > /dev/null 2>&1
expect_rc "OC-5 未定義の種類でも 0 で終わる" 0 $?

cat > "$work/zenn-article.md" <<'EOF'
---
title: "テスト記事の題"
type: "tech"
published: false
---

導入の1文目です。

## 結論

- **視覚ルールで定型装飾を防げる**。3色に絞る
- **自動化で配布用も同時出力できる**。内部設定を書き換える

## 1. 視覚ルール

視覚ルールは3つです。

## 2. 自動化

自動化は2段階です。

## 参考

- 出典A
EOF
out=$(python3 "$OUTLINE" "$work/zenn-article.md" --type explanation 2>&1)
expect "OC-6 YAML frontmatter と結論節のある記事で題を読み取り当たり 0 件" has "当たり: 0件" "$out"
expect "OC-6b frontmatter の title を題として出力する" has "題: テスト記事の題" "$out"
expect "OC-6c 結論項目と本編章の対応を出力する" has "一覧「視覚ルールで定型装飾を防げる」 → 章「1. 視覚ルール」" "$out"

cat > "$work/zenn-dup.md" <<'EOF'
---
title: "重複テスト"
---

導入です。

## 結論

- **視覚ルールA**。詳細
- **視覚ルールB**。詳細

## 1. 視覚ルール

結論です。

## 2. 未対応の章

結論です。
EOF
out=$(python3 "$OUTLINE" "$work/zenn-dup.md" --type explanation 2>&1)
expect "OC-7a 同一章への重複対応を当たりにする" has "[当たり] 章「1. 視覚ルール」に冒頭の一覧の複数の項目が対応しています" "$out"
expect "OC-7b 結論に未対応の章を当たりにする" has "[当たり] 結論の一覧に対応する項目が無い章があります: 「2. 未対応の章」" "$out"

cat > "$work/hr-doc.md" <<'EOF'
---
# 水平線で始まる通常の文書

本文です。

## 1. 最初の章

章の1文目です。
EOF
out=$(python3 "$OUTLINE" "$work/hr-doc.md" --type explanation 2>&1)
expect "OC-8 通常の水平線 --- を YAML frontmatter と誤認しない" has "題: 水平線で始まる通常の文書" "$out"

cat > "$work/packed-edge.md" <<'EOF'
**登録しました。**
設定値は `a。b` です。

```text
注意点が3つあります。
```

デモ準備は６つの手順で進めます。
EOF
out=$(bash "$PRECHECK" "$work/packed-edge.md")
expect "PK-3 太字閉じやインラインコード内の句点を1行2文と誤検知しない" not "登録しました" "$(awk '/^\[1行に2文以上を詰めた行\]/ { on = 1; next } /^\[/ { on = 0 } on' <<< "$out")"
expect "NP-1 全角数字・活用形の数予告を検出する" has "６つの手順で進めます" "$(awk '/^\[数を予告する前置き/ { on = 1; next } /^\[/ { on = 0 } on' <<< "$out")"
expect "NP-2 コードブロック内の数予告は出さない" not "注意点が3つあります" "$(awk '/^\[数を予告する前置き/ { on = 1; next } /^\[/ { on = 0 } on' <<< "$out")"

# --- adr-check.py ---
ADR_CHECK="$ROOT/skills/adr-writer/scripts/adr-check.py"
ADR_SAMPLES="$ROOT/skills/adr-writer/samples"
out=$(python3 "$ADR_CHECK" "$ADR_SAMPLES" 2>&1)
expect_rc "AD-1 同梱サンプルが検査に合格する" 0 $?
expect "AD-2 合格すると一覧を出す" has "| [ADR-0003](0003-move-to-managed-containers.md) |" "$out"
cp -R "$ADR_SAMPLES" "$work/adr"
sed -i 's/^- ステータス: 置き換え済み$/- ステータス: 承認/' "$work/adr/0001-run-on-single-vm.md"
out=$(python3 "$ADR_CHECK" "$work/adr" 2>&1)
expect_rc "AD-3 置き換え関係が不整合なら 1 で終わる" 1 $?
expect "AD-4 不整合のときは一覧を出さない" not "# ADR 一覧" "$out"

# --- postmortem-check.py ---
# 完成サンプルが合格し、tests/fixtures/postmortem-bad.md と、完成サンプルを1か所ずつ壊した文書が
# 不合格になることを確かめる
PMCHECK="$ROOT/skills/write-postmortem/scripts/postmortem-check.py"
PMSAMPLE="$ROOT/skills/write-postmortem/samples/postmortem-sample.md"
PMTEMPLATE="$ROOT/skills/write-postmortem/templates/postmortem.md"
PMBAD="$SCRIPT_DIR/fixtures/postmortem-bad.md"
for f in "$PMCHECK" "$PMSAMPLE" "$PMTEMPLATE" "$PMBAD"; do
  if [[ ! -f "$f" ]]; then
    echo "ファイルが見つかりません: $f" >&2
    exit 1
  fi
done

out=$(python3 "$PMCHECK" "$PMSAMPLE" 2>&1)
expect_rc "PM-1 完成サンプルは 0 で終わる" 0 $?
expect "PM-2 完成サンプルの違反は 0 件" has "NG: 0件" "$out"

out=$(python3 "$PMCHECK" "$PMBAD" 2>&1)
expect_rc "PM-3 不良例は 1 で終わる" 1 $?
expect "PM-4 不良例の欠けた章を出す" has "必須の章「影響範囲」がありません" "$out"
expect "PM-5 不良例の時間帯の書き忘れを出す" has "タイムラインに時間帯 (JST、UTC など) が書いてありません" "$out"
expect "PM-6 不良例の時刻の形式の違反を出す" has "タイムラインの時刻「9:52」が" "$out"
expect "PM-7 不良例の担当のない再発防止策を出す" has "再発防止策「設定の変更のレビューを徹底する」に担当がありません" "$out"
expect "PM-8 不良例の期限のない再発防止策を出す" has "再発防止策「設定の変更のレビューを徹底する」に期限がありません" "$out"
expect "PM-9 不良例の日付でない期限を出す" has "再発防止策「接続数を監視する」の期限「TODO」が" "$out"
expect "PM-10 不良例の個人を責める表現を出す" has "個人を責める表現があります (「田中さん」と「怠った」)" "$out"
expect "PM-11 不良例の未記入の印を出す" has "未記入の印「TODO」が残っています" "$out"

# pm_variant <名前> <sed の式>: 完成サンプルを sed で1か所壊して検査する
pm_variant() {
  sed -e "$2" "$PMSAMPLE" > "$work/pm-$1.md"
  python3 "$PMCHECK" "$work/pm-$1.md" 2>&1
}

out=$(pm_variant no-cause '/^## 根本原因$/,/^## 対応$/{/^## 対応$/!d;}')
expect_rc "PM-12 根本原因の章を消すと 1 で終わる" 1 $?
expect "PM-13 根本原因の章の欠落を出す" has "必須の章「根本原因」がありません" "$out"
expect "PM-14 根本原因の章の欠落だけを出す" has "NG: 1件" "$out"

out=$(pm_variant bad-time 's/^| 2026-03-10 09:52 |/| 09:52 |/')
expect_rc "PM-15 日付のない時刻は 1 で終わる" 1 $?
expect "PM-16 日付のない時刻を出す" has "タイムラインの時刻「09:52」が" "$out"

out=$(pm_variant time-order 's/^| 2026-03-10 09:58 |/| 2026-03-10 09:20 |/')
expect "PM-17 古い順でない時刻を出す" has "タイムラインの時刻「2026-03-10 09:20」が前の行より前です" "$out"

out=$(pm_variant no-owner 's/| 運用チーム | 2026-03-20 |/|  | 2026-03-20 |/')
expect_rc "PM-18 担当のない再発防止策は 1 で終わる" 1 $?
expect "PM-19 担当のない再発防止策を出す" has "に担当がありません" "$out"

out=$(pm_variant no-due 's/| 2026-04-30 |/| 未定 |/')
expect_rc "PM-20 期限が日付でない再発防止策は 1 で終わる" 1 $?
expect "PM-21 期限が日付でない再発防止策を出す" has "の期限「未定」が" "$out"

out=$(pm_variant blame 's/根本の原因である。$/根本の原因である。当番の作業者のミスで設定が変わった。/')
expect_rc "PM-22 個人を責める文は 1 で終わる" 1 $?
expect "PM-23 個人を責める文を出す" has "個人を責める表現があります (「作業者」と「ミス」)" "$out"

out=$(pm_variant named-owner 's/| 品質保証チーム |/| 山田さん |/')
expect "PM-24 担当の個人名を出す" has "個人を敬称で呼んでいます (「山田さん」)" "$out"

cp "$PMSAMPLE" "$work/pm-code.md"
printf '\n```text\n田中さんのミスで止まった。TODO\n```\n' >> "$work/pm-code.md"
out=$(python3 "$PMCHECK" "$work/pm-code.md" 2>&1)
expect_rc "PM-25 コードブロックの中は検査しない" 0 $?

out=$(python3 "$PMCHECK" "$PMTEMPLATE" 2>&1)
expect "PM-26 テンプレートに必須の6章がそろっている" not "必須の章" "$out"
expect "PM-27 テンプレートに未記入の印がない" not "未記入の印" "$out"
expect "PM-28 テンプレートの説明文の消し忘れを出す" has "テンプレートの書き方の説明 (行頭が「>」の引用) が残っています" "$out"
expect "PM-28b テンプレートの空の表を出す" has "タイムラインの表に行がありません" "$out"

python3 "$PMCHECK" "$work/no-such-report.md" > /dev/null 2>&1
expect_rc "PM-29 報告書がなければ 2 で終わる" 2 $?

out=$(pm_variant duty-blame 's/根本の原因である。$/根本の原因である。当番の運用担当が確認を怠った。/')
expect_rc "PM-30 役割名で個人を責める文は 1 で終わる" 1 $?
expect "PM-31 役割名で個人を責める文を出す" has "個人を責める表現があります (「当番」と「怠った」)" "$out"

out=$(pm_variant neglect 's/根本の原因である。$/根本の原因である。設定の確認を怠った。/')
expect "PM-32 人を指す語のない「怠った」を出す" has "個人を責める表現「怠った」があります" "$out"

out=$(pm_variant across-lines 's/根本の原因である。$/根本の原因である。担当者が\n設定の確認を怠った。/')
expect_rc "PM-33 改行をまたいで個人を責める文は 1 で終わる" 1 $?
expect "PM-34 改行をまたいで個人を責める文を出す" has "個人を責める表現があります (「担当者」と「怠った」)" "$out"

out=$(pm_variant leftover-quote 's/^## 概要$/## 概要\n\n> 3 から 5 文で書く。/')
expect_rc "PM-35 説明文の消し忘れは 1 で終わる" 1 $?
expect "PM-36 説明文の消し忘れを出す" has "テンプレートの書き方の説明 (行頭が「>」の引用) が残っています" "$out"

out=$(pm_variant not-blame 's/^## 概要$/## 概要\n\n復旧の判定は、エラー率 < 1% で、応答時間 > 3 秒の要求が 0 件の状態が 1 時間続くこととした。\nサーバー室の温度は摂氏 24 度だった。当番の運用担当が、障害の後に旧サーバーを処分した。/')
expect_rc "PM-37 不等号の組、摂氏、物の処分は違反にしない" 0 $?

out=$(pm_variant escaped-pipe 's/上限の 8 割を超えたら警報を出す |/上限の 8 割を超えたら警報を出す (宛先は運用 \\| 基盤) |/')
expect_rc "PM-38 表のセルの中の \\| で列がずれない" 0 $?

# --- runbook-check.py ---
# 完成サンプルが合格し、tests/fixtures/runbook-bad.md と、完成サンプルを壊した文書が不合格になることを確かめる
RBCHECK="$ROOT/skills/runbook-writer/scripts/runbook-check.py"
RBSAMPLE="$ROOT/skills/runbook-writer/samples/runbook-sample.md"
RBTEMPLATE="$ROOT/skills/runbook-writer/templates/runbook.md"
RBBAD="$SCRIPT_DIR/fixtures/runbook-bad.md"
for f in "$RBCHECK" "$RBSAMPLE" "$RBTEMPLATE" "$RBBAD"; do
  if [[ ! -f "$f" ]]; then
    echo "ファイルが見つかりません: $f" >&2
    exit 1
  fi
done

out=$(python3 "$RBCHECK" "$RBSAMPLE" 2>&1)
expect_rc "RB-1 完成サンプルは 0 で終わる" 0 $?
expect "RB-2 完成サンプルの違反は 0 件" has "NG: 0件" "$out"
rb_sample=$(cat "$RBSAMPLE")
expect "RB-2a キャッシュの警報は一次当番にも届く" has '| キャッシュのヒット率 | 90% 以上 | 70% を 10 分間下回る | 監視ダッシュボードの「Cache hit rate」 | `booking-oncall`、`booking-infra` |' "$rb_sample"
expect "RB-2b 障害の宣言に応答時間の条件がある" has 'API の応答時間 (95 パーセンタイル) が 2 秒を 10 分間超える' "$rb_sample"
expect "RB-2c 接続数を絞る操作に失敗したときの行動がある" has '5 分待っても接続数が下がらない、または予約の確定の合成監視が 2 回連続で失敗したときは直ちに 100% へ戻し' "$rb_sample"
expect "RB-2d 投稿権限は投稿可の表示で確かめる" has '自分の役割が `booking-incident` に「投稿可」として登録されている' "$rb_sample"
expect "RB-2e 内線は役割の代表番号と分かる" has '役割の代表番号である内線 5300' "$rb_sample"

out=$(python3 "$RBCHECK" "$RBBAD" 2>&1)
expect_rc "RB-3 不良例は 1 で終わる" 1 $?
expect "RB-4 不良例の欠けた章を出す" has "必須の章「適用範囲」がありません" "$out"
expect "RB-5 不良例の運用の前提の欠落を出す" has "運用の前提の表に「対象環境」がありません" "$out"
expect "RB-6 不良例の日付の違反を出す" has "最終更新日「2026年3月12日」が" "$out"
expect "RB-7 不良例の表の列の欠落を出す" has "章「監視ポイント」の表に必須の列「正常値」、「警報の宛先」がありません" "$out"
expect "RB-8 不良例の空の表を出す" has "エスカレーションの表に行がありません" "$out"
expect "RB-9 不良例の空の連絡先を出す" has "関係者連絡の表の1行目で「連絡先」が空です" "$out"
expect "RB-10 不良例の未記入の印を出す" has "未記入の印「TODO」が残っています" "$out"
expect "RB-11 不良例の置き換え印を出す" has "未記入の印「<サービス名>」が残っています" "$out"
expect "RB-12 不良例の説明文の消し忘れを出す" has "テンプレートの書き方の説明 (行頭が「>」の引用) が残っています" "$out"

# rb_variant <名前> <sed の式>: 完成サンプルを sed で1か所壊して検査する
rb_variant() {
  sed -e "$2" "$RBSAMPLE" > "$work/rb-$1.md"
  python3 "$RBCHECK" "$work/rb-$1.md" 2>&1
}

out=$(rb_variant no-rollback 's/^## ロールバック$/## 巻き戻し/')
expect_rc "RB-13 ロールバックの章を変えると 1 で終わる" 1 $?
expect "RB-14 ロールバックの章の欠落を出す" has "必須の章「ロールバック」がありません" "$out"

out=$(rb_variant empty-normal 's/| API の 5xx エラー率 | 1% 未満 |/| API の 5xx エラー率 |  |/')
expect_rc "RB-15 必須の列が空なら 1 で終わる" 1 $?
expect "RB-16 空の正常値を出す" has "監視ポイントの表の1行目で「正常値」が空です" "$out"

cp "$RBSAMPLE" "$work/rb-code.md"
printf '
```text
TODO deploy <service-name>
```
' >> "$work/rb-code.md"
out=$(python3 "$RBCHECK" "$work/rb-code.md" 2>&1)
expect_rc "RB-17 コマンドの写しに未記入の印があれば 1 で終わる" 1 $?
expect "RB-18 コードブロックの TODO を出す" has "未記入の印「TODO」が残っています" "$out"
expect "RB-19 コードブロックの置き換え印を出す" has "未記入の印「<service-name>」が残っています" "$out"

cp "$RBSAMPLE" "$work/rb-inequality.md"
printf '
復旧の判定は、エラー率 < 1%% で、応答時間 > 3 秒の要求が 0 件の状態が 15 分間続くこととした。
補助の判定は、エラー率が <1%% で応答時間が >3秒の要求を使うこととした。
' >> "$work/rb-inequality.md"
out=$(python3 "$RBCHECK" "$work/rb-inequality.md" 2>&1)
expect_rc "RB-20 不等号の組は置き換え印にしない" 0 $?

cp "$RBSAMPLE" "$work/rb-legit.md"
cat >> "$work/rb-legit.md" <<'RBEOF'

```sh
cat <<EOF > /etc/booking/app.conf
mode=readonly
EOF
psql booking <input.sql >out.log 2>&1
```

集計は `awk "$3<5 && $4>1"` で行う。型は `List<String>` と `Map<String, Object>` である。
経路は API <-> DB で、しきい値は値 <= 5 と >= 3 の間とする。<100 件 で応答が >2 秒 のときに見直す。
<kbd>Ctrl</kbd> と <BR> を使う。

<details>
<summary>補足</summary>

補足の手順。

</details>
RBEOF
out=$(python3 "$RBCHECK" "$work/rb-legit.md" 2>&1)
expect_rc "RB-20a ヒアドキュメント、リダイレクト、比較式、型、矢印、HTML 要素は置き換え印にしない" 0 $?
expect "RB-20b 正当な記号を足しても違反は 0 件" has "NG: 0件" "$out"

cp "$work/rb-legit.md" "$work/rb-real.md"
cat >> "$work/rb-real.md" <<'RBEOF'

```sh
kubectl -n <namespace> rollout restart deploy/<service-name>
curl -H "Authorization: Bearer <your-token>"
```

設定を <変更後の値> にし、<担当者> が TBD のまま確かめる。
RBEOF
out=$(python3 "$RBCHECK" "$work/rb-real.md" 2>&1)
expect_rc "RB-20c 正当な記号の近くの本物の置き換え印は 1 で終わる" 1 $?
expect "RB-20d コードブロックの <namespace> を出す" has "未記入の印「<namespace>」が残っています" "$out"
expect "RB-20e コードブロックの <service-name> を出す" has "未記入の印「<service-name>」が残っています" "$out"
expect "RB-20f コードブロックの <your-token> を出す" has "未記入の印「<your-token>」が残っています" "$out"
expect "RB-20g 日本語の <変更後の値> を出す" has "未記入の印「<変更後の値>」が残っています" "$out"
expect "RB-20h 日本語の <担当者> を出す" has "未記入の印「<担当者>」が残っています" "$out"
expect "RB-20i TBD を出す" has "未記入の印「TBD」が残っています" "$out"
expect "RB-20j 違反は置き換え印の 6 件だけ" has "NG: 6件" "$out"

out=$(python3 "$RBCHECK" "$RBTEMPLATE" 2>&1)
expect_rc "RB-21 テンプレートは未記入のため 1 で終わる" 1 $?
expect "RB-22 テンプレートに必須の9章がそろっている" not "必須の章" "$out"
expect "RB-23 テンプレートの置き換え印を出す" has "未記入の印「<サービス名>」が残っています" "$out"
expect "RB-24 テンプレートの説明文の消し忘れを出す" has "テンプレートの書き方の説明 (行頭が「>」の引用) が残っています" "$out"

python3 "$RBCHECK" "$work/no-such-runbook.md" > /dev/null 2>&1
expect_rc "RB-25 Runbook がなければ 2 で終わる" 2 $?

# --- threat-model-check.py ---
TMSKILL="$ROOT/skills/threat-model-writer"
TMCHECK="$TMSKILL/scripts/threat-model-check.py"
TMBAD="$SCRIPT_DIR/fixtures/threat-model-bad.md"
for f in "$TMCHECK" "$TMSKILL/samples/web-api-sample.md" "$TMSKILL/samples/llm-agent-sample.md" \
  "$TMSKILL/templates/threat-model.md" "$TMBAD"; do
  if [[ ! -f "$f" ]]; then
    echo "ファイルが見つかりません: $f" >&2
    exit 1
  fi
done

for name in web-api llm-agent; do
  out=$(python3 "$TMCHECK" "$TMSKILL/samples/$name-sample.md" 2>&1)
  expect_rc "TM-1 記入済みサンプルは 0 で終わる ($name)" 0 $?
  expect "TM-2 記入済みサンプルの違反は 0 件 ($name)" has "NG: 0件" "$out"
done

out=$(python3 "$TMCHECK" "$TMBAD" 2>&1)
expect_rc "TM-3 不良例は 1 で終わる" 1 $?
expect "TM-4 不良例の欠けた章を出す" has "必須の章「保護資産」がありません" "$out"
expect "TM-5 不良例の脅威 ID の重複を出す" has "39行目: 脅威 ID「T-02」が重複しています" "$out"
expect "TM-6 不良例の対処のない脅威を出す" has "40行目: 脅威「T-03」に対策も受容判断もありません" "$out"
expect "TM-7 不良例の未記入の印を出す" has "60行目: 未記入の印「TODO」が残っています" "$out"
expect "TM-8 不良例の存在しない ID への参照を出す" has "脅威一覧に存在しない ID「T-09」を参照しています" "$out"

out=$(python3 "$TMCHECK" "$TMSKILL/templates/threat-model.md" 2>&1)
expect_rc "TM-9 テンプレートは未記入のため 1 で終わる" 1 $?
expect "TM-10 テンプレートに必須の7章がそろっている" not "必須の章" "$out"

python3 "$TMCHECK" "$work/no-such-threat-model.md" > /dev/null 2>&1
expect_rc "TM-11 報告書がなければ 2 で終わる" 2 $?

# --- nfr-check.py ---
# 記入済みサンプルが合格し、tests/fixtures/nfr-bad.md とテンプレートが理由付きで不合格になることを確かめる。
# サンプルを1か所ずつ壊した文書と、数値の整合は test_nfr_check.py で見る
NFCHECK="$ROOT/skills/nfr-writer/scripts/nfr-check.py"
NFSAMPLE="$ROOT/skills/nfr-writer/samples/nfr-sample.md"
NFTEMPLATE="$ROOT/skills/nfr-writer/templates/nfr.md"
NFBAD="$SCRIPT_DIR/fixtures/nfr-bad.md"
for f in "$NFCHECK" "$NFSAMPLE" "$NFTEMPLATE" "$NFBAD"; do
  if [[ ! -f "$f" ]]; then
    echo "ファイルが見つかりません: $f" >&2
    exit 1
  fi
done

out=$(python3 "$NFCHECK" "$NFSAMPLE" 2>&1)
expect_rc "NF-1 記入済みサンプルは 0 で終わる" 0 $?
expect "NF-2 記入済みサンプルの違反は 0 件" has "NG: 0件" "$out"

out=$(python3 "$NFCHECK" "$NFBAD" 2>&1)
expect_rc "NF-3 不良例は 1 で終わる" 1 $?
expect "NF-4 不良例の欠けた分類を出す" has "必須の分類「移行性」がありません" "$out"
expect "NF-5 不良例の要件ID の重複を行番号付きで出す" has "15行目: 要件ID「NFR-AVL-001」が重複しています" "$out"
expect "NF-6 不良例の目標値の未記入を行番号付きで出す" has "15行目: 要件「NFR-AVL-001」の「目標値」が未記入です" "$out"
expect "NF-7 不良例の検証方法の未記入を行番号付きで出す" has "22行目: 要件「NFR-PRF-002」の「検証方法」が未記入です" "$out"
expect "NF-8 不良例の表の曖昧な表現を行番号付きで出す" has "21行目: 要件「NFR-PRF-001」の「目標値」に数値を伴わない曖昧な表現「高速に」" "$out"
expect "NF-9 不良例の本文の曖昧な表現を行番号付きで出す" has "24行目: 数値を伴わない曖昧な表現「十分に」" "$out"

out=$(python3 "$NFCHECK" "$NFTEMPLATE" 2>&1)
expect_rc "NF-10 テンプレートは未記入のため 1 で終わる" 1 $?
expect "NF-11 テンプレートに6分類がそろっている" not "必須の分類" "$out"

python3 "$NFCHECK" "$work/no-such-nfr.md" > /dev/null 2>&1
expect_rc "NF-12 定義書がなければ 2 で終わる" 2 $?

# --- cutover-check.py ---
# 記入済みサンプルが合格し、tests/fixtures/cutover-bad.md と、記入済みサンプルから必須の章・切り戻し手順の
# 定義を壊した文書と、未記入の印を足した文書が不合格 (終了コード 1) になることを確かめる
COCHECK="$ROOT/skills/cutover-plan/scripts/cutover-check.py"
COSAMPLE="$ROOT/skills/cutover-plan/samples/cutover-plan-sample.md"
COTEMPLATE="$ROOT/skills/cutover-plan/templates/cutover-plan.md"
COBAD="$SCRIPT_DIR/fixtures/cutover-bad.md"
for f in "$COCHECK" "$COSAMPLE" "$COTEMPLATE" "$COBAD"; do
  if [[ ! -f "$f" ]]; then
    echo "ファイルが見つかりません: $f" >&2
    exit 1
  fi
done

out=$(python3 "$COCHECK" "$COSAMPLE" 2>&1)
expect_rc "CP-1 記入済みサンプルは 0 で終わる" 0 $?
expect "CP-2 記入済みサンプルの違反は 0 件" has "NG: 0件" "$out"

out=$(python3 "$COCHECK" "$COBAD" 2>&1)
expect_rc "CP-3 不良例は 1 で終わる" 1 $?
expect "CP-4 不良例の欠けた章を出す" has "必須の章「連絡体制」がありません" "$out"
expect "CP-5 不良例の切り戻し手順の表の欠落を出す" has "章「切り戻し手順」に「手順」、「作業」、「担当」、「完了の確認」の列を持つ表がありません" "$out"
expect "CP-6 不良例の切り戻しの判断期限の欠落を出す" has "章「切り戻し手順」に「切り戻しの判断期限:」の行がありません" "$out"
expect "CP-7 不良例の未記入の印 TODO を出す" has "未記入の印「TODO」が残っています" "$out"
expect "CP-8 不良例の置き換え印を出す" has "未記入の印「<合格の基準>」が残っています" "$out"

# co_variant <名前> <sed の式>: 記入済みサンプルを sed で1か所壊して検査する
co_variant() {
  sed -e "$2" "$COSAMPLE" > "$work/co-$1.md"
  python3 "$COCHECK" "$work/co-$1.md" 2>&1
}

out=$(co_variant no-contact 's/^## 連絡体制$/## 連絡先/')
expect_rc "CP-9 必須の見出しを変えると 1 で終わる" 1 $?
expect "CP-10 必須の見出しの欠落を出す" has "必須の章「連絡体制」がありません" "$out"

out=$(co_variant no-rollback '/^## 切り戻し手順$/,/^## 切り替え後の確認項目$/{/^## 切り替え後の確認項目$/!d;}')
expect_rc "CP-11 切り戻し手順の章を消すと 1 で終わる" 1 $?
expect "CP-12 切り戻し手順の章の欠落を出す" has "必須の章「切り戻し手順」がありません" "$out"
expect "CP-13 切り戻し手順の章の欠落だけを出す" has "NG: 1件" "$out"

out=$(co_variant no-deadline '/^切り戻しの判断期限: /d')
expect_rc "CP-14 切り戻しの判断期限を消すと 1 で終わる" 1 $?
expect "CP-15 切り戻しの判断期限の欠落を出す" has "章「切り戻し手順」に「切り戻しの判断期限:」の行がありません" "$out"

out=$(co_variant empty-owner 's/^切り戻しの判断者: .*/切り戻しの判断者:/')
expect_rc "CP-16 切り戻しの判断者が空なら 1 で終わる" 1 $?
expect "CP-17 空の切り戻しの判断者を出す" has "「切り戻しの判断者」の中身がありません" "$out"

out=$(co_variant early-deadline 's/^切り戻しの判断期限: T+3時間/切り戻しの判断期限: T-30分/')
expect_rc "CP-18 T0 より前の判断期限は 1 で終わる" 1 $?
expect "CP-19 T0 より前の判断期限を出す" has "切り戻しの判断期限「T-30分」が T0 より後の時点ではありません" "$out"

out=$(co_variant deadline-off-timeline 's/^切り戻しの判断期限: T+3時間/切り戻しの判断期限: T+5時間/')
expect_rc "CP-20 タイムラインにない判断期限は 1 で終わる" 1 $?
expect "CP-21 タイムラインにない判断期限を出す" has "「切り戻しの判断期限」の時点「T+5時間」がタイムラインにありません" "$out"

out=$(co_variant no-rollback-steps 's/^| 手順 | 作業 | 担当 | 完了の確認 |$/| 順 | 作業 | 担当 | 完了の確認 |/')
expect_rc "CP-22 切り戻しの手順の表の列が欠けると 1 で終わる" 1 $?
expect "CP-23 切り戻しの手順の表の列の欠落を出す" has "章「切り戻し手順」の表に必須の列「手順」がありません" "$out"

out=$(co_variant tbd 's/^判定者: 移行責任者。/判定者: TBD。/')
expect_rc "CP-24 未記入の印 TBD は 1 で終わる" 1 $?
expect "CP-25 未記入の印 TBD を出す" has "未記入の印「TBD」が残っています" "$out"

cp "$COSAMPLE" "$work/co-placeholder.md"
printf '\n作業の後に <担当の役割> が結果を確かめる。\n' >> "$work/co-placeholder.md"
out=$(python3 "$COCHECK" "$work/co-placeholder.md" 2>&1)
expect_rc "CP-26 置き換え印が残ると 1 で終わる" 1 $?
expect "CP-27 置き換え印を出す" has "未記入の印「<担当の役割>」が残っています" "$out"

out=$(co_variant timeline-order 's/^| T+30分 | 2026-11-14 22:30 |/| T-3時間 | 2026-11-14 22:30 |/')
expect_rc "CP-28 古い順でないタイムラインは 1 で終わる" 1 $?
expect "CP-29 古い順でない時点を出す" has "タイムラインの時点「T-3時間」が前の行より前です" "$out"

out=$(co_variant go-after-t0 's/^判定の時点: T-2時間/判定の時点: T+1時間/')
expect_rc "CP-30 T0 より後の Go/No-Go の判定は 1 で終わる" 1 $?
expect "CP-31 T0 より後の Go/No-Go の判定を出す" has "Go/No-Go の判定の時点「T+1時間」が T0 より後です" "$out"

out=$(co_variant leftover-quote 's/^## 移行範囲$/## 移行範囲\n\n> 移すものと対象外を書く。/')
expect_rc "CP-32 説明文の消し忘れは 1 で終わる" 1 $?
expect "CP-33 説明文の消し忘れを出す" has "テンプレートの書き方の説明 (行頭が「>」の引用) が残っています" "$out"

out=$(python3 "$COCHECK" "$COTEMPLATE" 2>&1)
expect_rc "CP-34 テンプレートは未記入のため 1 で終わる" 1 $?
expect "CP-35 テンプレートに必須の8章がそろっている" not "必須の章" "$out"
expect "CP-36 テンプレートに切り戻しの見出し語がそろっている" not "の行がありません" "$out"
expect "CP-37 テンプレートの置き換え印を出す" has "未記入の印「<計画名>」が残っています" "$out"
expect "CP-38 テンプレートの説明文の消し忘れを出す" has "テンプレートの書き方の説明 (行頭が「>」の引用) が残っています" "$out"

python3 "$COCHECK" "$work/no-such-plan.md" > /dev/null 2>&1
expect_rc "CP-39 計画書がなければ 2 で終わる" 2 $?

# --- observability-check.py ---
# 記入済みサンプルが合格し、tests/fixtures/observability-bad.md と、記入済みサンプルから必須の章・
# アラート条件の数値と単位・通知先を壊した文書と、未記入の印を足した文書が不合格 (終了コード 1) になることを確かめる
OBCHECK="$ROOT/skills/observability-design/scripts/observability-check.py"
OBSAMPLE="$ROOT/skills/observability-design/samples/web-service-sample.md"
OBTEMPLATE="$ROOT/skills/observability-design/templates/observability-design.md"
OBBAD="$SCRIPT_DIR/fixtures/observability-bad.md"
for f in "$OBCHECK" "$OBSAMPLE" "$OBTEMPLATE" "$OBBAD"; do
  if [[ ! -f "$f" ]]; then
    echo "ファイルが見つかりません: $f" >&2
    exit 1
  fi
done

out=$(python3 "$OBCHECK" "$OBSAMPLE" 2>&1)
expect_rc "OB-1 記入済みサンプルは 0 で終わる" 0 $?
expect "OB-2 記入済みサンプルの違反は 0 件" has "NG: 0件" "$out"

out=$(python3 "$OBCHECK" "$OBBAD" 2>&1)
expect_rc "OB-3 不良例は 1 で終わる" 1 $?
expect "OB-4 不良例の欠けた章を出す" has "必須の章「SLOとエラーバジェット」がありません" "$out"
expect "OB-5 不良例の保持期間の単位の不備を出す" has "保持期間「400」に数値と単位" "$out"
expect "OB-6 不良例の通知先の未設定を出す" has "「通知先」が未設定です" "$out"
expect "OB-7 不良例のアラート条件の数値の不備を出す" has "条件に単位付きの数値" "$out"
expect "OB-8 不良例の未記入の印を出す" has "未記入の印「TODO」が残っています" "$out"

# ob_variant <名前> <sed の式>: 記入済みサンプルを sed で1か所壊して検査する
ob_variant() {
  sed -e "$2" "$OBSAMPLE" > "$work/ob-$1.md"
  python3 "$OBCHECK" "$work/ob-$1.md" 2>&1
}

out=$(ob_variant no-dashboard 's/^## ダッシュボード$/## 監視画面/')
expect_rc "OB-9 必須の見出しを変えると 1 で終わる" 1 $?
expect "OB-10 必須の見出しの欠落を出す" has "必須の章「ダッシュボード」がありません" "$out"

out=$(ob_variant bad-condition 's/5xx エラー率が 5% 以上の状態が 5 分間続く/エラー率が高い状態が 5 分間続く/')
expect_rc "OB-11 単位付きの数値のない条件は 1 で終わる" 1 $?
expect "OB-12 単位付きの数値のない条件を出す" has "アラート「AL-001」の条件に単位付きの数値" "$out"

out=$(ob_variant unset-notify 's/一次当番の呼び出し `booking-oncall` とチャット `booking-alert` | 5 分以内 |/未設定 | 5 分以内 |/')
expect_rc "OB-13 通知先が未設定なら 1 で終わる" 1 $?
expect "OB-14 通知先の未設定を出す" has "アラート「AL-001」の「通知先」が未設定です" "$out"

cp "$OBSAMPLE" "$work/ob-placeholder.md"
printf '
通知先は <通知先のチャット> に設定する。TODO
' >> "$work/ob-placeholder.md"
out=$(python3 "$OBCHECK" "$work/ob-placeholder.md" 2>&1)
expect_rc "OB-15 置き換え印と TODO が残ると 1 で終わる" 1 $?
expect "OB-16 置き換え印を出す" has "未記入の印「<通知先のチャット>」が残っています" "$out"
expect "OB-17 TODO を出す" has "未記入の印「TODO」が残っています" "$out"

out=$(python3 "$OBCHECK" "$OBTEMPLATE" 2>&1)
expect_rc "OB-18 テンプレートは未記入のため 1 で終わる" 1 $?
expect "OB-19 テンプレートに必須の7章がそろっている" not "必須の章" "$out"
expect "OB-20 テンプレートの置き換え印を出す" has "未記入の印「<サービス名>」が残っています" "$out"
expect "OB-21 テンプレートの説明文の消し忘れを出す" has "テンプレートの書き方の説明 (行頭が「>」の引用) が残っています" "$out"

out=$(ob_variant extra-signal-digit 's/| AL-001 | SIG-001 |/| AL-001 | SIG-0012、SIG-001 |/')
expect_rc "OB-22 余分な桁のあるシグナル参照は 1 で終わる" 1 $?
expect "OB-23 余分な桁のあるシグナル参照を出す" has "ID「SIG-0012」が SIG-001 の形式ではありません" "$out"

out=$(ob_variant continued-window 's/5xx エラー率が 5% 以上の状態が 5 分間続く/5xx エラー率が 5% 以上の状態が 5 分継続する/')
expect_rc "OB-24 分継続の評価期間は 0 で終わる" 0 $?
expect "OB-25 分継続の評価期間では違反がない" has "NG: 0件" "$out"

out=$(ob_variant gb-unit 's/データベースの接続数と CPU 使用率/データベースの接続数と CPU 使用率とストレージ使用量/;s/| AL-004 | SIG-003 | データベースの接続数 | 接続数が上限の 90% 以上の状態が 10 分間続く |/| AL-004 | SIG-003 | データベースのストレージ使用量 | 使用容量が 500 GB 以上の状態が 10 分間続く |/')
expect_rc "OB-26 GB の単位は 0 で終わる" 0 $?
expect "OB-27 GB の単位では違反がない" has "NG: 0件" "$out"

python3 "$OBCHECK" "$work/no-such-observability.md" > /dev/null 2>&1
expect_rc "OB-28 設計書がなければ 2 で終わる" 2 $?

# アラート設計の表を AL-004 の前で2つに分ける。2つ目の表の行と、その行の ID への参照も見る
ob_split='/^| AL-004 |/i\
\
| アラートID | 関連シグナル | 監視対象 | アラート条件 | 重大度 | 通知先 | 対応時間 |\
|---|---|---|---|---|---|---|'
out=$(ob_variant split-table "$ob_split")
expect_rc "OB-29 分けた表は 0 で終わる" 0 $?
expect "OB-30 分けた表では違反がない" has "NG: 0件" "$out"

out=$(ob_variant split-duplicate "$ob_split
s/^| AL-005 |/| AL-001 |/")
expect_rc "OB-31 分けた表の間の ID の重複は 1 で終わる" 1 $?
expect "OB-32 分けた表の間の ID の重複を出す" has "アラートID「AL-001」が重複しています" "$out"

out=$(ob_variant split-condition "$ob_split
s/接続数が上限の 90% 以上の状態が 10 分間続く/接続数が多い/")
expect_rc "OB-33 2つ目の表の違反は 1 で終わる" 1 $?
expect "OB-34 2つ目の表の条件の不備を出す" has "アラート「AL-004」の条件に単位付きの数値" "$out"

out=$(ob_variant undecided-notify 's/一次当番の呼び出し `booking-oncall` とチャット `booking-alert` | 5 分以内 |/**未定**（後日決定） | 5 分以内 |/')
expect_rc "OB-35 通知先が強調と説明の付いた未定なら 1 で終わる" 1 $?
expect "OB-36 強調と説明の付いた未定を出す" has "アラート「AL-001」の「通知先」が未設定です" "$out"

out=$(ob_variant undecided-owner 's/^設計の責任者: .*/設計の責任者: 未定/')
expect_rc "OB-37 設計の責任者が未定なら 1 で終わる" 1 $?
expect "OB-38 設計の責任者の未定を出す" has "「設計の責任者」が未設定です" "$out"

# ob_condition <番号> <名前> <条件> <終了コード> <出力に含まれる語>: AL-001 のアラート条件を置き換えて検査する
ob_condition() {
  local out rc
  out=$(ob_variant "condition-$1" "s#5xx エラー率が 5% 以上の状態が 5 分間続く#$3#")
  rc=$?
  expect_rc "OB-$1 $2の終了コードは $4" "$4" "$rc"
  expect "OB-$1 $2の出力" has "$5" "$out"
}
ob_condition 39 "式の比率の閾値" '`error_rate > 0.01` が 5 分以上続く' 0 "NG: 0件"
ob_condition 40 "バーンレートの倍率" 'バーンレートが 14.4 倍以上の状態が 10 分続く' 0 "NG: 0件"
ob_condition 41 "N 回中 M 回" 'エラー率が 5% 以上の状態が 5 データポイント中 3 回' 0 "NG: 0件"
ob_condition 42 "収集の間隔だけの条件" '5 分間隔で収集したエラー率が 5% 以上' 1 "アラート「AL-001」の条件に評価期間"


# --- performance-test-check.py ---
# 記入済みサンプルが合格し、tests/fixtures/performance-test-bad.md と、記入済みサンプルから必須の章・
# 想定同時利用者数・シナリオ比率・合格基準の数値を壊した文書と、未記入の印を足した文書が不合格 (終了コード 1) になることを確かめる
PTCHECK="$ROOT/skills/performance-test-plan/scripts/performance-test-check.py"
PTSAMPLE="$ROOT/skills/performance-test-plan/samples/ec-site-sample.md"
PTTEMPLATE="$ROOT/skills/performance-test-plan/templates/performance-test-plan.md"
PTBAD="$SCRIPT_DIR/fixtures/performance-test-bad.md"
for f in "$PTCHECK" "$PTSAMPLE" "$PTTEMPLATE" "$PTBAD"; do
  if [[ ! -f "$f" ]]; then
    echo "ファイルが見つかりません: $f" >&2
    exit 1
  fi
done

out=$(python3 "$PTCHECK" "$PTSAMPLE" 2>&1)
expect_rc "PT-1 記入済みサンプルは 0 で終わる" 0 $?
expect "PT-2 記入済みサンプルの違反は 0 件" has "NG: 0件" "$out"

out=$(python3 "$PTCHECK" "$PTBAD" 2>&1)
expect_rc "PT-3 不良例は 1 で終わる" 1 $?
expect "PT-4 不良例の欠けた章を出す" has "必須の章「実施環境」がありません" "$out"
expect "PT-5 不良例の想定同時利用者数の欠落を出す" has "負荷モデルの表に「想定同時利用者数」がありません" "$out"
expect "PT-6 不良例のシナリオ比率の不整合を出す" has "シナリオ比率の合計が 80% です" "$out"
expect "PT-7 不良例の応答時間の不備を出す" has "合格基準「PC-001」の応答時間「速い」に数値と時間の単位" "$out"

# pt_variant <名前> <sed の式>: 記入済みサンプルを sed で1か所壊して検査する
pt_variant() {
  sed -e "$2" "$PTSAMPLE" > "$work/pt-$1.md"
  python3 "$PTCHECK" "$work/pt-$1.md" 2>&1
}

out=$(pt_variant no-environment 's/^## 実施環境$/## 試験環境/')
expect_rc "PT-8 必須の見出しを変えると 1 で終わる" 1 $?
expect "PT-9 必須の見出しの欠落を出す" has "必須の章「実施環境」がありません" "$out"

out=$(pt_variant bad-users 's/| 想定同時利用者数 | 600 人 |/| 想定同時利用者数 | 多め |/')
expect_rc "PT-10 数値でない同時利用者数は 1 で終わる" 1 $?
expect "PT-11 数値でない同時利用者数を出す" has "負荷モデル「想定同時利用者数」の値「多め」に人数の数値と単位" "$out"

out=$(pt_variant bad-ratio 's/| SC-004 | カートの内容を確認し、注文を確定する | 10% |/| SC-004 | カートの内容を確認し、注文を確定する | 5% |/')
expect_rc "PT-12 比率の合計が 100% でなければ 1 で終わる" 1 $?
expect "PT-13 比率の合計の不整合を出す" has "シナリオ比率の合計が 95% です" "$out"

out=$(pt_variant bad-response 's/^| PC-001 | 全体 | 95 パーセンタイルで 2 秒以内 |/| PC-001 | 全体 | 速い |/')
expect_rc "PT-14 数値でない応答時間の基準は 1 で終わる" 1 $?
expect "PT-15 数値でない応答時間の基準を出す" has "合格基準「PC-001」の応答時間「速い」に数値と時間の単位" "$out"

cp "$PTSAMPLE" "$work/pt-placeholder.md"
printf '
想定利用者数は <同時利用者数> に設定する。TODO
' >> "$work/pt-placeholder.md"
out=$(python3 "$PTCHECK" "$work/pt-placeholder.md" 2>&1)
expect_rc "PT-16 置き換え印と TODO が残ると 1 で終わる" 1 $?
expect "PT-17 置き換え印を出す" has "未記入の印「<同時利用者数>」が残っています" "$out"
expect "PT-18 TODO を出す" has "未記入の印「TODO」が残っています" "$out"

out=$(python3 "$PTCHECK" "$PTTEMPLATE" 2>&1)
expect_rc "PT-19 テンプレートは未記入のため 1 で終わる" 1 $?
expect "PT-20 テンプレートに必須の8章がそろっている" not "必須の章" "$out"
expect "PT-21 テンプレートの置き換え印を出す" has "未記入の印「<計画名>」が残っています" "$out"
expect "PT-22 テンプレートの説明文の消し忘れを出す" has "テンプレートの書き方の説明 (行頭が「>」の引用) が残っています" "$out"

python3 "$PTCHECK" "$work/no-such-performance-test-plan.md" > /dev/null 2>&1
expect_rc "PT-23 計画書がなければ 2 で終わる" 2 $?

# pt_case <番号> <説明> <sed の式> <終了コード> <出力に含む文字列>: 終了コードと出力をまとめて確かめる
pt_case() {
  local out rc
  out=$(pt_variant "case-$1" "$3")
  rc=$?
  expect_rc "PT-$1 $2の終了コードは $4" "$4" "$rc"
  expect "PT-$1 $2の出力" has "$5" "$out"
}
PT_SPLIT='/^| SC-003 /i\
\
更新系のシナリオ。\
\
| シナリオID | 操作 | 比率 | 前提データ | 測定対象 |\
|---|---|---|---|---|'
pt_case 24 "分けた表" "$PT_SPLIT" 0 "NG: 0件"
pt_case 25 "分けた2つ目の表の空欄" "$PT_SPLIT"$'\n''/^| SC-004 /s/|[^|]*|$/|  |/' 1 "試験シナリオの表の2行目で「測定対象」が空です"
pt_case 26 "分けた2つ目の表の ID の重複" "$PT_SPLIT"$'\n''s/^| SC-004 /| SC-001 /' 1 "シナリオID「SC-001」が重複しています"
pt_case 27 "未定の試験責任者" 's/^| 試験責任者 |.*/| 試験責任者 | 未定（後日決定） |/' 1 "「試験責任者」が未設定です"
pt_case 28 "記号だけの担当" 's/| 基盤担当 |/| - |/' 1 "「担当」が未設定です"
pt_case 29 "未定の合格判定" 's/^合格判定: .*/合格判定: **未定**/' 1 "「合格判定」が未設定です"
pt_case 30 "あいまいな中断の条件" 's/^中断: .*/中断: 何か問題があれば止める。/' 1 "「中断」に止める条件の数値と単位"
pt_case 31 "合格判定の欠落" '/^合格判定: /d' 1 "「合格判定:」の行がありません"
pt_case 32 "シナリオの参照切れ" 's/SC-001 から SC-004 が/SC-001 から SC-009 が/' 1 "試験シナリオの表に存在しない ID「SC-009」"
pt_case 33 "観測の参照切れ" 's/OB-001 から OB-005 の画面/OB-001 から OB-009 の画面/' 1 "ボトルネック観測方法の表に存在しない ID「OB-009」"
pt_case 34 "合格基準の参照切れ" 's/^合格判定: .*/合格判定: PC-001 から PC-009 をすべて満たすこと。/' 1 "合格基準の表に存在しない ID「PC-009」"
pt_case 35 "英字の単位の合格基準" 's#^| PC-001 .*#| PC-001 | 全体 | p95 < 0.5s | 500 msg/s 以上 | 0% | 中央 50 min |#' 0 "NG: 0件"
pt_case 36 "全角と毎秒の合格基準" 's#^| PC-001 .*#| PC-001 | 全体 | 95%ile 1.5 sec 以下 | 毎秒 22 件以上 | 0 件 | 中央 50 分 |#' 0 "NG: 0件"
pt_case 37 "仮想利用者の単位" 's/^| 想定同時利用者数 | 600 人 /| 想定同時利用者数 | 600 VUs /' 0 "NG: 0件"
pt_case 38 "インスタンスの種類と台数" 's/^| 負荷発生装置 | [^|]*/| 負荷発生装置 | c6i.xlarge × 3 /' 0 "NG: 0件"
pt_case 39 "開放型" 's#^| 負荷モデルの種類 | [^|]*#| 負荷モデルの種類 | 開放型 #;s#^| 想定同時利用者数 | 600 人 #| 想定同時利用者数 | なし (到着率 50 リクエスト/秒で制御) #;s#^| 1人あたりの操作間隔 | [^|]*#| 1人あたりの操作間隔 | なし (到着率で制御) #' 0 "NG: 0件"
pt_case 40 "リスクなし" '/^## リスクと未確認事項$/,$ { s/^| Q-001 .*/なし/; /^|/d; }' 0 "NG: 0件"
pt_case 41 "逆向きの応答時間" 's/^| PC-001 | 全体 | 95 パーセンタイルで 2 秒以内 /| PC-001 | 全体 | 95 パーセンタイルで 2 秒以上 /' 1 "合格の向きが逆です"
pt_case 42 "逆向きのスループット" 's#| 50 リクエスト/秒以上 |#| 50 リクエスト/秒以下 |#' 1 "合格の向きが逆です"
pt_case 43 "100% を超えるエラー率" '/^| PC-001 /s/0.1% 未満/150% 未満/' 1 "0% から 100% の範囲"
pt_case 44 "0 人の同時利用者数" 's/^| 想定同時利用者数 | 600 人 /| 想定同時利用者数 | 0 人 /' 1 "が 0 です"
pt_case 45 "定常負荷時間より長い測定区間" '/^| PC-001 /s/中央 50 分/90 分/' 1 "定常負荷時間より長くなっています"
pt_case 46 "実施予定日より後の最終更新日" 's/^| 最終更新日 | .*/| 最終更新日 | 2026-07-19 |/' 1 "実施予定日「2026-07-18」より後です"

# --- api-design-check.py ---
# 完成サンプルが合格し、tests/fixtures/api-design-bad.md と、完成サンプルを1か所ずつ壊した文書が不合格 (終了コード 1) になることを確かめる
ADCHECK="$ROOT/skills/api-design-writer/scripts/api-design-check.py"
ADSAMPLE="$ROOT/skills/api-design-writer/samples/equipment-booking-sample.md"
ADTEMPLATE="$ROOT/skills/api-design-writer/templates/api-design.md"
ADBAD="$SCRIPT_DIR/fixtures/api-design-bad.md"
for f in "$ADCHECK" "$ADSAMPLE" "$ADTEMPLATE" "$ADBAD"; do
  if [[ ! -f "$f" ]]; then
    echo "ファイルが見つかりません: $f" >&2
    exit 1
  fi
done

out=$(python3 "$ADCHECK" "$ADBAD" 2>&1)
expect_rc "AD-1 不良例は 1 で終わる" 1 $?
expect "AD-1 不良例の違反の件数" has "NG: 21件" "$out"

out=$(python3 "$ADCHECK" "$ADTEMPLATE" 2>&1)
expect_rc "AD-2 テンプレートは未記入のため 1 で終わる" 1 $?
expect "AD-2 テンプレートに必須の9章がそろっている" not "必須の章" "$out"

python3 "$ADCHECK" "$work/no-such-api-design.md" > /dev/null 2>&1
expect_rc "AD-3 設計書がなければ 2 で終わる" 2 $?

# ad_case <番号> <説明> <sed の式> <終了コード> <出力に含む文字列>: 完成サンプルを書き換えて検査する
ad_case() {
  local out rc
  sed -e "$3" "$ADSAMPLE" > "$work/ad-$1.md"
  out=$(python3 "$ADCHECK" "$work/ad-$1.md" 2>&1)
  rc=$?
  expect_rc "AD-$1 $2の終了コードは $4" "$4" "$rc"
  expect "AD-$1 $2の出力" has "$5" "$out"
}
AD_SPLIT='/^| API-008 | DELETE /i\
\
| 操作ID | メソッド | パス | 概要 | 認可 |\
|---|---|---|---|---|'
ad_case 4 "完成サンプル" '' 0 "NG: 0件"
ad_case 5 "詳細定義の漏れ" '/^### API-008 /,/^## エラー体系$/ { /^## エラー体系$/!d; }' 1 "エンドポイント「API-008」の詳細定義が"
ad_case 6 "一覧の漏れ" '/^| API-008 | DELETE /d' 1 "詳細定義「API-008」がエンドポイント一覧にありません"
ad_case 7 "エラーコードの定義の漏れ" '/^| `RESERVATION_CONFLICT` | 409 /d' 1 "エラーコード「RESERVATION_CONFLICT」がエラー体系の表に定義されていません"
ad_case 8 "認可の空欄" '/^| API-003 | POST /s/| 備品管理者 |$/|  |/' 1 "「API-003」の「認可」が空です"
ad_case 9 "未定の認可" '/^| API-003 | POST /s/| 備品管理者 |$/| 未定（後日決定） |/' 1 "「API-003」の「認可」が未設定です"
ad_case 10 "冪等性の方針の漏れ" '/^| API-008 | 取り消し/d' 1 "更新系の操作「API-008」(DELETE) の方針が"
ad_case 11 "分けた表" "$AD_SPLIT" 0 "NG: 0件"
ad_case 12 "分けた2つ目の表の未定の認可" "$AD_SPLIT"$'\n''/^| API-008 | DELETE /s/|[^|]*|$/| 未定 |/' 1 "「API-008」の「認可」が未設定です"
ad_case 13 "列の足りない分けた表" '/^## リクエスト\/レスポンス定義$/i\
| 操作ID | メソッド |\
|---|---|\
| API-008 | DELETE |\
' 1 "エンドポイント一覧の表に必須の列「パス」、「概要」、「認可」がありません"
ad_case 14 "説明付きのハイフンの認可" '/^| API-003 | POST /s/| 備品管理者 |$/| - (後で決める) |/' 1 "「API-003」の「認可」が未設定です"
ad_case 15 "未定の状態" '/^| Q-002 /s/| 確認中 |$/| 未定 |/' 1 "未確認事項「Q-002」の「状態」が未設定です"
ad_case 16 "概要の欄の参照切れ" 's/| 備品を登録する |/| API-099 の結果を返す |/' 1 "存在しない操作ID「API-099」を参照しています"
ad_case 17 "未定義のロール" '/^| API-003 | POST /s/| 備品管理者 |$/| 備品管理者、監査担当 |/' 1 "認可の「監査担当」が、認証認可の表のロールにありません"
ad_case 18 "エラー体系と違うステータス" 's/412 の `VERSION_MISMATCH`/409 の `VERSION_MISMATCH`/' 1 "ステータス 409 が、エラー体系の表の 412 と違います"
ad_case 19 "パスパラメーターの漏れ" '/^| `item_id` | パス /s/| パス |/| クエリ |/' 1 "パスの変数「{item_id}」が、リクエストの表にありません"
ad_case 20 "ページングの方式の食い違い" 's/^方式: カーソル方式.*/方式: オフセット方式/' 1 "方式「オフセット方式」と合いません"
ad_case 21 "ボディなしの書き方" 's/204 を返す。本文なし。/204 No Content を返す。レスポンスボディはない。/' 0 "NG: 0件"


# --- system-test-check.py ---
# 記入済みサンプルが合格し、tests/fixtures/system-test-bad.md と、記入済みサンプルから必須の章・
# 空欄・入退場基準の定量性・障害管理の数値を壊した文書と、未記入の印を足した文書が不合格 (終了コード 1) になることを確かめる
STCHECK="$ROOT/skills/system-test-plan/scripts/system-test-check.py"
STSAMPLE="$ROOT/skills/system-test-plan/samples/order-system-sample.md"
STTEMPLATE="$ROOT/skills/system-test-plan/templates/system-test-plan.md"
STBAD="$SCRIPT_DIR/fixtures/system-test-bad.md"
for f in "$STCHECK" "$STSAMPLE" "$STTEMPLATE" "$STBAD"; do
  if [[ ! -f "$f" ]]; then
    echo "ファイルが見つかりません: $f" >&2
    exit 1
  fi
done

out=$(python3 "$STCHECK" "$STSAMPLE" 2>&1)
expect_rc "ST-1 記入済みサンプルは 0 で終わる" 0 $?
expect "ST-2 記入済みサンプルの違反は 0 件" has "NG: 0件" "$out"

out=$(python3 "$STCHECK" "$STBAD" 2>&1)
expect_rc "ST-3 不良例は 1 で終わる" 1 $?
expect "ST-4 不良例の欠けた章を出す" has "必須の章「リスク」がありません" "$out"
expect "ST-5 不良例の空欄を出す" has "環境の表の1行目で「本番との差異」が空です" "$out"
expect "ST-6 不良例の定量化されていない入場基準を出す" has "入退場基準「CR-001」の基準「環境が十分に整っていること」に数値と単位または件数" "$out"
expect "ST-7 不良例の障害管理の数値不足を出す" has "障害管理の重大度「1」の「初動連絡」「速やかに連絡」に時間または営業日の数値" "$out"

# st_variant <名前> <sed の式>: 記入済みサンプルを sed で1か所壊して検査する
st_variant() {
  sed -e "$2" "$STSAMPLE" > "$work/st-$1.md"
  python3 "$STCHECK" "$work/st-$1.md" 2>&1
}

out=$(st_variant no-entry-exit 's/^## 入退場基準$/## 開始と終了の基準/')
expect_rc "ST-8 必須の見出しを変えると 1 で終わる" 1 $?
expect "ST-9 必須の見出しの欠落を出す" has "必須の章「入退場基準」がありません" "$out"

out=$(st_variant vague-criterion 's#^| CR-001 | 入場 | [^|]*|#| CR-001 | 入場 | 環境が十分に整っていること |#')
expect_rc "ST-10 数値でない入場基準は 1 で終わる" 1 $?
expect "ST-11 数値でない入場基準を出す" has "入退場基準「CR-001」の基準「環境が十分に整っていること」に数値と単位または件数" "$out"

out=$(st_variant empty-environment 's#| 本番は DB 2 台構成だが試験環境は 1 台。データ量は本番の 80% |#|  |#')
expect_rc "ST-12 必須の表の空欄は 1 で終わる" 1 $?
expect "ST-13 必須の表の空欄を出す" has "環境の表の1行目で「本番との差異」が空です" "$out"

out=$(st_variant vague-incident 's/検出から 15 分以内にテスト責任者と開発責任者へ連絡/速やかに連絡/')
expect_rc "ST-14 数値でない初動連絡は 1 で終わる" 1 $?
expect "ST-15 数値でない初動連絡を出す" has "障害管理の重大度「1」の「初動連絡」「速やかに連絡」に時間または営業日の数値" "$out"

out=$(st_variant reversed-schedule 's/^| 機能・画面・権限テスト | 2026-08-03 | 2026-08-14 |/| 機能・画面・権限テスト | 2026-08-15 | 2026-08-14 |/')
expect_rc "ST-16 開始日が終了日より後なら 1 で終わる" 1 $?
expect "ST-17 日程の前後関係を出す" has "開始日「2026-08-15」が終了日「2026-08-14」より後です" "$out"

out=$(st_variant schedule-period-start 's/^| 環境とデータ準備 | 2026-07-27 |/| 環境とデータ準備 | 2026-07-28 |/')
expect_rc "ST-17b スケジュールの最初の開始日がテスト期間とずれると 1 で終わる" 1 $?
expect "ST-17c テスト期間と日程の両端のずれを出す" has "スケジュールの最初の開始日「2026-07-28」がテスト期間の開始日「2026-07-27」と一致しません" "$out"

out=$(st_variant testcase-total-mismatch 's/計画したテストケース 18 件の実行結果/計画したテストケース 17 件の実行結果/')
expect_rc "ST-17d テストケース総数と種別の合計がずれると 1 で終わる" 1 $?
expect "ST-17e テストケース件数のずれを出す" has "テスト種別表の合計 239 件が一致しません" "$out"

out=$(st_variant dependency-overlap 's/^| 外部連携テスト | 2026-08-17 |/| 外部連携テスト | 2026-08-14 |/')
expect_rc "ST-17f 依存工程の終了日より後でない開始なら 1 で終わる" 1 $?
expect "ST-17g 依存工程との日程の矛盾を出す" has "依存する工程「機能・画面・権限テスト」の終了日「2026-08-14」より後ではありません" "$out"

out=$(st_variant data-not-ready 's/個人情報を含まない | 2026-07-31 |/個人情報を含まない | 2026-08-04 |/')
expect_rc "ST-17h データの利用開始日前に始めるなら 1 で終わる" 1 $?
expect "ST-17i データ準備日との矛盾を出す" has "依存するテストデータ「DAT-004」の利用開始日「2026-08-04」以降ではありません" "$out"

out=$(st_variant environment-not-ready 's/試験用チャット | 2026-08-10 |/試験用チャット | 2026-08-28 |/')
expect_rc "ST-17j 環境の準備完了日前に始めるなら 1 で終わる" 1 $?
expect "ST-17k 環境準備日との矛盾を出す" has "依存する環境「ENV-003」の準備完了日「2026-08-28」以降ではありません" "$out"

cp "$STSAMPLE" "$work/st-placeholder.md"
printf '
連絡先は <連絡先> に設定する。TODO
' >> "$work/st-placeholder.md"
out=$(python3 "$STCHECK" "$work/st-placeholder.md" 2>&1)
expect_rc "ST-18 置き換え印と TODO が残ると 1 で終わる" 1 $?
expect "ST-19 置き換え印を出す" has "未記入の印「<連絡先>」が残っています" "$out"
expect "ST-20 TODO を出す" has "未記入の印「TODO」が残っています" "$out"

out=$(python3 "$STCHECK" "$STTEMPLATE" 2>&1)
expect_rc "ST-21 テンプレートは未記入のため 1 で終わる" 1 $?
expect "ST-22 テンプレートに必須の10章がそろっている" not "必須の章" "$out"
expect "ST-23 テンプレートの置き換え印を出す" has "未記入の印「<計画名>」が残っています" "$out"
expect "ST-24 時間を含む置き換え印を出す" has "未記入の印「<15 分以内の連絡先>」が残っています" "$out"
expect "ST-25 テンプレートの説明文の消し忘れを出す" has "テンプレートの書き方の説明 (行頭が「>」の引用) が残っています" "$out"

# st_case <番号> <説明> <sed の式> <終了コード> <出力に含む文字列>: 記入済みサンプルを書き換えて検査する
st_case() {
  local out rc
  out=$(st_variant "case-$1" "$3")
  rc=$?
  expect_rc "ST-$1 $2の終了コードは $4" "$4" "$rc"
  expect "ST-$1 $2の出力" has "$5" "$out"
}
st_case 27 "空行で途切れた表" '/^| TR-005 /i\
\
' 1 "見出しの行と区切りの行 (|---|) がありません"
st_case 28 "列の足りない2つ目の表" '/^## 対象外範囲$/i\
| 範囲ID | 機能・対象 |\
|---|---|\
| TR-001 | 追加の機能 |\
' 1 "必須の列「テスト観点」、「優先度」、「根拠」がありません"
st_case 29 "未定の計画名" 's/^| 計画名 | .*/| 計画名 | 【未定】 |/' 1 "計画の前提の表の「計画名」が「【未定】」です"
st_case 30 "本文の参照切れ" 's/^| CR-001 | 入場 | 環境 ENV-001 と ENV-002/| CR-001 | 入場 | 環境 ENV-001 と ENV-99/' 1 "参照した ID「ENV-99」が、章「環境」の表にありません"
st_case 31 "どの種別も扱わない範囲" 's/TR-001 から TR-003、TR-006 を/TR-001 から TR-003 を/' 1 "範囲ID「TR-006」を、どのテスト種別も参照していません"
st_case 32 "逆向きの未解決障害数" 's/重大度1・2 の未解決障害が 0 件/重大度1・2 の未解決障害が 5 件以上/' 1 "「5 件以上」の向きが逆か、ありません"
st_case 33 "0 分以内の初動連絡" 's/検出から 15 分以内に/検出から 0 分以内に/' 1 "の時間が 0 です"
st_case 34 "テストの終了前の退場判定" '/^| 退場判定と残課題整理 /{ s/2026-09-03/2026-08-01/; s/| [^|]* |$/| すべてのテスト工程 |/; }' 1 "依存する工程「運用・性能関連テスト」の終了日「2026-09-02」より後ではありません"
st_case 35 "実務で使う表記" 's/重大度1・2 の未解決障害が 0 件/重大度1・2 の未解決障害がゼロ/; s/検出から 15 分以内/検出から １５ 分以内/; s/^障害票の置き場:/- **障害票の置き場**:/; s/2026-07-27 から 2026-09-09/2026-07-27～2026-09-09/' 0 "NG: 0件"

python3 "$STCHECK" "$work/no-such-system-test-plan.md" > /dev/null 2>&1
expect_rc "ST-26 計画書がなければ 2 で終わる" 2 $?


# --- database-design-check.py ---
# 記入済みサンプルが合格し、tests/fixtures/database-design-bad.md と、記入済みサンプルから
# マイグレーションの見出し語・使用インデックス・保持方針を壊した文書が不合格 (終了コード 1) になることを確かめる
DBCHECK="$ROOT/skills/database-design-writer/scripts/database-design-check.py"
DBSAMPLE="$ROOT/skills/database-design-writer/samples/training-booking-sample.md"
DBTEMPLATE="$ROOT/skills/database-design-writer/templates/database-design.md"
DBBAD="$SCRIPT_DIR/fixtures/database-design-bad.md"
for f in "$DBCHECK" "$DBSAMPLE" "$DBTEMPLATE" "$DBBAD"; do
  if [[ ! -f "$f" ]]; then
    echo "ファイルが見つかりません: $f" >&2
    exit 1
  fi
done

out=$(python3 "$DBCHECK" "$DBSAMPLE" 2>&1)
expect_rc "DB-1 記入済みサンプルは 0 で終わる" 0 $?
expect "DB-2 記入済みサンプルの違反は 0 件" has "NG: 0件" "$out"
expect "DB-3 記入済みサンプルの件数を出す" has "テーブル: 5件 (有効: 4件)、制約: 5件、検索: 7件、マイグレーション: 6件" "$out"

out=$(python3 "$DBCHECK" "$DBBAD" 2>&1)
expect_rc "DB-4 不良例は 1 で終わる" 1 $?
expect "DB-5 不良例の違反の件数" has "NG: 20件" "$out"
expect "DB-6 不良例の ER図の違反を出す" has "erDiagram に有効なテーブル一覧にないエンティティ「audit_logs」があります" "$out"
expect "DB-7 不良例の外部キーの参照切れを出す" has "外部キー参照先テーブル「categories」がテーブル一覧にありません" "$out"
expect "DB-8 不良例のインデックス設計の食い違いを出す" has "使用インデックス「idx_courses_status_category」がテーブル「TBL-002」のテーブル定義にありません" "$out"
expect "DB-9 不良例のマイグレーションの不備を出す" has "破壊的な変更ですが、切り戻しまたは検証方法にバックアップ・退避・復元の扱いがありません" "$out"

out=$(python3 "$DBCHECK" "$DBTEMPLATE" 2>&1)
expect_rc "DB-10 テンプレートは未記入のため 1 で終わる" 1 $?
expect "DB-11 テンプレートに必須の9章がそろっている" not "必須の章" "$out"
expect "DB-12 テンプレートの置き換え印を出す" has "未記入の印「<システム名>」が残っています" "$out"

# db_variant <名前> <sed の式>: 記入済みサンプルを sed で1か所壊して検査する
db_variant() {
  sed -e "$2" "$DBSAMPLE" > "$work/db-$1.md"
  python3 "$DBCHECK" "$work/db-$1.md" 2>&1
}

out=$(db_variant no-rollback-policy '/^切り戻し方針:/d')
expect_rc "DB-13 マイグレーションの見出し語がなければ 1 で終わる" 1 $?
expect "DB-14 切り戻し方針の欠落を出す" has "章「マイグレーション設計」に「切り戻し方針:」の行がありません" "$out"

out=$(db_variant unknown-index '/^| QRY-001 /s/idx_courses_category_status/idx_courses_status_category/')
expect_rc "DB-15 使用インデックスがテーブル定義になければ 1 で終わる" 1 $?
expect "DB-16 使用インデックスの食い違いを出す" has "使用インデックス「idx_courses_status_category」がテーブル「TBL-002」のテーブル定義にありません" "$out"

out=$(db_variant missing-retention '/^| TBL-003 (`course_sessions`) |/d')
expect_rc "DB-17 有効テーブルの保持方針がなければ 1 で終わる" 1 $?
expect "DB-18 保持方針の欠落を出す" has "有効なテーブル「TBL-003」(course_sessions) の保持期間と削除方針が" "$out"

python3 "$DBCHECK" "$work/no-such-database-design.md" > /dev/null 2>&1
expect_rc "DB-19 設計書がなければ 2 で終わる" 2 $?

echo
echo "PASS ${pass} / FAIL ${fail}"
if [[ "$fail" -ne 0 ]]; then
  exit 1
fi
exit 0
