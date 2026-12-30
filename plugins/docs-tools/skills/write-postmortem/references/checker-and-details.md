# 障害報告書 事実メモ例・blameless 書き換え・検査仕様・エージェント別配置

このファイルは `write-postmortem/SKILL.md` の補足リファレンスである。事実メモの項目と例、blameless 表現の書き換え例、`scripts/postmortem-check.py` の全検査項目・非検出項目、および対応エージェント別の配置パスをまとめる。

## 入力（事実メモ）の項目と例

| 事実 | 使う章 | 例 |
|---|---|---|
| 異常の始まりと終わりの日時・時間帯 | 概要、影響範囲、タイムライン | 2026-03-10 09:52〜10:39 (JST) |
| 影響機能、利用者数、要求数、データ影響 | 影響範囲 | 予約確定とログイン、約 4,200 人、データ損失なし |
| 時刻つきの出来事（変更反映・検知・着手・原因特定・復旧・確認） | タイムライン、対応 | 09:58 警報、10:22 設定戻し開始 |
| 直接原因と防げなかった理由 | 根本原因 | 接続上限既定値が変更。レビュー画面に生成後値が出なかった |
| 再発防止策の案・担当チーム・期限 | 再発防止策 | 生成後設定値の差分表示、基盤チーム、2026-03-31 |
| 事実の出どころ（監視・ログ・チャット・変更記録） | 全章 | エラー率はアクセスログから集計 |

```text
3/10 朝、予約サイトで 503 が多発。09:52 ごろから。監視の警報は 09:58。
当番が 10:12 に DB の接続待ちを確認。09:30 に入れたテンプレート更新が怪しい。
10:22 に設定を戻し始め、10:39 に全台反映でエラー率が戻った。
接続上限の既定値が 100 から 10 に変わっていた。レビューでは版の番号しか見えていなかった。
対策案: 生成後の設定値の差分を出す (基盤、3月末)、接続数の監視 (運用、3/20)。
```

## blameless 表現の書き換え例

| 避ける書き方 | 書き換えの例 |
|---|---|
| 作業者のミスで、接続の上限が 10 になった | テンプレートの既定値の変更で、接続の上限が 10 になった |
| レビュー担当者が確認を怠った | レビューの画面に、生成後の設定値の差分が出なかった |
| 担当が手順を守らなかった | 手順書に、設定を戻す手順がなかった |
| 再発防止策: 担当者に注意を徹底させる | 再発防止策: 生成後の設定値の差分をレビューの画面に表示する |
| 担当: Aさん | 担当: 基盤チーム |

## 検査スクリプト詳細仕様 (`scripts/postmortem-check.py`)

### 検出すること
- 必須6章が `##` 見出しで1回ずつ決まった順にない
- タイムライン章に時間帯（JST/UTC/GMT/日本時間/協定世界時）がない、最初の表に「時刻」列/行がない、時刻が `YYYY-MM-DD HH:MM` の実在日時でない、古い順でない
- 再発防止策章の最初の表に「担当」「期限」列/行がない、担当が空または `未定`/`TBD`/`調整中` 等、期限が `YYYY-MM-DD` の実在日付でない
- 人を敬称（さん・氏・君）で呼んでいる（「お客さん」「皆さん」「摂氏」「華氏」は除外）
- 人を指す語（担当者・作業者・操作者・オペレーター・新人・当事者・レビュアー・開発者・運用者・管理者・担当・当番 等）または敬称付き名前と、責める語（ミス・過失・のせい・責任・誤操作・反省）が同じ文または表の同じセルにある
- 単体で責める語（怠る形・確認不足・注意不足・不注意・不手際・気の緩み・うっかり・犯人・戦犯・落ち度・怠慢・始末書・懲戒・処罰・人の処分表現）がある（物の処分は除外）
- 未記入印（`TODO`/`TBD`/`FIXME`/`XXX`/`未記入`/`要記入`/`○○`/`{{...}}`/日本語 `<...>` 等。不等号組は除外）とテンプレート引用 (行頭 `>`) の消し忘れ（人の発言やログはコードブロックに入れる）
- 表セル内の `\|` は文字 `|` として扱う

### 検出できないこと
- 敬称のない人名（「田中が〜」）、様/殿やひらがな名＋さん、辞書外の人を責める表現（「担当の判断が甘かった」等）、事実の正しさと内容の過不足、コードブロック・インラインコード内（ログ貼り付け時は人名を伏せる）

## 対応エージェント別の使い方

`write-postmortem/` フォルダごと各エージェントの skills ディレクトリへ置く（python3 3.8 以上が必要）。

| エージェント | 置き場 (プロジェクト共有) | 置き場 (個人) | 呼び方 | 検査スクリプトのパスの例 |
|---|---|---|---|---|
| Claude Code (プラグイン) | `/plugin install docs-tools@mamezou-agent-kit` で導入 | 同左 | `/docs-tools:write-postmortem` | `${CLAUDE_SKILL_DIR}/scripts/postmortem-check.py` |
| Claude Code (手動配置) | `.claude/skills/write-postmortem/` | `~/.claude/skills/write-postmortem/` | `/write-postmortem` | `${CLAUDE_SKILL_DIR}/scripts/postmortem-check.py` |
| OpenAI Codex | `.agents/skills/write-postmortem/` | `~/.agents/skills/write-postmortem/` | 依頼文で Skill 名を挙げる | `.agents/skills/write-postmortem/scripts/postmortem-check.py` |
| Google Antigravity | `.agents/skills/write-postmortem/` | `~/.gemini/config/skills/write-postmortem/` (または `~/.agents/skills/write-postmortem/`) | 依頼文で Skill 名を挙げる | `.agents/skills/write-postmortem/scripts/postmortem-check.py` |
| GitHub Copilot | `.github/skills/write-postmortem/` (または `.agents/skills/write-postmortem/`) | `~/.copilot/skills/write-postmortem/` | 依頼文で Skill 名を挙げる | `.github/skills/write-postmortem/scripts/postmortem-check.py` |

送付前に `/docs-tools:draft-precheck` を通してよい。
