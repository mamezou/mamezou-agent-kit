# agent-audit

Claude Code・Google Antigravity (Gemini)・Gemini CLI・OpenAI Codex・OpenCode・GitHub Copilot・Cursor 等、**全 AI コーディングエージェント横断**で環境・履歴・コードベース・テスト・Backlog・コストの棚卸し監査を行う Skill 5 本です。

すべてのスキルは **読み取り専用・承認前ゲート** を原則とし、設定ファイルの書き換え・コード削除・PR 作成・Issue クローズは棚卸しレポートを人間が確認した後の別工程として分離しています。

## 収録 Skill

| Skill | 働き | 同梱スクリプト |
|---|---|---|
| `agent-env-audit` | 全 AI エージェントの設定・履歴保持期間（最低 6 ヶ月）の棚卸し、過去履歴からの CPU/RAM ボトルネック (`COMPUTE WINS`)・遅いツール呼び出し (`TOOL CALL WINS`)・頻出失敗パターンの Eval/ルール改善候補抽出 | `collect-agent-env.py`（Linux / macOS / Windows 対応・認証ファイル非読取・ホームパス正規化）、`audit-report-check.py`（レポート必須章・機密/絶対パス漏れ検査） |
| `slop-audit` | コードベース全体に溜まった AI 生成の不要コード（失敗しないテスト・無意味ラッパー・冗長コメント・不要レガシー互換・重複ロジック）をサンプリングなしで全件走査し、別エージェントで反証したレポートを返す | なし |
| `test-purge-audit` | テスト実行時間・Flaky 傾向のベースライン計測と直近 30 日の実 CI 失敗からの `GOOD TEST` 保護を行い、残存テストを `keep / trim / delete` に棚卸しする | なし |
| `backlog-triage` | Open PR / Open Issue を直近 7 日のメンテナ更新を除外したうえで全件照合し、クローズ候補内訳・迷った 20 件・コメント案 3 種・優先 Open 項目 TOP 10 を承認用レポートで返す | なし |
| `cost-latency-audit` | 重複 DB クエリ・過剰取得・キャッシュ欠如・巨大ペイロード・過剰ログ・不要ジョブを棚卸しして別エージェントで反証する（課金・認証・マイグレーション・データ削除は `HUMAN_GATE` で自動変更禁止） | なし |

## インストール

### Claude Code (marketplace)

```
/plugin marketplace add mamezou/mamezou-agent-kit
/plugin install agent-audit@mamezou-agent-kit
```

### SKILL.md 対応エージェント (Antigravity / Codex / GitHub Copilot など)

`plugins/agent-audit/skills/` 配下の Skill フォルダを、使うエージェントの skills ディレクトリ（`.agents/skills/`、`~/.agents/skills/`、`~/.gemini/config/skills/`、`.github/skills/` 等）へ配置します。Antigravity CLI (`agy`) では `agy plugin install mamezou-agent-kit/plugins/agent-audit` でも導入できます。

```sh
# Linux / macOS / WSL の例
mkdir -p ~/.agents/skills
cp -r mamezou-agent-kit/plugins/agent-audit/skills/* ~/.agents/skills/
```

```powershell
# Windows (PowerShell) の例
New-Item -ItemType Directory -Force "$HOME\.agents\skills" | Out-Null
Copy-Item -Recurse -Force "mamezou-agent-kit\plugins\agent-audit\skills\*" "$HOME\.agents\skills\"
```

## 同梱スクリプトの実行例

Python 3.9 以上の標準ライブラリだけでオフライン動作します。

```sh
# Linux / macOS / WSL: 全 AI エージェントの設定・履歴保持状態を機械収集
python3 plugins/agent-audit/skills/agent-env-audit/scripts/collect-agent-env.py --markdown

# 棚卸しレポートの必須章と機密・絶対パス漏れを検査
python3 plugins/agent-audit/skills/agent-env-audit/scripts/audit-report-check.py path/to/report.md
```

```powershell
# Windows (PowerShell)
py -3 plugins\agent-audit\skills\agent-env-audit\scripts\collect-agent-env.py --markdown
```

## テスト

リポジトリ直下で次を実行すると、プラグインマニフェスト整合性テストと `agent-audit` 同梱スクリプトの回帰テストを実行できます。

```sh
python3 -m pytest tests plugins/agent-audit/tests
```

## ライセンス

Apache-2.0
