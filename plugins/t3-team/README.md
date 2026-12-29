# t3-team

T3 Code 上の複数スレッド・スレッドグループ・定期タスクを、**1本の窓口スレッド（`👑 Maestro`）と案件別の担当スレッド（既定2階層）**に整理し、ローカルの Markdown ファイル群（`RULES.md`・`agents/`・`handoffs/`・`routines/`）で長期運用するための T3 Code 専用プラグインです。

常駐スレッドによる案件状態の保持・定例レポートと、`delegate_task`（`isolation: "worktree"`）による並列コード編集・単発クロスレビューを住み分け、秘密情報混入や参照切れを防ぐオフライン検査スクリプト（`t3-team-check.py`）を同梱しています。

> 着想参考: Adriano Binhara 氏（`@binhara`）が公開している T3 Code 編成ワークフローの知見を参考に、2階層デフォルト・`worktree` 併用・機械検査付きの日本語オリジナル設計として書き起こしています。

## 収録物

| パス | 内容 |
|---|---|
| `SKILL.md` | T3 Code 環境確認・最小ヒアリング・承認ゲート付き編成・差分点検・疎通確認の手順 |
| `templates/RULES.md` | 全スレッド共通の承認境界・信頼境界（他エージェント承認代替禁止・外部入力データ扱い）・秘密情報ルール |
| `templates/agent.md` | 1画面で読める常駐スレッド役割シートのテンプレート |
| `templates/handoff.md` | セッションリセット（`freshContext`）をまたいで引き継ぐ現在地メモのテンプレート |
| `templates/routine.md` | `schedule_task` から参照される定期タスク手順書のテンプレート |
| `scripts/t3-team-check.py` | 秘密情報混入・未置換プレースホルダー・必須ガードレール欠落・参照切れを検査するオフラインスクリプト |
| `tests/test_t3_team_check.py` | `t3-team-check.py` の pytest 回帰テスト |

## インストール

### T3 Code 上の各エージェント（Codex / Antigravity / Claude Code 等）

リポジトリを clone し、T3 Code で使うエージェントの skills ディレクトリへ `plugins/t3-team` をフォルダごと配置します。

```sh
# Linux / macOS / WSL（共通の ~/.agents/skills/ へ配置する例）
mkdir -p ~/.agents/skills
cp -r mamezou-agent-kit/plugins/t3-team ~/.agents/skills/t3-team

# Claude Code プロバイダを使う場合
mkdir -p ~/.claude/skills
cp -r mamezou-agent-kit/plugins/t3-team ~/.claude/skills/t3-team

# Google Antigravity プロバイダを使う場合
mkdir -p ~/.gemini/config/skills
cp -r mamezou-agent-kit/plugins/t3-team ~/.gemini/config/skills/t3-team
```

```powershell
# Windows (PowerShell)
New-Item -ItemType Directory -Force "$HOME\.agents\skills" | Out-Null
Copy-Item -Recurse -Force "mamezou-agent-kit\plugins\t3-team" "$HOME\.agents\skills\t3-team"
```

Claude Code marketplace 経由でも導入できます。

```text
/plugin marketplace add mamezou/mamezou-agent-kit
/plugin install t3-team@mamezou-agent-kit
```

配置後、T3 Code のスレッドで「`t3-team` スキルで T3 Code を整理して」と依頼すると、環境確認とヒアリングから開始します。スレッドグループを使う場合は、あらかじめ T3 Code の `Settings → Labs → Thread groups` を有効にしておきます（無効のままでもタイトルプレフィックス方式で編成できます）。

## 検査スクリプトの実行例

Python 3.9 以上の標準ライブラリだけでオフライン動作します。

```sh
python3 plugins/t3-team/scripts/t3-team-check.py ~/t3-team
```

違反がなければ終了コード `0`、違反があれば行番号とルール ID（`T3T001`〜`T3T005`）を出力して終了コード `1` を返します。

## テスト

リポジトリ直下で次を実行します。

```sh
python3 -m pytest tests plugins/t3-team/tests
```

## ライセンス

Apache-2.0
