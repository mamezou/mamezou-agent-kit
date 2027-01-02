# 構成テンプレートの選び方と規約

`${CLAUDE_SKILL_DIR}/assets/patterns/` のテンプレートを使うときに読む。描き方の細部は `aws-guide.md`、`azure-guide.md`、`onprem-guide.md`、`drawio.md` に従う。

テンプレートは架空の構成である。写してから、実構成にない要素を消し、名称・CIDR・リージョンを実際の値に替える。
テンプレートにあることを理由に、実構成にない要素を残さない。

## 選択基準

| 判断したいこと | テンプレート | 入っている要素 |
|---|---|---|
| AWS 3 層構成で、層の間の通信をどこまで許可しているか | `aws-3tier.drawio` | VPC、3 種類のサブネット × 2 AZ、ALB、AWS WAF、ECS、Amazon RDS、NAT ゲートウェイ、層ごとのセキュリティグループ |
| AWS で 1 つの AZ が止まっても処理が続くか | `aws-multi-az.drawio` | VPC、3 種類のサブネット × 2 AZ、ALB、AWS WAF、ECS、Amazon SQS と VPC エンドポイント、Amazon RDS、Site-to-Site VPN |
| Azure で 1 つのゾーンが止まっても処理が続くか | `azure-zone-redundant.drawio` | VNet、4 つのサブネット、2 ゾーン、Application Gateway、WAF ポリシー、VM、Service Bus、SQL Database、サイト間 VPN |
| オンプレミスとの回線が止まったとき、どの経路に移るか | `hybrid-expressroute-vpn.drawio` | 上の Azure の要素、データセンター、ExpressRoute(常用)、サイト間 VPN(予備) |
| Azure ハブ&スポークで、公開入口・外向き・管理の通信がどこを通るか | `azure-hub-spoke.drawio` | ハブ VNet、2 つのスポーク VNet、ピアリング、Application Gateway、WAF ポリシー、Azure Firewall、Azure Bastion、App Service、SQL Database、Private Endpoint、VM、Log Analytics、Azure Monitor |
| オンプレミスと Azure の間で、ID 連携・DNS・バックアップがどの経路を通るか | `hybrid-onprem-azure.drawio` | 拠点の 2 つのセグメント、ExpressRoute(常用)、サイト間 VPN(予備)、Microsoft Entra ID、AD DS、DNS Private Resolver、プライベート DNS ゾーン、Recovery Services コンテナー |
| style 文字列だけがほしい、またはオンプレミスだけの図 | `assets/template-*.drawio` | 枠、アイコン、線の例 |

- 1 枚で答える判断事項は 1 つにする。AZ 障害と回線障害の両方を判断するなら、図を 2 枚に分ける
- AWS の Web、アプリ、DB だけの構成は `aws-3tier.drawio` から始める。キューや拠点との接続があれば `aws-multi-az.drawio` から始める
- AWS とオンプレミスのハイブリッドは `aws-multi-az.drawio` から始める。Direct Connect を常用にするなら、下の「差し替え」に従う
- `azure-hub-spoke.drawio` と `hybrid-onprem-azure.drawio` は、選定基準、差し替え、経路の読み方を `azure-topology-guide.md` にまとめてある
- 該当するテンプレートがなければ、近いものを無理に使わず、`assets/template-*.drawio` から組み立てる

## 配置

| 要素 | AWS | Azure |
|---|---|---|
| リージョン | AWS Cloud の中に枠を描く | VNet の名称に書く。複数リージョンの図では枠を描く |
| VPC / VNet | リージョンの枠の中 | サブスクリプションの枠の中 |
| 可用性ゾーン | VPC の中に枠を描き、その中にサブネットを置く。サブネットは 1 つの AZ に属する | サブネットの中に枠を描く。サブネットはゾーンをまたぐ |
| ロードバランサー | VPC の中、AZ の枠の外に 1 つ。配置先のサブネットはラベルに書く。セキュリティグループの枠を描く図では、配置先のパブリックサブネットごとに描く | Application Gateway は専用サブネットの中。使うゾーンはラベルに書く |
| WAF | VPC の外、リージョンの中(CloudFront 用はリージョンの外)。関連付け先へ破線 | WAF ポリシーを VNet の外に置き、関連付け先へ破線 |
| DB | RDS と Aurora は DB 用サブネットの中。DynamoDB は VPC の外 | SQL Database は VNet の外。サブネットの Private Endpoint と結ぶ。`azure-hub-spoke.drawio` では、属するスポークのリソース グループの枠の中に置く |
| キュー | SQS は VPC の外、リージョンの中。閉域なら、アプリ用サブネットごとに置いた VPC エンドポイントと結ぶ | Service Bus は VNet の外。Private Endpoint と結ぶ(Premium が必要) |
| VPN | 仮想プライベートゲートウェイは、中心を VPC の枠の線に合わせる(インターネットゲートウェイも同じ) | VPN Gateway は `GatewaySubnet` の中 |
| 専用線 | Direct Connect はリージョンの枠の外、拠点との間 | ExpressRoute 回線はサブスクリプションの枠と拠点の間、ゲートウェイは `GatewaySubnet` の中 |
| 拠点 | AWS Cloud の枠の外、左側 | サブスクリプションの枠の外、左側 |

