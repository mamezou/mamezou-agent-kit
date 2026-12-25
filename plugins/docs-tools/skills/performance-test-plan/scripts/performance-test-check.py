#!/usr/bin/env python3
"""性能・負荷試験計画書の構成と記載ルールの機械検査。

Markdown の計画書を読み、次の違反を [NG] の行で出す。標準ライブラリだけで動き、
ネットワークには接続しない。

- 必須の8章 (目的と対象範囲、負荷モデル、試験シナリオ、合格基準、
  ボトルネック観測方法、実施環境、実施手順と終了条件、リスクと未確認事項) が
  `##` の見出しで 1回ずつ、この順にない。見出しの先頭の番号 (「1. 」など) は無視する。
  章の中身がない
- 先頭の試験の前提の表に、計画名、対象システム、対象環境、試験責任者、実施予定日、
  最終更新日がないか空である。実施予定日と最終更新日が YYYY-MM-DD の実在する日付でない。
  最終更新日が実施予定日より後である
- 目的の行、対象と対象外の行がない
- 負荷モデル、試験シナリオ、合格基準、ボトルネック観測方法、実施環境、実施手順、
  リスクと未確認事項の表に必須の列がない。行がない。必須の列が空である。
  必須の列がそろう表が章に2つ以上あるときは、書いた順につないで1つの表として見る
- 必須の欄と、目的・正常終了・中断・再実施・合格判定の行が「未定」「調整中」「TBD」「-」などである
- 負荷モデルの種類、想定同時利用者数、1人あたりの操作間隔、負荷の立ち上げ時間、
  定常負荷時間、想定データ量がない。人数・時間・データ量に数値と単位がない。人数と定常負荷時間が 0 である。
  開放型では、人数と操作間隔に「なし (到着率で制御)」と書けるが、到着率の数値と単位がない
- シナリオ ID・基準 ID・観測 ID の形式が違うか重複している。表にない ID を文書のどこかで参照している。
  シナリオ比率に百分率がないか、合計が 100% でない
- 合格基準に全体の行がない。応答時間・スループット・エラー率に数値、単位、合格の向きがない。向きが逆である。
  応答時間に集計方法がない。エラー率が 100% を超える。測定区間に時間がないか、定常負荷時間より長い
- 観測方法にアプリケーション、データベース、インフラの層がない。収集間隔に時間がない。
  ボトルネック判定に数値と単位がない
- 実施環境に環境の種類、構成、データ、負荷発生装置、監視がない。構成・データ・負荷発生装置の
  数値がない
- 実施手順と終了条件に、正常終了、中断、再実施、合格判定の行がないか中身がない。
  中断に、止める条件の数値と単位がない
- TODO、TBD、○○、<対象システム>、<service-name> などの未記入の印が残っている。
  ヒアドキュメントとリダイレクト (<<EOF、<input.sql)、比較式 ($3<5、<=、<->、<100 件)、
  型の引数 (List<String>)、主な HTML 要素 (<kbd>、<BR>、</details>) は印とみなさない
- テンプレートの書き方の説明 (行頭が「>」の引用) が残っている

章や表の位置を読むときはコードブロックを見ない。未記入の印は、コマンドの写しに残ることがあるため、
コードブロックとインラインコードの中も見る。検出できないことは SKILL.md の「検査スクリプト」の節に書く。

使い方: performance-test-check.py <計画書.md>
終了コード: 0 は違反なし、1 は違反あり、2 は引数の誤りか読めないファイル
"""
from datetime import datetime
from decimal import Decimal, InvalidOperation
import html
import re
import sys
import unicodedata

REQUIRED = (
    "目的と対象範囲", "負荷モデル", "試験シナリオ", "合格基準",
    "ボトルネック観測方法", "実施環境", "実施手順と終了条件", "リスクと未確認事項",
)

REQUIRED_TABLES = {
    "目的と対象範囲": ("区分", "機能または経路", "理由"),
    "負荷モデル": ("項目", "値", "根拠"),
    "試験シナリオ": ("シナリオID", "操作", "比率", "前提データ", "測定対象"),
    "合格基準": ("基準ID", "対象", "応答時間", "スループット", "エラー率", "測定区間"),
    "ボトルネック観測方法": ("観測ID", "層", "指標", "収集方法", "収集間隔", "ボトルネック判定の見方"),
    "実施環境": ("項目", "内容", "本番との差異"),
    "実施手順と終了条件": ("手順", "時点", "作業", "担当", "完了の確認"),
    "リスクと未確認事項": ("番号", "種別", "内容", "対応または確認先", "期限", "状態"),
}

METADATA_FIELDS = ("計画名", "対象システム", "対象環境", "試験責任者", "実施予定日", "最終更新日")
DATE_FIELDS = ("実施予定日", "最終更新日")
# 人や役割を書く欄。「なし」に理由が続いても、決まっていないとみなす
OWNER_FIELDS = ("試験責任者", "担当")
LOAD_ITEMS = ("負荷モデルの種類", "想定同時利用者数", "1人あたりの操作間隔", "負荷の立ち上げ時間", "定常負荷時間", "想定データ量")
ENVIRONMENT_ITEMS = ("環境の種類", "構成", "データ", "負荷発生装置", "監視")
# 開放型では、到着率で負荷を決めるため「なし」と書ける項目
OPEN_MODEL_ITEMS = ("想定同時利用者数", "1人あたりの操作間隔")
END_LABELS = ("正常終了", "中断", "再実施", "合格判定")
LABELS = ("目的",) + END_LABELS
REQUIRED_LAYERS = ("アプリケーション", "データベース", "インフラ")
RISK_TYPES = ("リスク", "未確認")
# 決まった値しか書けない列。値の検査で見るため、「未確認」「確認中」を未定とみなさない
ENUM_COLUMNS = ("種別", "状態")
RISK_STATES = ("未対応", "対応中", "確認中", "解決済み", "受容", "なし")

FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")
HEADING = re.compile(r"^(#{1,6})[ \t]+(.*?)[ \t]*#*[ \t]*$")
NUMBERING = re.compile(r"^[0-9]+(?:\.[0-9]+)*[.．、]?[ \t]*")
SEPARATOR_CELL = re.compile(r"^:?-+:?$")
CELL_DELIMITER = re.compile(r"(?<!\\)\|")
QUOTE = re.compile(r"^ {0,3}>[ \t]?")
DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
LIST_ITEM = re.compile(r"^[ \t]*(?:[-*+]|[0-9]+[.)])[ \t]+")

SC_ID = re.compile(r"SC-[0-9]{3}")
PC_ID = re.compile(r"PC-[0-9]{3}")
OB_ID = re.compile(r"OB-[0-9]{3}")

ID_TITLES = {"SC": "試験シナリオ", "PC": "合格基準", "OB": "ボトルネック観測方法"}
# 「NFR-PC-001」のような、ほかの体系の ID の一部には当てない
ID_TOKEN = re.compile(r"(?<![A-Za-z0-9_-])(SC|PC|OB)-([0-9]+)(?![A-Za-z0-9_]|-[A-Za-z0-9])")
# 「SC-001-SC-004」と「SC-001〜004」のような範囲。後ろの ID を読めるように書き直す
ID_JOINED = re.compile(r"((?:SC|PC|OB)-[0-9]+)[ \t]*[-‐‑–—][ \t]*(?=(?:SC|PC|OB)-[0-9])")
ID_SHORT_RANGE = re.compile(
    r"(?<![A-Za-z0-9_-])(SC|PC|OB)(-[0-9]{3})([ \t]*(?:[-‐‑–—~〜/・]|から)[ \t]*)([0-9]{3})"
    r"(?=[ \t]*(?:$|[、。,.()|」/・]|まで|の|が|を|は|と|で|に|も))"
)

