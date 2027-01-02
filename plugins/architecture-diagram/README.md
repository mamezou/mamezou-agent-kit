# architecture-diagram

判断に使える構成図を draw.io で描くための Agent Skill。クラウドとオンプレミス(事務所・自宅)のネットワークに対応する。
誰が何を判断する図かを先に決める。実在する境界と公式アイコン(オンプレミスは draw.io 内蔵のアイコン)で描き、AI 生成にありがちな装飾
(パステル背景、角丸カードの反復、色帯付き注記、造語ラベル、区別のない矢印、公式アイコンの着色)を排する。

ガイド・チェックリスト・テンプレートは AWS、Azure、オンプレミスに対応。いずれも draw.io 内蔵のアイコン
(`mxgraph.aws4`、`azure2`、`mxgraph.cisco19` と `mxgraph.vvd`)で描けるため、アイコンセットの別途ダウンロードは不要。

## 使い方

Claude Code では、marketplace から導入する。Claude Code を起動し、次の2行を実行する。

```
/plugin marketplace add mamezou/mamezou-agent-kit
/plugin install architecture-diagram@mamezou-agent-kit
```

「構成図」「draw.io」「図をレビュー」を含む依頼で読み込まれる。手動で呼ぶときの名前は
`/architecture-diagram:architecture-diagram`。

SKILL.md 形式に対応する他のエージェントで使う場合は、リポジトリを clone し
`plugins/architecture-diagram/` を各エージェントの skills ディレクトリへ置く。
配置先は GitHub Copilot が `.github/skills/` または `~/.copilot/skills/`、
Codex と Antigravity が `.agents/skills/` または `~/.agents/skills/`
(Antigravity は `~/.gemini/config/skills/` や `agy plugin install` も使える)。

```sh
git clone https://github.com/mamezou/mamezou-agent-kit

# GitHub Copilot(プロジェクト共有)
mkdir -p .github/skills
cp -r mamezou-agent-kit/plugins/architecture-diagram .github/skills/architecture-diagram

# Codex / Antigravity / Copilot 共通(個人)
mkdir -p ~/.agents/skills
cp -r mamezou-agent-kit/plugins/architecture-diagram ~/.agents/skills/architecture-diagram

# Claude Code(marketplace を使わない手動配置)
mkdir -p ~/.claude/skills
cp -r mamezou-agent-kit/plugins/architecture-diagram ~/.claude/skills/architecture-diagram
```

## 見本

この Skill を使って描いた図。どれも架空の構成である。`samples/` に、編集元の `.drawio` と PNG がある(施設予約サイト、EC サイト、生産管理は `.drawio` だけ)。

### AWS: 受注サイト

![受注サイトの AWS 構成と AZ 障害時に残る経路](samples/aws-web.png)

読み手は受注サイトの開発・運用の担当者。1 つの AZ が止まっても受注を続けられるかを判断する。

### AWS: 施設予約サイト(3 層構成)

[`samples/aws-3tier-reservation.drawio`](samples/aws-3tier-reservation.drawio) を draw.io で開く。
構成テンプレート `aws-3tier.drawio` のアプリ層を EC2、DB を RDS for MySQL に替え、ALB のアクセスログを保管する Amazon S3 を足した例である。

読み手は予約サイトの運用とセキュリティの担当者。予約 DB に届く通信が、アプリ層からのものだけかを判断する。

### Azure: 経費精算システム

![経費精算システムの Azure 構成と社外からの到達経路](samples/azure-internal.png)

読み手は情報システムの担当者。社外から入る経路が、事務所のサイト間 VPN と管理者の Azure Bastion の 2 つだけかを判断する。

### Azure: EC サイト(ハブ&スポーク構成)

[`samples/azure-hub-spoke-ec.drawio`](samples/azure-hub-spoke-ec.drawio) を draw.io で開く。
構成テンプレート `azure-hub-spoke.drawio` に、架空の会社「あおば雑貨」の要件を記入した例である。

読み手は EC サイトの運用とセキュリティの担当者。外向き通信が Azure Firewall だけから出るかを判断する。

### ハイブリッド: 生産管理(オンプレミス連携構成)

[`samples/hybrid-onprem-azure-factory.drawio`](samples/hybrid-onprem-azure-factory.drawio) を draw.io で開く。
構成テンプレート `hybrid-onprem-azure.drawio` に、架空の会社「みなと精機」の要件を記入した例である。