ExpressRoute 回線は、課金上はサブスクリプションに属するリソースである。テンプレートでは、接続プロバイダーを通る区間を示すため枠の外に置いている。
回線の所有者を判断する図では、所有するサブスクリプションの名称をラベルに書く。

枠の中の要素は、XML でもその枠の子にしてある(`parent` が枠の id、座標は枠の左上からの値)。枠を動かすと中身と線の経由点も動く。
要素を足すときも同じ形で書く。書き方は `drawio.md` の「枠と中身の親子関係」にある。

セキュリティグループは、許可の範囲が判断事項に関わる図でだけ描く(`aws-3tier.drawio`)。サブネットの枠の中に `#DD344C` の実線の枠を置き、対象のアイコンを枠の子にする。
枠の下段に、名称と許可するインバウンド通信を `許可: <送信元> から TCP <ポート>` の形で書く。同じセキュリティグループを複数の AZ で使うときは、同じ名称と許可を書いた枠を AZ ごとに置く。
ALB も同じで、枠が AZ をまたがないよう、パブリックサブネットごとに枠とアイコンを置く。ALB が 1 つであることは注記に書く。WAF の破線は、AZ ごとに描いた ALB のアイコンすべてへ引く。
通信の線には、どちらの AZ でも許可と同じポートのラベルを付ける。

サブネットの枠に付く鍵の印は、draw.io での名前が `group_security_group` だが、AWS のサブネットの印である。セキュリティグループの枠には印を付けない。
両方の枠を描く図では、取り違えを防ぐため、サブネットの名称の後に「サブネット」と書く(例: `app-private-a サブネット`)。
`aws-3tier.drawio` は、枠の色の意味(パブリックサブネット、プライベートサブネット、セキュリティグループ)も凡例に載せている。

WAF の破線は設定の関連付けで、通信の経路ではない。利用者からの線は、WAF を関連付けたロードバランサーへ直接引く。

## 凡例

- 線種が 2 つ以上なら凡例を置く。位置は右下、枠の外。注記は凡例の上の行に置き、横に並べない
- WAF などの関連付けの線には「設定の関連付け(通信は通らない)」と書く
- 凡例の見本は `line` 図形で描き、色・太さ・破線を図の中の線と同じにする
- 凡例には図で使った線種だけを載せる。使わなくなった線種は消す

| 意味 | AWS | Azure・ハイブリッド |
|---|---|---|
| 判断事項に関わる経路 | `#147EBA` 実線 太さ 2.5 | `#0078D4` 実線 太さ 2.5 |
| 障害時に使う予備の経路 | `#147EBA` 破線 `8 4` 太さ 2 | `#0078D4` 破線 `8 4` 太さ 2 |
| そのほかの通信 | `#414D5C` 実線 太さ 1.5 | `#404040` 実線 太さ 1.5 |
| 設定の関連付け | `#687078` 破線 `7 5` 太さ 2 | `#666666` 破線 `7 5` 太さ 1.5 |
| Azure Firewall を通る通信(`azure-hub-spoke.drawio`) | なし | `#5C2D91` 実線 太さ 2 |
| VNet ピアリング(`azure-hub-spoke.drawio`) | なし | `#666666` 実線 太さ 3、矢印なし |

## 命名

図に書く名称は、実環境の名称を優先する。次の規約は、名称が決まっていないときに使う。

