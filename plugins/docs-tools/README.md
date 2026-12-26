# docs-tools

日本語で文書を作る作業を分担するためのエージェント 2 本と Skill 20 本。
調査とレビューを読み取り専用のサブエージェントへ渡し、本体は判断と統合に専念する。送付文面は
実例と型を使って作り、送る前に機械検査・情報保護の確認・依頼との照合を行う。長文の正式資料や
公開前記事では、必要に応じて `docs-tools:doc-review` に1回だけ通し読みや原資料照合を頼む。

前提にしている運用は、先方向けの連絡と内部向けの連絡を分けて書き、作業の記録を日付ごとの
作業ログに残す進め方。置き場と宛先の書式は利用側のリポジトリで決める。

## 使い方

Claude Code では、marketplace から導入する。Claude Code を起動し、次の2行を実行する。

```
/plugin marketplace add mamezou/mamezou-agent-kit
/plugin install docs-tools@mamezou-agent-kit
```

Skill は `/docs-tools:send-draft` のように名前空間つきで呼ぶ。エージェントは
`docs-tools:doc-review` / `docs-tools:repo-survey` の名前で呼ぶ。

`SKILL.md` 形式に対応する他のエージェントで使う場合は、リポジトリを clone し、
`plugins/docs-tools/skills/` 配下の必要な Skill フォルダを各エージェントの skills ディレクトリへ置く。
配置先は GitHub Copilot が `.github/skills/` または `~/.copilot/skills/`、
Codex と Antigravity が `.agents/skills/` または `~/.agents/skills/`。
Antigravity CLI では `agy plugin install mamezou-agent-kit/plugins/docs-tools` でプラグイン単位の導入もできる。

```sh
git clone https://github.com/mamezou/mamezou-agent-kit

# 例: GitHub Copilot (プロジェクト共有 .github/skills/) へ必要な Skill を置く場合
mkdir -p .github/skills
cp -r mamezou-agent-kit/plugins/docs-tools/skills/doc-structure .github/skills/
cp -r mamezou-agent-kit/plugins/docs-tools/skills/draft-precheck .github/skills/
cp -r mamezou-agent-kit/plugins/docs-tools/skills/plan-visual-page .github/skills/
cp -r mamezou-agent-kit/plugins/docs-tools/skills/adr-writer .github/skills/
cp -r mamezou-agent-kit/plugins/docs-tools/skills/write-postmortem .github/skills/
cp -r mamezou-agent-kit/plugins/docs-tools/skills/runbook-writer .github/skills/
cp -r mamezou-agent-kit/plugins/docs-tools/skills/threat-model-writer .github/skills/
cp -r mamezou-agent-kit/plugins/docs-tools/skills/nfr-writer .github/skills/
cp -r mamezou-agent-kit/plugins/docs-tools/skills/cutover-plan .github/skills/
cp -r mamezou-agent-kit/plugins/docs-tools/skills/observability-design .github/skills/
cp -r mamezou-agent-kit/plugins/docs-tools/skills/performance-test-plan .github/skills/
cp -r mamezou-agent-kit/plugins/docs-tools/skills/api-design-writer .github/skills/
cp -r mamezou-agent-kit/plugins/docs-tools/skills/database-design-writer .github/skills/
cp -r mamezou-agent-kit/plugins/docs-tools/skills/system-test-plan .github/skills/
```

skills ディレクトリへの個別コピーで使う場合、Claude Code 形式のサブエージェント定義 (`agents/*.md`) は読み込まれないため、レビューや原資料調査はメインのエージェント自身で行う。
Claude Code の会話の記録 (`~/.claude/projects/` 配下の JSONL) と `lib/transcript.py` を読む `skills/session-recall` および `skills/draft-precheck` の `scripts/code-origin.sh` は Claude Code 前提で、`precheck.sh` や `outline-check.py` など他の同梱スクリプトは単体で動く。

## 収録物

