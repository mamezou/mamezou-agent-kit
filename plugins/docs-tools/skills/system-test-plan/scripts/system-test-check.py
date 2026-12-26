#!/usr/bin/env python3
"""システムテスト計画書の構成と記載ルールの機械検査。

Markdown の計画書を読み、次の違反を [NG] の行で出す。標準ライブラリだけで動き、
ネットワークには接続しない。

- 必須の10章 (テスト範囲、対象外範囲、テスト種別、環境、テストデータ、体制、
  スケジュール、入退場基準、障害管理、リスク) が `##` の見出しで 1回ずつ、この順にない。
  見出しの先頭の番号 (「1. 」など) は無視する。章の中身がない
- 先頭の計画の前提の表に、計画名、対象システム、テスト責任者、テスト期間、最終更新日がない。
  最終更新日とテスト期間の日付が読めない、または前後関係が矛盾する。
  テスト期間が、準備工程を含むスケジュール全体の最初の開始日から最後の終了日までと一致しない
- 表に見出しの行と区切りの行がない (空行で途切れた表を含む)。行のセルが見出しの列より多い。
  各章の表に必須の列がない。行がない。必須の列が空である。必須の列を1つでも持つ表は、書いた順につないで
  1つの表として見て、足りない列を出す。必須の列を1つも持たない表だけを補助の表とみなす
- 範囲ID、種別ID、環境ID、データID、基準ID、リスク番号の形式が違うか重複する。重大度が重複する。
  リスクの状態が 未対応、対応中、解決済み、受容 のどれでもない
- 文書のどこかで参照した TR、TT、ENV、DAT、CR、RSK の ID が表にない。範囲は間の番号も見る。
  どのテスト種別からも参照しない範囲ID がある
- 計画名、対象システム、テスト責任者、管理者、担当、判定者や、根拠・対応などの必須の欄が
  「未定」「後日決定」「協議中」「該当なし」「-」などである
- 入退場基準で入場か退場のどちらかがない。基準に数値と単位または件数がない。
  負の数がある。合格率や完了率が 0% 超から 100% の「以上」でない、または「100% を超える」のように満たせない。未解決障害数が 0 件か「以下」でない。
  計画したテストケースの総数が、テスト種別表の件数の合計や、測定方法に書いた内訳と合わない、
  または各種別で総数へ含めるか分からない
- スケジュール、環境、テストデータ、リスクの日付が YYYY-MM-DD の実在する日付でない。
  依存関係に工程名や ENV/DAT の ID を書いたとき、前工程の終了前に後工程が始まる、
  または環境・データの準備日より前に使う工程が始まる。表に無い工程名を書いている。
  退場判定がテストの工程の終了前に始まる
- 障害管理に必須の見出し語がない。初動連絡と対応期限に時間や営業日の数値がない、
  負の数、0 分以内である、「以内」「以下」「まで」のような上限でない (24 時間以上、24 時間超など)
- TODO、TBD、○○、<計画名>、<service-name> などの未記入の印が残っている。
  ヒアドキュメントとリダイレクト (<<EOF、<input.sql)、比較式 ($3<5、<=、<100 件)、
  型の引数 (List<String>)、主な HTML 要素 (<kbd>、<BR>、</details>) は印とみなさない
- テンプレートの書き方の説明 (行頭が「>」の引用) が残っている

構造の検査と文字列の検査は分けている。章や表の位置を読むときはコードブロックを見ないため、
コードブロック内の見出しや表は章・表の判定に影響しない。一方、未記入の印はコマンドの写しに残ることがあるため、
コードブロックとインラインコードの中も文字列として見る。検出できないことは SKILL.md の「検査スクリプト」の節に書く。

使い方: system-test-check.py <計画書.md>
終了コード: 0 は違反なし、1 は違反あり、2 は引数の誤りか読めないファイル
"""
import html
import re
import sys
import unicodedata
from collections import namedtuple
from datetime import datetime
from decimal import Decimal

REQUIRED = (
    "テスト範囲", "対象外範囲", "テスト種別", "環境", "テストデータ",
    "体制", "スケジュール", "入退場基準", "障害管理", "リスク",
)

REQUIRED_TABLES = {
    "テスト範囲": ("範囲ID", "機能・対象", "テスト観点", "優先度", "根拠"),
    "対象外範囲": ("対象", "対象外とする理由", "扱う計画または確認先"),
    "テスト種別": ("種別ID", "テスト種別", "目的", "主な実施内容", "完了の確認"),
    "環境": ("環境ID", "用途", "構成", "本番との差異", "準備完了日", "管理者"),
    "テストデータ": ("データID", "データ", "件数または範囲", "作成方法", "個人情報の扱い", "利用開始日"),
    "体制": ("役割", "責任範囲", "担当またはチーム", "連絡先"),
    "スケジュール": ("工程", "開始日", "終了日", "成果物", "担当", "依存関係"),
    "入退場基準": ("基準ID", "区分", "基準", "測定方法", "判定者"),
    "障害管理": ("重大度", "定義", "初動連絡", "対応期限", "退場への影響"),
    "リスク": ("番号", "内容", "影響", "対応", "期限", "状態"),
}

REQUIRED_LABELS = {
    "障害管理": ("障害票の置き場", "重大度の判定者"),
}

METADATA_FIELDS = ("計画名", "対象システム", "テスト責任者", "テスト期間", "最終更新日")
OWNER_FIELD = "テスト責任者"
OWNER_COLUMNS = ("担当", "担当またはチーム", "管理者", "判定者")
OWNER_LABELS = ("重大度の判定者",)

ID_FORMATS = {
    "範囲ID": ("TR", "範囲ID"),
    "種別ID": ("TT", "種別ID"),
    "環境ID": ("ENV", "環境ID"),
    "データID": ("DAT", "データID"),
    "基準ID": ("CR", "基準ID"),
    "番号": ("RSK", "リスク番号"),
}

ID_TITLES = {
    "TR": "テスト範囲", "TT": "テスト種別", "ENV": "環境", "DAT": "テストデータ", "CR": "入退場基準", "RSK": "リスク",
}
# 決まった値しか書けない列。値の検査で見るため、未定の検査はしない
ENUM_COLUMNS = ("区分", "状態")
# 理由のない「なし」が、決まった値になる列
NONE_COLUMNS = ("依存関係", "本番との差異", "個人情報の扱い", "退場への影響")
# 「連携先の仕様が未定」のように、決まっていないことを内容として書く列。語だけの値を未定とみなす
CONTENT_COLUMNS = ("内容", "影響", "対象外とする理由")

RISK_STATES = ("未対応", "対応中", "解決済み", "受容")

FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")
HEADING = re.compile(r"^(#{1,6})[ \t]+(.*?)[ \t]*#*[ \t]*$")
NUMBERING = re.compile(r"^[0-9]+(?:\.[0-9]+)*[.．、]?[ \t]*")
SEPARATOR_CELL = re.compile(r"^:?-+:?$")
CELL_DELIMITER = re.compile(r"(?<!\\)\|")
QUOTE = re.compile(r"^ {0,3}>[ \t]?")
DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
PERIOD = re.compile(
    r"([0-9]{4}-[0-9]{2}-[0-9]{2})\s*(?:から|[-‐‑–—―−~〜])\s*([0-9]{4}-[0-9]{2}-[0-9]{2})\s*(?:まで)?"
)
LIST_ITEM = re.compile(r"^[ \t]*(?:[-*+]|[0-9]+[.)])[ \t]+")
MARKUP = re.compile(r"[*`_~]")