| 対象 | 形 | 例 |
|---|---|---|
| 要素の id | `<種類>-<区別>` の英小文字とハイフン | `subnet-app-a`、`vm-1` |
| ラベルの id | `<要素の id>-label` | `alb-label` |
| 線の id | `edge-<始点>-<終点>` | `edge-alb-web-a` |
| 凡例の id | `legend-line-<意味>`、`legend-text-<意味>` | `legend-line-backup` |
| AWS のサブネット | `<用途>-private-<AZ の末尾>`、`public-<AZ の末尾>` | `app-private-a` |
| Azure のサブネット | `snet-<用途> サブネット` | `snet-pe サブネット` |
| ゲートウェイ用サブネット(Azure) | `GatewaySubnet` 固定 | `GatewaySubnet` |
| ゾーンの枠 | AWS は `AZ <AZ 名>`、Azure は `可用性ゾーン <番号>` | `AZ ap-northeast-1a` |
| ファイル | `<クラウド>-<主題>.drawio` | `aws-order.drawio` |

- 枠のラベルには、名称の次の行に CIDR を書く。VPC と VNet は同じ行でよい
- 拠点とクラウドの CIDR は重ねない。重なっていれば、図を直さずユーザーに伝える

## セキュリティと可用性の観点

図から答えられるかを確かめる。答えが実構成として「いいえ」のときは、図を理想の形に描き替えず、完了時に指摘として伝える。

セキュリティ

- [ ] インターネットから入る経路がすべて WAF を関連付けたロードバランサーを通る
- [ ] アプリと DB が、インターネットから直接届くサブネットにない
- [ ] DB とキューへの経路が閉域か公開かを、図の要素で判断できる(エンドポイントを省略していない)
- [ ] 拠点からの経路の終端と、届く先が分かる
- [ ] 外向き通信の出口が分かる(判断事項に関わる場合)
- [ ] 公開する図に、実環境の CIDR、アカウント ID、ホスト名が残っていない

可用性

- [ ] アプリが 2 つ以上のゾーンにあり、どちらにもロードバランサーから線がある
- [ ] DB の待機系の場所、またはゾーン冗長であることが分かる
- [ ] 1 つのゾーンを隠しても、入口から DB までの経路がつながる
- [ ] NAT ゲートウェイなどゾーンに属する要素が、1 つのゾーンだけに偏っていない
- [ ] 拠点との接続に予備の経路があるか、ないことが分かる
- [ ] 常用と予備の経路が、拠点側で同じ機器を通っていないかが分かる

## 差し替え

| 変えたいこと | 直す箇所 |
|---|---|
| 3 層構成のポートを替える | `sg-app-*` と `sg-db-*` の許可の記載と、`edge-alb-app-*`、`edge-app-*-rds` のラベルを同じ値にする。ALB の受信ポートは `sg-alb-*` と `edge-igw-alb-*` を直す |
| ECS を EC2 にする | `aws-3tier.drawio` は `app-*`、`aws-multi-az.drawio` は `web-*` と `worker-*` の `shape` を `mxgraph.aws4.instance2` にし、ラベルを替える |
| RDS を Aurora にする | `rds-*` の `shape` を `mxgraph.aws4.aurora_instance` にする。`edge-rds-replication` と、`aws-multi-az.drawio` では `replication-label` も消し、注記をフェイルオーバーの説明に替える |
| AWS の接続を Direct Connect にする | 拠点とリージョンの枠の間に `resIcon=mxgraph.aws4.direct_connect` を置き、`edge-vgw-cgw` を 2 本に分ける。VPN を予備に残すなら予備の線種で引く |
| Azure の VM を VM Scale Sets にする | `vm-*` を消し、ゾーンの枠をまたぐ位置に `compute/VM_Scale_Sets.svg` を 1 つ置いて、ラベルに使うゾーンを書く |
| SQS へ公開エンドポイントで接続する(閉域にしない) | `endpoint-sqs-*` とそのラベル、つながる線を消す。NAT ゲートウェイを通る経路として、タスク → NAT ゲートウェイ → インターネットゲートウェイ → SQS の線を引く |
| ゾーンを 3 つにする | 枠を縦に 3 段並べる。1400×900 に収まらなければ、文字を小さくせずページの高さを増やす |

## 検査

```sh
python3 "${CLAUDE_SKILL_DIR}/scripts/check-drawio.py" --profile aws <図.drawio>
```

- `--profile` には `aws`、`aws-3tier`、`azure`、`azure-hub-spoke`、`hybrid`、`hybrid-onprem-azure` のどれかを指定する。`azure-hub-spoke.drawio` と `hybrid-onprem-azure.drawio` から作った図は、同じ名前のものにする。`aws-3tier.drawio` から作った図は `aws-3tier` にする(`aws` はキューと拠点接続も求める)。テンプレートの要素を意図して消した図では、`--profile` を付けない
- 要素が足りないと出ても、実構成になければ足さない
- 重なりと文字切れは検査できない。続けて `export-png.sh` で書き出し、目で確認する