| パス | 内容 |
|---|---|
| `agents/doc-review.md` | ドキュメント・差分のレビュー。指摘を「対象箇所 / 問題 / 根拠 / 修正案」で返す読み取り専用エージェント。読者としての通し読みを依頼すると、読んでつかえた箇所を返す。元の資料との照らし合わせを依頼すると、元の資料と合わない記述と、裏づけのない記述を返す。依頼との照合を依頼すると、依頼者の指示にない追加と、指示にある内容の欠落と、断定の強さの違いを返す |
| `agents/repo-survey.md` | リポジトリ内の調査・横断検索・資料要約。根拠をパスと行番号で返す読み取り専用エージェント |
| `skills/send-draft/SKILL.md` | 先方向け・内部向けの送付文面ドラフトの作り方 (Teams・Slack・メール)。先方向けは過去の送信済み実例を確認し、テンプレートを使う。依頼の仕分け、メールの下書きの手順、置き場と命名、送付前チェック。送信は依頼者本人が行う |
| `skills/send-draft/templates/*.txt` | 依頼・相談・返信・共有案内・報告・内部連絡・メール (新規・返信) のひな形 8 本 |
| `skills/send-draft/templates/brief.md` | 事実や判断を多く含む複雑な送付文面で、必要に応じて使う設計メモの型。8 つの欄の書き方の説明と記入例。設計メモは送らない |
| `skills/doc-draft/SKILL.md` | 設計書・手順書・共有ページなど、チャット文面より長い資料を新しく書くとき、全面的に書き直すときの手順。原資料調査、構成と執筆、原資料との照合、送付前チェック、依頼者への報告 |
| `skills/doc-draft/templates/brief.md` | 大規模な正式資料で、必要に応じて書き手へ渡す指示書の型。8 項目の書き方の説明と記入例。利用は任意 |
| `skills/doc-structure/SKILL.md` | 長い資料の構成を作る、直す、レビューするときの手順。資料の種類 (判断を求める資料・設計の記録・手順書・説明の資料) を 1 つ決め、読み手、決めることの一覧、範囲外を決めてから、種類ごとの単位で章を切る。載せる中身の一覧は `doc-draft`、文の検査は `draft-precheck` が行い、この Skill は骨子と章立てだけを扱う。スライドと配る資料も扱い、最初の全体、部分、最後の全体の順と、ページの題とリードの決まりを足す |
| `skills/doc-structure/assets/outline-*.md` | 種類ごとの骨子の型 4 本と、スライドの全体図とページの表の型 `outline-slides.md` |
| `skills/doc-structure/references/*-checklist.md` | 種類ごとのチェックリスト 4 本と、種類のチェックリストと一緒に使うスライドのチェックリスト `slides-checklist.md`。【骨子】の印の項目は本文を書く前に、ほかの項目は本文を書いた後に確認する |
| `skills/doc-structure/references/principles.md` | 12 の観点の詳細、スライドに足す決まり、出典 |
| `skills/doc-structure/references/cross-review.md` | 仕上げに、別のモデルで動く CLI (Codex CLI、Antigravity CLI、Devin CLI) へ構成のレビューを頼む手順。送ってよい資料の確認、依頼文、実行、変更が無いことの確認、指摘の扱い、失敗したとき。Devin CLI の手順は、最後まで通った実績がまだ無い |
| `skills/doc-structure/samples/decision-*.md` | 判断を求める資料の、直す前と直した後の見本。架空の題材 |
| `skills/doc-structure/scripts/outline-check.py` | 書いた後の機械の検査。`outline-check.py <資料> --type <decision、record、runbook、explanation>` で単体でも実行できる。先頭の YAML frontmatter と `結論` 節にも対応し、骨組み、冒頭の一覧と章の対応、見出し、章ごとの字数と表、同じ数値の重なり、手順書の要素を見る。止めない (終了コードは常に 0)。当たりは 1 件ずつ現物で判定する |
| `skills/adr-writer/SKILL.md` | 技術選定や構成変更の判断を ADR (設計判断の記録) に残す手順。聞き取る項目、選択肢の比較、事実・推測・未確認の書き分け、見直し条件、既存の ADR を置き換える手順。特定のエージェントの機能を使わない |
| `skills/adr-writer/templates/adr-*.md` | ADR のテンプレート 2 本。影響が小さい判断の軽量版 (`adr-light.md`) と、判断基準や戻し方も残す詳細版 (`adr-full.md`) |
| `skills/adr-writer/samples/*.md` | 架空の備品予約システムを題材にした記入済みの ADR 3 本。クラウド構成の選定、認証方式の選定、クラウド構成の決定の置き換え |
| `skills/adr-writer/scripts/adr-check.py` | ADR の機械検査と一覧の生成。`adr-check.py <ADR の置き場>` で単体でも実行できる。必須項目の欠落、使えないステータス、番号の重複、置き換え関係の不整合があると 1 で終わり、合格すると一覧の Markdown を出す |
| `skills/draft-precheck/SKILL.md` | 送付前・公開前チェック。同梱スクリプトの機械検査、情報保護の確認、コードブロックの各行の出どころ確認を行い、用途別プロファイル (internal / external-message / deliverable / article) で検出の扱いを決める。`doc-review` は長文の正式資料や公開前記事で必要に応じて1回だけ使う |
| `skills/draft-precheck/references/*.md` | 用途別プロファイル 4 本。社内 Slack・内部メモ (`internal`)、先方宛て Teams・メール短文 (`external-message`)、納品資料・正式な共有ページ (`deliverable`)、技術ブログ記事 (`article`) ごとの確認項目 |
| `skills/draft-precheck/scripts/precheck.sh` | 機械検査の本体。`precheck.sh <ファイル>` で単体でも実行できる。1 文 60 字・読点が 2 つ以上の文・予告の文・同じ形の文の連続・物や事柄を主語にしがちな文末の検知は、行頭が `\|` の表の行とコードブロックを数えない。同じ括弧の繰り返しは、表の行も数える。`precheck.sh --slides <ファイル>` はスライドの文用で、同じ括弧の繰り返し・長い識別子の繰り返し・バイト数を出さず、題材しだいで誤検知になる項目の見出しに「(スライド: 要確認)」を付ける |
| `skills/draft-precheck/scripts/code-origin.sh` | 文面のコードブロックの各行が、会話の記録のどこ (依頼者の入力・エラーでないツールの結果・成功したコマンド・Claude の応答) に出ていたかと、どこにも出ていない行を表示する。`code-origin.sh <下書き> [<会話の記録>]` で単体でも実行できる。止めない (終了コードは常に 0) |
| `skills/session-recall/SKILL.md` | 前のセッションの会話の記録を語で探す手順と、結果の扱い (元の資料を探す手がかりで、根拠にしない。見つからないことを「行わなかった」根拠にしない) |
| `skills/session-recall/scripts/session-recall.sh` | 今の案件のディレクトリの会話の記録 (`~/.claude/projects/` の下の JSONL とサブエージェントの記録) を読み、依頼者の入力・Claude の応答・ツールの呼び出し・ツールの結果から語を含む箇所を新しい順に出す。各行の `cwd` が案件のディレクトリの下にある行だけを使い、秘匿値らしい値は伏せ字にする |
| `lib/transcript.py` | `session-recall.sh` と `code-origin.sh` が使う、会話の記録を読む共通の処理 |
| `tests/run.sh` | 同梱スクリプトの検査。`tests/fixtures/` の文書を `precheck.sh` に通し、同じ括弧の繰り返しと読点の検知の出力を期待値と比べる。`skills/doc-structure/samples/` の見本を `outline-check.py` に通し、当たりの件数を期待値と比べる。`tests/fixtures/transcripts/` の会話の記録で、`session-recall.sh` (ほかの案件の記録を読まないこと、配列形式のツールの結果、別ファイルに保存された結果、秘匿値の伏せ字) と `code-origin.sh` (出どころの区分、どこにも出ていない行) の出力を期待値と比べる。`skills/adr-writer/samples/` の見本と、それを壊したものを `adr-check.py` に通し、終了コードと一覧を確かめる。`skills/write-postmortem/` の完成サンプルが `postmortem-check.py` を合格し、`tests/fixtures/postmortem-bad.md` と、完成サンプルから章・時刻・担当・期限を壊した文書と、個人を責める文 (役割名を使った文、改行をまたぐ文) やテンプレートの説明文を足した文書が不合格になり、不等号の組・「摂氏」・物の処分・セルの中の `\|` を足した文書が合格することを確かめる。`skills/runbook-writer/` の完成サンプルが `runbook-check.py` を合格し、`tests/fixtures/runbook-bad.md` と、完成サンプルから章と必須の列の値を壊した文書と、コードブロックに未記入の印を足した文書が不合格になり、不等号の組と、ヒアドキュメント・リダイレクト・比較式・型の引数・矢印・HTML 要素を足した文書が合格することを確かめる。`skills/nfr-writer/` の記入済みサンプルが `nfr-check.py` を合格し、`tests/fixtures/nfr-bad.md` とテンプレートが不合格になることを確かめる。`skills/cutover-plan/` の記入済みサンプルが `cutover-check.py` を合格し、`tests/fixtures/cutover-bad.md` と、記入済みサンプルから必須の見出し・切り戻し手順の章・切り戻しの判断期限と判断者と手順の表を壊した文書と、未記入の印を足した文書が終了コード 1 で不合格になることを確かめる。`skills/observability-design/` の記入済みサンプルが `observability-check.py` を合格し、`tests/fixtures/observability-bad.md` と、記入済みサンプルから必須の章・アラート条件の数値と単位・通知先を壊した文書と、未記入の印を足した文書が終了コード 1 で不合格になること、余分な桁のある ID 参照を検出すること、分継続の評価期間や GB の単位を使った条件が合格することを確かめる。`skills/performance-test-plan/` の記入済みサンプルが `performance-test-check.py` を合格し、`tests/fixtures/performance-test-bad.md` と、記入済みサンプルから必須の章・想定同時利用者数・シナリオ比率・合格基準の数値を壊した文書と、未記入の印を足した文書が終了コード 1 で不合格になることを確かめる。`skills/api-design-writer/` の完成サンプルが `api-design-check.py` を合格し、`tests/fixtures/api-design-bad.md` と、完成サンプルから詳細定義・エラーコードの定義・認可・冪等性の方針を壊した文書が終了コード 1 で不合格になることを確かめる。`skills/system-test-plan/` の記入済みサンプルが `system-test-check.py` を合格し、`tests/fixtures/system-test-bad.md` と、記入済みサンプルから必須の章・入退場基準の定量性・テストケース件数の整合・テスト期間と日程の両端・依存関係と日程/準備日・障害管理の数値を壊した文書と、未記入の印を足した文書が終了コード 1 で不合格になることを確かめる。リポジトリの直下から `bash plugins/docs-tools/tests/run.sh` で実行する |
| `tests/test_outline_check.py` | `outline-check.py` の回帰テスト。合格・違反・境界値の文書をテスト内で作り、当たりの全文と件数を比べる。リポジトリの直下から `python3 -m pytest plugins/docs-tools/tests` で実行する (`pytest` が要る) |
| `tests/test_adr_check.py` | `adr-check.py` と ADR の見本・テンプレートのテスト。見本の合格と一覧の全文、見本を 1 か所ずつ壊したときの誤りを確かめる。実行方法は `test_outline_check.py` と同じ |
| `skills/work-log/SKILL.md` | 当日の作業ログ `work-log-YYYYMMDD.md` の作成・追記。書式と定型の記録 (判断や文面の根拠になった実行の、実行した人・日時・場所・対象と範囲・原文・結果の要点・元の結果を含む) |
| `skills/codex-review/SKILL.md` | 成果物のクロスレビューを Codex CLI へ依頼する手順。ハングを避ける実行形 |
| `skills/gemini-review/SKILL.md` | 成果物のクロスレビューを Antigravity CLI (agy、Gemini) へ依頼する手順。資料の本文を指示文に入れ、道具を使わせずに講評を受け取る実行形 |
| `skills/plan-visual-page/SKILL.md` | 計画書・手順書・方針の説明を、読み手がファイルを開かずに判断できるスタンドアロン HTML の図のページにする手順。明示依頼時に共有用 PDF・投稿文の下書き・外部公開(claude.ai Artifact 等)も扱う |
| `skills/plan-visual-page/reference/*` | 完成見本 (`example.html`)、印刷用 CSS (`print.css`)、共有欄の部品 (`share-box.html`)、PDF 書き出し (`export_pdf.py`)、環境別公開アダプター (`adapters/claude-artifact.md`) |
| `skills/write-postmortem/SKILL.md` | 障害の事実メモから、個人を責めない (blameless) 形式の障害報告書 (ポストモーテム) を作る手順。入力にする事実メモ、作成手順、必須の6章 (概要、影響範囲、タイムライン、根本原因、対応、再発防止策) の書き方、blameless 表現の指針と書き換えの例、Claude Code / Codex / Antigravity / Copilot ごとの置き場と呼び方 |
| `skills/write-postmortem/templates/postmortem.md` | 報告書のテンプレート。必須の6章と、章ごとの書き方の説明 |
| `skills/write-postmortem/samples/postmortem-sample.md` | 架空の Web サービス (予約サイト) の障害を題材にした完成サンプル |
| `skills/write-postmortem/scripts/postmortem-check.py` | 報告書の機械検査。`postmortem-check.py <報告書>` で単体でも実行できる。必須の6章の欠落と順、タイムラインの時刻の形式 (YYYY-MM-DD HH:MM) と並び順と時間帯、再発防止策の担当と期限 (YYYY-MM-DD)、人を敬称で呼ぶ表記と個人を責める表現 (役割名を使った書き方と、改行をまたぐ文を含む)、未記入の印、テンプレートの説明文 (行頭が `>` の引用) の消し忘れを見る。違反がなければ 0、違反があれば 1、読めないファイルなら 2 で終わる |
| `tests/test_postmortem_check.py` | `postmortem-check.py` の回帰テスト。完成サンプルを1か所ずつ書き換えた文書で、違反の文言と終了コードを比べる。リポジトリの直下から `python3 -m pytest plugins/docs-tools/tests` で実行する |
| `skills/runbook-writer/SKILL.md` | サービス運用者が障害対応・オンコール・エスカレーション用の運用 Runbook (運用手順書) を統一形式で整備する手順。`doc-structure` の手順書テンプレートとの使い分け、入力にする資料、作成手順、必須の9章 (目的、適用範囲、監視ポイント、初動対応、エスカレーション、復旧手順、ロールバック、関係者連絡、参照先) の書き方、Claude Code / Codex / Antigravity / Copilot ごとの置き場と呼び方 |
| `skills/runbook-writer/templates/runbook.md` | Runbook のテンプレート。必須の9章、運用の前提の表、章ごとの書き方の説明 |
| `skills/runbook-writer/samples/runbook-sample.md` | 架空の Web サービス (予約サイト) の本番運用を題材にした記入済みサンプル。監視の値、初動、連絡順、復旧、ロールバック、関係者、参照先を具体例で示す |
| `skills/runbook-writer/scripts/runbook-check.py` | Runbook の機械検査。`runbook-check.py <Runbook>` で単体でも実行できる。必須の9章の欠落と順、章の中身、運用の前提の表、監視ポイント・初動対応・エスカレーション・関係者連絡の必須の列と空欄、未記入の印、テンプレートの説明文 (行頭が `>` の引用) の消し忘れを見る。違反がなければ 0、違反があれば 1、読めないファイルなら 2 で終わる |
| `tests/test_runbook_check.py` | `runbook-check.py` の回帰テスト。完成サンプルを1か所ずつ書き換えた文書で、違反の文言と終了コードを比べ、README の不良例の出力例を実際の出力の全文と比べる。実行方法は `test_postmortem_check.py` と同じ |
| `skills/threat-model-writer/SKILL.md` | 構成図や設計書から脅威モデリング報告書を作る手順。ADR・障害報告書・Runbook の Skill との使い分け、確認する情報、事実・仮定・未確認の書き分け、必須の7章 (対象範囲と前提、保護資産、信頼境界とデータフロー、脅威一覧、リスク評価、対策と担当・期限、残存リスクと受容判断) の書き方 |
| `skills/threat-model-writer/templates/threat-model.md` | 報告書のテンプレート。必須の7章、Mermaid のデータフロー図、判定基準の表、章ごとの書き方の説明 |
| `skills/threat-model-writer/references/stride-catalog.md` | STRIDE の6分類ごとの脅威の例、対策、確認方法。防御と設計レビューの目的に限り、攻撃手順は載せない |
| `skills/threat-model-writer/samples/*.md` | 架空のシステムを題材にした記入済みサンプル 2 本。Web アプリと API (`web-api-sample.md`)、LLM エージェントと外部ツールの連携 (`llm-agent-sample.md`) |
| `skills/threat-model-writer/scripts/threat-model-check.py` | 報告書の機械検査。`threat-model-check.py <報告書>` で単体でも実行できる。章と表の欠落、未記入の印、ID の重複、存在しない ID への参照、対策も受容判断もない脅威、リスクの判定の矛盾、図と表の食い違いを見る。違反がなければ 0、違反があれば 1、読めないファイルなら 2 で終わる |
| `tests/test_threat_model_check.py` | `threat-model-check.py` の回帰テスト。サンプル 2 本の合格と、1か所ずつ壊した文書の違反の文言を、通信を禁止した状態で確かめる。カタログの件数と README の出力例も見る。実行方法は `test_postmortem_check.py` と同じ |
| `skills/nfr-writer/SKILL.md` | 要件定義で非機能要件定義書を作る手順。対象の6分類 (可用性、性能・拡張性、運用・保守性、移行性、セキュリティ、システム環境)、ADR・Runbook・障害報告書の Skill との使い分け、聞き取り、要件化、優先度付け、数値の矛盾の確認、合意の確認 |
| `skills/nfr-writer/references/hearing-questions.md` | 6分類のヒアリング質問集。分類ごとに 6 問。聞き方と、答えが決まらないときに未確認事項として残す手順 |
| `skills/nfr-writer/templates/nfr.md` | 非機能要件定義書のテンプレート。6分類の要件の表 (要件ID、要件、目標値、測定条件、検証方法、優先度、根拠、合意状況)、数値の整合、未確認事項の表 |
| `skills/nfr-writer/samples/nfr-sample.md` | 架空の部品商社の受発注システムを題材にした記入済みサンプル。26 件の要件と、稼働率・RTO/RPO・バックアップなどの数値を突き合わせた計算 |
| `skills/nfr-writer/scripts/nfr-check.py` | 定義書の機械検査。`nfr-check.py <定義書>` で単体でも実行できる。分類の欠落、要件ID の重複と形式、必須の欄の未記入、優先度と合意状況の書き方、未確認事項との対応、数値を伴わない曖昧な表現、未記入の印を行番号付きで出す。違反がなければ 0、違反があれば 1、読めないファイルなら 2 で終わる |
| `tests/test_nfr_check.py` | `nfr-check.py` の回帰テスト。記入済みサンプルの合格と数値の整合、`tests/fixtures/nfr-bad.md` とサンプルを1か所ずつ壊した文書の違反の文言と行番号、README の出力例を確かめる。実行方法は `test_postmortem_check.py` と同じ |
| `skills/cutover-plan/SKILL.md` | システム移行やリリース切り替えのカットオーバー計画書を作る手順。`runbook-writer`・`doc-structure`・`adr-writer`・`write-postmortem` との使い分け、時点 (T-n、T0、T+n) の書き方、入力にする資料、作成手順、必須の8章 (移行範囲、前提条件、タイムライン、作業手順と担当、Go/No-Go 判定基準、切り戻し手順、切り替え後の確認項目、連絡体制) の書き方、Claude Code / Codex / Antigravity / Copilot ごとの置き場と呼び方 |
| `skills/cutover-plan/templates/cutover-plan.md` | 計画書のテンプレート。必須の8章、計画の前提の表、T-7日 から T+4時間 までのタイムラインの骨組み、Go/No-Go と切り戻しの見出し語の行、章ごとの書き方の説明 |
| `skills/cutover-plan/samples/cutover-plan-sample.md` | 架空の会員ポータルの会員データベースを、オンプレミスの DB サーバーからクラウドのマネージド DB へ移す計画を題材にした記入済みサンプル。T-14日 のリハーサルから T+14日 の旧 DB の停止判断までのタイムライン、判定項目、切り戻しの判断期限と手順、切り替え後の確認項目、連絡体制を具体例で示す |
| `skills/cutover-plan/scripts/cutover-check.py` | 計画書の機械検査。`cutover-check.py <計画書>` で単体でも実行できる。必須の8章の欠落と順と中身、計画の前提の表、必須の表の列と空欄、タイムラインの時点の形 (`T-1日`、`T0`、`T+30分`) と並び順と T-・T0・T+ の行のそろい、Go/No-Go の判定の時点・判定者・No-Go のときの対応、切り戻しを判断する条件・判断者・判断期限 (T0 より後で、タイムラインにある時点) の定義漏れ、未記入の印、テンプレートの説明文 (行頭が `>` の引用) の消し忘れを見る。違反がなければ 0、違反があれば 1、読めないファイルなら 2 で終わる |
| `tests/test_cutover_check.py` | `cutover-check.py` の回帰テスト。記入済みサンプルが合格し、必須の章の欠落、切り戻し手順の定義漏れ、時点の形と並びの違反、未記入の印を1か所ずつ入れた文書が不合格になることと、テンプレート・SKILL.md・README・マニフェストの記載を確かめる。実行方法は `test_postmortem_check.py` と同じ |
| `skills/observability-design/SKILL.md` | サービスの監視・SLO設計書を作る手順。`nfr-writer`・`runbook-writer`・`adr-writer`・`write-postmortem` との使い分け、入力にする資料、作成手順、必須の7章 (対象サービス、監視シグナル、重大度と通知先、アラート設計、SLOとエラーバジェット、ダッシュボード、運用と見直し) の書き方、ID と参照の決まり、Claude Code / Codex / Antigravity / Copilot ごとの置き場と呼び方 |
| `skills/observability-design/templates/observability-design.md` | 設計書のテンプレート。必須の7章、先頭の設計の前提の表、対象サービスの表、監視シグナル・重大度と通知先・アラート・SLO・ダッシュボードの表、運用と見直しの見出し語、章ごとの書き方の説明 |
| `skills/observability-design/samples/web-service-sample.md` | 架空の Web サービス (宿泊予約サービス) を題材にした記入済みサンプル。メトリクス・ログ・トレース・合成監視、4段階の重大度と通知先、6件のアラート、3件の SLO とエラーバジェット、3つのダッシュボードを具体例で示す |
| `skills/observability-design/scripts/observability-check.py` | 設計書の機械検査。`observability-check.py <設計書>` で単体でも実行できる。必須の7章の欠落と順と中身、設計の前提の表、対象サービスの必須項目、必須の表の列と空欄 (分けた表はつないで見る)、メトリクス/ログ/トレースのそろい、ID の形式と重複と参照、アラート条件の単位付き数値と評価期間または連続回数、保持期間・初動の目安・対応時間・測定期間・更新間隔の数値と単位、責任者・通知先などの必須の欄の「未定」「-」、運用と見直しの見出し語、未記入の印、テンプレートの説明文の消し忘れを見る。違反がなければ 0、違反があれば 1、読めないファイルなら 2 で終わる |
| `tests/test_observability_check.py` | `observability-check.py` の回帰テスト。記入済みサンプルが合格し、必須の章の欠落、表や ID の不備、数値と単位の不備、必須の欄の「未定」、分けた表の2つ目の違反、未記入の印を1か所ずつ入れた文書が不合格になることと、式の閾値や「5 データポイント中 3 回」のような条件が合格することと、テンプレート・README・マニフェストの記載を確かめる。実行方法は `test_postmortem_check.py` と同じ |
| `skills/performance-test-plan/SKILL.md` | Web サービスや API の性能・負荷試験計画書を作る手順。`nfr-writer`・`observability-design`・`cutover-plan`・`write-postmortem` との使い分け、入力にする資料、作成手順、必須の8章 (目的と対象範囲、負荷モデル、試験シナリオ、合格基準、ボトルネック観測方法、実施環境、実施手順と終了条件、リスクと未確認事項) の書き方、Claude Code / Codex / Antigravity / Copilot ごとの置き場と呼び方 |
| `skills/performance-test-plan/templates/performance-test-plan.md` | 計画書のテンプレート。必須の8章、試験の前提の表、負荷モデル・試験シナリオ・合格基準・ボトルネック観測方法・実施環境・実施手順・リスクの表、正常終了・中断・再実施・合格判定の見出し語、章ごとの書き方の説明 |
| `skills/performance-test-plan/samples/ec-site-sample.md` | 架空の EC サイトの夏期セール前の負荷試験を題材にした記入済みサンプル。同時 600 人、4つのシナリオ比率、応答時間・スループット・エラー率の合格基準、5つの観測方法、本番との差異、終了条件を具体例で示す |
| `skills/performance-test-plan/scripts/performance-test-check.py` | 計画書の機械検査。`performance-test-check.py <計画書>` で単体でも実行できる。必須の8章の欠落と順と中身、試験の前提の表、負荷モデルの必須項目と数値・単位、シナリオ ID と比率の合計 100%、応答時間・スループット・エラー率の合格基準と向き、観測層と収集間隔・判定の数値、実施環境の必須項目、正常終了・中断・再実施・合格判定、シナリオ・基準・観測の ID の参照切れ、「未定」や「-」の値、日付と測定区間の矛盾、リスクと未確認事項、未記入の印、テンプレートの説明文の消し忘れを見る。違反がなければ 0、違反があれば 1、読めないファイルなら 2 で終わる |
| `tests/test_performance_test_check.py` | `performance-test-check.py` の回帰テスト。記入済みサンプルが合格し、必須の章や負荷モデルの項目の欠落、シナリオ比率の不整合、応答時間・スループット・エラー率の数値や単位の不備、観測方法・実施環境・終了条件の不備、ID の参照切れ、「未定」の値、逆向きの合格条件、未記入の印を入れた文書が不合格になることと、分けた表、開放型の負荷モデル、実務で使う単位の表記が誤って不合格にならないことと、テンプレート・README・マニフェストの記載を確かめる。実行方法は `test_postmortem_check.py` と同じ |
| `skills/api-design-writer/SKILL.md` | 要件メモや既存のエンドポイント一覧から REST API 設計書を作る手順。起動条件、入力の聞き取り項目、作成手順、冪等性の方針の選び方、検査手順、完了条件、Claude Code / Codex / Antigravity / Copilot ごとの置き場と呼び方 |
| `skills/api-design-writer/templates/api-design.md` | 設計書の記入用テンプレート。必須の9章 (リソース設計、エンドポイント一覧、リクエスト/レスポンス定義、エラー体系、認証認可、ページング、冪等性、バージョニングと互換性方針、未確認事項) と、章ごとの書き方の説明 |
| `skills/api-design-writer/samples/equipment-booking-sample.md` | 架空の備品予約サービスを題材にした完成サンプル。備品と予約の8つの操作、14 個のエラーコード、2つのロール、カーソル方式のページング、冪等キーと版の照合による再送の扱いを具体例で示す |
| `skills/api-design-writer/scripts/api-design-check.py` | 設計書の機械検査。`api-design-check.py <設計書>` で単体でも実行できる。必須の9章と表の欠落、一覧と詳細定義の対応漏れと食い違い、一覧に無い操作ID の参照、パスの変数とパスパラメーターの食い違い、未定義のエラーコードの参照と HTTP ステータスの食い違い、エラーの本文の形の欠落、認可の欄の未記入と未定義のロール、ページングの方式と操作の項目の食い違い、更新系の操作の冪等性の方針の欠落、「未定」や「-」の値、未記入の印、テンプレートの説明文の消し忘れを行番号付きで出す。分けた表はつないで見る。違反がなければ 0、違反があれば 1、読めないファイルなら 2 で終わる |
| `tests/test_api_design_check.py` | `api-design-check.py` の回帰テスト。完成サンプルの合格、1か所ずつ壊した文書の違反の行番号と文言、分けた表と「未定」の書き方の見逃しと誤検出、テンプレート・README・マニフェストの記載を確かめる。実行方法は `test_postmortem_check.py` と同じ |
| `skills/database-design-writer/SKILL.md` | 要件メモや既存 DDL から ER図付きデータベース設計書を作る手順。`sdd` の `data-design-writer` との使い分け、入力の聞き取り項目、作成手順、制約・インデックス・マイグレーションの書き方、検査手順、完了条件、Claude Code / Codex / Antigravity / Copilot ごとの置き場と呼び方 |
| `skills/database-design-writer/templates/database-design.md` | 設計書の記入用テンプレート。必須の9章 (設計方針、テーブル一覧、ER図、テーブル定義、制約・整合性設計、インデックス設計、保持期間・個人情報、マイグレーション設計、未確認事項) と、章ごとの書き方の説明 |
| `skills/database-design-writer/samples/training-booking-sample.md` | 架空の社内研修申込サービスを題材にした完成サンプル。利用者・講座・開催回・申込の ER図、主キー・外部キー・CHECK、複合一意インデックス、定員超過防止のトランザクション、7つの検索用途、旧申込移行から旧テーブル削除までの6段階のマイグレーションを具体例で示す |
| `skills/database-design-writer/scripts/database-design-check.py` | 設計書の機械検査。`database-design-check.py <設計書>` で単体でも実行できる。必須の9章と表の欠落、テーブル一覧と ER図・詳細定義の対応漏れ、主キー欠落、外部キーとインデックス対象カラムの参照切れ、制約の実現方法と検証方法の欠落、インデックス設計とテーブル定義の索引名の食い違い、有効テーブルの保持方針の欠落、マイグレーションの見出し語・適用順・後方互換・切り戻し・検証方法の不備、破壊的変更のバックアップ・退避・復元の欠落、「未定」や「-」の値、未記入の印、テンプレートの説明文の消し忘れを行番号付きで出す。違反がなければ 0、違反があれば 1、読めないファイルなら 2 で終わる |
| `tests/test_database_design_check.py` | `database-design-check.py` の回帰テスト。記入済みサンプルが合格し、必須の章や見出し語の欠落、ER図・外部キー・インデックスの参照切れ、制約と検索設計の不備、保持方針の欠落、マイグレーションの順序・後方互換・破壊的変更の扱い、未記入の印を入れた文書が不合格になることと、テンプレート・SKILL.md・README・マニフェストの記載を確かめる。実行方法は `test_postmortem_check.py` と同じ |
| `skills/system-test-plan/SKILL.md` | システム開発案件の全体テスト計画書を作る手順。`performance-test-plan`・`nfr-writer`・`cutover-plan` との使い分け、入力にする資料、作成手順、必須の10章 (テスト範囲、対象外範囲、テスト種別、環境、テストデータ、体制、スケジュール、入退場基準、障害管理、リスク) の書き方、Claude Code / Codex / Antigravity / Copilot ごとの置き場と呼び方 |
| `skills/system-test-plan/templates/system-test-plan.md` | 計画書のテンプレート。必須の10章、先頭の計画の前提の表、テスト範囲・対象外範囲・テスト種別・環境・テストデータ・体制・スケジュール・入退場基準・障害管理・リスクの表、障害管理の見出し語、章ごとの書き方の説明 |
| `skills/system-test-plan/samples/order-system-sample.md` | 架空の部品商社の受発注システム刷新を題材にした記入済みサンプル。業務機能・外部連携・権限・運用を含むテスト範囲と種別、環境とデータの ID、役割別の体制、工程別の日程、数値で書いた入退場基準、重大度ごとの障害管理、期限付きのリスクを示す。性能・負荷試験の詳細は専用計画へ委ねる全体計画の見本 |
| `skills/system-test-plan/scripts/system-test-check.py` | 計画書の機械検査。`system-test-check.py <計画書>` で単体でも実行できる。必須の10章の欠落と順と中身、計画の前提の表、必須の表の列と空欄 (分けた表はつないで見る)、区切りの行の無い表と列の多すぎる行、ID と重大度の重複、ID の参照切れとどの種別も扱わない範囲、入場と退場のそろい、入退場基準の数値と単位と向き、テストケース総数と種別件数と内訳の整合、テスト期間とスケジュール両端の整合、スケジュールと環境・データ・リスクの日付、工程名または ENV/DAT の ID で書いた依存関係と日程・準備日の整合、退場判定とテストの工程の前後、障害管理の必須の見出し語と連絡・対応期限の時間、「未定」や「-」の値、未記入の印、テンプレートの説明文の消し忘れを見る。違反がなければ 0、違反があれば 1、読めないファイルなら 2 で終わる |
| `tests/test_system_test_check.py` | `system-test-check.py` の回帰テスト。記入済みサンプルが合格し、必須の章や表の列の欠落、空欄、定量化されていない入退場基準、日付と依存関係の矛盾、担当の未定、ID の重複と参照切れ、逆向きの合格条件、障害管理の数値不足、未記入の印を入れた文書が不合格になることと、分けた表、番号付き見出し、全角の数字、リスクなしが誤って不合格にならないことと、テンプレート・SKILL.md・README・マニフェストの記載を確かめる。実行方法は `test_postmortem_check.py` と同じ |

