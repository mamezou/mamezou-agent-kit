---
name: architecture-diagram
description: クラウドとオンプレミス(事務所・自宅)の構成図を作る・直す・レビューするときに使う。「構成図」「アーキテクチャ図」「ネットワーク図」「draw.io」「概念図」「図をレビュー」で発動する。誰が何を判断する図かを先に決め、実在する境界と公式アイコンで描き、AI的な装飾(パステル背景、角丸カード反復、色帯付き注記、造語ラベル、区別のない矢印)を排する。
---

# 構成図の作り方

判断に使える図を作る。「何を置くか」より先に「誰が何を判断する図か」を決める。

## 手順

1. **図の要否**: 構造と接続関係を示すときだけ図にする（文章で足りるなら文章）。概念図（全体を描かない説明図）は伝える要素だけに絞り、実装済み/未実装・凡例・線種区別を入れず、複数案比較は1枚に並べる。
2. **目的を一文で定義**: 読者・判断事項・見た後の行動を決める（不明なら推測せずユーザーに聞く）。
3. **実在する境界を先に配置**: AWS はクラウド＞アカウント（単一なら省略可）＞リージョン＞VPC＞AZ＞サブネット、Azure はテナント＞サブスクリプション＞VNet＞サブネット、オンプレミスは拠点＞セグメント(VLAN/サブネット)＞機器（または拠点＞物理ホスト＞VM）の1系統入れ子。構成にない境界や役割箱を作らない。
4. **要素と公式アイコン配置**: 左から右へ並べ公式アイコンを使う（オンプレミスは draw.io 内蔵セットを統一使用）。構成にない要素を足さない。
5. **接続線・凡例**: 直線・直角で線種と動作ラベル（名詞句）により経路を区別し、2線種以上なら凡例を置く。
6. **引き算**: 白背景・直角・細線。色は意味を決めた枠線と線のみ。説明文は本文へ移す（詳細ルール・アンチパターン集・指示テンプレートは `${CLAUDE_SKILL_DIR}/references/antipatterns-and-prompts.md`）。
7. **保存・検査・PNG 目視**: `${CLAUDE_SKILL_DIR}/references/drawio.md` に従い `.drawio` を保存し、`python3 "${CLAUDE_SKILL_DIR}/scripts/check-drawio.py" <図>` で検証後、`bash "${CLAUDE_SKILL_DIR}/scripts/export-png.sh" <図>` で PNG 書き出しして自分の目で確認する。
8. **完了報告**: PNG 目視有無、描かなかった実構成要素、省略値、ガイド外の検索アイコン/箱、迷った箇所、ガイド指定の報告事項を伝える。

## テンプレートの選択

判断事項に合うテンプレートを写し、実構成にない要素を消して名称と値を替える（使用前に `${CLAUDE_SKILL_DIR}/references/patterns.md` を読む）。

| 判断したいこと | テンプレート(`${CLAUDE_SKILL_DIR}/assets/patterns/`) |
|---|---|
| AWS 3 層構成(ALB・ECS/EC2・RDS)で、層の間の通信をどこまで許可しているか | `aws-3tier.drawio` |
| AWS で 1 つの AZ が止まっても処理が続くか | `aws-multi-az.drawio` |
| Azure で 1 つのゾーンが止まっても処理が続くか | `azure-zone-redundant.drawio` |
| オンプレミスとの回線が止まったとき、どの経路に移るか(ExpressRoute と VPN) | `hybrid-expressroute-vpn.drawio` |
| Azure ハブ&スポークで、公開入口・外向き・管理の通信がどこを通るか | `azure-hub-spoke.drawio` |
| オンプレミスと Azure の間で、ID 連携・DNS・バックアップがどの経路を通るか | `hybrid-onprem-azure.drawio` |
| 上記以外・オンプレミス単体 | 下の「参照」の `template-*.drawio` から組み立てる（AWS ハイブリッドは `aws-multi-az.drawio` 起点） |

`azure-hub-spoke.drawio` と `hybrid-onprem-azure.drawio` は、使う前に `${CLAUDE_SKILL_DIR}/references/azure-topology-guide.md`(選定基準・差し替え・経路の読み方)を読む。記入例は `${CLAUDE_SKILL_DIR}/samples/azure-hub-spoke-ec.drawio` と `${CLAUDE_SKILL_DIR}/samples/hybrid-onprem-azure-factory.drawio`。