# 決まっていないことを示す値。全角の英数字と記号を半角に直し、強調とコードの記号を除いた値に当てる (undecided を参照)。
# performance-test-check.py と同じ考え方で、語の後の区切りまで見る。「未定義の値の件数」のような語の一部には当たらない
UNDECIDED_SUBJECT = (
    r"(?:(?:(?:担当|判断|判定|確認|責任|管理|通知|連絡|対応|当番|窓口|チーム|役割|方法|内容|詳細|時期|日程|日時|期限|体制"
    r"|条件|基準|根拠|目標|目的|数値|値|件数|人数|環境|構成|データ|差異|手順|名称|対象)(?:者|先)?){1,3}"
    r"[ \t]*(?:は|が|も|:)?[ \t]*)?(?:現在|現時点では|まだ)?[ \t]*"
)
UNDECIDED_WORD = (
    r"(?:未定|未決(?:定)?|未記入|TBD|T\.B\.D\.?|TBC|TBA|TODO|(?:決まって|決めて)い(?:ない|ません)"
    r"|(?:別途|後日|今後|追って|後で|これから)(?:協議|検討|定める|調整|決定|決める|連絡|記入|記載|確定)(?:する|します|予定)?"
    r"|(?:決まり|確定|決定)次第(?:記入|記載|連絡)?(?:する|します)?)"
)
UNSETTLED_WORD = (
    r"(?:未確定|未設定|未確認|未選定|未調整|未検討|未作成|不明|調整中|検討中|確認中|協議中|相談中|選定中|策定中|作成中|保留中?"
    r"|要確認|要検討|要調整|要相談|要協議)"
)
NONE_WORD = r"(?:(?:該当|特に)?[ \t]*(?:なし|無し)|N/?A)"
POLITE = r"(?:です|である)?"
OPENING = r"[\s(「『【\[]*"
CLOSING = r"[\s)」』】\]]*"
BOUNDARY = r"(?=$|[\s。、,.:;()「」『』【】\[\]])"
DASH = r"[-‐‑–—―−ー─]"
DASHES = (
    rf"(?:[-‐‑–—―−ー─/?.・…]+{CLOSING}(?:$|[。(])"
    rf"|{DASH}+(?:[ \t]+(?![0-9])\S|(?=[\u3041-\u3096\u30a1-\u30fa\u3400-\u9fff])))"
)
# 「(確認中、出荷済み) の遷移」のように、状態の名前を並べた値の2つ目。未定とはみなさない
NEXT_STATE = r"[ \t]*[^、。()0-9]{0,12}(?:済み?|中|待ち|完了|確定|取消|取り消し|キャンセル|承認|却下|受付|保留)(?:[、,)」のとや]|$)"
UNSETTLED_END = rf"(?:$|[。.:;]|[、,](?!{NEXT_STATE}))"
# 語の後ろか末尾の括弧に「未定」があるときは、前に値があっても決まっていないとみなす。例: 運用チーム (担当者未定)
UNDECIDED_NOTE = rf".*\({UNDECIDED_SUBJECT}{UNDECIDED_WORD}{POLITE}\)[。.]?$"
# テスト責任者、担当、判定者など。「なし。後日決める」「不明 (確認する)」のように説明が続いても、相手が決まっていないとみなす
NO_OWNER = re.compile(
    rf"{OPENING}(?:{UNDECIDED_SUBJECT}(?:{UNDECIDED_WORD}|{UNSETTLED_WORD}|{NONE_WORD}){POLITE}{BOUNDARY}|{DASHES})"
    rf"|.*\({UNDECIDED_SUBJECT}{UNSETTLED_WORD}{POLITE}\)[。.]?$|{UNDECIDED_NOTE}",
    re.IGNORECASE,
)
# ほかの欄。「なし (構成もデータ量も同じ)」のように理由を添えた「なし」と、「未確定の注文」のように
# 状態の名前として使った語は、決まった値とみなす
NO_VALUE = re.compile(
    rf"{OPENING}(?:{UNDECIDED_SUBJECT}(?:{UNDECIDED_WORD}{POLITE}{BOUNDARY}"
    rf"|{UNSETTLED_WORD}{POLITE}{CLOSING}(?:\([^()]*\)?)?{CLOSING}{UNSETTLED_END}"
    rf"|{NONE_WORD}{POLITE}{CLOSING}[。.]?{CLOSING}$)|{DASHES})|{UNDECIDED_NOTE}",
    re.IGNORECASE,
)
# 「正常系を実行する。詳細は後日決定する」「データ量は未定」のように、後ろの文が決まっていない値
UNDECIDED_SENTENCE = re.compile(
    rf"(?:{UNDECIDED_SUBJECT}|.*(?:は|が|も|を)[ \t]*(?:まだ|現在)?[ \t]*){UNDECIDED_WORD}{POLITE}[ \t]*$", re.IGNORECASE)
NO_CONTENT = re.compile(
    rf"{OPENING}(?:(?:{UNDECIDED_WORD}|{UNSETTLED_WORD}){POLITE}{CLOSING}(?:\([^()]*\))?[。.]?{CLOSING}$"
    rf"|{NONE_WORD}{POLITE}{CLOSING}[。.]?{CLOSING}$|{DASHES})",
    re.IGNORECASE,
)
UNSETTLED_WITH_NOTE = re.compile(rf"{UNSETTLED_WORD}{POLITE}[ \t]*\(([^()]*)\)$", re.IGNORECASE)
NONE_ONLY = re.compile(r"(?:該当|特に)?[ \t]*(?:なし|無し)(?:です)?[。.]?$")
NONE_WITH_NOTE = re.compile(rf"{NONE_WORD}[ \t]*\(([^()]*)\)[。.]?$", re.IGNORECASE)
NONE_SECTION = re.compile(
    r"(?:(?:リスク|該当(?:する)?(?:事項|項目|リスク)?|現時点|特)(?:と|は|も|に|で|の|:|[ \t])*)*"
    r"(?:なし|無し|ない|ありません)(?:です)?[ \t]*(?:$|[。、(].*)"
)

# 文書の全体から読む ID。「NFR-TR-001」「CR-2026-001」のような、ほかの体系の ID の一部には当てない
ID_PREFIX = r"(?:TR|TT|ENV|DAT|CR|RSK)"
ID_START = r"(?<![A-Za-z0-9_-])"
ID_END = r"(?![A-Za-z0-9_]|-[A-Za-z0-9])"
SHORT_END = r"(?=[ \t]*(?:$|[、。,.()|」/・+]|まで|の|が|を|は|と|で|に|も))"
ID_RANGE = re.compile(
    rf"{ID_START}(?P<prefix>{ID_PREFIX})-(?P<first>[0-9]+)(?:"
    rf"[ \t]*(?:から|[-‐‑–—―−~〜])[ \t]*(?P=prefix)-(?P<last>[0-9]+){ID_END}"
    rf"|(?<=-[0-9]{{3}})(?:[ \t]*[~〜][ \t]*|[‐‑–—―−-])(?P<short>[0-9]{{3}}){SHORT_END}"
    rf"|[ \t]*から[ \t]*(?P<until>[0-9]{{3}})(?=[ \t]*(?:$|まで|[、。,.()|])))"
)
ID_TOKEN = re.compile(rf"{ID_START}({ID_PREFIX})-([0-9]+){ID_END}")
# 「TR-001・002」「TR-001/002」の後ろの番号
ID_LISTED = re.compile(rf"{ID_START}({ID_PREFIX})-[0-9]{{3}}((?:[ \t]*[・/][ \t]*[0-9]{{3}})+){SHORT_END}")
ALL_SCOPES = re.compile(r"(?:すべて|全て|全)(?:の)?(?:テスト)?(?:対象)?範囲")

# 入退場基準の定量性。件数、割合、人数、期間、時間、残数のどれかを要求する。
NUMBER = r"[0-9][0-9,]*(?:\.[0-9]+)?"
NUMBER_START = r"(?<![A-Za-z0-9_.])(?<![0-9],)"
TIME_UNIT = r"(?:営業日|日間?|週間?|(?:か|ヶ|ヵ|カ|ケ)月間?|時間|分間?|秒間?)"
DEFECT_UNIT = r"(?:件|個|票|つ)"
PEOPLE_UNIT = r"(?:人|名)"
OTHER_UNIT = (
    r"(?:本|回|ケース|画面|項目|機能|シナリオ|パターン|台|環境|種類?|帳票|API|ファイル|テーブル|レコード|行|ページ|箇所|[かヶヵ]所"
    r"|セット|業務|拠点|店舗|ロール|役割|ジョブ|バッチ|点|割|ミリ秒|ms)"
)
QUANTITY = re.compile(
    rf"{NUMBER_START}(?P<n>{NUMBER})[ \t]*(?:(?P<percent>%|パーセント)|(?P<defect>{DEFECT_UNIT})|(?P<people>{PEOPLE_UNIT})"
    rf"|(?P<time>{TIME_UNIT})|(?P<other>{OTHER_UNIT}))|(?P<zero>ゼロ|(?<![0-9A-Za-z_.,/-])0(?![0-9.,A-Za-z_/-]))(?:[ \t]*件)?"
)
# 負の数の符号。「10-20 件」「15 分-30 分」の範囲、「API-1」の番号、「サーバー2 台」の長音は符号とみなさない。
# 符号と数字の間が空いているときは、欄や句の先頭か助詞の後ろだけを符号とみなす (「合格率 - 95% 以上」は区切り)
NEGATIVE_SIGN = re.compile(
    rf"(?:(?<![A-Za-z0-9_])(?<!%)(?:[-‐‑–−]|(?<![\u30a1-\u30fa\u30fc])ー)|マイナス[ \t]*|[▲△][ \t]*"
    rf"|(?:^|[はがをもで、。:(])[ \t]*[-‐‑–−ー—―][ \t]*)$")