`skills/codex-review` は Codex CLI (`codex`) を別途インストールした環境で使う。対象ファイルの内容を
OpenAI のサービスへ送るため、利用者が明示して呼んだときだけ使い、機密を含む成果物には使わない。
`skills/gemini-review` も同じ扱いで、Antigravity CLI (`agy`) を別途インストールしてログインした環境で使う。
`skills/doc-structure` の仕上げのレビューも、資料を外部のサービスへ送る。顧客の資料、未公開の設計の情報、秘密の値、
個人の情報を含む資料は、外部の CLI に送ってよいと依頼者が決めているときだけ送る。CLI が無い環境では、レビューを行わずに進める。
`skills/plan-visual-page` は、外部通信なしのスタンドアロン HTML を既定の出力とし、環境を問わず使える。共有用の PDF を書き出すときは Python の playwright と Chromium または Google Chrome が要る。claude.ai Artifact へ公開するときだけ `reference/adapters/claude-artifact.md` を使う。
`skills/session-recall` と、`skills/draft-precheck` のコードの出どころの表示と、`skills/doc-structure` と `skills/adr-writer` の機械の検査と、`skills/write-postmortem` の報告書の検査と、`skills/runbook-writer` の Runbook の検査と、`skills/threat-model-writer` の報告書の検査と、`skills/nfr-writer` の定義書の検査と、`skills/cutover-plan` の計画書の検査と、`skills/observability-design` の設計書の検査と、`skills/performance-test-plan` の計画書の検査と、`skills/api-design-writer` の設計書の検査と、`skills/database-design-writer` の設計書の検査と、`skills/system-test-plan` の計画書の検査は、python3 (標準ライブラリだけ) を使う。
ほかの Skill とエージェントは追加のコマンドを必要としない。