## 配置・凡例・命名の規約

- **可用性ゾーン**: AWS は AZ 枠の中にサブネット。Azure はサブネットがゾーンをまたぐためサブネットの中にゾーン枠。
- **ロードバランサー**: AWS は VPC 内・AZ 枠外に1つ（SG 枠を描く図は public サブネットごと）。Azure Application Gateway は専用サブネット内。
- **親子関係**: 枠内要素は `parent` を枠 id にし相対座標で書く。
- **WAF**: 通信経路に挟まず VPC/VNet 外へ置き関連付け先へ破線（凡例に「通信は通らない」）。
- **DB・キュー**: マネージドサービスは VPC/VNet 外、RDS/Aurora は DB サブネット内。閉域接続は AWS VPC エンドポイント / Azure Private Endpoint をサブネット内へ明示し注記で省略しない。
- **接続手段**: AWS IGW/VGW は中心を VPC 枠線へ合わせ、Azure GW は `GatewaySubnet` 内、拠点はクラウド外左側。
- **凡例・命名**: 2線種以上で右下に置き注記と行分け（常用＝実線、予備＝破線）。id は `subnet-app-a`/`edge-alb-web-a` 形式、枠ラベルは実環境名と CIDR。

## セキュリティと可用性の確認

実構成が満たさない項目は理想形へ改変せず完了時に指摘として伝える。

- [ ] インターネット入口が WAF 関連付け済みロードバランサーを通る
- [ ] アプリと DB がインターネット直接到達サブネットにない
- [ ] DB・キュー経路が閉域か公開か分かる
- [ ] 1 ゾーンを隠しても入口から DB まで経路がつながる
- [ ] DB 待機系の場所またはゾーン冗長が分かる
- [ ] 拠点接続の予備経路の有無が分かる

## コアルール・確認

- 構成全体と通信経路を1枚に入れ、実在境界のみ描く（リージョンサービスを VPC 内に入れない、外部サービスはクラウド外）。
- 白背景＋枠線、公式アイコンの色・縦横比厳守、全テキストに同一フォント明示、`.drawio` 正本から PNG 再生成、公開する図・社外へ出す図に顧客名・固有リソース名・ローカルパス・個人名を含めない。
- タイトルだけで主題と判断事項が分かり、図だけで判断事項に答えられ、重なり・文字切れ・無意味な装飾（色帯注記・パステル角丸カード反復・造語ラベル・錠剤ラベル）がないことを PNG で確認する。

## 参照(必要なときだけ読む)

※ 非 Claude Code 環境では `${CLAUDE_SKILL_DIR}` をこの `SKILL.md` があるフォルダへ読み替える。

| 場面 | 読むもの |
|---|---|
| 図全般の原則・SVG 埋め込み / アンチパターン集・指示の型 | `${CLAUDE_SKILL_DIR}/references/principles.md`、`${CLAUDE_SKILL_DIR}/references/antipatterns-and-prompts.md` |
| AWS 図を描く・確認/レビューする | `${CLAUDE_SKILL_DIR}/references/aws-guide.md`、`${CLAUDE_SKILL_DIR}/references/aws-checklist.md`、`${CLAUDE_SKILL_DIR}/assets/template-aws.drawio` |
| Azure 図を描く・確認/レビューする | `${CLAUDE_SKILL_DIR}/references/azure-guide.md`、`${CLAUDE_SKILL_DIR}/references/azure-checklist.md`、`${CLAUDE_SKILL_DIR}/assets/template-azure.drawio` |
| オンプレミス・自宅の図を描く・確認/レビューする | `${CLAUDE_SKILL_DIR}/references/onprem-guide.md`、`${CLAUDE_SKILL_DIR}/references/onprem-checklist.md`、`${CLAUDE_SKILL_DIR}/assets/template-onprem.drawio` |
| XML・フォント・接続線・PNG 書き出し / パターン詳細 | `${CLAUDE_SKILL_DIR}/references/drawio.md`、`${CLAUDE_SKILL_DIR}/references/patterns.md` |
| アイコン検索・XML 検査・PNG 書き出しスクリプト | `${CLAUDE_SKILL_DIR}/scripts/find-icon.sh`、`${CLAUDE_SKILL_DIR}/scripts/check-drawio.py`、`${CLAUDE_SKILL_DIR}/scripts/export-png.sh` |