RANGE_BEFORE_SIGN = re.compile(
    rf"[0-9][ \t]*(?:%|パーセント|{DEFECT_UNIT}|{PEOPLE_UNIT}|{TIME_UNIT}|{OTHER_UNIT})[-‐‑–−ー]$")
# 数量と間違えやすい数字。重大度1・2、重大度 1 から 3
SEVERITY = re.compile(r"(?:重大度|重要度|優先度|ランク|レベル)[ \t]*[0-9A-Z](?:[ \t]*(?:[・/、,~〜-]|から|と|か|または|および)[ \t]*[0-9A-Z](?![0-9A-Za-z]|[ \t]*(?:件|個|%)))*")
DEFECT = re.compile(r"障害|不具合|欠陥|バグ|未解決|残件|残課題|未修正|未対応|エラー")
OPEN_DEFECT = re.compile(r"未解決|残|未対応|未修正|未完了|新規|発生|障害数|件数")
OTHER_SUBJECT = re.compile(r"ケース|項目|画面|データ|環境|確認対象|要員|担当|機能|シナリオ|マスタ|手順|期間")
BAD_RATE = re.compile(r"(?:失敗|エラー|不合格|未実行|未実施|未完了|未解決|未消化|障害|欠陥|不良|不具合|NG)(?:の)?(?:発生)?(?:率|割合)")
GOOD_RATE = re.compile(r"率|割合|カバレッジ|網羅|完了|合格|実行|実施|成功|達成|もの")
SUBJECTIVE = re.compile(
    r"(?:問題|支障|異常|懸念)(?:が|は|も)?[ \t]*(?:ない|なし|無い|無し|ありません)|十分|適切|良好|妥当|おおむね|概ね|ほぼ|だいたい")
NEGATED = r"(?:ない|ず|なければ|ません)"
UPPER_AFTER = (
    rf"以下|以内|未満|まで(?!に)|(?:を[ \t]*)?(?:[超越]え{NEGATED}|上回ら{NEGATED})|(?:を[ \t]*)?下回(?!ら)|より(?:も)?(?:少な|小さ|低)"
)
LOWER_AFTER = (
    rf"以上|以降|(?:を[ \t]*)?(?:超(?!え{NEGATED})|越え(?!{NEGATED})|上回(?!ら))|(?:を[ \t]*)?下回ら{NEGATED}|より(?:も)?(?:多|大き|高|上)"
)
# 「以上」と違い、その値を含まない向き。「100% を超える」は満たせない
EXCEEDS_AFTER = re.compile(rf"[ \t(]*(?:(?:を[ \t]*)?(?:超(?!え{NEGATED})|越え(?!{NEGATED})|上回(?!ら))|より(?:も)?(?:多|大き|高|上))")
EXCEEDS_BEFORE = re.compile(r"(?<![-=])>[ \t]*$")
DIRECTION_AFTER = re.compile(rf"[ \t(]*(?:(?P<upper>{UPPER_AFTER})|(?P<lower>{LOWER_AFTER}))")
DIRECTION_BEFORE = re.compile(
    r"(?:(?P<upper><=?|[≤≦⩽]|上限|最大|多くとも)|(?P<lower>(?<![-=])>=?|[≥≧⩾]|下限|最低|少なくとも))(?:[ \t]|でも|は|を|:|約)*$")
# 「5 件以上の場合は退場しない」のような、満たさないときの言い方。向きが逆になる
REJECTED = re.compile(r"[ \t]*(?:なら|であれば|の?(?:場合|とき|時)|あれば|残(?:る|って)[^、。]{0,4}(?:場合|とき|なら))[^。]*(?:ない|不可|延期|中断|見送|認めず|ません)")

# 障害管理の期限。「当日中」「翌営業日中」は、数値が無くても期限が決まる
DURATION = re.compile(rf"{NUMBER_START}({NUMBER})[ \t]*{TIME_UNIT}")
DAY_NAME = r"(?:当日|同日|即日|翌日|翌営業日|次の?営業日|翌週|当週|週内|月内|当月|翌月)"
# 「翌営業日以降」「当日から」「当日 24 時間超」のような、始まりや超過を示す語。期限にならない
NOT_LIMIT = r"以降|以後|以上|から|[超越](?!え(?:ない|ず))|過ぎ|より後|経過後"
NAMED_DEADLINE = re.compile(
    rf"{DAY_NAME}(?:(?!{NOT_LIMIT})[^、。]){{0,12}}?(?:中|まで|以内|に)|(?:即日|当日|翌営業日)(?![^、。(]{{0,12}}(?:{NOT_LIMIT}))")
# 期限の上限の言い方。数値の後ろにこれが無い「24 時間超」「24 時間以上」「2 日後」は、期限とみなさない
LIMIT_AFTER = re.compile(
    r"[ \t]*(?:半|程度|ほど)?[ \t]*(?:\([^()]*\))?[ \t]*"
    r"(?:以内|以下|未満|中(?!断|止)|の?うちに|を?[超越]え(?:ない|ず)|[をが]?(?:上限|期限|限度)"
    r"|(?:後|目)?(?:の)?[ \t]*(?:[0-9]{1,2}(?::[0-9]{2}|[ \t]*時(?:[ \t]*[0-9]{1,2}[ \t]*分)?)|正午|午前中?|始業|終業|朝|夕方)?(?:時刻?)?[ \t]*まで)")
LIMIT_BEFORE = re.compile(r"(?:<=?|[≤≦⩽]|上限|最大|最長|遅くとも|長くとも)(?:[ \t]|でも|は|を|:|約)*$")

# テストケースの件数。「テストケース 180 件」「180 件のテストケース」「テストケース総数は 240 件」
CASE_UNIT = r"(?:件|個|本|ケース)"
TEST_CASES = re.compile(
    rf"(?P<label>[^\s、。()+=]*?)テストケース(?:の)?(?:総数|件数|数|合計)?(?:は|が|:)?[ \t]*(?:全|計|合計)?[ \t]*(?P<after>[0-9][0-9,]*)[ \t]*{CASE_UNIT}"
    rf"|{NUMBER_START}(?P<before>[0-9][0-9,]*)[ \t]*{CASE_UNIT}の(?P<label2>[^\s、。()+=0-9]{{0,12}}?)テストケース"
)
CASE_LABEL_FILLER = re.compile(r"計画した|計画する|計画済みの|予定した|実施する|実行する|全体の|全部の|すべての|全ての|全|総|計")
CASE_PART = re.compile(r"うち|優先度|重大度|追加|回帰|再実行|未実行|自動|残")
TEST_CASE_EXCLUDED = re.compile(r"総数(?:に|には|へ|へは)?[ \t]*(?:含め(?:ない|ず|ません)|対象外)|件数には含め(?:ない|ず|ません)")
BREAKDOWN = re.compile(rf"(?<![A-Za-z0-9_-])(TT-[0-9]{{3}})(?![0-9])[^0-9、。+=]{{0,20}}?([0-9][0-9,]*)[ \t]*{CASE_UNIT}")

# スケジュールの依存関係は「、」またはコンマで区切る。
DEPENDENCY_SEPARATOR = re.compile(r"[、,]")
COMPLETION = re.compile(r"[ \t]*(?:の|が)?[ \t]*(?:(?:すべて|全て)[ \t]*)?(?:準備|利用開始)?(?:完了|終了|開始)?(?:後|まで)?$")
ALL_TEST_PROCESSES = re.compile(r"(?:すべて|全て|全)(?:の)?(?:テスト|試験)(?:の)?工程")
ALL_PROCESSES = re.compile(r"(?:すべて|全て|全)(?:の)?(?:先行|前)?(?:の)?工程|上記(?:の)?(?:すべて|全て|全工程)")
PROCESS_LIKE = re.compile(r"[^のをがはに\s]*(?:テスト|試験|工程|準備|判定|整理|検証|リハーサル)")
TEST_PROCESS = re.compile(r"テスト|試験")
NOT_TEST_PROCESS = re.compile(r"準備|設計|計画|環境|作成|判定|レビュー")
EXIT_PROCESS = re.compile(r"(?:退場|終了|完了)(?:の)?判定")