harness-ja プラグインは任意の併用先。併用すると、送付文面の禁止語と内部表現は hook が編集時にも
検査し、案件固有の禁止語は `.claude/harness.json` の `draftPrecheck.bannedTerms` に置ける。
また、`sdd` プラグインと併用すると、`sdd` 側の機能要件 (`req-writer`)・全体設計 (`design-writer`)・データ設計 (`data-design-writer`)・タスク分解 (`task-planner`) と、このプラグインの `nfr-writer`・`adr-writer`・`api-design-writer`・`threat-model-writer`・`observability-design`・`system-test-plan`・`performance-test-plan`・`cutover-plan`・`runbook-writer` を ID でつなぎ、`sdd-check.py` で文書横断の参照切れ・数値逆転・テスト証跡を一括検査できる。
単体でも全 Skill とエージェントは動く。

## ADR の検査と一覧

リポジトリの直下で次を実行すると、同梱の見本を検査し、ADR の一覧を表示できる。

```sh
python3 plugins/docs-tools/skills/adr-writer/scripts/adr-check.py plugins/docs-tools/skills/adr-writer/samples
```

自分のプロジェクトでは、引数を ADR の置き場 (例: `docs/adr`) に変える。`--output docs/adr/README.md` を付けると、
合格したときだけ一覧をファイルに書き込む。指定したファイルは上書きされる。
誤りがあると、ファイル名と誤りを標準エラーに出し、終了コード 1 で終わるため、CI の検査にも使える。

## 記事構成の検査

リポジトリの直下で次を実行すると、当たりと件数だけを表示できる。`grep` を外すと、章の一覧や字数も出る。

```sh
python3 plugins/docs-tools/skills/doc-structure/scripts/outline-check.py article.md --type explanation \
  | grep -E '^(\[当たり\]|当たり:)'
```

`outline-check.py` の終了コードは、当たりがあっても 0 になる。合否は終了コードでなく、当たりの行で判断する。

合格例:

```markdown
# 監視の説明

監視の仕組みを、収集と通知に分けて説明する。

- 収集の方法
- 通知の経路

## 収集の方法

エージェントが値を集める。

### 集める間隔

60秒ごとに集める。

## 通知の経路

担当者へメールを送る。
```

```text
当たり: 0件
```

違反例:

```markdown
# 監視の説明

監視の仕組みを、収集と通知に分けて説明する。

- 収集の方法
- 通知の経路

## 収集の方法

- エージェントが値を集める

#### 集める間隔

60秒ごとに集める。

## 通知の経路（メール）

担当者へメールを送る。
```

```text
[当たり] 章の結論の1文が無い章: 収集の方法
[当たり] 見出し「通知の経路（メール）」に括弧の注記があります
[当たり] 見出しの階層が1つ飛んでいます: 「収集の方法」→「集める間隔」
当たり: 3件
```