# 決まっていないことを示す値。全角の英数字と記号を半角に直し、強調とコードの記号を除いた値に当てる (undecided を参照)。
# observability-check.py と同じ考え方で、語の後の区切りまで見る。「未定義の値の件数」のような語の一部には当たらない
UNDECIDED_SUBJECT = (
    r"(?:(?:(?:担当|判断|判定|確認|責任|通知|連絡|対応|当番|窓口|チーム|役割|方法|内容|詳細|時期|日程|日時|期限|体制"
    r"|条件|基準|根拠|目標|目的|数値|値|人数|環境|構成|監視|データ|差異|手順|合格|中断|再実施)(?:者|先)?){1,3}"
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
OPENING = r"[\s(「【\[]*"
CLOSING = r"[\s)」】\]]*"
BOUNDARY = r"(?=$|[\s。、,.:;()「」【】\[\]])"
DASHES = r"[-‐‑–—―−ー─/?.・]+" + CLOSING + r"(?:$|[。(])"
# 語の後ろか末尾の括弧に「未定」があるときは、前に値があっても決まっていないとみなす。例: 運用チーム (担当者未定)
UNDECIDED_NOTE = rf".*\({UNDECIDED_SUBJECT}{UNDECIDED_WORD}{POLITE}\)[。.]?$"
# 試験責任者と担当。「なし。後日決める」「不明 (確認する)」のように説明が続いても、相手が決まっていないとみなす
NO_OWNER = re.compile(
    rf"{OPENING}(?:{UNDECIDED_SUBJECT}(?:{UNDECIDED_WORD}|{UNSETTLED_WORD}|{NONE_WORD}){POLITE}{BOUNDARY}|{DASHES})"
    rf"|.*\({UNDECIDED_SUBJECT}{UNSETTLED_WORD}{POLITE}\)[。.]?$|{UNDECIDED_NOTE}",
    re.IGNORECASE,
)
# ほかの欄。「なし (台数もサイズも同じ)」のように理由を添えた「なし」と、「未確定の注文」のように
# 状態の名前として使った語は、決まった値とみなす
NO_VALUE = re.compile(
    rf"{OPENING}(?:{UNDECIDED_SUBJECT}(?:{UNDECIDED_WORD}{POLITE}{BOUNDARY}"
    rf"|{UNSETTLED_WORD}{POLITE}{CLOSING}(?:\([^()]*\)?)?{CLOSING}(?:$|[。、,.:;])"
    rf"|{NONE_WORD}{POLITE}{CLOSING}[。.]?{CLOSING}$)|{DASHES})|{UNDECIDED_NOTE}",
    re.IGNORECASE,
)
# リスクの内容。「担当者が未定」は、未確認事項の正しい内容なので、語だけの値を未定とみなす
NO_CONTENT = re.compile(
    rf"{OPENING}(?:(?:{UNDECIDED_WORD}|{UNSETTLED_WORD}){POLITE}{CLOSING}(?:\([^()]*\))?[。.]?{CLOSING}$|{DASHES})",
    re.IGNORECASE,
)
UNSETTLED_WITH_NOTE = re.compile(rf"{UNSETTLED_WORD}{POLITE}[ \t]*\(([^()]*)\)$", re.IGNORECASE)
NONE_ONLY = re.compile(r"(?:該当|特に)?[ \t]*(?:なし|無し)(?:です)?[。.]?$")
NONE_WITH_NOTE = re.compile(rf"{NONE_WORD}[ \t]*\(([^()]*)\)[。.]?$", re.IGNORECASE)
NONE_SECTION = re.compile(
    r"(?:(?:リスク|未確認(?:の)?事項|該当(?:する)?(?:事項|項目)?|現時点|特)(?:と|・|、|や|は|も|に|で|:|[ \t])*)*"
    r"(?:なし|無し|ない|ありません)(?:です)?(?:。.*)?$"
)
MARKUP = re.compile(r"[*`_~]")

# 未記入の印とみなす <...> の判定に使う文字の範囲。runbook-check.py と同じ判定にそろえる。
# 性能の比較式で使う英字の単位 (<0.5s、<50rps) は、この検査だけで加える
JAPANESE = "\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff々〆"
HTML_TAGS = (
    "a|abbr|b|blockquote|br|caption|cite|code|dd|del|details|div|dl|dt|em|figcaption|figure"
    "|h[1-6]|hr|i|img|ins|kbd|li|mark|ol|p|picture|pre|q|s|samp|section|small|span|strong"
    "|sub|summary|sup|table|tbody|td|th|thead|tr|u|ul|var|wbr"
)
NUMBER_WITH_UNIT = (
    r"[0-9]+(?:\.[0-9]+)?[ \t]?(?:%|％|秒|分|時間|件|ms|ミリ秒|台|回|日"
    r"|(?:s|sec|min|h|[rtq]ps|[rtq]pm|req|msg|VUs?|users?|[KMGT]i?B)(?![A-Za-z]))"
)
NOT_IN_PLACEHOLDER = r"<>\n=/$&\"'`|\\"
PLACEHOLDER = re.compile(
    r"(?<![A-Za-z])(?:TODO|TBD|FIXME|XXX)(?![A-Za-z])"
    r"|未記入|要記入|○○|〇〇|●●|××"
    r"|\{\{[^{}]*\}\}"
    rf"|(?<![A-Za-z0-9<])<(?!(?i:{HTML_TAGS})>)"
    r"(?:[a-z][a-z0-9]*(?:[_-][a-z0-9]+)*|[A-Za-z][A-Za-z0-9]*(?:[_-][A-Za-z0-9]+)+)>"
    rf"|(?<!<)<(?!{NUMBER_WITH_UNIT})(?=[^{NOT_IN_PLACEHOLDER}]*[{JAPANESE}])"
    rf"[^\s!\-{NOT_IN_PLACEHOLDER}][^{NOT_IN_PLACEHOLDER}]{{0,58}}(?<![\s\-])>"
    r"|＜[^\s＜＞、。,]{1,30}＞"
)

NUMBER = r"[0-9][0-9,]*(?:\.[0-9]+)?"
NUMBER_START = r"(?<![A-Za-z0-9_.])(?<![0-9],)"
COUNT = rf"{NUMBER_START}(?P<n>{NUMBER})(?:[ \t]*[十百千万億兆]+|[ \t]?[kM])?[ \t]*(?:の[ \t]*)?"
RATIO = re.compile(rf"^({NUMBER})[ \t]*%$")


def units(japanese, english):
    """単位の式。英字の単位は、語の途中で終わらないようにする。"""
    return rf"(?:{japanese}|(?:{english})(?![A-Za-z0-9_]))"


def quantity(*patterns):
    return tuple(re.compile(pattern, re.IGNORECASE) for pattern in patterns)


TIME_SECONDS = (
    (r"マイクロ秒|(?:[uμ]s)(?![A-Za-z_])", Decimal("0.000001")),
    (r"ミリ秒|(?:ms|msecs?|milliseconds?)(?![A-Za-z_])", Decimal("0.001")),
    (r"秒間?|(?:s|secs?|seconds?)(?![A-Za-z_])", Decimal(1)),
    (r"分間?|(?:m|mins?|minutes?)(?![A-Za-z_])", Decimal(60)),
    (r"時間|(?:h|hrs?|hours?)(?![A-Za-z_])", Decimal(3600)),
    (r"(?:営業)?日間?|(?:d|days?)(?![A-Za-z_])", Decimal(86400)),
    (r"週間?|weeks?(?![A-Za-z_])", Decimal(604800)),
    (r"(?:か|ヶ|ヵ|カ|ケ)月間?", Decimal(2592000)),
)
TIME_UNIT = "(?:" + "|".join(pattern for pattern, _ in TIME_SECONDS) + ")"
ONE_DURATION = re.compile(rf"({NUMBER})[ \t]*({TIME_UNIT})", re.IGNORECASE)
# 「1 時間 30 分」「1h30m」は1つの長さとして読む
DURATION = re.compile(
    rf"{NUMBER_START}{NUMBER}[ \t]*{TIME_UNIT}(?:[ \t]*{NUMBER}[ \t]*{TIME_UNIT})*", re.IGNORECASE)

PERCENTILE_MARK = r"[ \t]*(?:ile|tile|タイル|点)"
PERCENT = quantity(rf"{NUMBER_START}(?P<n>{NUMBER})[ \t]*(?:%(?!{PERCENTILE_MARK})|パーセント)")
USER_UNITS = units(
    r"(?:同時|仮想)?(?:人|名|ユーザー?|利用者|アカウント|セッション|接続|コネクション|クライアント|スレッド)",
    r"(?:(?:concurrent|virtual|active)[ \t]+){0,2}(?:users?|sessions?|connections?|clients?|threads?|accounts?)|VUs?|v-?users?",
)
OTHER_UNIT = r"(?![0-9.,]*[ \t]*(?:%|/|秒|分|時|日|ミリ秒|ms|rps|tps|件))"
USERS = quantity(
    rf"{COUNT}{USER_UNITS}(?![ \t]*/)",
    r"(?:同時(?:接続|利用者?|ユーザー?|セッション|実行|アクセス|ログイン)?数?|仮想(?:ユーザー?|利用者)数?"
    r"|(?:ユーザー?|利用者|セッション|接続|スレッド)数|(?<![A-Za-z0-9_])VUs?)"
    rf"(?:[ \t]|は|が|を|:|=|約|最大)*(?P<n>{NUMBER}){OTHER_UNIT}",
)
RATE_NOUNS = units(
    r"リクエスト|要求|トランザクション|件|メッセージ|イベント|操作|クエリ|注文|予約|ジョブ|コール|ページ|回|レコード|行|人|セッション",
    r"requests?|reqs?|transactions?|txs?|messages?|msgs?|events?|ops|operations?|quer(?:y|ies)|jobs?|calls?|pages?|pv|hits?|records?|rows?",
)
PER_TIME = units(r"秒|分|時間?|日", r"s|secs?|seconds?|m|mins?|minutes?|h|hrs?|hours?|d|days?")
THROUGHPUT = quantity(
    rf"{COUNT}(?:[ \t]?[^\s0-9/、。,()<>=|]{{1,20}}){{0,3}}?[ \t]*(?:/|毎|(?<![A-Za-z])per[ \t])[ \t]*(?:1[ \t]*)?{PER_TIME}",
    rf"{COUNT}(?:[a-z]?ps|[rtq]p[mh]|iops|[kMG]bps)(?![A-Za-z0-9_])",
    r"(?:毎[ \t]*(?:秒|分|時間?)|(?<![0-9.])1[ \t]*(?:秒|分|時間|日)(?=[ \t]*[0-9])|(?:1[ \t]*)?(?:秒|分|時間?|日)(?:間[ \t]*に?|[ \t]*(?:あたり|当たり|当り|につき)))"
    r"(?:[ \t]|に|で|は|:|約|平均|最低|最大|少なくとも|でも|[<>]=?|[≥≧≤≦])*"
    rf"(?P<n>{NUMBER})(?:[ \t]*[千万億]+)?{OTHER_UNIT.replace('|件', '')}[ \t]*(?:{RATE_NOUNS})?",
)
DATA_UNITS = units(
    r"件|個|レコード|行|人|名|アカウント|点|品目|品種|種|ファイル|枚|冊|通|ドキュメント|文書|オブジェクト|メッセージ|キー|社|店舗|テーブル|バイト",
    r"[kMGTP]i?B|bytes?|records?|rows?|files?|documents?|docs?|objects?|messages?|keys?|items?|users?|SKUs?",
)
DATA_VOLUME = quantity(rf"{COUNT}{DATA_UNITS}")
CONFIG_UNITS = units(
    r"台|式|個|つ|基|ノード|インスタンス|タスク|コンテナー?|ポッド|レプリカ|ワーカー|プロセス|スレッド|シャード|クラスター?|ユニット|コア|並列",
    r"nodes?|instances?|tasks?|containers?|pods?|replicas?|workers?|process(?:es)?|threads?|shards?|clusters?|units?|VMs?|v?CPUs?|cores?|ACUs?|[RW]CUs?|DTUs?",
)
CONFIG = quantity(
    rf"{COUNT}{CONFIG_UNITS}",
    rf"(?:[×✕*]|(?<![A-Za-z0-9])x)[ \t]*(?P<n>{NUMBER})(?![A-Za-z0-9_])",  # c6i.xlarge × 3
    rf"{NUMBER_START}(?P<n>{NUMBER})[ \t]*(?:[×✕*]|x(?![A-Za-z0-9]))[ \t]*[A-Za-z]",  # 3 × c6i.xlarge
    rf"同時実行数?[ \t]*(?P<n>{NUMBER})",
)
ERROR_COUNT = quantity(rf"{COUNT}{units('件|回|個', 'errors?|failures?')}")
OTHER_COUNT = quantity(rf"{COUNT}{units('回|倍|本|リクエスト|トランザクション|エラー|ページ', 'times|errors?|requests?|msgs?')}")
MEASURES = PERCENT + THROUGHPUT + USERS + DATA_VOLUME + CONFIG + OTHER_COUNT

STATISTIC = re.compile(
    r"平均|中央値|最大|最長|(?<![A-Za-z])(?:avg|average|mean|median|max|percentile)(?![A-Za-z])"
    rf"|{NUMBER_START}{NUMBER}[ \t]*(?:パーセンタイル|%{PERCENTILE_MARK}|th(?![A-Za-z]))|パーセンタイル[ \t]*{NUMBER}"
    rf"|(?<![A-Za-z0-9_])p[ \t]?\(?{NUMBER}(?![A-Za-z0-9_])"
    rf"|{NUMBER_START}{NUMBER}[ \t]*(?:%|パーセント)[ \t]*(?:以上[ \t]*)?の[^、。0-9]{{1,12}}(?:が|は|で)"
    r"|(?:すべて|全て)の[^、。0-9]{1,12}(?:が|は|で)|全(?:リクエスト|要求|件|操作|応答)",
    re.IGNORECASE,
)

# 合格の向き。「2 秒を超えない」は上限、「50 件/秒を下回らない」は下限
UPPER, LOWER = "上限", "下限"
NEGATED = r"(?:ない|ず|なければ|ません)"
AFTER_UPPER = (
    rf"以下|以内|未満|まで(?!に)|(?:を[ \t]*)?(?:超え{NEGATED}|上回ら{NEGATED})|以上(?:に(?:は)?なら|かから){NEGATED}"
    rf"|(?:を[ \t]*)?下回(?!ら)|より(?:も)?(?:短|速|早|小さ|少な|低)"
)
AFTER_LOWER = (
    rf"以上|(?:を[ \t]*)?(?:超(?!え{NEGATED})|上回(?!ら))|(?:を[ \t]*)?下回ら{NEGATED}|より(?:も)?(?:長|遅|大き|多|高)"
)
BEFORE_UPPER = r"<=?|[≤≦⩽]|上限"
BEFORE_LOWER = r"(?<![-=])>=?|[≥≧⩾]|下限|最低|少なくとも"
DIRECTION_AFTER = re.compile(rf"[ \t(]*(?:(?P<upper>{AFTER_UPPER})|(?P<lower>{AFTER_LOWER}))")
DIRECTION_BEFORE = re.compile(
    rf"(?:(?P<upper>{BEFORE_UPPER})|(?P<lower>{BEFORE_LOWER}))(?:[ \t]|でも|は|を|:|約)*$")
DIRECTION_ANYWHERE = re.compile(
    rf"(?P<upper>{AFTER_UPPER}|{BEFORE_UPPER})|(?P<lower>{AFTER_LOWER}|{BEFORE_LOWER})")
# 「2 秒以上の要求は」「1% 以上なら中断」のような、合格の条件ではない言い方
NOT_CRITERION = re.compile(r"[ \t]*(?:の|は|が|で|なら|に(?:な|達)|と(?:な|き)|し?た(?:ら|場合)|場合|とき|時)")
BELOW_ZERO = re.compile(r"(?<![0-9.,])0(?:\.0+)?[ \t]*(?:%|件|回)[ \t]*(?:未満|を?下回)|<[ \t]*0(?:\.0+)?[ \t]*(?:%|件|回)")

# 中断の条件とみなさない時間。「5 分後に止める」「10 分以内に止める」「3 分ほど様子を見る」
NOT_THRESHOLD_TIME = re.compile(
    r"[ \t]*(?:(?:後|前|ごと|毎|間隔|おき)|(?:ほど|程度|間)?[ \t]*様子|以内(?:に|で)[^、。]{0,8}(?:止|中断|中止|停止|判断|連絡|報告))")
STOP_TRIGGER = re.compile(
    r"以上|以下|以内|未満|超|下回|上回|続|継続|連続|達し|到達|停止|発生|なら|場合|とき|時点|たら|れば|落ち|失敗|切れ|になっ")
# 観測方法の表と合格基準の表に書いた閾値を、ID で指す条件
STOP_BY_ID = re.compile(r"(?:OB|PC)-[0-9]{3}[^。]{0,40}(?:超|下回|上回|満たさ|満たせ|外れ|達し|閾値|しきい値)")
CONTINUES = re.compile(r"[ \t]*(?:以上|超|を超えて)?[ \t]*(?:にわた|継続|持続|連続|続)")
# 測定区間のうち、区間の長さではない時間。「5 分ごとに集計」「最初の 5 分を除く」
NOT_WINDOW_LENGTH = re.compile(r"[ \t]*(?:ごと|毎|間隔|おき|平均|単位|刻み|(?:を|は)?[ \t]*(?:除|含めない))")
CALENDAR = re.compile(
    r"[0-9]{4}[-/][0-9]{1,2}[-/][0-9]{1,2}|(?:[0-9]{4}[ \t]*年[ \t]*)?[0-9]{1,2}[ \t]*月[ \t]*[0-9]{1,2}[ \t]*日"
    r"|(?<![0-9])[0-9]{1,2}[ \t]*時(?!間)(?:[ \t]*[0-9]{1,2}[ \t]*分)?"
)


def strip_number(title):
    return NUMBERING.sub("", title).strip()


def cells(row):
    """表の行をセルの一覧にする。`\\|` は列の区切りでなく、セルの中の | として扱う。"""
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


def joined(values):
    return "、".join(f"「{value}」" for value in values)


def normalized(value):
    """全角の英数字と記号、HTML の文字参照、強調とコードの記号の違いをなくす。"""
    text = re.sub(r"(?i)<br[ \t]*/?>", "、", html.unescape(value))
    text = unicodedata.normalize("NFKC", text).replace("**", "").replace("`", "")
    return re.sub(r"[ \t]+", " ", text).strip()


def measured(value):
    """数量を読むための文。日付と時刻と ID の数字は、数量と間違えないように除く。"""
    return ID_TOKEN.sub(" ", CALENDAR.sub(" ", normalized(value)))


def without_notes(text):
    return re.sub(r"\([^()]*\)", " ", text)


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
    """リスクの対応か確認先が決まっていないか。「確認中。事業責任者へ確認する」のように相手があれば決まっている。"""
    if undecided(value, re.compile(UNDECIDED_NOTE)):
        return True
    parts = [part for part in re.split(r"[。、,:;]", unicodedata.normalize("NFKC", value)) if part.strip()]
    for part in parts:
        note = UNSETTLED_WITH_NOTE.match(MARKUP.sub("", part).strip())
        if not undecided(part) or (note and not undecided(note.group(1))):
            return False
    return bool(parts)


def is_none(value):
    return NONE_ONLY.match(normalized(value)) is not None


def amounts(patterns, text):
    """数量を [(始まり, 終わり, 数値)] で返す。"""
    return [(m.start(), m.end(), Decimal(m.group("n").replace(",", "")))
            for pattern in patterns for m in pattern.finditer(text)]


def durations(text):
    """時間の長さを [(始まり, 終わり, 秒)] で返す。"""
    result = []
    for m in DURATION.finditer(text):
        total = Decimal(0)
        for number, unit in ONE_DURATION.findall(m.group(0)):
            factor = next(f for pattern, f in TIME_SECONDS if re.fullmatch(pattern, unit, re.IGNORECASE))
            total += Decimal(number.replace(",", "")) * factor
        result.append((m.start(), m.end(), total))
    return result


def directions(text, found):
    """数量ごとの合格の向きを [(向き, 向きの語の後の文)] で返す。数量に付かない向きは、ほかに無いときだけ使う。"""
    result = []
    for start, end, _ in found:
        after = DIRECTION_AFTER.match(text, end)
        before = DIRECTION_BEFORE.search(text[:start])
        inside = DIRECTION_ANYWHERE.search(text[start:end])  # 50 件以上/秒
        m = after or before or inside
        if m:
            result.append((UPPER if m.group("upper") else LOWER, text[after.end():] if after else ""))
    if not result:
        m = DIRECTION_ANYWHERE.search(text)
        if m:
            result.append((UPPER if m.group("upper") else LOWER, text[m.end():]))
    return result


def has_stop_condition(value):
    """止める条件に、数値と単位、または閾値を書いた行の ID があるか。"""
    if STOP_BY_ID.search(normalized(value)):
        return True
    text = measured(value)
    if re.search(r"過?半数", text):
        return True
    found = amounts(MEASURES, text) + [
        d for d in durations(text) if not NOT_THRESHOLD_TIME.match(text, d[1])]
    for start, end, _ in found:
        clause = re.split(r"[。\n]", text[end:], maxsplit=1)[0][:25]
        if DIRECTION_BEFORE.search(text[:start]) or STOP_TRIGGER.search(clause):
            return True
    return False


def window_length(value):
    """測定区間の長さ (秒)。1つに決められない書き方なら None を返す。"""
    text = without_notes(measured(value))
    found = durations(text)
    if len(found) == 2:
        between = text[found[0][1]:found[1][0]]
        if re.fullmatch(r"[ \t]*後?[ \t]*(?:から|~|〜|-|–|—)[ \t]*(?:T\+|開始)?[ \t]*", between):
            return found[1][2] - found[0][2]
    found = [d for d in found if not NOT_WINDOW_LENGTH.match(text, d[1])]
    if len(found) != 1 or re.search(r"後|経過|T\+|[×✕*]|[0-9][ \t]*回", text):
        return None
    return found[0][2]


def as_dict(header, values):
    return dict(zip(header, values + [""] * (len(header) - len(values))))


def decimal_text(value):
    """Decimal を 95 や 99.5 の読みやすい表記にする。"""
    return format(value.normalize(), "f")


class PerformanceTestPlan:
    def __init__(self, path):
        with open(path, encoding="utf-8") as f:
            self.lines = f.read().split("\n")
        self.in_code = []
        self.headings = []  # (行の添字, 階層, 番号を除いた題)
        self.problems = []  # (行の添字か None, 文言)
        self.defined = {}  # {ID の接頭辞: 表に書いた ID の集合}
        self.id_cells = set()  # ID を定義した行の添字
        self._scan()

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

    def tables(self, start, end):
        """章の中の表を [(最初の行の添字, 見出しのセル, [(行の添字, セル)])] で返す。"""
        groups = []
        rows = []
        for i in range(start + 1, end):
            s = self.lines[i].strip()
            if not self.in_code[i] and s.startswith("|"):
                rows.append((i, cells(s)))
                continue
            if rows:
                groups.append(rows)
                rows = []
        if rows:
            groups.append(rows)

        result = []
        for rows in groups:
            header_line, header = rows[0]
            body = rows[1:]
            if body and all(SEPARATOR_CELL.match(c) for c in body[0][1]):
                body = body[1:]
            result.append((header_line, header, body))
        return result

    def has_content(self, start, end):
        """章に、見出しと引用の説明文と空行以外の中身があるか。"""
        for i in range(start + 1, end):
            s = self.lines[i].strip()
            if not s or HEADING.match(s) or QUOTE.match(self.lines[i]):
                continue
            return True
        return False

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

    def check_metadata(self):
        first_section = len(self.lines)
        for i, level, _ in self.headings:
            if level == 2:
                first_section = i
                break
        tables = self.tables(-1, first_section)
        if not tables:
            self.ng(None, "先頭に試験の前提の表がありません。計画名、対象システム、対象環境、試験責任者、実施予定日、最終更新日を書く")
            return
        table_line = tables[0][0]
        # 改訂履歴などの補助の表があってもよい。「項目」と「内容」の表が2つ以上あれば、つないで見る
        body = [(i, as_dict(header, values)) for _, header, rows in tables
                if {"項目", "内容"} <= set(header) for i, values in rows]
        if not any({"項目", "内容"} <= set(header) for _, header, _ in tables):
            self.ng(table_line, "試験の前提の表は「項目」と「内容」の列で書く")
            return
        fields = {}
        for i, row in body:
            key, value = row["項目"], row["内容"]
            if key in fields:
                self.ng(i, f"試験の前提の表に項目「{key}」が2回あります")
            fields[key] = (i, value)
        for name in METADATA_FIELDS:
            if name not in fields:
                self.ng(table_line, f"試験の前提の表に「{name}」がありません")
                continue
            i, value = fields[name]
            if not value.strip():
                self.ng(i, f"試験の前提の表の「{name}」が空です")
            elif name not in DATE_FIELDS and undecided(value, NO_OWNER if name in OWNER_FIELDS else NO_VALUE):
                self.ng(i, f"試験の前提の表の「{name}」が未設定です (「{value.strip()}」)")
        dates = {}
        for name in DATE_FIELDS:
            if name in fields:
                i, value = fields[name]
                if valid_date(value.strip()):
                    dates[name] = value.strip()
                elif value.strip() and not PLACEHOLDER.search(value):
                    self.ng(i, f"{name}「{value}」が 2026-07-10 の形式 (YYYY-MM-DD) の実在する日付ではありません")
        if len(dates) == 2 and dates["最終更新日"] > dates["実施予定日"]:
            self.ng(fields["最終更新日"][0],
                    f"最終更新日「{dates['最終更新日']}」が実施予定日「{dates['実施予定日']}」より後です。"
                    "計画は実施前に確定し、延期や再実施のときは実施予定日も直す")

    def check_required_table(self, title, start, end):
        """必須の列と空欄と未定の値を見る。必須の列がそろう表の行を、書いた順につないで返す。

        「参照系」と「更新系」のように表を分けてあっても、1つの表として扱う。
        行は、行の添字 (_line) と表の中の行番号 (_number) を含む辞書で返し、行が無ければ None を返す。
        """
        required = REQUIRED_TABLES[title]
        tables = self.tables(start, end)
        complete = [table for table in tables if set(required) <= set(table[1])]
        self.check_auxiliary_tables(title, [table for table in tables if table not in complete])
        if title == "リスクと未確認事項" and self.no_risk(start, end, tables, complete):
            return None
        if not complete:
            if not tables:
                self.ng(start, f"章「{title}」に{joined(required)}の列を持つ表がありません")
                return None
            # 補助の表があってもよい。必須の列が最も多い表で、不足する列を出す
            best = max(tables, key=lambda table: sum(column in table[1] for column in required))
            missing = [column for column in required if column not in best[1]]
            self.ng(best[0], f"章「{title}」の表に必須の列{joined(missing)}がありません")
            return None
        rows = []
        for table_line, header, body in complete:
            if not body:
                self.ng(start if len(complete) == 1 else table_line, f"{title}の表に行がありません")
            for number, (i, values) in enumerate(body, start=1):
                row = as_dict(header, values)
                row["_line"] = i
                row["_number"] = number
                rows.append(row)
        open_model = title == "負荷モデル" and self.is_open_model(rows)
        for row in rows:
            self.check_cells(title, row, required, open_model)
        return rows or None

    def check_cells(self, title, row, required, open_model):
        """1行の空欄と未定の値を見る。未定の値は空にして、単位や形式の違反を重ねて出さない。"""
        none_row = title == "リスクと未確認事項" and self.is_none_row(row)
        for column in required:
            value = row[column]
            if none_row and (not value or is_none(value) or undecided(value, re.compile(DASHES))):
                row[column] = ""
                continue
            if not value.strip():
                self.ng(row["_line"], f"{title}の表の{row['_number']}行目で「{column}」が空です")
            elif column not in ENUM_COLUMNS and self.is_undecided_cell(title, column, row, open_model):
                self.ng(row["_line"], f"{title}の表の{row['_number']}行目で「{column}」が未設定です (「{value}」)")
                row[column] = ""

    def is_undecided_cell(self, title, column, row, open_model):
        value = row[column]
        if is_none(value) and (
            (title == "目的と対象範囲" and row["区分"] == "対象外" and column == "機能または経路")
            or (title == "試験シナリオ" and column == "前提データ")
            or (open_model and column == "値" and row["項目"] in OPEN_MODEL_ITEMS)
            or (title == "リスクと未確認事項" and (
                (column == "対応または確認先" and row["状態"] in ("受容", "なし"))
                or (column == "期限" and row["状態"] in ("受容", "解決済み", "なし"))))
        ):
            return False
        if title == "リスクと未確認事項" and column == "内容":
            return undecided(value, NO_CONTENT)
        if title == "リスクと未確認事項" and column == "対応または確認先":
            return undecided_action(value)
        return undecided(value, NO_OWNER if column in OWNER_FIELDS else NO_VALUE)

    def check_auxiliary_tables(self, title, tables):
        """必須の列がそろわない補助の表でも、担当の列の未定は見る。見出しの無い表は、続きの行の書き誤りとして出す。"""
        for line, header, body in tables:
            second = self.lines[line + 1].strip() if line + 1 < len(self.lines) else ""
            if not (second.startswith("|") and all(SEPARATOR_CELL.match(c) for c in cells(second))):
                self.ng(line, f"章「{title}」の表に、見出しの行と区切りの行 (|---|) がありません。"
                              "表の途中の空行を消すか、分けた表にも見出しを書く")
                continue
            if "担当" not in header:
                continue
            for i, values in body:
                value = as_dict(header, values)["担当"]
                if undecided(value, NO_OWNER):
                    self.ng(i, f"{title}の補助の表の「担当」が未設定です (「{value}」)")

    def no_risk(self, start, end, tables, complete):
        """リスクも未確認事項も無いことを、表の代わりか空の表の下に「なし」と書いてあるか。"""
        if len(tables) != len(complete) or any(body for _, _, body in complete):
            return False
        for i in range(start + 1, end):
            s = self.lines[i].strip()
            if self.in_code[i] or not s or s.startswith("|") or HEADING.match(s) or QUOTE.match(self.lines[i]):
                continue
            return NONE_SECTION.match(normalized(LIST_ITEM.sub("", self.lines[i]))) is not None
        return False

    @staticmethod
    def is_none_row(row):
        content = row["内容"]
        return is_none(content) or (
            is_none(row["番号"]) and (not content or undecided(content, re.compile(DASHES))))

    @staticmethod
    def is_open_model(rows):
        for row in rows:
            if row["項目"].strip() == "負荷モデルの種類":
                value = row["値"]
                return "開放型" in value and "混合" not in value and not value.strip().startswith("閉鎖型")
        return False

    def label_content(self, start, end, label):
        """見出し語の行の添字と中身を返す。中身は、同じ行と、続く行と箇条書きをつないだもの。"""
        def label_line(i, names):
            pattern = "|".join(map(re.escape, names))
            return re.match(rf"^[ \t]*(?:[-*+][ \t]+)?[*_]{{0,2}}(?:{pattern})[*_]{{0,2}}[ \t]*[:：][*_]{{0,2}}[ \t]*(.*)$",
                            self.lines[i])

        for i in range(start + 1, end):
            m = None if self.in_code[i] else label_line(i, (label,))
            if not m:
                continue
            parts = [m.group(1).strip()]
            blank = False
            for j in range(i + 1, end):
                line = self.lines[j]
                if not line.strip():
                    blank = True
                    continue
                item = LIST_ITEM.match(line)
                if (self.in_code[j] or line.strip().startswith("|") or HEADING.match(line) or QUOTE.match(line)
                        or label_line(j, LABELS) or (not item and (blank or not any(parts)))):
                    break
                parts.append(LIST_ITEM.sub("", line).strip())
                blank = False
            return i, "\n".join(part for part in parts if part)
        return None, ""

    def check_label(self, title, start, end, label):
        line, content = self.label_content(start, end, label)
        if line is None:
            self.ng(start, f"章「{title}」に「{label}:」の行がありません")
        elif not content:
            self.ng(line, f"「{label}」の中身がありません。同じ行か、次の箇条書きに書く")
        elif all(undecided(part) for part in content.split("\n")):
            self.ng(line, f"「{label}」が未設定です (「{content.splitlines()[0]}」)")
        elif PLACEHOLDER.search(content):
            pass
        elif label == "正常終了" and not durations(measured(content)):
            self.ng(line, "「正常終了」に数値と時間の単位 (例: 60 分) がありません")
        elif label == "中断" and not has_stop_condition(content):
            self.ng(line, "「中断」に止める条件の数値と単位 (例: エラー率が 5% を超える状態が 5 分続いた場合) がありません")

    def row_map(self, rows, key_column, table_name):
        result = {}
        for row in rows:
            key = row.get(key_column, "").strip()
            if not key:
                continue
            if key in result:
                self.ng(row["_line"], f"{table_name}に項目「{key}」が2回あります")
            result[key] = row
        return result

    def check_scope(self, rows, start):
        kinds = [row.get("区分", "").strip() for row in rows]
        if "対象" not in kinds:
            self.ng(start, "目的と対象範囲の表に区分「対象」の行がありません")
        if "対象外" not in kinds:
            self.ng(start, "目的と対象範囲の表に区分「対象外」の行がありません")

    def check_load_model(self, rows):
        items = self.row_map(rows, "項目", "負荷モデルの表")
        first_line = rows[0]["_line"] if rows else None
        for name in LOAD_ITEMS:
            if name not in items:
                self.ng(first_line, f"負荷モデルの表に「{name}」がありません")
        if "負荷モデルの種類" in items:
            row = items["負荷モデルの種類"]
            value = row["値"].strip()
            if value and not any(kind in value for kind in ("閉鎖型", "開放型", "混合")):
                self.ng(row["_line"], f"負荷モデル「負荷モデルの種類」の値「{value}」が「閉鎖型」、「開放型」、「混合」のどれでもありません")
        if self.is_open_model(rows):
            rates = [amount for row in rows for column in ("値", "根拠")
                     for amount in amounts(THROUGHPUT, measured(row[column]))]
            if not any(value > 0 for _, _, value in rates) and "負荷モデルの種類" in items:
                self.ng(items["負荷モデルの種類"]["_line"],
                        "開放型の負荷モデルに到着率の数値と単位 (例: 到着率 50 リクエスト/秒) がありません。「想定同時利用者数」の値か「到着率」の行に書く")
            for name in OPEN_MODEL_ITEMS:
                # 「なし (到着率で制御)」か到着率そのものなら、人数と間隔の数値は求めない
                if name in items:
                    text = normalized(items[name]["値"])
                    if re.match(r"(?:該当)?(?:なし|無し)|対象外|不要|N/?A|(?:設定|指定)しない", text) or (
                            "到着" in text or amounts(THROUGHPUT, text)):
                        del items[name]
        self.check_amounts(items, "値", "負荷モデル", "の値", (
            ("想定同時利用者数", USERS, "人数の数値と単位 (例: 600 人)", True),
            ("1人あたりの操作間隔", None, "数値と時間の単位 (例: 平均 12 秒)", False),
            ("負荷の立ち上げ時間", None, "数値と時間の単位 (例: 10 分)", False),
            ("定常負荷時間", None, "数値と時間の単位 (例: 60 分)", True),
            ("想定データ量", DATA_VOLUME, "数値とデータ量の単位 (例: 商品 200000 件、50 GB)", False),
        ))

    def check_amounts(self, items, column, table_name, particle, rules):
        """項目ごとに、数値と単位があるかと、0 でないかを見る。数量の式が None なら時間として読む。"""
        for name, patterns, example, positive in rules:
            if name not in items:
                continue
            row = items[name]
            value = row[column].strip()
            if not value or PLACEHOLDER.search(value):
                continue
            text = measured(value)
            found = durations(text) if patterns is None else amounts(patterns, text)
            if not found:
                self.ng(row["_line"], f"{table_name}「{name}」{particle}「{value}」に{example} がありません")
            elif positive and all(amount == 0 for _, _, amount in found):
                self.ng(row["_line"], f"{table_name}「{name}」{particle}「{value}」が 0 です。0 より大きい値を書く")

    def check_ids(self, rows, column, pattern, label):
        seen = {}
        self.defined[label[:2]] = seen
        for row in rows:
            self.id_cells.add(row["_line"])
            value = row.get(column, "").strip()
            if not value:
                continue
            if not pattern.fullmatch(value):
                self.ng(row["_line"], f"{column}「{value}」が {label} の形式ではありません")
            elif value in seen:
                self.ng(row["_line"], f"{column}「{value}」が重複しています (最初は{seen[value] + 1}行目)")
            else:
                seen[value] = row["_line"]

    def check_scenarios(self, rows):
        self.check_ids(rows, "シナリオID", SC_ID, "SC-001")
        if len(rows) < 2:
            line = rows[0]["_line"] if rows else None
            self.ng(line, "試験シナリオの表には2行以上のシナリオを書く")
        total = Decimal("0")
        for row in rows:
            scenario = row.get("シナリオID", "").strip() or f"{row['_number']}行目"
            value = row.get("比率", "").strip()
            m = RATIO.fullmatch(normalized(value)) if value else None
            if not m:
                if value:
                    self.ng(row["_line"], f"シナリオ「{scenario}」の比率「{value}」に百分率 (例: 45%) がありません")
                continue
            try:
                ratio = Decimal(m.group(1).replace(",", ""))
            except InvalidOperation:
                self.ng(row["_line"], f"シナリオ「{scenario}」の比率「{value}」が数値ではありません")
                continue
            if ratio <= 0 or ratio > 100:
                self.ng(row["_line"], f"シナリオ「{scenario}」の比率「{value}」が 0% より大きく 100% 以下の値ではありません")
            total += ratio
        if abs(total - Decimal("100")) > Decimal("0.01"):
            self.ng(rows[0]["_line"] if rows else None,
                    f"シナリオ比率の合計が {decimal_text(total)}% です。100% になるように各シナリオの比率を見直す")

    def check_criteria(self, rows, steady):
        self.check_ids(rows, "基準ID", PC_ID, "PC-001")
        if not any("全体" in row.get("対象", "") for row in rows):
            self.ng(rows[0]["_line"] if rows else None, "合格基準の表に対象「全体」の行がありません")
        for row in rows:
            criteria = row.get("基準ID", "").strip() or f"{row['_number']}行目"
            self.check_response(row, criteria)
            self.check_throughput(row, criteria)
            self.check_error_rate(row, criteria)
            window = row.get("測定区間", "").strip()
            if window and not PLACEHOLDER.search(window):
                found = durations(measured(window))
                length = window_length(window)
                if not found:
                    self.ng(row["_line"], f"合格基準「{criteria}」の測定区間「{window}」に数値と時間の単位 (例: 中央 50 分) がありません")
                elif all(amount == 0 for _, _, amount in found):
                    self.ng(row["_line"], f"合格基準「{criteria}」の測定区間「{window}」が 0 です。0 より大きい値を書く")
                elif steady and length is not None and length > steady:
                    self.ng(row["_line"], f"合格基準「{criteria}」の測定区間「{window}」が、負荷モデルの定常負荷時間より長くなっています")

    def check_direction(self, row, name, value, text, found, expected, allow_range=False):
        """合格の向きがあるか、逆でないかを見る。"""
        outside = without_notes(text)
        outside_found = found(outside)
        if outside_found:
            text = outside
        pairs = directions(text, outside_found or found(text))
        right = any(direction == expected for direction, _ in pairs)
        wrong = [rest for direction, rest in pairs if direction != expected]
        if not pairs:
            self.ng(row["_line"], f"{name}「{value}」に合格の向き (以上、以下、以内、未満など) がありません")
        elif wrong and (not right or (not allow_range and any(not NOT_CRITERION.match(rest) for rest in wrong))):
            example = "以下、以内、未満など" if expected == UPPER else "以上など"
            self.ng(row["_line"], f"{name}「{value}」の合格の向きが逆です。{expected}になる向き ({example}) で書く")

    def check_response(self, row, criteria):
        value = row["応答時間"].strip()
        if not value or PLACEHOLDER.search(value):
            return
        name = f"合格基準「{criteria}」の応答時間"
        text = measured(value)
        found = durations(text)
        if not found:
            self.ng(row["_line"], f"{name}「{value}」に数値と時間の単位 (例: 95 パーセンタイルで 2 秒以内) がありません")
        elif all(amount == 0 for _, _, amount in found):
            self.ng(row["_line"], f"{name}「{value}」が 0 です。0 より大きい値を書く")
        if not STATISTIC.search(text):
            self.ng(row["_line"], f"{name}「{value}」に集計方法 (例: 平均、95 パーセンタイル) がありません")
        self.check_direction(row, name, value, text, durations, UPPER)

    def check_throughput(self, row, criteria):
        value = row["スループット"].strip()
        if not value or PLACEHOLDER.search(value):
            return
        name = f"合格基準「{criteria}」のスループット"
        text = measured(value)
        found = amounts(THROUGHPUT, text)
        if not found:
            self.ng(row["_line"], f"{name}「{value}」に数値と単位 (例: 50 リクエスト/秒以上) がありません")
        elif all(amount == 0 for _, _, amount in found):
            self.ng(row["_line"], f"{name}「{value}」が 0 です。0 より大きい値を書く")
        # 「50 リクエスト/秒以上、60 リクエスト/秒以下」のように、上限を添えた範囲は受け付ける
        self.check_direction(row, name, value, text, lambda t: amounts(THROUGHPUT, t), LOWER, allow_range=True)

    def check_error_rate(self, row, criteria):
        value = row["エラー率"].strip()
        if not value or PLACEHOLDER.search(value):
            return
        name = f"合格基準「{criteria}」のエラー率"
        text = measured(value)
        outside = without_notes(text)
        if amounts(PERCENT + ERROR_COUNT, outside):
            text = outside
        percents = amounts(PERCENT, text)
        found = percents + amounts(ERROR_COUNT, text)
        success = "成功" in text  # 成功率 99.9% 以上
        if not found:
            self.ng(row["_line"], f"{name}「{value}」に百分率の数値 (例: 0.1% 未満) がありません")
        elif any(amount > 100 for _, _, amount in percents) or BELOW_ZERO.search(text):
            self.ng(row["_line"], f"{name}「{value}」が 0% から 100% の範囲の、満たせる値ではありません")
        exact = Decimal(100) if success else Decimal(0)
        if found and all(amount == exact for _, _, amount in found) and not DIRECTION_ANYWHERE.search(text):
            return  # 「0%」「0 件」は、向きを書かなくても意味が決まる
        self.check_direction(row, name, value, text, lambda t: amounts(PERCENT + ERROR_COUNT, t),
                             LOWER if success else UPPER)

    def check_observations(self, rows):
        self.check_ids(rows, "観測ID", OB_ID, "OB-001")
        for layer in REQUIRED_LAYERS:
            if not any(layer in row.get("層", "") for row in rows):
                self.ng(rows[0]["_line"] if rows else None, f"ボトルネック観測方法に層「{layer}」の行がありません")
        for row in rows:
            observation = row.get("観測ID", "").strip() or f"{row['_number']}行目"
            interval = row.get("収集間隔", "").strip()
            if interval and not PLACEHOLDER.search(interval) and not (
                    any(amount > 0 for _, _, amount in durations(measured(interval)))
                    or re.search(r"毎[ \t]*(?:秒|分|時)", interval)):
                self.ng(row["_line"], f"観測「{observation}」の収集間隔「{interval}」に数値と時間の単位 (例: 10 秒) がありません")
            judgement = row.get("ボトルネック判定の見方", "").strip()
            if judgement and not PLACEHOLDER.search(judgement) and not self.has_threshold(judgement):
                self.ng(row["_line"], f"観測「{observation}」のボトルネック判定の見方に数値と単位 (例: CPU 85% 以上が 3 分続く) がありません")

    @staticmethod
    def has_threshold(value):
        """閾値の数値と単位があるか。「高い状態が 3 分続く」の「3 分」は、続く長さなので閾値とみなさない。"""
        text = measured(value)
        return bool(amounts(MEASURES, text)) or any(
            not CONTINUES.match(text, end) for _, end, _ in durations(text))

    def check_environment(self, rows):
        items = self.row_map(rows, "項目", "実施環境の表")
        first_line = rows[0]["_line"] if rows else None
        for name in ENVIRONMENT_ITEMS:
            if name not in items:
                self.ng(first_line, f"実施環境の表に「{name}」がありません")
        self.check_amounts(items, "内容", "実施環境", "の内容", (
            ("構成", CONFIG, "数値と構成の単位 (例: アプリケーション 3 台)", True),
            ("データ", DATA_VOLUME, "数値とデータ量の単位 (例: 商品 200000 件)", False),
            ("負荷発生装置", CONFIG + USERS, "数値と台数 (例: 専用ワーカー 3 台)", True),
        ))

    def check_references(self):
        """手順、合格判定、各表、本文の ID が、定義した表にあるか。定義する表が無い章は、表の欠落だけを出す。"""
        for i, line in enumerate(self.lines):
            if self.in_code[i]:
                continue
            text = ID_JOINED.sub(r"\1 〜 ", unicodedata.normalize("NFKC", line))
            text = ID_SHORT_RANGE.sub(r"\1\2\3\1-\4", text)
            for prefix, digits in sorted(set(ID_TOKEN.findall(text))):
                ref = f"{prefix}-{digits}"
                if prefix not in self.defined or ref in self.defined[prefix]:
                    continue
                if len(digits) == 3:
                    self.ng(i, f"{ID_TITLES[prefix]}の表に存在しない ID「{ref}」を参照しています")
                elif i not in self.id_cells:
                    self.ng(i, f"ID「{ref}」が {prefix}-001 の形式ではありません")

    def steady_seconds(self, rows):
        """定常負荷時間 (秒)。段階や繰り返しのように1つに決められない書き方なら None を返す。"""
        for row in rows:
            if row["項目"].strip() == "定常負荷時間":
                text = without_notes(measured(row["値"]))
                found = durations(text)
                if len(found) == 1 and not re.search(r"[×✕*]|各|ごと|段階|[0-9][ \t]*回", text):
                    return found[0][2]
        return None

    def check_risks(self, rows):
        for row in rows:
            number = row.get("番号", "").strip() or f"{row['_number']}行目"
            risk_type = row.get("種別", "").strip()
            if risk_type and risk_type not in RISK_TYPES:
                self.ng(row["_line"], f"リスクと未確認事項「{number}」の種別「{risk_type}」が「リスク」、「未確認」のどれでもありません")
            state = row.get("状態", "").strip()
            if state and state not in RISK_STATES:
                self.ng(row["_line"], f"リスクと未確認事項「{number}」の状態「{state}」が「未対応」、「対応中」、「確認中」、「解決済み」、「受容」、「なし」のどれでもありません")
            deadline = row.get("期限", "").strip()
            if deadline and not is_none(deadline) and not PLACEHOLDER.search(deadline) and not valid_date(deadline):
                self.ng(row["_line"], f"リスクと未確認事項「{number}」の期限「{deadline}」が 2026-07-17 の形式 (YYYY-MM-DD) の実在する日付ではありません")

    def check_wording(self):
        quoted_before = False
        for i, line in enumerate(self.lines):
            # コマンドの写しに残った置き換え印も利用者が気づけるように、コードの中も見る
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
        self.check_metadata()
        tables = {}
        for title in REQUIRED_TABLES:
            if title in found:
                rows = self.check_required_table(title, *found[title])
                if rows is not None:
                    tables[title] = rows
        for title, labels in (("目的と対象範囲", ("目的",)), ("実施手順と終了条件", END_LABELS)):
            if title in found and self.has_content(*found[title]):
                for label in labels:
                    self.check_label(title, *found[title], label)
        if "目的と対象範囲" in tables:
            self.check_scope(tables["目的と対象範囲"], found["目的と対象範囲"][0])
        if "負荷モデル" in tables:
            self.check_load_model(tables["負荷モデル"])
        if "試験シナリオ" in tables:
            self.check_scenarios(tables["試験シナリオ"])
        if "合格基準" in tables:
            self.check_criteria(tables["合格基準"], self.steady_seconds(tables.get("負荷モデル", [])))
        if "ボトルネック観測方法" in tables:
            self.check_observations(tables["ボトルネック観測方法"])
        if "実施環境" in tables:
            self.check_environment(tables["実施環境"])
        if "リスクと未確認事項" in tables:
            self.check_risks(tables["リスクと未確認事項"])
        self.check_references()
        self.check_wording()
        return sorted(self.problems, key=lambda p: -1 if p[0] is None else p[0])


def main(argv):
    if len(argv) != 2:
        print("使い方: performance-test-check.py <計画書.md>", file=sys.stderr)
        return 2
    path = argv[1]
    try:
        document = PerformanceTestPlan(path)
    except (OSError, UnicodeDecodeError) as e:
        print(f"計画書を読めません: {path} ({e})", file=sys.stderr)
        return 2
    problems = document.run()
    print(f"検査: {path}")
    for index, message in problems:
        where = "" if index is None else f"{index + 1}行目: "
        print(f"[NG] {where}{message}")
    print(f"NG: {len(problems)}件")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