# 未記入の印とみなす <...> の判定に使う文字の範囲。cutover-check.py の判定を元にし、数値で始まる日本語の印も検出する。
JAPANESE = "\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff々〆"
HTML_TAGS = (
    "a|abbr|b|blockquote|br|caption|cite|code|dd|del|details|div|dl|dt|em|figcaption|figure"
    "|h[1-6]|hr|i|img|ins|kbd|li|mark|ol|p|picture|pre|q|s|samp|section|small|span|strong"
    "|sub|summary|sup|table|tbody|td|th|thead|tr|u|ul|var|wbr"
)
NOT_IN_PLACEHOLDER = r"<>\n=/$&\"'`|\\"
PLACEHOLDER = re.compile(
    r"(?<![A-Za-z])(?:TODO|TBD|FIXME|XXX)(?![A-Za-z])"
    r"|未記入|要記入|○○|〇〇|●●|××"
    r"|\{\{[^{}]*\}\}"
    rf"|(?<![A-Za-z0-9<])<(?!(?i:{HTML_TAGS})>)"
    r"(?:[a-z][a-z0-9]*(?:[_-][a-z0-9]+)*|[A-Za-z][A-Za-z0-9]*(?:[_-][A-Za-z0-9]+)+)>"
    rf"|(?<!<)<(?=[^{NOT_IN_PLACEHOLDER}]*[{JAPANESE}])"
    rf"[^\s!\-{NOT_IN_PLACEHOLDER}][^{NOT_IN_PLACEHOLDER}]{{0,58}}(?<![\s\-])>"
    r"|＜[^\s＜＞、。,]{1,30}＞"
)


Table = namedtuple("Table", "line header rows headed")


def strip_number(title):
    return NUMBERING.sub("", title).strip()


def normalized(value):
    """全角の英数字と記号、HTML の文字参照、強調とコードの記号の違いをなくす。"""
    text = re.sub(r"(?i)<br[ \t]*/?>", "、", html.unescape(value))
    text = unicodedata.normalize("NFKC", text).replace("**", "").replace("`", "")
    return re.sub(r"[ \t]+", " ", text).strip()


def without_notes(value):
    """括弧の中の補足を除く。"""
    previous = None
    while previous != value:
        previous, value = value, re.sub(r"\([^()]*\)", " ", value)
    return re.sub(r"[ \t]+", " ", value).strip()


def undecided(value, pattern=NO_VALUE):
    """「未定」「-」などの、決まっていないことを示す値か。強調やコードの記号と、全角・半角の違いは無視する。"""
    if not value.strip():
        return False
    text = re.sub(r"\s+", " ", MARKUP.sub("", unicodedata.normalize("NFKC", value))).strip()
    if not text or pattern.match(text):
        return True
    note = NONE_WITH_NOTE.match(text)  # なし (未定)
    return note is not None and undecided(note.group(1))


def undecided_action(value):
    """リスクの対応が決まっていないか。「確認中。事業責任者へ確認する」のように続きがあれば決まっている。"""
    if undecided(value, re.compile(UNDECIDED_NOTE)):
        return True
    parts = [part for part in re.split(r"[。、,:;]", unicodedata.normalize("NFKC", value)) if part.strip()]
    for part in parts:
        note = UNSETTLED_WITH_NOTE.match(MARKUP.sub("", part).strip())
        if not undecided(part) or (note and not undecided(note.group(1))):
            return False
    return bool(parts)


def id_ranges(text):
    """ID の範囲を [(書いてある文字列, 接頭辞, 始まり, 終わり)] で返す。"""
    return [(m.group(0), m.group("prefix"), int(m.group("first")),
             int(m.group("last") or m.group("short") or m.group("until"))) for m in ID_RANGE.finditer(text)]


def ids_in(text):
    """文の中の ID を集合にする。「DAT-001 から DAT-004」と「ENV-001〜003」は間の番号も含める。"""
    ids = set()
    for m in ID_RANGE.finditer(text):
        prefix, first, last = m.group("prefix"), m.group("first"), m.group("last") or m.group("short") or m.group("until")
        ids.update((f"{prefix}-{first}", f"{prefix}-{last}"))
        if int(last) - int(first) < 1000:
            ids.update(f"{prefix}-{number:03d}" for number in range(int(first) + 1, int(last)))
    rest = ID_RANGE.sub(" ", text)
    for m in ID_LISTED.finditer(rest):
        ids.update(f"{m.group(1)}-{number}" for number in re.findall(r"[0-9]{3}", m.group(2)))
    ids.update(f"{prefix}-{number}" for prefix, number in ID_TOKEN.findall(rest))
    return ids


def is_negative(text, start):
    """start から始まる数値の直前に、負の符号があるか。"""
    before = text[:start]
    return NEGATIVE_SIGN.search(before) is not None and not RANGE_BEFORE_SIGN.search(before)


def within_limit(text, start, end):
    """start から end までの期間が、「24 時間以内」のような期限の上限か。"""
    if LIMIT_AFTER.match(text, end):
        return True
    return LIMIT_BEFORE.search(text[:start]) is not None and not re.match(rf"[ \t]*[をは]?[ \t]*(?:{NOT_LIMIT}|後)", text[end:])


def direction(text, start, end):
    """数量の合格の向きを "upper"、"lower"、None で返す。"""
    m = DIRECTION_AFTER.match(text, end)
    if m:
        found = "upper" if m.group("upper") else "lower"
        if REJECTED.match(text, m.end()):
            return "lower" if found == "upper" else "upper"
        return found
    m = DIRECTION_BEFORE.search(text[max(0, start - 30):start])
    return ("upper" if m.group("upper") else "lower") if m else None


def criterion_problem(value):
    """入退場基準の値の違反の文言を返す。違反がなければ None を返す。"""
    missing = "に数値と単位または件数がありません。完了率、件数、未解決障害数などで書く"
    if re.match(rf"{OPENING}{NONE_WORD}(?:$|[\s。、(])", value):
        return "では、何が無いことを求めるのか分かりません。「重大度1の未解決障害が 0 件」のように対象と件数で書く"
    text = SEVERITY.sub(lambda m: "重大度" + " " * (len(m.group(0)) - 3), ID_TOKEN.sub(lambda m: " " * len(m.group(0)), value))
    text = DATE.sub(lambda m: " " * len(m.group(0)), text)
    found = []
    previous, defects = 0, False
    for m in QUANTITY.finditer(text):
        if is_negative(text, m.start()):
            sign = NEGATIVE_SIGN.search(text[:m.start()]).group(0).lstrip("はがをもで、。:( \t")
            return f"の「{sign}{value[m.start():m.end()]}」が負の数です。割合は 0% より大きく 100% 以下、件数や時間は 0 以上の値で書く"
        before = text[previous:m.start()]
        if DEFECT.search(before):
            defects = True
            subject = before
        elif OTHER_SUBJECT.search(before):
            defects = False
        if m.group("zero") and not (defects or re.search(r"残|未|数|件", before)):
            continue
        found.append(m)
        previous = m.end()
        way = direction(text, m.start(), m.end())
        shown = value[m.start():m.end()]
        number = Decimal(0) if m.group("zero") else Decimal(m.group("n").replace(",", ""))
        after = DIRECTION_AFTER.match(text, m.end())
        if after:
            shown = value[m.start():after.end()]
        if m.group("percent"):
            clause = re.split(r"[、。]", text[max(0, m.start() - 200):m.start()])[-1]
            rates = list(re.finditer(BAD_RATE, clause))
            if number > 100:
                return f"の「{shown}」が 100% を超えています。0% より大きく 100% 以下の値で書く"
            if number == 100 and (EXCEEDS_AFTER.match(text, m.end()) or (not after and EXCEEDS_BEFORE.search(text[:m.start()]))):
                return f"の「{shown}」は、100% を超える値を求めていて満たせません。「100%」か「100% 以上」、または 100% より小さい値で書く"
            if rates:
                if way == "lower" or (way is None and number > 0):
                    return f"の「{shown}」の向きが逆か、ありません。失敗や未完了の割合は「以下」で書く"
            elif GOOD_RATE.search(clause) or way:
                if number == 0:
                    return f"の「{shown}」は、何も終わっていなくても満たします。0% より大きく 100% 以下の値で書く"
                if way == "upper" or (way is None and number < 100):
                    return f"の「{shown}」の向きが逆か、ありません。合格率、実行率、完了率は「以上」か 100% で書く"
        elif defects and (m.group("defect") or m.group("zero")):
            tail = text[m.end():]
            # 「障害票 20 件の確認完了率」「障害 20 件がすべて解決」の 20 件は、残ってよい件数ではない
            if re.match(r"[ \t]*(?:の(?!み)|中|のうち)", tail) and number > 0:
                continue
            if (number > 0 and way is None and not OPEN_DEFECT.search(subject)
                    and re.search(r"解決|修正|クローズ|完了|再テスト", tail)):
                continue
            if way == "lower" or (number > 0 and way is None) or (number == 0 and re.match(r"[ \t]*未満", tail)):
                return f"の「{shown}」の向きが逆か、ありません。未解決障害数は「0 件」か「3 件以下」のように書く"
    rest = DIRECTION_AFTER.sub(" ", QUANTITY.sub(" ", text))
    if found and not re.search(rf"[A-Za-z{JAPANESE}]", re.sub(r"である|とする|です|約|計|全|が|は|で|を|に|の", "", rest)):
        return "では、何の数値か分かりません。「重大度1の未解決障害が 0 件」のように対象を書く"
    if not found and not (DEFECT.search(text) and re.search(r"(?:障害|不具合|欠陥|バグ)(?:が|は|も)?[ \t]*(?:1件も)?(?:なし|無し|ない|存在しない|残っていない)", text)):
        return missing
    if SUBJECTIVE.search(text) and all(m.group("people") or m.group("time") or m.group("other") == "回" for m in found):
        return missing
    return None