違反例を次のように直すと、合格例になる。

| 当たり | 直し方 |
|---|---|
| 章の結論の1文が無い | 章の最初の箇条書きを「エージェントが値を集める。」の1文にする |
| 見出しに括弧の注記がある | 見出しを「通知の経路」にし、注記の中身は本文に書く |
| 見出しの階層が飛んでいる | `##` の直下の `####` を `###` にする |

コードブロックの中の `#` で始まる行は、見出しとして数えない。

## 非機能要件定義書の作成と検査 (nfr-writer)

`skills/nfr-writer` は、非機能要件を、測れる目標値と検証方法まで決めて文書にする Skill。
質問集で聞き取り、テンプレートの6分類の表を埋め、数値の矛盾を計算で確かめ、同梱の検査スクリプトで違反が 0 件になるまで直す。
答えの無い欄は「未確認 (Q-001)」と書いて「未確認事項」の表に載せる。この形の欄は違反にせず、`[未確認]` の行と件数で知らせる。

| エージェント | 置き場 | 呼び方 |
|---|---|---|
| Claude Code | プラグインを導入する。手動なら `.claude/skills/nfr-writer/` | `/docs-tools:nfr-writer` (手動配置では `/nfr-writer`) |
| OpenAI Codex | `.agents/skills/nfr-writer/` または `~/.agents/skills/nfr-writer/` | 依頼文で Skill の名前を挙げる |
| Google Antigravity | `.agents/skills/nfr-writer/` または `~/.gemini/config/skills/nfr-writer/` | 依頼文で Skill の名前を挙げる |
| GitHub Copilot | `.github/skills/nfr-writer/` または `~/.copilot/skills/nfr-writer/` | 依頼文で Skill の名前を挙げる |

リポジトリの直下で次を実行すると、記入済みサンプルと不良例を検査できる。

```sh
python3 plugins/docs-tools/skills/nfr-writer/scripts/nfr-check.py \
  plugins/docs-tools/skills/nfr-writer/samples/nfr-sample.md
# 検査: plugins/docs-tools/skills/nfr-writer/samples/nfr-sample.md
# 要件: 26件、未確認の欄: 0件
# NG: 0件

python3 plugins/docs-tools/skills/nfr-writer/scripts/nfr-check.py \
  plugins/docs-tools/tests/fixtures/nfr-bad.md
# 検査: plugins/docs-tools/tests/fixtures/nfr-bad.md
# [NG] 必須の分類「移行性」がありません
# [NG] 15行目: 要件ID「NFR-AVL-001」が重複しています (最初は14行目)
# [NG] 15行目: 要件「NFR-AVL-001」の「目標値」が未記入です
# [NG] 21行目: 要件「NFR-PRF-001」の「目標値」に数値を伴わない曖昧な表現「高速に」があります
# [NG] 22行目: 要件「NFR-PRF-002」の「検証方法」が未記入です
# [NG] 24行目: 数値を伴わない曖昧な表現「十分に」があります
# [NG] 30行目: 未記入の印「TODO」が残っています
# [NG] 36行目: 要件「NFR-SEC-001」の「目標値」に確認番号がありません。「未確認 (Q-001)」の形で書き、未確認事項の表に載せる
# [NG] 42行目: 要件「NFR-ENV-001」の優先度「最優先」が「必須」、「推奨」、「任意」のどれでもありません
# 要件: 6件、未確認の欄: 0件
# NG: 9件
```

`nfr-check.py` は、違反がなければ 0、違反があれば 1 で終わるため、CI や hook の合否に使える。
目標値の妥当性と、要件どうしの数値の矛盾は検出できない。検出できることとできないことの全部は、`skills/nfr-writer/SKILL.md` の「検査スクリプト」の節にある。

## カットオーバー計画書の作成と検査 (cutover-plan)

`skills/cutover-plan` は、システム移行やリリース切り替えのカットオーバー計画書を作る Skill。
テンプレートを複製して必須の8章 (移行範囲、前提条件、タイムライン、作業手順と担当、Go/No-Go 判定基準、切り戻し手順、切り替え後の確認項目、連絡体制) を埋め、同梱の検査スクリプトで違反が 0 件になるまで直す。
時点は T0 (切り替えの開始) からの差で `T-1日`、`T0`、`T+30分` のように書き、切り戻し手順には `切り戻しを判断する条件:`、`切り戻しの判断者:`、`切り戻しの判断期限:` の行を書く。
記入済みサンプルは、架空の会員ポータルの会員データベースを、オンプレミスの DB サーバーからクラウドのマネージド DB へ移す計画を題材にしている。
障害の初動と復旧の手順書には `skills/runbook-writer` を使う。
手順は Claude Code、Codex、Antigravity、GitHub Copilot で同じで、置き場と呼び方だけが違う。

| エージェント | 置き場 | 呼び方 |
|---|---|---|
| Claude Code | プラグインを導入する。手動なら `.claude/skills/cutover-plan/` | `/docs-tools:cutover-plan` (手動配置では `/cutover-plan`) |
| OpenAI Codex | `.agents/skills/cutover-plan/` または `~/.agents/skills/cutover-plan/` | 依頼文で Skill の名前を挙げる |
| Google Antigravity | `.agents/skills/cutover-plan/` または `~/.gemini/config/skills/cutover-plan/` | 依頼文で Skill の名前を挙げる |
| GitHub Copilot | `.github/skills/cutover-plan/` または `~/.copilot/skills/cutover-plan/` | 依頼文で Skill の名前を挙げる |

リポジトリの直下で次を実行すると、記入済みサンプルと不良例を検査できる。違反の行は `[NG]` で始まり、最後に件数が出る。

```sh
python3 plugins/docs-tools/skills/cutover-plan/scripts/cutover-check.py \
  plugins/docs-tools/skills/cutover-plan/samples/cutover-plan-sample.md
# 検査: plugins/docs-tools/skills/cutover-plan/samples/cutover-plan-sample.md
# NG: 0件

python3 plugins/docs-tools/skills/cutover-plan/scripts/cutover-check.py \
  plugins/docs-tools/tests/fixtures/cutover-bad.md
# 検査: plugins/docs-tools/tests/fixtures/cutover-bad.md
# [NG] 必須の章「連絡体制」がありません
# [NG] 14行目: 未記入の印「TODO」が残っています
# [NG] 48行目: 章「切り戻し手順」に「手順」、「作業」、「担当」、「完了の確認」の列を持つ表がありません
# [NG] 48行目: 章「切り戻し手順」に「切り戻しを判断する条件:」の行がありません
# [NG] 48行目: 章「切り戻し手順」に「切り戻しの判断者:」の行がありません
# [NG] 48行目: 章「切り戻し手順」に「切り戻しの判断期限:」の行がありません
# [NG] 56行目: 未記入の印「<合格の基準>」が残っています
# NG: 7件
```

`cutover-check.py` は、違反がなければ 0、違反があれば 1 で終わるため、CI や hook の合否に使える。
所要時間の見積もりの正しさや、判断期限から切り戻して計画停止の枠に収まるかは検出できない。検出できることとできないことの全部は、`skills/cutover-plan/SKILL.md` の「検査スクリプト」の節にある。

## 監視・SLO設計書の作成と検査 (observability-design)

`skills/observability-design` は、サービスのメトリクス・ログ・トレース、監視項目、アラート条件、重大度、通知先、SLO/エラーバジェット、ダッシュボード要件を体系的に定義する監視・SLO設計書を作る Skill。
テンプレートを複製して必須の7章 (対象サービス、監視シグナル、重大度と通知先、アラート設計、SLOとエラーバジェット、ダッシュボード、運用と見直し) を埋め、同梱の検査スクリプトで違反が 0 件になるまで直す。
記入済みサンプルは架空の宿泊予約 Web サービスを題材にし、シグナル ID・アラート ID・SLO ID の参照、重大度ごとの通知先、エラーバジェットの消耗時の対応を具体例で示す。
非機能要件の目標値そのものを合意するときは `skills/nfr-writer`、警報を受けた当番の操作手順には `skills/runbook-writer` を使う。
手順は Claude Code、Codex、Antigravity、GitHub Copilot で同じで、置き場と呼び方だけが違う。

| エージェント | 置き場 | 呼び方 |
|---|---|---|
| Claude Code | プラグインを導入する。手動なら `.claude/skills/observability-design/` | `/docs-tools:observability-design` (手動配置では `/observability-design`) |
| OpenAI Codex | `.agents/skills/observability-design/` または `~/.agents/skills/observability-design/` | 依頼文で Skill の名前を挙げる |
| Google Antigravity | `.agents/skills/observability-design/` または `~/.gemini/config/skills/observability-design/` | 依頼文で Skill の名前を挙げる |
| GitHub Copilot | `.github/skills/observability-design/` または `~/.copilot/skills/observability-design/` | 依頼文で Skill の名前を挙げる |

リポジトリの直下で次を実行すると、記入済みサンプルと不良例を検査できる。違反の行は `[NG]` で始まり、最後に件数が出る。