読み手は情報システムの担当者。拠点との回線が止まったときに、どの業務が続くかを判断する。

2 つの見本の要件と、図での書き方の対応は [`references/azure-topology-guide.md`](references/azure-topology-guide.md) にある。

### オンプレミス: 小さな事務所のネットワーク

![事務所ネットワークの構成と、来客用 Wi-Fi から業務 PC・NAS への遮断](samples/onprem-office.png)

読み手は事務所の IT 担当者。来客用 Wi-Fi の端末が、業務 PC と NAS に届かないかを判断する。

## 構成テンプレート

`assets/patterns/` に、写して使うテンプレートがある。どれにも VPC / VNet とサブネットの枠、通信の線、凡例が入っている。
ほかに入っている要素は `references/patterns.md` の「選択基準」にある。
枠と中身は draw.io の親子関係にしてあり、枠を動かすと中のアイコンと線も動く。

| ファイル | 判断できること |
|---|---|
| `aws-3tier.drawio` | AWS 3 層構成(ALB・ECS/EC2・RDS)で、層の間の通信をどこまで許可しているか |
| `aws-multi-az.drawio` | AWS で 1 つの AZ が止まっても処理が続くか |
| `azure-zone-redundant.drawio` | Azure で 1 つのゾーンが止まっても処理が続くか |
| `hybrid-expressroute-vpn.drawio` | ExpressRoute が止まったとき、サイト間 VPN に移れるか |
| `azure-hub-spoke.drawio` | Azure ハブ&スポーク構成で、公開入口・外向き・管理の通信がどこを通るか |
| `hybrid-onprem-azure.drawio` | オンプレミスと Azure の間で、ID 連携・DNS・バックアップがどの経路を通るか |

選び方、配置・凡例・命名の規約、要素の差し替え方は `references/patterns.md` にある。
PNG は同梱していない。draw.io で開くか、`scripts/export-png.sh` で書き出す。

### AWS 3 層構成テンプレートの使い方

1. テンプレートを写す。

   ```sh
   cp plugins/architecture-diagram/assets/patterns/aws-3tier.drawio aws-myapp.drawio
   ```

2. draw.io で開き、タイトル、CIDR、AZ 名を実際の値に替える。実構成にない要素(AWS WAF、NAT ゲートウェイなど)は、つながる線と、使わなくなった凡例・注記ごと消す。
3. アプリ層が EC2 なら、`app-a` と `app-c` の style の `mxgraph.aws4.ecs_task` を `mxgraph.aws4.instance2` に替え、ラベルも直す。
4. 赤い枠(セキュリティグループ)の名称、送信元、ポートを実際の設定に替え、線のラベルのポートも同じ値にする。同じ名前の枠と線は AZ ごとにあるので、両方を直す。
   ALB は 1 つだが、枠が AZ をまたがないように、パブリックサブネットごとに描いてある。AWS WAF の関連付けの破線も両方の ALB へ引いてある。
   鍵の印が付き、名称に「サブネット」とある緑と青緑の枠はサブネットである。赤い枠には印がない。
5. 検査する。必要な要素と、ALB → アプリ層 → RDS の線の不足を報告する。

   ```sh
   python3 plugins/architecture-diagram/scripts/check-drawio.py --profile aws-3tier aws-myapp.drawio
   ```

6. PNG を書き出し、文字や線の重なりを目で確認する。

   ```sh
   bash plugins/architecture-diagram/scripts/export-png.sh aws-myapp.drawio
   ```

エージェントに頼むときは「AWS 3 層構成のテンプレートで、このシステムの構成図を描いて」のように依頼する。

### Azure ハブ&スポーク・オンプレミス連携テンプレートの使い方

[`references/azure-topology-guide.md`](references/azure-topology-guide.md) に、2 つの構成の選び方、要件別の差し替え、通信経路の読み方、セキュリティと可用性の確認項目がある。
写して値を替えたら、次のように検査する。

```sh
cp plugins/architecture-diagram/assets/patterns/azure-hub-spoke.drawio azure-myapp.drawio
python3 plugins/architecture-diagram/scripts/check-drawio.py --profile azure-hub-spoke azure-myapp.drawio
```

オンプレミス連携では、`hybrid-onprem-azure.drawio` と `--profile hybrid-onprem-azure` を使う。