def test_case_count(text):
    """文に書いたテストケースの件数。「正常系テストケース 100 件、異常系テストケース 80 件」は足し、内訳は足さない。"""
    counts = []
    outside = without_notes(text)
    for m in TEST_CASES.finditer(outside):
        if m.group("before") and is_negative(outside, m.start("before")):
            continue
        label = CASE_LABEL_FILLER.sub("", m.group("label") or m.group("label2") or "")
        if "うち" in outside[max(0, m.start() - 4):m.start()] or "うち" in label:
            continue
        counts.append((label, int((m.group("after") or m.group("before")).replace(",", ""))))
    if not counts:
        return None
    whole = [count for label, count in counts if not label]
    return whole[0] if whole else sum(dict(counts).values())


def cells(row):
    """表の行 (| で始まる行) をセルの一覧にする。`\\|` は列の区切りでなく、セルの中の | として扱う。"""
    s = row.strip()
    if s.startswith("|"):
        s = s[1:]
    if s.endswith("|") and not s.endswith("\\|"):
        s = s[:-1]
    return [c.strip().replace("\\|", "|") for c in CELL_DELIMITER.split(s)]


def valid_date(value):
    if not DATE.fullmatch(value):
        return False
    try:
        datetime.strptime(value, "%Y-%m-%d")
    except ValueError:
        return False
    return True


def parse_date(value):
    if not valid_date(value):
        return None
    return datetime.strptime(value, "%Y-%m-%d").date()


def joined(values):
    return "、".join(f"「{value}」" for value in values)