```sh
python3 plugins/docs-tools/skills/observability-design/scripts/observability-check.py \
  plugins/docs-tools/skills/observability-design/samples/web-service-sample.md
# 検査: plugins/docs-tools/skills/observability-design/samples/web-service-sample.md
# NG: 0件

python3 plugins/docs-tools/skills/observability-design/scripts/observability-check.py \
  plugins/docs-tools/tests/fixtures/observability-bad.md
# 検査: plugins/docs-tools/tests/fixtures/observability-bad.md
# [NG] 必須の章「SLOとエラーバジェット」がありません
# [NG] 監視シグナルに種別「ログ」、「トレース」がありません。メトリクス、ログ、トレースをそれぞれ1行以上書く
# [NG] 3行目: 設計の前提の表に「サービス責任者」がありません
# [NG] 8行目: 最終更新日「2026年12月14日」が 2026-12-14 の形式 (YYYY-MM-DD) の実在する日付ではありません
# [NG] 12行目: テンプレートの書き方の説明 (行頭が「>」の引用) が残っています。消す。人の発言などを引用するときは、コードブロックに入れる
# [NG] 14行目: 対象サービスの表に「利用者への影響」がありません
# [NG] 24行目: 監視シグナル「SIG-001」の保持期間「400」に数値と単位 (例: 400 日、3 か月) がありません
# [NG] 25行目: 監視シグナル「SIG-002」の種別「metric」が「メトリクス」、「ログ」、「トレース」、「合成監視」のどれでもありません
# [NG] 31行目: 重大度「緊急」の「通知先」が未設定です (「未設定」)。重大度と通知先の表に実際に届く役割、チーム、チャット、呼び出しの名前を書く
# [NG] 38行目: アラート「AL-001」の条件に単位付きの数値 (例: 5%、800 ミリ秒、10 件) がありません
# [NG] 38行目: アラート「AL-001」の条件に評価期間 (例: 5 分間) または連続回数 (例: 連続 3 回) がありません
# [NG] 38行目: アラート「AL-001」の「通知先」が未設定です (「-」)。アラート設計の表に実際に届く役割、チーム、チャット、呼び出しの名前を書く
# [NG] 38行目: アラート「AL-001」の対応時間「すぐ」に数値と単位 (例: 5 分以内、1 営業日以内) がありません
# [NG] 39行目: アラート「AL-002」が監視シグナルの表に存在しない ID「SIG-999」を参照しています
# [NG] 39行目: アラート「AL-002」の重大度「最優先」が重大度と通知先の表にありません
# [NG] 45行目: ダッシュボード「`booking-oncall`」の更新間隔「5」に数値と単位 (例: 1 分、1 時間) がありません
# [NG] 45行目: ダッシュボード「`booking-oncall`」が存在しない ID「AL-003」を参照しています
# [NG] 47行目: 章「運用と見直し」に「変更時の確認:」の行がありません
# [NG] 49行目: 「設計の責任者」の中身がありません。同じ行か、次の箇条書きに書く
# [NG] 51行目: 「見直し頻度」に数値と単位 (例: 3 か月ごと) がありません
# [NG] 51行目: 未記入の印「TODO」が残っています
# [NG] 53行目: 未記入の印「<試験の方法>」が残っています
# NG: 22件
```

`observability-check.py` は、違反がなければ 0、違反があれば 1 で終わるため、CI や hook の合否に使える。
閾値や SLO が業務に合うか、エラーバジェットの計算が正しいか、通知先が実在するかは検出できない。検出できることとできないことの全部は、`skills/observability-design/SKILL.md` の「検査スクリプト」の節にある。

## 性能・負荷試験計画書の作成と検査 (performance-test-plan)

`skills/performance-test-plan` は、性能・負荷試験の目的、対象範囲、負荷モデル、利用者操作のシナリオ比率、応答時間・スループット・エラー率の合格基準、ボトルネック観測方法、実施環境、終了条件を1本の計画書にまとめる Skill。
テンプレートを複製して必須の8章 (目的と対象範囲、負荷モデル、試験シナリオ、合格基準、ボトルネック観測方法、実施環境、実施手順と終了条件、リスクと未確認事項) を埋め、同梱の検査スクリプトで違反が 0 件になるまで直す。
記入済みサンプルは架空の EC サイトの夏期セール前の負荷試験を題材にし、想定同時利用者数 600 人、シナリオ比率の合計 100%、応答時間・スループット・エラー率の合格基準、アプリケーション・データベース・インフラなどの観測方法を具体例で示す。
性能要件そのものを合意するときは `skills/nfr-writer`、監視項目や SLO を設計するときは `skills/observability-design`、試験を含む移行当日の段取りには `skills/cutover-plan` を使う。
手順は Claude Code、Codex、Antigravity、GitHub Copilot で同じで、置き場と呼び方だけが違う。

| エージェント | 置き場 | 呼び方 |
|---|---|---|
| Claude Code | プラグインを導入する。手動なら `.claude/skills/performance-test-plan/` | `/docs-tools:performance-test-plan` (手動配置では `/performance-test-plan`) |
| OpenAI Codex | `.agents/skills/performance-test-plan/` または `~/.agents/skills/performance-test-plan/` | 依頼文で Skill の名前を挙げる |
| Google Antigravity | `.agents/skills/performance-test-plan/` または `~/.gemini/config/skills/performance-test-plan/` | 依頼文で Skill の名前を挙げる |
| GitHub Copilot | `.github/skills/performance-test-plan/` または `~/.copilot/skills/performance-test-plan/` | 依頼文で Skill の名前を挙げる |

リポジトリの直下で次を実行すると、記入済みサンプルと不良例を検査できる。違反の行は `[NG]` で始まり、最後に件数が出る。

```sh
python3 plugins/docs-tools/skills/performance-test-plan/scripts/performance-test-check.py \
  plugins/docs-tools/skills/performance-test-plan/samples/ec-site-sample.md
# 検査: plugins/docs-tools/skills/performance-test-plan/samples/ec-site-sample.md
# NG: 0件

python3 plugins/docs-tools/skills/performance-test-plan/scripts/performance-test-check.py \
  plugins/docs-tools/tests/fixtures/performance-test-bad.md
# 検査: plugins/docs-tools/tests/fixtures/performance-test-bad.md
# [NG] 必須の章「実施環境」がありません
# [NG] 3行目: 試験の前提の表に「試験責任者」がありません
# [NG] 8行目: 実施予定日「2026年8月20日」が 2026-07-10 の形式 (YYYY-MM-DD) の実在する日付ではありません
# [NG] 11行目: 目的と対象範囲の表に区分「対象外」の行がありません
# [NG] 23行目: 負荷モデルの表に「想定同時利用者数」がありません
# [NG] 23行目: 負荷モデルの表に「想定データ量」がありません
# [NG] 23行目: 負荷モデル「負荷モデルの種類」の値「高負荷」が「閉鎖型」、「開放型」、「混合」のどれでもありません
# [NG] 24行目: 負荷モデル「1人あたりの操作間隔」の値「少し空ける」に数値と時間の単位 (例: 平均 12 秒) がありません
# [NG] 32行目: シナリオ比率の合計が 80% です。100% になるように各シナリオの比率を見直す
# [NG] 33行目: 試験シナリオの表の2行目で「測定対象」が空です
# [NG] 39行目: 合格基準「PC-001」の応答時間「速い」に数値と時間の単位 (例: 95 パーセンタイルで 2 秒以内) がありません
# [NG] 39行目: 合格基準「PC-001」の応答時間「速い」に集計方法 (例: 平均、95 パーセンタイル) がありません
# [NG] 39行目: 合格基準「PC-001」の応答時間「速い」に合格の向き (以上、以下、以内、未満など) がありません
# [NG] 39行目: 合格基準「PC-001」のスループット「十分な件数」に数値と単位 (例: 50 リクエスト/秒以上) がありません
# [NG] 39行目: 合格基準「PC-001」のスループット「十分な件数」に合格の向き (以上、以下、以内、未満など) がありません
# [NG] 39行目: 合格基準「PC-001」のエラー率「低い」に百分率の数値 (例: 0.1% 未満) がありません
# [NG] 39行目: 合格基準「PC-001」のエラー率「低い」に合格の向き (以上、以下、以内、未満など) がありません
# [NG] 39行目: 合格基準「PC-001」の測定区間「ピーク時」に数値と時間の単位 (例: 中央 50 分) がありません
# [NG] 45行目: ボトルネック観測方法に層「データベース」の行がありません
# [NG] 45行目: ボトルネック観測方法に層「インフラ」の行がありません
# [NG] 45行目: 観測「OB-001」の収集間隔「随時」に数値と時間の単位 (例: 10 秒) がありません
# [NG] 45行目: 観測「OB-001」のボトルネック判定の見方に数値と単位 (例: CPU 85% 以上が 3 分続く) がありません
# [NG] 47行目: 章「実施手順と終了条件」に「正常終了:」の行がありません
# [NG] 47行目: 章「実施手順と終了条件」に「再実施:」の行がありません
# [NG] 47行目: 章「実施手順と終了条件」に「合格判定:」の行がありません
# [NG] 53行目: 「中断」に止める条件の数値と単位 (例: エラー率が 5% を超える状態が 5 分続いた場合) がありません
# [NG] 59行目: リスクと未確認事項「Q-001」の状態「未確認」が「未対応」、「対応中」、「確認中」、「解決済み」、「受容」、「なし」のどれでもありません
# [NG] 59行目: リスクと未確認事項「Q-001」の期限「2026-08-32」が 2026-07-17 の形式 (YYYY-MM-DD) の実在する日付ではありません
# NG: 28件
```

`performance-test-check.py` は、違反がなければ 0、違反があれば 1 で終わるため、CI や hook の合否に使える。
想定同時利用者数や合格基準が業務の実態に合うか、監視ツールが実際に値を収集できるか、本番と試験環境の差異が性能へ与える影響は検出できない。検出できることとできないことの全部は、`skills/performance-test-plan/SKILL.md` の「検査スクリプト」の節にある。

## REST API 設計書の作成と検査 (api-design-writer)

`skills/api-design-writer` は、要件メモや既存のエンドポイント一覧から、リソース設計、エンドポイント一覧、リクエスト/レスポンス定義、エラー体系、認証認可、ページング、冪等性、バージョニングと互換性方針を1本の設計書にまとめる Skill。
Claude Code では `/docs-tools:api-design-writer` で呼ぶ。ほかのエージェントの置き場と呼び方は、`skills/api-design-writer/SKILL.md` の「置き場と呼び方」の節にある。
API 方式の選定など1つの判断を残すときは `skills/adr-writer`、性能や可用性の目標値を合意するときは `skills/nfr-writer` を使う。

リポジトリの直下で次を実行すると、完成サンプルと不良例を検査できる。違反の行は `[NG]` で始まり、最後に件数が出る。