### 図の検査

描いた図は次のコマンドで検査できる。`python3` の標準ライブラリだけで動き、ネットワークへは接続しない。

```sh
python3 plugins/architecture-diagram/scripts/check-drawio.py --profile aws <図の .drawio>
```

XML の破損、id の参照切れ、フォント指定の漏れ、凡例にない線種、枠の中にあるのに枠の子になっていない要素を報告する。`--profile`(`aws`、`aws-3tier`、`azure`、`azure-hub-spoke`、`hybrid`、`hybrid-onprem-azure`)を付けると、構成に必要な要素の不足も報告する。
文字や線の重なりは検査できないため、PNG を目で確認する。

テンプレートと検査スクリプトのテストは、リポジトリの直下で `python3 -m pytest tests/test_architecture_diagram_patterns.py` を実行する。

## 中身

| パス | 内容 |
|---|---|
| `assets/patterns/` | 構成テンプレート(AWS 3 層、AWS マルチ AZ、Azure ゾーン冗長、Azure ハブ&スポーク、ハイブリッド 2 種) |
| `references/azure-topology-guide.md` | Azure ハブ&スポーク構成とオンプレミス連携構成の選び方、差し替え、通信経路の読み方、確認項目、見本の要件 |
| `references/patterns.md` | 構成テンプレートの選択基準、配置・凡例・命名の規約、セキュリティと可用性の観点、差し替え方 |
| `scripts/check-drawio.py` | 図の XML、参照、フォント、凡例、必要な要素を検査する |
| `SKILL.md` | 手順、原則、AI っぽい図の癖と直し方、AI に描かせる指示の型、確認項目 |
| `references/principles.md` | 図全般の原則、デザイン、フォント、SVG 埋め込み、公開前チェック |
| `references/aws-guide.md` | AWS 公式の色、グループ、アイコン、サービスごとの描き方、アイコン名の表、レイアウト |
| `references/aws-checklist.md` | AWS 図の確認チェックリスト |
| `references/azure-guide.md` | Azure の境界、色、内蔵アイコン、レイアウト |
| `references/azure-checklist.md` | Azure 図の確認チェックリスト |
| `references/onprem-guide.md` | オンプレミス・自宅ネットワークの枠の決め方、内蔵アイコン、線種、レイアウト、公開範囲 |
| `references/onprem-checklist.md` | オンプレミス・自宅ネットワーク図の確認チェックリスト |
| `references/drawio.md` | XML の書き方、線の接続点と経路、フォント、PNG 書き出し、アイコン名の検索、既存の図を直す手順 |
| `scripts/export-png.sh` | draw.io → PNG。XML の破損、圧縮保存、フォント指定の漏れ、出力寸法を検証する |
| `scripts/find-icon.sh` | 手元の draw.io に入っているアイコンの名前を検索する(AWS、Azure) |
| `assets/template-aws.drawio` | AWS 図のテンプレート。style 文字列を写す元 |
| `assets/template-azure.drawio` | Azure 図のテンプレート。style 文字列を写す元 |
| `assets/template-onprem.drawio` | オンプレミス図のテンプレート。style 文字列を写す元 |
| `samples/` | 見本の図(AWS、Azure、ハイブリッド、オンプレミス)。編集元の `.drawio` と、書き出した PNG(`aws-3tier-reservation`、`azure-hub-spoke-ec`、`hybrid-onprem-azure-factory` は `.drawio` だけ) |

## PNG 書き出しに必要なもの

`drawio`(Draw.io Desktop)、`ffmpeg`、`ffprobe`、`fontconfig`、`python3`、図で指定したフォント
(既定 `IPAPGothic`。環境変数 `DIAGRAM_FONT` で変更)。画面のない環境では `xvfb-run`。
アイコン名の検索(`scripts/find-icon.sh`)に必要なものは `python3` と、Draw.io Desktop 本体の `app.asar`。

エージェントから使うときは配置した Skill ディレクトリ内の `scripts/export-png.sh`(Claude Code では `${CLAUDE_SKILL_DIR}/scripts/export-png.sh`)を実行する。手で実行するときは
clone したリポジトリのパスで実行する。

```sh
bash plugins/architecture-diagram/scripts/export-png.sh <図の .drawio>
```

## ライセンス

Apache License 2.0。`LICENSE` を参照。