class SystemTestPlan:
    def __init__(self, path):
        with open(path, encoding="utf-8") as f:
            self.lines = f.read().split("\n")
        self.in_code = []
        self.headings = []  # (行の添字, 階層, 番号を除いた題)
        self.problems = []  # (行の添字か None, 文言)
        self.own_ids = {}  # {ID を定義した行の添字: その行の ID の集合}
        self.reported = set()  # 依存関係の検査で出した (行の添字, ID)
        self._scan()
        self.all_tables = self._read_tables()

    def _scan(self):
        fence = None
        for i, line in enumerate(self.lines):
            m = FENCE.match(line)
            if fence is None:
                if m:
                    fence = m.group(1)
                    self.in_code.append(True)
                    continue
                self.in_code.append(False)
                h = HEADING.match(line)
                if h:
                    self.headings.append((i, len(h.group(1)), strip_number(h.group(2))))
            else:
                self.in_code.append(True)
                if (m and m.group(1)[0] == fence[0] and len(m.group(1)) >= len(fence)
                        and not m.group(2).strip()):
                    fence = None

    def ng(self, index, message):
        self.problems.append((index, message))

    def sections(self):
        """`##` の章を (題, 見出しの行の添字, 章の終わりの添字) で返す。"""
        result = []
        for k, (i, level, title) in enumerate(self.headings):
            if level != 2:
                continue
            end = len(self.lines)
            for j, lv, _ in self.headings[k + 1:]:
                if lv <= 2:
                    end = j
                    break
            result.append((title, i, end))
        return result

    def _read_tables(self):
        """文書の表を全部読む。セルは normalized を通した値で持つ。"""
        groups, rows = [], []
        for i, line in enumerate(self.lines):
            if not self.in_code[i] and line.strip().startswith("|"):
                rows.append((i, cells(line)))
            elif rows:
                groups.append(rows)
                rows = []
        if rows:
            groups.append(rows)
        tables = []
        for rows in groups:
            line, header = rows[0]
            headed = len(rows) > 1 and all(SEPARATOR_CELL.match(c) for c in rows[1][1])
            tables.append(Table(
                line, [re.sub(r"\s", "", normalized(c)) for c in header],
                [(i, [normalized(c) for c in values]) for i, values in rows[2 if headed else 1:]], headed))
        return tables

    def tables(self, start, end):
        return [t for t in self.all_tables if start < t.line < end and t.headed]

    def check_table_shapes(self):
        for table in self.all_tables:
            if not table.headed:
                self.ng(table.line, "表に、見出しの行と区切りの行 (|---|) がありません。"
                                    "表の途中の空行を消すか、分けた表にも見出しを書く")
                continue
            for i, values in table.rows:
                if len(values) > len(table.header):
                    self.ng(i, "表の行のセルが見出しの列より多くあります。セルの中の | は \\| と書く")

    def check_structure(self):
        found = {}
        for title, start, end in self.sections():
            if title not in REQUIRED:
                continue
            if title in found:
                self.ng(start, f"必須の章「{title}」が2回あります。1つにまとめる")
            else:
                found[title] = (start, end)
        for name in REQUIRED:
            if name not in found:
                self.ng(None, f"必須の章「{name}」がありません")
        present = [name for name in REQUIRED if name in found]
        if sorted(present, key=lambda name: found[name][0]) != present:
            self.ng(None, "必須の章の順が違います。" + "、".join(REQUIRED) + "の順に並べる")
        for title, (start, end) in found.items():
            if not self.has_content(start, end):
                self.ng(start, f"章「{title}」の中身がありません")
        return found

    def has_content(self, start, end):
        """章に、見出しと引用の説明文と空行以外の中身があるか。"""
        for i in range(start + 1, end):
            s = self.lines[i].strip()
            if not s or HEADING.match(s) or QUOTE.match(self.lines[i]):
                continue
            return True
        return False

    def check_metadata(self):
        """先頭の計画の前提の表を見る。"""
        first_section = len(self.lines)
        for i, level, _ in self.headings:
            if level == 2:
                first_section = i
                break
        tables = self.tables(-1, first_section)
        if not tables:
            self.ng(None, "先頭に計画の前提の表がありません。" + "、".join(METADATA_FIELDS) + "を書く")
            return None
        table_line, header, body, _ = tables[0]
        if "項目" not in header or "内容" not in header:
            self.ng(table_line, "計画の前提の表は「項目」と「内容」の列で書く")
            return None
        period = None
        item_col, content_col = header.index("項目"), header.index("内容")
        fields = {}
        for i, row in body:
            if item_col >= len(row):
                continue
            key = row[item_col]
            value = row[content_col] if content_col < len(row) else ""
            if key in fields:
                self.ng(i, f"計画の前提の表に項目「{key}」が2回あります")
            fields[key] = (i, value.strip())
        for name in METADATA_FIELDS:
            if name not in fields:
                self.ng(table_line, f"計画の前提の表に「{name}」がありません")
            elif not fields[name][1]:
                self.ng(fields[name][0], f"計画の前提の表の「{name}」が空です")
        if OWNER_FIELD in fields:
            i, value = fields[OWNER_FIELD]
            self.check_owner(i, value, f"計画の前提の表の「{OWNER_FIELD}」")
        for name in ("計画名", "対象システム", "テスト期間", "最終更新日"):
            if name in fields:
                i, value = fields[name]
                if self.check_value(i, value, f"計画の前提の表の「{name}」"):
                    fields[name] = (i, "")
        if "最終更新日" in fields:
            i, value = fields["最終更新日"]
            if value and not PLACEHOLDER.search(value) and not valid_date(value):
                self.ng(i, f"最終更新日「{value}」が 2026-07-10 の形式 (YYYY-MM-DD) の実在する日付ではありません")
        if "テスト期間" in fields:
            i, value = fields["テスト期間"]
            if value and not PLACEHOLDER.search(value):
                m = PERIOD.fullmatch(value)
                if not m:
                    self.ng(i, f"テスト期間「{value}」が 2026-07-27 から 2026-08-28 の形式ではありません")
                else:
                    start, end = parse_date(m.group(1)), parse_date(m.group(2))
                    if start is None or end is None:
                        self.ng(i, f"テスト期間「{value}」に実在しない日付があります")
                    elif start > end:
                        self.ng(i, f"テスト期間「{value}」は開始日が終了日より後です")
                    else:
                        period = (start, end)
        return period

    def check_owner(self, index, value, where):
        """担当や判定者の値が「未定」「-」などなら違反にする。空と未記入の印は、別の違反として出す。"""
        if value and not PLACEHOLDER.search(value) and undecided(value, NO_OWNER):
            self.ng(index, f"{where}が「{value}」です。役割かチーム名を書く")

    def check_value(self, index, value, where, column=""):
        """必須の欄の値が「未定」「後日決定」などなら違反にして、True を返す。"""
        if not value or PLACEHOLDER.search(value):
            return False
        if column in NONE_COLUMNS and NONE_ONLY.match(value):
            return False
        if column in CONTENT_COLUMNS:
            bad = undecided(value, NO_CONTENT)
        elif column == "対応":
            bad = undecided_action(value)
        else:
            bad = undecided(value) or any(
                UNDECIDED_SENTENCE.match(MARKUP.sub("", part).strip()) for part in without_notes(value).split("。") if part.strip())
        if bad:
            self.ng(index, f"{where}が「{value}」です。確認先と期限を決めて記入する")
        return bad

    def check_owner_columns(self, title, start, end):
        """必須の列を1つも持たない補助の表でも、担当や管理者の列を見る。"""
        required = REQUIRED_TABLES.get(title, ())
        for _, header, body, _ in self.tables(start, end):
            if any(column in header for column in required):
                continue
            for i, row in body:
                for column, value in zip(header, row + [""] * (len(header) - len(row))):
                    if column in OWNER_COLUMNS:
                        if not value:
                            self.ng(i, f"{title}の表の「{column}」が空です")
                        self.check_owner(i, value, f"{title}の表の「{column}」")

    def check_required_table(self, title, start, end):
        """必須の列、空欄、未定の値を見る。必須の列を1つでも持つ表の行を、書いた順につないで返す。

        「事前」と「当日」のように表を分けてあっても、1つの表として扱う。未定の値は空にして、形式の違反を重ねて出さない。
        (最初の表の見出しの行の添字, [(行の添字, 表の中の行番号, {列: 値})]) を返し、行が無ければ None を返す。
        """
        required = REQUIRED_TABLES[title]
        tables = [t for t in self.tables(start, end) if any(column in t.header for column in required)]
        if not tables:
            self.ng(start, f"章「{title}」に{joined(required)}の列を持つ表がありません")
            return None
        rows = []
        for table_line, header, body, _ in tables:
            missing = [column for column in required if column not in header]
            if missing:
                hint = "。補助の表なら、必須の列と違う列名にする" if 2 * len(missing) >= len(required) else ""
                self.ng(table_line, f"章「{title}」の表に必須の列{joined(missing)}がありません{hint}")
            if not body:
                self.ng(table_line, f"{title}の表に行がありません")
            for number, (i, values) in enumerate(body, start=1):
                row = dict.fromkeys(required, "")
                row.update(zip(header, values))
                rows.append((i, number, row))
                for column in header:
                    where = f"{title}の表の「{column}」"
                    if column in required and not row.get(column):
                        self.ng(i, f"{title}の表の{number}行目で「{column}」が空です")
                    elif column in OWNER_COLUMNS:
                        if not row.get(column):
                            self.ng(i, f"{where}が空です")
                        else:
                            self.check_owner(i, row[column], where)
                    elif column in required and column not in ENUM_COLUMNS:
                        if self.check_value(i, row[column], where, column):
                            row[column] = ""
        return (tables[0].line, rows) if rows else None

    def check_ids(self, title, table):
        """ID の形式と重複を見る。"""
        required = REQUIRED_TABLES[title]
        id_column = next((column for column in required if column in ID_FORMATS), None)
        if id_column is None:
            return
        prefix, display = ID_FORMATS[id_column]
        seen = {}
        pattern = re.compile(rf"^{prefix}-[0-9]{{3}}$")
        for i, _, row in table[1]:
            value = row[id_column]
            self.own_ids.setdefault(i, set()).update(ids_in(value))
            if not value or PLACEHOLDER.search(value):
                continue
            if not pattern.fullmatch(value):
                self.ng(i, f"{display}「{value}」が {prefix}-001 の形式ではありません")
                continue
            if value in seen:
                self.ng(i, f"{display}「{value}」が重複しています (最初は{seen[value] + 1}行目)")
            else:
                seen[value] = i

    def check_date_column(self, title, table, column, example):
        for i, number, row in table[1]:
            value = row[column]
            if value and not PLACEHOLDER.search(value) and not valid_date(value):
                self.ng(i, f"{title}の表の{number}行目の「{column}」の値「{value}」が {example} の形式 (YYYY-MM-DD) の実在する日付ではありません")

    def check_schedule(self, table):
        for i, number, row in table[1]:
            start_value, end_value = row["開始日"], row["終了日"]
            start = end = None
            if start_value and not PLACEHOLDER.search(start_value):
                start = parse_date(start_value)
                if start is None:
                    self.ng(i, f"スケジュールの表の{number}行目の開始日「{start_value}」が YYYY-MM-DD の実在する日付ではありません")
            if end_value and not PLACEHOLDER.search(end_value):
                end = parse_date(end_value)
                if end is None:
                    self.ng(i, f"スケジュールの表の{number}行目の終了日「{end_value}」が YYYY-MM-DD の実在する日付ではありません")
            if start is not None and end is not None and start > end:
                self.ng(i, f"スケジュールの表の{number}行目は開始日「{start_value}」が終了日「{end_value}」より後です")

    @staticmethod
    def process_names(part, processes):
        """依存関係の1項目が指す工程名を返す。「A完了後」と「A と B」も、表の工程名であれば読む。"""
        def match(text):
            text = text.strip()
            return text if text in processes else COMPLETION.sub("", text).strip()

        if match(part) in processes:
            return [match(part)]
        for separator in (r"[ \t]*(?:と|および|及び)[ \t]*", r"[ \t]*[/+&][ \t]*", r"[ \t]*・[ \t]*"):
            names = [match(name) for name in re.split(separator, part) if name.strip()]
            if len(names) > 1 and all(name in processes for name in names):
                return names
        return []

    def dependencies(self, value, own, table, processes):
        """依存関係の欄を (工程名の一覧, ID の一覧, 表に無い工程名の一覧) に分ける。"""
        names, ids, unknown = [], [], []
        for part in (part.strip() for part in DEPENDENCY_SEPARATOR.split(without_notes(value)) if part.strip()):
            found = self.process_names(part, processes)
            if found:
                names += found
                continue
            whole = COMPLETION.sub("", part).strip()
            order = [row["工程"] for _, _, row in table[1] if row["工程"]]
            if ALL_TEST_PROCESSES.fullmatch(whole):
                names += [name for name in order if name != own and self.is_test_process(name)]
            elif ALL_PROCESSES.fullmatch(whole):
                names += order[:order.index(own)] if own in order else order
            elif ids_in(part):
                rest = ID_LISTED.sub(" ", ID_RANGE.sub(" ", part))
                rest = re.sub(r"環境|(?:テスト)?データ|と|および|及び|[・/+&]", " ", ID_TOKEN.sub(" ", rest))
                # 「ENV-003 の一部」のような説明文は、日付を見ない
                if not COMPLETION.sub("", rest).strip():
                    ids += sorted(ids_in(part))
            elif PROCESS_LIKE.fullmatch(whole):
                unknown.append(whole)
        return list(dict.fromkeys(names)), list(dict.fromkeys(ids)), unknown

    @staticmethod
    def is_test_process(name):
        return TEST_PROCESS.search(name) is not None and not NOT_TEST_PROCESS.search(name)

    def id_dates(self, table, id_column, date_column):
        """表の ID と、読めた準備日または利用日を返す。重複や形式の違反は check_ids と check_date_column が出す。"""
        ids = set()
        dates = {}
        if table is None:
            return ids, dates
        for _, _, row in table[1]:
            value = row[id_column]
            if not value or PLACEHOLDER.search(value):
                continue
            ids.add(value)
            raw_date = row[date_column]
            if raw_date and not PLACEHOLDER.search(raw_date):
                parsed = parse_date(raw_date)
                if parsed is not None:
                    dates[value] = (parsed, raw_date)
        return ids, dates

    def check_schedule_dependencies(self, table, environment_table, data_table):
        """依存関係のうち、工程名または ENV/DAT の ID と一致する項目の日付の前後関係を見る。

        「すべてのテスト工程」は、表の中のテストの工程の全部とみなす。工程名の形なのに表に無い項目は、書き誤りとして出す。
        「○○の一部のケース完了後」のような説明文は工程名と一致しないため検査しない。
        依存関係に書かなかった前提や、日程が実現可能かどうかは検査できない。
        """
        processes = {}
        for i, number, row in table[1]:
            process = row["工程"]
            if process and not PLACEHOLDER.search(process) and process not in processes:
                processes[process] = (i, number, row)
        environment_ids, environment_dates = self.id_dates(environment_table, "環境ID", "準備完了日")
        data_ids, data_dates = self.id_dates(data_table, "データID", "利用開始日")

        for i, number, row in table[1]:
            dependency = row["依存関係"]
            start_value = row["開始日"]
            if PLACEHOLDER.search(dependency) or PLACEHOLDER.search(start_value):
                continue
            start = parse_date(start_value)
            if start is None:
                continue
            process = row["工程"] or f"{number}行目"
            names, ids, unknown = self.dependencies(dependency, row["工程"], table, processes)
            for name in unknown:
                self.ng(i, f"スケジュールの表の{number}行目の依存関係「{name}」が、表の工程名にありません。工程名どおりに書く。"
                           "この計画の外の前提は「結合テスト完了報告書」のように成果物の名前で書く")
            for item in names:
                if item == row["工程"]:
                    self.ng(i, f"スケジュールの表の{number}行目「{process}」が自分自身に依存しています。依存関係を修正する")
                    continue
                self.check_after(i, number, row, item, processes[item][2], "依存する工程")
            for item in ids:
                if item.startswith("ENV-"):
                    kind, defined, dates, date_name = "環境", environment_ids, environment_dates, "準備完了日"
                elif item.startswith("DAT-"):
                    kind, defined, dates, date_name = "テストデータ", data_ids, data_dates, "利用開始日"
                else:
                    continue
                if defined and item not in defined:
                    self.ng(i, f"スケジュールの表の{number}行目の依存関係「{item}」に対応する{kind}の行がありません")
                    self.reported.add((i, item))
                elif item in dates:
                    ready, ready_value = dates[item]
                    if ready > start:
                        self.ng(i, f"スケジュールの表の{number}行目「{process}」の開始日「{start_value}」が、"
                                   f"依存する{kind}「{item}」の{date_name}「{ready_value}」以降ではありません。依存関係か日程を修正する")
            # 依存関係の書き方にかかわらず、退場判定は、表のテストの工程が全部終わってから始める
            if EXIT_PROCESS.search(row["工程"]):
                for name, (_, _, other) in processes.items():
                    if name not in names and self.is_test_process(name):
                        self.check_after(i, number, row, name, other, "先に終えるテストの工程")

    def check_after(self, index, number, row, name, other, relation):
        """工程の開始日が、先に終える工程の終了日より後か。"""
        start_value, end_value = row["開始日"], other["終了日"]
        start, end = parse_date(start_value), parse_date(end_value)
        if start is not None and end is not None and start <= end:
            process = row["工程"] or f"{number}行目"
            self.ng(index, f"スケジュールの表の{number}行目「{process}」の開始日「{start_value}」が、"
                           f"{relation}「{name}」の終了日「{end_value}」より後ではありません。依存関係か日程を修正する")

    def check_schedule_period(self, table, period):
        """テスト期間を、準備工程を含むスケジュール全体の最初の開始日と最後の終了日へ照合する。"""
        starts = []
        ends = []
        for i, number, row in table[1]:
            start_value, end_value = row["開始日"], row["終了日"]
            if start_value and not PLACEHOLDER.search(start_value):
                start = parse_date(start_value)
                if start is not None:
                    starts.append((start, i, start_value))
            if end_value and not PLACEHOLDER.search(end_value):
                end = parse_date(end_value)
                if end is not None:
                    ends.append((end, i, end_value))
        if starts:
            first = min(starts, key=lambda item: item[0])
            if first[0] != period[0]:
                self.ng(first[1], f"スケジュールの最初の開始日「{first[2]}」がテスト期間の開始日「{period[0].isoformat()}」と一致しません。"
                                  "テスト期間は、準備工程を含む最初の工程の開始日から最後の工程の終了日までを書く")
        if ends:
            last = max(ends, key=lambda item: item[0])
            if last[0] != period[1]:
                self.ng(last[1], f"スケジュールの最後の終了日「{last[2]}」がテスト期間の終了日「{period[1].isoformat()}」と一致しません。"
                                 "テスト期間は、準備工程を含む最初の工程の開始日から最後の工程の終了日までを書く")

    def check_entry_exit(self, table):
        kinds = set()
        for i, number, row in table[1]:
            kind = row["区分"]
            criterion_id = row["基準ID"] or f"{number}行目"
            if kind in ("入場", "退場"):
                kinds.add(kind)
            elif kind and not PLACEHOLDER.search(kind):
                self.ng(i, f"入退場基準「{criterion_id}」の区分「{kind}」は「入場」または「退場」と書く")
            criterion = row["基準"]
            if criterion and not PLACEHOLDER.search(criterion):
                problem = criterion_problem(criterion)
                if problem:
                    self.ng(i, f"入退場基準「{criterion_id}」の基準「{criterion}」{problem}")
        if table[1]:
            if "入場" not in kinds:
                self.ng(table[0], "入退場基準に区分「入場」の行がありません")
            if "退場" not in kinds:
                self.ng(table[0], "入退場基準に区分「退場」の行がありません")

    def check_test_case_totals(self, types_table, criteria_table):
        """入退場基準のテストケース総数を、テスト種別表の件数へ照合する。

        総数を使う基準があるときは、各種別の「完了の確認」に `テストケース N 件` を書くか、
        全体計画の総数へ含めないことを明記させる。件数は「完了の確認」だけから読み、
        実施内容と完了の確認へ同じ件数を書いても二重に数えない。測定方法に種別ごとの内訳があれば、それも照合する。
        「TT-001 のテストケース 180 件」のように種別を1つ以上指した基準は、その種別の件数の合計と比べる。
        """
        counts = {row["種別ID"]: test_case_count(row["完了の確認"]) for _, _, row in types_table[1] if row["種別ID"]}
        totals = []
        for i, number, row in criteria_table[1]:
            criterion_id = row["基準ID"] or f"{number}行目"
            criterion = row["基準"]
            total = test_case_count(criterion)
            if total is None or PLACEHOLDER.search(criterion):
                continue
            scope = sorted(op for op in ids_in(criterion) if op.startswith("TT-"))
            if not scope and any(CASE_PART.search(criterion[max(0, m.start() - 12):m.end()]) for m in TEST_CASES.finditer(criterion)):
                continue
            if scope:
                known = [counts.get(op) for op in scope]
                if None not in known and sum(known) != total:
                    self.ng(i, f"入退場基準「{criterion_id}」のテストケース {total} 件と、"
                               f"テスト種別表の{joined(scope)}の {sum(known)} 件が一致しません。内訳または総数を修正する")
                continue
            totals.append((i, criterion_id, total))
            parts = [(op, int(count.replace(",", ""))) for op, count in BREAKDOWN.findall(row["測定方法"])]
            for op, count in parts:
                if counts.get(op) is not None and counts[op] != count:
                    self.ng(i, f"入退場基準「{criterion_id}」の測定方法の内訳「{op} {count} 件」が、テスト種別表の {counts[op]} 件と一致しません")
            if parts and sum(count for _, count in parts) != total:
                self.ng(i, f"入退場基準「{criterion_id}」の計画したテストケース {total} 件と、"
                           f"測定方法の内訳の合計 {sum(count for _, count in parts)} 件が一致しません。内訳または総数を修正する")
        if not totals:
            return

        counted_total = 0
        unaccounted = []
        for i, number, row in types_table[1]:
            type_id = row["種別ID"] or f"{number}行目"
            count = test_case_count(row["完了の確認"])
            if any(TEST_CASE_EXCLUDED.search(value) for value in row.values()):
                continue
            if count is not None:
                counted_total += count
            else:
                unaccounted.append((i, type_id))

        for i, type_id in unaccounted:
            self.ng(i, f"テスト種別「{type_id}」の完了の確認にテストケース件数がなく、全体計画の総数へ含めるかどうかも分かりません。"
                       "入退場基準で総数を使うため、件数または総数に含めないことを明記する")
        if unaccounted:
            return
        for i, criterion_id, total in totals:
            if counted_total != total:
                self.ng(i, f"入退場基準「{criterion_id}」の計画したテストケース {total} 件と、"
                           f"テスト種別表の合計 {counted_total} 件が一致しません。内訳または総数を修正する")

    def check_incidents(self, table):
        seen = {}
        for i, number, row in table[1]:
            severity = row["重大度"] or f"{number}行目"
            if row["重大度"] and not PLACEHOLDER.search(severity):
                key = re.sub(r"^重大度|\s", "", severity)
                if key in seen:
                    self.ng(i, f"重大度「{severity}」が重複しています (最初は{seen[key] + 1}行目)")
                seen.setdefault(key, i)
            for column in ("初動連絡", "対応期限"):
                value = row[column]
                if not value or PLACEHOLDER.search(value):
                    continue
                where = f"障害管理の重大度「{severity}」の「{column}」「{value}」"
                found = [(Decimal(m.group(1).replace(",", "")), within_limit(value, m.start(), m.end())) for m in DURATION.finditer(value)]
                if any(is_negative(value, m.start()) for m in DURATION.finditer(value)):
                    self.ng(i, f"{where}の時間が負の数です。守れる長さの期限を書く")
                elif any(amount == 0 for amount, _ in found):
                    self.ng(i, f"{where}の時間が 0 です。守れる長さの期限を書く")
                elif any(limited for _, limited in found) or NAMED_DEADLINE.search(value):
                    continue
                elif found or re.search(DAY_NAME, value):
                    self.ng(i, f"{where}では、いつまでに行うか分かりません。「24 時間以内」のように上限で書く")
                else:
                    self.ng(i, f"{where}に時間または営業日の数値がありません")

    def check_risks(self, table):
        for i, number, row in table[1]:
            risk_id = row["番号"] or f"{number}行目"
            state = row["状態"]
            if state and not PLACEHOLDER.search(state) and state not in RISK_STATES:
                self.ng(i, f"リスク「{risk_id}」の状態「{state}」は{joined(RISK_STATES)}のどれかで書く")

    def labeled(self, start, end, label):
        """章の中の「見出し語: 中身」の行を探し、(行の添字, 同じ行の中身, 続く行か箇条書き) を返す。

        「- **障害票の置き場**: 中身」のように、箇条書きや太字で書いた見出し語も読む。
        """
        labels = [name for names in REQUIRED_LABELS.values() for name in names]

        def content(i, names):
            pattern = "|".join(map(re.escape, names))
            m = re.match(rf"(?:{pattern}) ?: ?(.*)$", normalized(LIST_ITEM.sub("", self.lines[i], count=1)))
            return m.group(1).strip() if m else None

        for i in range(start + 1, end):
            value = None if self.in_code[i] else content(i, (label,))
            if value is None:
                continue
            items = []
            blank = False
            for j in range(i + 1, end):
                line = self.lines[j]
                if not line.strip():
                    blank = True
                    continue
                item = LIST_ITEM.match(line)
                if (self.in_code[j] or line.strip().startswith("|") or HEADING.match(line) or QUOTE.match(line)
                        or content(j, labels) is not None or (blank and not item)):
                    break
                items.append(normalized(LIST_ITEM.sub("", line, count=1)))
                blank = False
            return i, value, [item for item in items if item]
        return None

    def check_labels(self, title, start, end):
        """必須の見出し語の行を見る。"""
        for label in REQUIRED_LABELS[title]:
            found = self.labeled(start, end, label)
            if found is None:
                self.ng(start, f"章「{title}」に「{label}:」の行がありません")
                continue
            i, value, items = found
            content = value or "、".join(items)
            if not content:
                self.ng(i, f"「{label}」の中身がありません。同じ行か、次の箇条書きに書く")
                continue
            if label in OWNER_LABELS:
                self.check_owner(i, content, f"「{label}」")
            else:
                self.check_value(i, content, f"「{label}」")

    def risk_is_none(self, start, end):
        """リスク章が「なし」「特になし (理由)」と、その説明だけか。表があるときは、表を検査する。"""
        contents = []
        for i in range(start + 1, end):
            if self.in_code[i] or QUOTE.match(self.lines[i]):
                continue
            s = self.lines[i].strip()
            if s.startswith("|"):
                return False
            if s and not HEADING.match(s):
                contents.append(normalized(LIST_ITEM.sub("", s, count=1)))
        return bool(contents) and NONE_SECTION.match(contents[0]) is not None and not undecided(contents[0], re.compile(UNDECIDED_NOTE))

    def check_references(self, tables, found):
        """文書の全体で参照した ID が表にあるか。定義の行では、その行の ID だけを除いて見る。"""
        defined = {}
        for prefix, title in ID_TITLES.items():
            table = tables.get(title)
            # 章や表が無いときは、その違反だけを出す。リスクが「なし」のときは、どの RSK も参照切れになる
            if table is None and not (title == "リスク" and title in found and title not in tables):
                continue
            column = next(c for c in REQUIRED_TABLES[title] if c in ID_FORMATS)
            defined[prefix] = {row[column] for _, _, row in table[1]} if table else set()
            # 空行で途切れた表の ID。途切れたことは表の形の検査で出すため、参照切れを重ねて出さない
            for broken in self.all_tables:
                if not broken.headed and found[title][0] < broken.line < found[title][1]:
                    defined[prefix].update(broken.header[:1] + [values[0] for _, values in broken.rows])
                    self.own_ids.update({i: ids_in(values[0]) for i, values in broken.rows})
        for i, line in enumerate(self.lines):
            if self.in_code[i]:
                continue
            text = normalized(line)
            for written, _, first, last in id_ranges(text):
                if first > last:
                    self.ng(i, f"ID の範囲「{written}」の始まりが、終わりより後の番号です")
            for name in sorted(ids_in(text) - self.own_ids.get(i, set())):
                prefix = name.split("-")[0]
                if prefix in defined and name not in defined[prefix] and (i, name) not in self.reported:
                    self.ng(i, f"参照した ID「{name}」が、章「{ID_TITLES[prefix]}」の表にありません")

    def check_scope_coverage(self, scope_table, types_table):
        """どのテスト種別からも参照しない範囲ID を出す。"""
        texts = [value for _, _, row in types_table[1] for value in row.values()]
        if any(PLACEHOLDER.search(text) or ALL_SCOPES.search(text) for text in texts):
            return
        used = set().union(*map(ids_in, texts))
        for i, _, row in scope_table[1]:
            name = row["範囲ID"]
            if re.fullmatch(r"TR-[0-9]{3}", name) and name not in used:
                self.ng(i, f"範囲ID「{name}」を、どのテスト種別も参照していません。テスト種別の表の実施内容に書く")

    def check_wording(self):
        quoted_before = False
        for i, line in enumerate(self.lines):
            for m in PLACEHOLDER.finditer(line):
                self.ng(i, f"未記入の印「{m.group(0)}」が残っています")
            if self.in_code[i]:
                quoted_before = False
                continue
            quoted = QUOTE.match(line) is not None
            if quoted and not quoted_before:
                self.ng(i, "テンプレートの書き方の説明 (行頭が「>」の引用) が残っています。消す。"
                           "人の発言などを引用するときは、コードブロックに入れる")
            quoted_before = quoted

    def run(self):
        found = self.check_structure()
        self.check_table_shapes()
        test_period = self.check_metadata()
        tables = {}
        for title in REQUIRED_TABLES:
            if title not in found:
                continue
            if title == "リスク" and self.risk_is_none(*found[title]):
                continue
            tables[title] = self.check_required_table(title, *found[title])
        for title in found:
            self.check_owner_columns(title, *found[title])
        for title, table in tables.items():
            if table is None:
                continue
            self.check_ids(title, table)
        if tables.get("テスト範囲") is not None and tables.get("テスト種別") is not None:
            self.check_scope_coverage(tables["テスト範囲"], tables["テスト種別"])
        if tables.get("環境") is not None:
            self.check_date_column("環境", tables["環境"], "準備完了日", "2026-07-31")
        if tables.get("テストデータ") is not None:
            self.check_date_column("テストデータ", tables["テストデータ"], "利用開始日", "2026-07-30")
        if tables.get("リスク") is not None:
            self.check_date_column("リスク", tables["リスク"], "期限", "2026-07-29")
            self.check_risks(tables["リスク"])
        if tables.get("スケジュール") is not None:
            self.check_schedule(tables["スケジュール"])
            self.check_schedule_dependencies(tables["スケジュール"], tables.get("環境"), tables.get("テストデータ"))
            if test_period is not None:
                self.check_schedule_period(tables["スケジュール"], test_period)
        if tables.get("入退場基準") is not None:
            self.check_entry_exit(tables["入退場基準"])
            if tables.get("テスト種別") is not None:
                self.check_test_case_totals(tables["テスト種別"], tables["入退場基準"])
        if "障害管理" in found:
            self.check_labels("障害管理", *found["障害管理"])
            if tables.get("障害管理") is not None:
                self.check_incidents(tables["障害管理"])
        self.check_references(tables, found)
        self.check_wording()
        return sorted(self.problems, key=lambda p: -1 if p[0] is None else p[0])


def main(argv):
    if len(argv) != 2:
        print("使い方: system-test-check.py <計画書.md>", file=sys.stderr)
        return 2
    path = argv[1]
    try:
        plan = SystemTestPlan(path)
    except (OSError, UnicodeDecodeError) as e:
        print(f"計画書を読めません: {path} ({e})", file=sys.stderr)
        return 2
    problems = plan.run()
    print(f"検査: {path}")
    for index, message in problems:
        where = "" if index is None else f"{index + 1}行目: "
        print(f"[NG] {where}{message}")
    print(f"NG: {len(problems)}件")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