```sh
python3 plugins/docs-tools/skills/api-design-writer/scripts/api-design-check.py \
  plugins/docs-tools/skills/api-design-writer/samples/equipment-booking-sample.md
# 検査: plugins/docs-tools/skills/api-design-writer/samples/equipment-booking-sample.md
# NG: 0件

python3 plugins/docs-tools/skills/api-design-writer/scripts/api-design-check.py \
  plugins/docs-tools/tests/fixtures/api-design-bad.md
# 検査: plugins/docs-tools/tests/fixtures/api-design-bad.md
# [NG] 必須の章「未確認事項」がありません
# [NG] 7行目: 設計の前提の表の「設計責任者」が未設定です (「未定」)
# [NG] 9行目: 最終更新日「2026年12月25日」が 2026-12-25 の形式 (YYYY-MM-DD) の実在する日付ではありません
# [NG] 22行目: エンドポイント一覧「API-002」の「認可」が空です
# [NG] 28行目: エンドポイント一覧「API-003」の「認可」が未設定です (「未定(後日決定)」)
# [NG] 28行目: エンドポイント「API-003」の詳細定義が、章「リクエスト/レスポンス定義」にありません
# [NG] 28行目: 更新系の操作「API-003」(DELETE) の方針が、章「冪等性」の表にありません
# [NG] 34行目: 詳細定義「API-001」のリクエストに、オフセット方式のページングのパラメーター (例: offset、page) がありません
# [NG] 34行目: 詳細定義「API-001」のリクエストに、1ページの件数のパラメーター (例: limit) がありません
# [NG] 50行目: 詳細定義「API-002」の「PUT /v1/reservations」が、エンドポイント一覧の「POST /v1/reservations」 (22行目) と違います
# [NG] 67行目: エラーコード「RESERVATION_CONFLICT」がエラー体系の表に定義されていません
# [NG] 69行目: 詳細定義「API-009」がエンドポイント一覧にありません
# [NG] 69行目: 詳細定義「API-009」に「エラー」の見出しがありません
# [NG] 77行目: 詳細定義「API-009」の「レスポンス」が未設定です (「TODO」)
# [NG] 77行目: 未記入の印「TODO」が残っています
# [NG] 79行目: 章「エラー体系」に、エラーの本文の形がありません。JSON の例か、項目の表 (項目、型、説明) を書く
# [NG] 91行目: 「認可の判定」が未設定です (「調整中」)
# [NG] 97行目: 章「ページング」に「終端の判定:」の行がありません
# [NG] 101行目: 既定の件数 200 件が、上限の件数 100 件より多くなっています
# [NG] 111行目: 冪等性「API-002」の「方式」が未設定です (「未定」)
# [NG] 121行目: 「廃止の予告期間」に期間の数値と単位 (例: 6 か月) がありません
# NG: 21件
```

`api-design-check.py` は、違反がなければ 0、違反があれば 1 で終わるため、CI や hook の合否に使える。
リソースの分け方の良し悪し、要件にある操作の抜け、認可の条件が業務に合うか、レート制限と認証方式の中身は検出できない。検出できることとできないことの全部は、`skills/api-design-writer/SKILL.md` の「検査スクリプト」の節にある。

## データベース設計書の作成と検査 (database-design-writer)

`skills/database-design-writer` は、要件メモ、画面や API の一覧、既存 DDL から、設計方針、テーブル一覧、Mermaid の ER図、カラムと制約を含むテーブル定義、業務整合性、検索用途に基づくインデックス、保持期間と個人情報、後方互換と切り戻しを含むマイグレーションを1本の設計書にまとめる Skill。
テンプレートを複製して必須の9章を埋め、同梱の検査スクリプトで違反が 0 件になるまで直す。
記入済みサンプルは架空の社内研修申込サービスを題材にし、利用者・講座・開催回・申込の ER図、主キー・外部キー・CHECK、定員超過防止のトランザクション、検索用途ごとの索引、旧申込移行から旧テーブル削除までのマイグレーションを具体例で示す。
機能要件 ID からデータ設計・タスク・テストまで横断検査するときは `sdd` プラグインの `data-design-writer` を使う。この Skill は要件管理の枠組みが無い案件でも使える独立した DB 設計書として、制約・インデックス・保持・マイグレーションの実務的な記述を重視する。
手順は Claude Code、Codex、Antigravity、GitHub Copilot で同じで、置き場と呼び方だけが違う。

| エージェント | 置き場 | 呼び方 |
|---|---|---|
| Claude Code | プラグインを導入する。手動なら `.claude/skills/database-design-writer/` | `/docs-tools:database-design-writer` (手動配置では `/database-design-writer`) |
| OpenAI Codex | `.agents/skills/database-design-writer/` または `~/.agents/skills/database-design-writer/` | 依頼文で Skill の名前を挙げる |
| Google Antigravity | `.agents/skills/database-design-writer/` または `~/.gemini/config/skills/database-design-writer/` | 依頼文で Skill の名前を挙げる |
| GitHub Copilot | `.github/skills/database-design-writer/` または `~/.copilot/skills/database-design-writer/` | 依頼文で Skill の名前を挙げる |

リポジトリの直下で次を実行すると、記入済みサンプルと不良例を検査できる。違反の行は `[NG]` で始まり、最後に件数が出る。

```sh
python3 plugins/docs-tools/skills/database-design-writer/scripts/database-design-check.py \
  plugins/docs-tools/skills/database-design-writer/samples/training-booking-sample.md
# 検査: plugins/docs-tools/skills/database-design-writer/samples/training-booking-sample.md
# テーブル: 5件 (有効: 4件)、制約: 5件、検索: 7件、マイグレーション: 6件
# NG: 0件

python3 plugins/docs-tools/skills/database-design-writer/scripts/database-design-check.py \
  plugins/docs-tools/tests/fixtures/database-design-bad.md
# 検査: plugins/docs-tools/tests/fixtures/database-design-bad.md
# [NG] 7行目: 先頭の前提の表の「設計責任者」が未設定です (「未定」)
# [NG] 8行目: 最終更新日「2026年12月25日」が 2026-12-25 の形式 (YYYY-MM-DD) の実在する日付ではありません
# [NG] 14行目: 章「設計方針」に「トランザクション方針:」の行がありません
# [NG] 31行目: 有効なテーブル「TBL-003」(course_sessions) の保持期間と削除方針が章「保持期間・個人情報」にありません
# [NG] 44行目: erDiagram に有効なテーブル一覧にないエンティティ「audit_logs」があります
# [NG] 82行目: 詳細定義「TBL-001」の物理名「user_accounts」が、テーブル一覧の「users」(29行目) と違います
# [NG] 106行目: TBL-001 のインデックス「idx_users_retired_at」の対象カラム「retirement_date」が詳細定義「TBL-001」のカラム定義にありません
# [NG] 141行目: TBL-003 のカラム定義「course_id」の外部キー参照先テーブル「categories」がテーブル一覧にありません
# [NG] 190行目: 制約・整合性設計「CST-001」の対象に、テーブル一覧に存在しないテーブルID「TBL-099」があります
# [NG] 190行目: 制約・整合性設計「CST-001」の検証方法に、テスト、SQL、件数確認などの確認手段がありません
# [NG] 190行目: テーブル一覧に存在しないテーブルID「TBL-099」を参照しています
# [NG] 200行目: インデックス設計「QRY-001」の使用インデックス「idx_courses_status_category」がテーブル「TBL-002」のテーブル定義にありません
# [NG] 205行目: インデックス設計「QRY-006」の想定頻度「必要なとき」に回数や件数の数値がありません
# [NG] 217行目: 章「マイグレーション設計」に「切り戻し方針:」の行がありません
# [NG] 221行目: 「適用戦略」に後方互換または Expand-Contract などの互換性方針がありません
# [NG] 231行目: 適用順「1」が重複しています (最初は230行目)
# [NG] 231行目: マイグレーション設計「MIG-002」の後方互換「たぶん大丈夫」は使えません。「あり (理由)」または「なし (停止または移行手順の理由)」の形で書く
# [NG] 235行目: マイグレーション設計「MIG-006」は破壊的な変更ですが、切り戻しまたは検証方法にバックアップ・退避・復元の扱いがありません
# [NG] 241行目: 未確認事項「Q-001」の期限「2027-02-30」が 2026-12-25 の形式 (YYYY-MM-DD) の実在する日付ではありません
# [NG] 241行目: 未記入の印「TODO」が残っています
# テーブル: 5件 (有効: 4件)、制約: 5件、検索: 7件、マイグレーション: 6件
# NG: 20件
```

`database-design-check.py` は、違反がなければ 0、違反があれば 1 で終わるため、CI や hook の合否に使える。
正規化の良し悪し、カラム型やインデックス順が実データとクエリ計画に合うか、マイグレーション時間やロック時間、保持期間の法的妥当性は検出できない。検出できることとできないことの全部は、`skills/database-design-writer/SKILL.md` の「検査スクリプト」の節にある。

## システムテスト計画書の作成と検査 (system-test-plan)

`skills/system-test-plan` は、システム開発案件のシステムテスト全体について、テスト範囲、対象外範囲、テスト種別、環境、テストデータ、体制、スケジュール、入退場基準、障害管理、リスクを1本の計画書にまとめる Skill。
テンプレートを複製して必須の10章を埋め、同梱の検査スクリプトで違反が 0 件になるまで直す。
記入済みサンプルは架空の部品商社の受発注システム刷新を題材にし、業務機能・外部連携・権限・運用を含むテスト範囲と種別、環境とデータの ID、役割別の体制、工程別の日程、数値で書いた入退場基準、重大度ごとの初動連絡と対応期限を具体例で示す。
性能・負荷試験を行う場合、負荷モデル、シナリオ比率、応答時間・スループット・エラー率の詳細な合格基準は `skills/performance-test-plan` を正本にし、この全体計画には実施範囲、成果物、スケジュール上の依存関係、退場への影響だけを書く。
手順は Claude Code、Codex、Antigravity、GitHub Copilot で同じで、置き場と呼び方だけが違う。

| エージェント | 置き場 | 呼び方 |
|---|---|---|
| Claude Code | プラグインを導入する。手動なら `.claude/skills/system-test-plan/` | `/docs-tools:system-test-plan` (手動配置では `/system-test-plan`) |
| OpenAI Codex | `.agents/skills/system-test-plan/` または `~/.agents/skills/system-test-plan/` | 依頼文で Skill の名前を挙げる |
| Google Antigravity | `.agents/skills/system-test-plan/` または `~/.gemini/config/skills/system-test-plan/` | 依頼文で Skill の名前を挙げる |
| GitHub Copilot | `.github/skills/system-test-plan/` または `~/.copilot/skills/system-test-plan/` | 依頼文で Skill の名前を挙げる |

リポジトリの直下で次を実行すると、記入済みサンプルと不良例を検査できる。違反の行は `[NG]` で始まり、最後に件数が出る。

