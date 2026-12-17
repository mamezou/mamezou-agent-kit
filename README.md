# mamezou-agent-kit

mamezou が公開している AI エージェント向けの Skill・エージェント・hook 集です。SKILL.md 形式に対応する各種エージェントで利用でき、Claude Code ではこのリポジトリを marketplace として登録して必要なプラグインだけをインストールできます。

| プラグイン | 種類 | 働き |
|---|---|---|
| [harness-ja](plugins/harness-ja/) | hook | クラウド変更コマンド(az / aws / cdk)は、手順書の Read と `[change-go: <案件>]` だけの行がなければ実行させない。`.claude/` 配下の書き換えは、`[harness-go]` だけの行がなければ実行させない。人に届く送信・投稿のツールは既定で止め、送付文面の内部パスやローカル拡張子も止める。正式資料向けの語彙・日付検査は任意。hook の変更案を、過去の会話の記録で試してから入れる道具を含む |
| [architecture-diagram](plugins/architecture-diagram/) | Skill | 構成図を draw.io で描くときの手順・原則・チェックリスト・テンプレート(AWS / Azure / オンプレミス) |
| [pptx-design](plugins/pptx-design/) | Skill | PowerPoint(.pptx)の視覚設計・ネイティブ図表・変形(Morph)と微小距離アニメーション制御・見せる資料から配る資料への変換・Copilot in PowerPoint 用カスタムスキル出力 |
| [docs-tools](plugins/docs-tools/) | エージェント + Skill | 文書作業の分担。差分レビュー・リポジトリ調査の読み取り専用エージェント、長い資料の構成の骨子と点検、計画の図解ページ作成、送付文面の実例利用と型と送付前チェック、作業ログ、前のセッションの会話の記録の検索、Codex CLI / Antigravity CLI (Gemini) へのクロスレビュー依頼 |

hook は操作と応答を検査して止める道具、Skill は作業のときに読み込まれる知識、エージェントは調査やレビューを引き受ける読み取り専用の分担先です。

## インストール

Claude Code を起動し、次のコマンドを実行します。install は必要なプラグインの分だけ実行します。

```
/plugin marketplace add mamezou/mamezou-agent-kit
/plugin install harness-ja@mamezou-agent-kit
/plugin install architecture-diagram@mamezou-agent-kit
/plugin install pptx-design@mamezou-agent-kit
/plugin install docs-tools@mamezou-agent-kit
```

harness-ja の導入後、利用者は利用側プロジェクトで `/harness-ja:harness-init` を実行します。
`/harness-ja:harness-init` はサンプル設定を複製するので、利用者はプロジェクト固有の設定
(手順書の場所、必読資料、送付文面の置き場)に書き換えて使います。設定ファイルがなければ hook は何もしません。
詳細は各プラグインの README を参照してください。

## 動作環境

- Linux(bash、GNU coreutils、`jq`)。macOS は未検証
- architecture-diagram の PNG 書き出しには Draw.io Desktop が必要(プラグインの README 参照)
- pptx-design の OOXML 検査・変換は python3(標準ライブラリのみ)で動作し、PNG 書き出しには LibreOffice + `pdftoppm`(Windows は PowerPoint)を使う(プラグインの README 参照)
- docs-tools の `/docs-tools:codex-review` には Codex CLI が必要。利用者が明示して呼んだときだけ使い、成果物を外部サービスへ送る点を承知のうえで使う(プラグインの README 参照)

## ライセンス

Apache-2.0
