---
name: verify-init
description: "リポジトリに、変更後のローカル検査・異常系検証・証跡報告を行う verify スキルを配置する。現物のテスト構成から最小限の SKILL.md を作る。「verify スキルを作って」「自己検証を入れて」「/harness-ja:verify-init」で呼び出す。"
---

# verify スキルの配置

変更後に毎回実行できる軽い自己検証スキル `verify` を、現物の設定・テスト構成から作成する。

## 配置先と注意

- **複数エージェント共用 (推奨)**: `<リポジトリルート>/.agents/skills/verify/SKILL.md` (Codex / Antigravity / Devin CLI / GitHub Copilot が検出。`.agents/` は `.claude/` 保護 hook の対象外になる)
- **Claude Code**: `.claude/skills/verify/SKILL.md`、または承認後に `.claude/skills/verify` を `../../.agents/skills/verify` へのディレクトリリンクにする (ファイル単位のリンクや複製は使わない)
  - ルートの `.claude/skills/verify/` は Claude Code 同梱の `/verify` を置き換え、文書・テスト以外のコミット直前に自動実行の対象になるため、短時間で終わる検査に絞る
  - サブディレクトリ (`apps/web/.claude/skills/verify/` 等) への配置は、ルート起動の他エージェントからは自動検出されない場合がある
  - `.claude/` 配下への作成・編集・リンク作成は、`.claude/harness.json` の `harnessChange.token` (既定 `[harness-go]`) だけの行による承認後に行う

## 手順

1. `package.json`・`pyproject.toml`・`Makefile`・CI 定義・`CLAUDE.md`・`docs/SECURITY.md` を読み、**外部や稼働中ホストへ接続せずに動く**ビルド・静的検査・単体テストのコマンドを特定する。推測で存在しないコマンドを書かない。既存の `verify` があれば差分で更新する。
2. 次の雛形の `<...>` を埋めた完成案と配置先を依頼者に示し、承認後に 1 回で配置する (Ansible `--check` や `terraform plan` など実環境へ接続・秘密情報を参照しうるコマンドは、依頼者が明示許可した対象以外入れない)。

````markdown
---
name: verify
description: "コード・設定の変更後にローカル検査と異常系確認を実行し、証跡を報告する。文書やコメントだけの変更では使わない。"
---

1. `<ローカルのビルド・静的検査・単体テストのコマンド>` を実行する。
2. 今回の変更が壊れそうな入力・境界条件・失敗経路を考え、ローカルで実際に試す。
3. 検証で自分が作成した一時ファイルやプロセスだけを片付ける (既存の未追跡ファイルは消さない)。
4. 実行したコマンド、結果の要点 (秘密情報は除く)、試した壊し方、未検証の範囲を報告する。

稼働中ホストや本番環境への接続・適用・外部送信は行わない。
````

  - **SDD 運用案件 (`docs/sdd.json` または `docs/requirements/` がある場合)**: 生成する `verify` スキルの手順に次の 2 点を含める。
    - `sdd-check.py` がリポジトリ内に配置済み (`.agents/skills/sdd-check/scripts/sdd-check.py` や `.claude/skills/sdd-check/scripts/sdd-check.py` 等) の場合は、`--code --diff` を付けた実行 (`python3 .agents/skills/sdd-check/scripts/sdd-check.py docs/sdd.json --code --diff`、`docs/sdd.json` が無い構成では `docs --code --diff`) により、フィーチャーブランチ上の変更差分 (コミット済み差分＋未コミット変更) と仕様書・コード・テスト内の `AC-*` 証跡の整合を検査すること
    - 変更したテストのアサーションが対象 `AC-*` の条件を実質的に満たしているか (コメントにタグを書いただけの形骸化テストでないか) の確認

3. 配置した手順 1 の検査コマンドを実際に 1 回実行し、通ることと所要時間・未検証の範囲を報告する。