```sh
python3 plugins/docs-tools/skills/system-test-plan/scripts/system-test-check.py \
  plugins/docs-tools/skills/system-test-plan/samples/order-system-sample.md
# 検査: plugins/docs-tools/skills/system-test-plan/samples/order-system-sample.md
# NG: 0件

python3 plugins/docs-tools/skills/system-test-plan/scripts/system-test-check.py \
  plugins/docs-tools/tests/fixtures/system-test-bad.md
# 検査: plugins/docs-tools/tests/fixtures/system-test-bad.md
# [NG] 必須の章「リスク」がありません
# [NG] 7行目: 計画の前提の表の「テスト責任者」が「未定」です。役割かチーム名を書く
# [NG] 8行目: テスト期間「2026-08-28 から 2026-08-03」は開始日が終了日より後です
# [NG] 9行目: 最終更新日「2026年7月10日」が 2026-07-10 の形式 (YYYY-MM-DD) の実在する日付ではありません
# [NG] 11行目: 未記入の印「TODO」が残っています
# [NG] 15行目: 章「テスト範囲」の表に必須の列「根拠」がありません
# [NG] 17行目: 範囲ID「TR-001」を、どのテスト種別も参照していません。テスト種別の表の実施内容に書く
# [NG] 35行目: 環境の表の1行目で「本番との差異」が空です
# [NG] 35行目: 環境の表の「管理者」が「-」です。役割かチーム名を書く
# [NG] 47行目: 未記入の印「<連絡先>」が残っています
# [NG] 53行目: スケジュールの表の1行目は開始日「2026-08-14」が終了日「2026-08-03」より後です
# [NG] 59行目: 入退場基準「CR-001」の基準「環境が十分に整っていること」に数値と単位または件数がありません。完了率、件数、未解決障害数などで書く
# [NG] 60行目: 基準ID「CR-001」が重複しています (最初は59行目)
# [NG] 60行目: 入退場基準「CR-001」の基準「品質上問題ないこと」に数値と単位または件数がありません。完了率、件数、未解決障害数などで書く
# [NG] 62行目: 章「障害管理」に「障害票の置き場:」の行がありません
# [NG] 62行目: 章「障害管理」に「重大度の判定者:」の行がありません
# [NG] 66行目: 障害管理の重大度「1」の「初動連絡」「速やかに連絡」に時間または営業日の数値がありません
# [NG] 66行目: 障害管理の重大度「1」の「対応期限」「早めに直す」に時間または営業日の数値がありません
# NG: 18件
```

`system-test-check.py` は、違反がなければ 0、違反があれば 1 で終わるため、CI や hook の合否に使える。
テスト範囲が要件を漏れなく覆うか、件数や工数が実現可能か、数値化された入退場基準が品質の合意として妥当か、中断基準と再開基準が要るか、工程名や ENV/DAT の ID に一致しない説明文の依存関係が日付と合うかは検出できない。検出できることとできないことの全部は、`skills/system-test-plan/SKILL.md` の「検査スクリプト」の節にある。

## Runbook の作成と検査 (runbook-writer)

`skills/runbook-writer` は、障害対応・オンコール・エスカレーション用の運用 Runbook (運用手順書) を統一形式で整備する Skill。
計画メンテナンスや定常作業の手順書には、`skills/doc-structure` の手順書テンプレート (`assets/outline-runbook.md` / `references/runbook-checklist.md`) を使う。
テンプレートを複製して必須の9章 (目的、適用範囲、監視ポイント、初動対応、エスカレーション、復旧手順、ロールバック、関係者連絡、参照先) を埋め、同梱の検査スクリプトで違反が 0 件になるまで直す。
完成サンプルは架空の予約サイトの本番運用を題材にし、監視の値、初動の操作、連絡順、復旧とロールバックの判断、関係者への連絡、参照先を具体例で示す。
手順は Claude Code、Codex、Antigravity、GitHub Copilot で同じで、置き場と呼び方だけが違う。

| エージェント | 置き場 | 呼び方 |
|---|---|---|
| Claude Code | プラグインを導入する。手動なら `.claude/skills/runbook-writer/` | `/docs-tools:runbook-writer` (手動配置では `/runbook-writer`) |
| OpenAI Codex | `.agents/skills/runbook-writer/` または `~/.agents/skills/runbook-writer/` | 依頼文で Skill の名前を挙げる |
| Google Antigravity | `.agents/skills/runbook-writer/` または `~/.gemini/config/skills/runbook-writer/` | 依頼文で Skill の名前を挙げる |
| GitHub Copilot | `.github/skills/runbook-writer/` または `~/.copilot/skills/runbook-writer/` | 依頼文で Skill の名前を挙げる |

リポジトリの直下で次を実行すると、完成サンプルを検査できる。違反の行は `[NG]` で始まり、最後に件数が出る。

```sh
python3 plugins/docs-tools/skills/runbook-writer/scripts/runbook-check.py \
  plugins/docs-tools/skills/runbook-writer/samples/runbook-sample.md
# 検査: plugins/docs-tools/skills/runbook-writer/samples/runbook-sample.md
# NG: 0件

python3 plugins/docs-tools/skills/runbook-writer/scripts/runbook-check.py \
  plugins/docs-tools/tests/fixtures/runbook-bad.md
# 検査: plugins/docs-tools/tests/fixtures/runbook-bad.md
# [NG] 必須の章「適用範囲」がありません
# [NG] 3行目: 運用の前提の表に「対象環境」がありません
# [NG] 7行目: 最終更新日「2026年3月12日」が 2026-03-12 の形式 (YYYY-MM-DD) の実在する日付ではありません
# [NG] 11行目: 未記入の印「TODO」が残っています
# [NG] 13行目: テンプレートの書き方の説明 (行頭が「>」の引用) が残っています。消す。人の発言などを引用するときは、コードブロックに入れる
# [NG] 17行目: 章「監視ポイント」の表に必須の列「正常値」、「警報の宛先」がありません
# [NG] 25行目: 未記入の印「<サービス名>」が残っています
# [NG] 27行目: エスカレーションの表に行がありません
# [NG] 44行目: 関係者連絡の表の1行目で「連絡先」が空です
# NG: 9件
```

`runbook-check.py` は、違反がなければ 0、違反があれば 1 で終わるため、CI や hook の合否に使える。
コマンドが実際の環境で動くか、監視の値が運用の実態に合うか、連絡先が今も使えるかは検出できない。検出できることとできないことの全部は、`skills/runbook-writer/SKILL.md` の「検査スクリプト」の節にある。

## 脅威モデリング報告書の作成と検査 (threat-model-writer)

`skills/threat-model-writer` は、構成図や設計書をもとに、保護資産、信頼境界、データフロー、STRIDE による脅威、リスク評価、対策、残存リスクの受容判断を1本の報告書にまとめる Skill。
Claude Code では `/docs-tools:threat-model-writer` で呼ぶ。ほかのエージェントの置き場と呼び方は、`skills/threat-model-writer/SKILL.md` の「置き場と呼び方」の節にある。
リポジトリで作業するエージェント向けの安全境界 `docs/SECURITY.md` を整えるときは、harness-ja の `security-model` を使う。

リポジトリの直下で次を実行すると、記入済みサンプルと不良例を検査できる。

```sh
python3 plugins/docs-tools/skills/threat-model-writer/scripts/threat-model-check.py \
  plugins/docs-tools/skills/threat-model-writer/samples/llm-agent-sample.md
# 検査: plugins/docs-tools/skills/threat-model-writer/samples/llm-agent-sample.md
# NG: 0件

python3 plugins/docs-tools/skills/threat-model-writer/scripts/threat-model-check.py \
  plugins/docs-tools/tests/fixtures/threat-model-bad.md
# 検査: plugins/docs-tools/tests/fixtures/threat-model-bad.md
# [NG] 必須の章「保護資産」がありません
# [NG] 39行目: 脅威 ID「T-02」が重複しています (最初は 38行目)
# [NG] 40行目: 脅威「T-03」に対策も受容判断もありません
# [NG] 52行目: 脅威「T-01」のリスク「低」が、影響度 2 × 発生可能性 3 の判定「高」と違います
# [NG] 60行目: 未記入の印「TODO」が残っています
# [NG] 61行目: 章「対策と担当・期限」が、脅威一覧に存在しない ID「T-09」を参照しています
# NG: 6件
```

脅威の見落とし、評価の妥当性、対策の効果は検出できない。検査に合格しても、設計レビューで人が確かめる。

## 障害報告書の作成と検査 (write-postmortem)

`skills/write-postmortem` は、障害の事実メモから、個人を責めない (blameless) 形式の障害報告書を作る Skill。
テンプレートを複製して必須の6章 (概要、影響範囲、タイムライン、根本原因、対応、再発防止策) を埋め、同梱の検査スクリプトで違反が 0 件になるまで直す。
手順は Claude Code、Codex、Antigravity、GitHub Copilot で同じで、置き場と呼び方だけが違う。

| エージェント | 置き場 | 呼び方 |
|---|---|---|
| Claude Code | プラグインを導入する。手動なら `.claude/skills/write-postmortem/` | `/docs-tools:write-postmortem` (手動配置では `/write-postmortem`) |
| OpenAI Codex | `.agents/skills/write-postmortem/` または `~/.agents/skills/write-postmortem/` | 依頼文で Skill の名前を挙げる |
| Google Antigravity | `.agents/skills/write-postmortem/` または `~/.gemini/config/skills/write-postmortem/` | 依頼文で Skill の名前を挙げる |
| GitHub Copilot | `.github/skills/write-postmortem/` または `~/.copilot/skills/write-postmortem/` | 依頼文で Skill の名前を挙げる |

リポジトリの直下で次を実行すると、完成サンプルを検査できる。違反の行は `[NG]` で始まり、最後に件数が出る。

```sh
python3 plugins/docs-tools/skills/write-postmortem/scripts/postmortem-check.py \
  plugins/docs-tools/skills/write-postmortem/samples/postmortem-sample.md
# 検査: plugins/docs-tools/skills/write-postmortem/samples/postmortem-sample.md
# NG: 0件

python3 plugins/docs-tools/skills/write-postmortem/scripts/postmortem-check.py \
  plugins/docs-tools/tests/fixtures/postmortem-bad.md
# 検査: plugins/docs-tools/tests/fixtures/postmortem-bad.md
# [NG] 必須の章「影響範囲」がありません
# [NG] 7行目: タイムラインに時間帯 (JST、UTC など) が書いてありません。章の1文目に書く
# [NG] 11行目: タイムラインの時刻「9:52」が 2026-03-10 09:30 の形式 (YYYY-MM-DD HH:MM、24時間制) の実在する日時ではありません
# ...
```

`postmortem-check.py` は、違反がなければ 0、違反があれば 1 で終わるため、CI や hook の合否に使える。
敬称のない人の名前、「様」の付いた名前とひらがなの名前、決まった語を使わずに人を責める書き方は検出できない。検出できることとできないことの全部は、`skills/write-postmortem/SKILL.md` の「検査スクリプト」の節にある。

## ライセンス

Apache License 2.0。`LICENSE` を参照。
