# Azure ハブ&スポーク構成・オンプレミス連携構成の利用ガイド

次の 2 つのテンプレートを、提案書や設計書の図に使うときに読む。

| 構成 | テンプレート | 記入済みサンプル | 検査の `--profile` |
|---|---|---|---|
| ハブ&スポーク | `assets/patterns/azure-hub-spoke.drawio` | `samples/azure-hub-spoke-ec.drawio` | `azure-hub-spoke` |
| オンプレミス連携 | `assets/patterns/hybrid-onprem-azure.drawio` | `samples/hybrid-onprem-azure-factory.drawio` | `hybrid-onprem-azure` |

配置、凡例、命名の共通規約は `patterns.md`、XML の書き方は `drawio.md` にある。
サービスの仕様、SKU、提供リージョンは変わる。図に書く前に Microsoft Learn で確認する。

## 構成の選び方

図で判断したいことから選ぶ。

| 判断したいこと、要件 | 選ぶテンプレート |
|---|---|
| 複数のシステムの外向き通信を 1 か所で制御し、記録したい | ハブ&スポーク |
| 公開入口、外向き通信、管理者の接続が、それぞれどこを通るかを示したい | ハブ&スポーク |
| システムや部門ごとに VNet を分け、VNet の間の通信を制限したい | ハブ&スポーク |
| 拠点の利用者やサーバーが Azure のシステムを使う | オンプレミス連携 |
| 拠点の AD DS を Azure でも使い、Microsoft Entra ID と同期する | オンプレミス連携 |
| 拠点のデータを Azure にバックアップする | オンプレミス連携 |
| 回線障害のときに移る経路だけを示したい | `hybrid-expressroute-vpn.drawio` |
| 1 つのゾーンが止まっても処理が続くかだけを示したい | `azure-zone-redundant.drawio` |

- VNet が 1 つで、増やす予定も外向き通信を集約する要件もなければ、ハブ&スポークにしない。Azure Firewall と Azure Bastion の費用と運用が、分離の効果に見合わない
- 両方の要件があるときは、図を 2 枚に分ける。1 枚目はハブ&スポークで通信の制御を、2 枚目はオンプレミス連携で拠点との経路を示す。実構成では、ゲートウェイをハブ VNet の `GatewaySubnet` に置く
- VPN と ExpressRoute の選び方は次のとおり

| 要件 | 接続 |
|---|---|
| 短期間で始めたい、帯域の変動を許容できる | サイト間 VPN だけ |
| 帯域を安定させたい、インターネットを通したくない | ExpressRoute |
| 回線が止まっても業務を続けたい | ExpressRoute を常用、サイト間 VPN を予備(テンプレートの形) |

ExpressRoute は専用の経路だが、標準では暗号化されない。暗号化が要件なら、MACsec や ExpressRoute 上の IPsec を別に検討する。

## 使う手順

1. テンプレートを写す。

   ```sh
   cp plugins/architecture-diagram/assets/patterns/azure-hub-spoke.drawio azure-myapp.drawio
   ```

2. 実構成にない要素を、つながる線、ラベル、使わなくなった凡例と一緒に消す。
3. 「必ず差し替える箇所」の値を実際の値に替える。
4. 「要件別の差し替え」で、合う行の変更をする。
5. 注記を、その図の判断に要る前提だけに書き直す。
6. 検査する。

   ```sh
   python3 plugins/architecture-diagram/scripts/check-drawio.py --profile azure-hub-spoke azure-myapp.drawio
   ```

   要素を意図して消したときは `--profile` を付けない。
7. `scripts/export-png.sh` で PNG を書き出し、文字と線の重なりを目で確認する。

エージェントに頼むときは「Azure ハブ&スポークのテンプレートで、このシステムの構成図を描いて」のように依頼する。

## 必ず差し替える箇所

id は draw.io の「データの編集」か、XML の `id` で探す。

ハブ&スポーク

| 箇所 | 要素の id |
|---|---|
| タイトル、サブスクリプション名、リージョン | `title`、`subscription` |
| リソース グループの名称 | `rg-hub`、`rg-spoke-1`、`rg-spoke-2` |
| PaaS の枠の見出し | `paas-spoke-1`。公開アクセスを残すなら「公開アクセス無効」を消す |
| VNet の名称と CIDR | `vnet-hub`、`vnet-spoke-1`、`vnet-spoke-2` |
| サブネットの名称と CIDR | `subnet-*`。`AzureFirewallSubnet` と `AzureBastionSubnet` の名称は固定 |
| SKU、台数、ゾーン | `app-gateway-label`、`firewall-label`、`bastion-label`、`app-service-label`、`sql-database-label` |
| 外部の接続先 | `external-api`、`edge-firewall-external` |
| 線のポートと用途 | `edge-app-pe-sql`、`edge-app-firewall`、`edge-vm-firewall`、`edge-firewall-pe-sql`、`edge-bastion-vm` |
| VM のサブネットの有効なルート | `route-batch`。ハブの CIDR は `vnet-hub` と同じ値にする |
| 受信と送信の経路、管理通信のルート、既定ルートの注記 | `note-path`、`note-route`、`note` |

検査は VNet の枠を、名称の先頭の `ハブ VNet` か `vnet-hub`、`スポーク … VNet` か `vnet-spoke` で見分ける。実環境の名称がこれと違うときは、実環境の名称を優先し、`--profile` を付けずに検査する。

オンプレミス連携

| 箇所 | 要素の id |
|---|---|
| 拠点の名称と CIDR、セグメントの VLAN と CIDR | `onprem`、`segment-server`、`segment-client` |
| サーバーの役割、ホスト名、IP アドレス | `entra-connect`、`dc-onprem`、`file-server` |
| 拠点の機器 | `core-switch`、`router-er`、`router-vpn` |
| 回線とゲートウェイの名称、帯域、SKU | `er-circuit-label`、`gw-er-label`、`gw-vpn-label` |
| VNet とサブネットの名称と CIDR | `vnet`、`subnet-*`。`GatewaySubnet` の名称は固定 |
| DNS ゾーン、バックアップの冗長化と保持期間 | `dns-zone-label`、`backup-vault-label` |

CIDR を決めるときの注意

- 拠点とすべての VNet で範囲を重ねない
- `AzureFirewallSubnet` と `AzureBastionSubnet` は /26 以上にする。VPN と ExpressRoute のゲートウェイを併用する `GatewaySubnet` は /27 以上にする
- DNS Private Resolver の受信エンドポイントには専用のサブネット(/28 以上)を使う。App Service の VNet 統合のサブネットも、ほかのリソースと共用しない

## 要件別の差し替え

ハブ&スポーク

| 要件 | 直す箇所 |
|---|---|
| スポークを増やす | `rg-spoke-2` を中身ごと複製し、id、名称、CIDR を替える。ハブへのピアリングの線を足す。収まらなければページの高さを増やす |
| スポークが 1 つ | `rg-spoke-2` とつながる線、`edge-firewall-pe-sql` を消す。VM がなくなり Azure Bastion の接続先もなくなるなら、`subnet-bastion` と `admin`、`note-route` も消す |
| App Service を VM にする | `app-service` と `pe-web` を、ラベルとつながる線ごと消し、`subnet-integration` をアプリ用サブネットに替えて VM を置く。Application Gateway から VM へ、VM から `pe-sql` と `firewall` へ線を引く。検査は `--profile` なし |
| Application Gateway をシステムごとに持つ | `subnet-appgw` を中身ごとスポークの VNet の枠へ、`waf-policy` とラベルをスポークのリソース グループの枠へ移す。`parent` と座標を移した先の枠の左上からの値に直す |
| DB を Azure Database for PostgreSQL にする | `sql-database` の `image` を `databases/Azure_Database_PostgreSQL_Server.svg` に替え、ポートを TCP 5432 にする |
| 拠点からも接続する | `vnet-hub` に `GatewaySubnet` と VPN Gateway を足す。枠の高さを広げる。ピアリングで、ハブ側の「ゲートウェイ転送を許可」とスポーク側の「リモート ゲートウェイを使用」を設定する |
| ハブとスポークでサブスクリプションを分ける | `subscription` を 2 つに分け、それぞれに VNet を入れる。ピアリングの線は 2 つの枠をまたぐので `parent` を `1` にする |

オンプレミス連携

| 要件 | 直す箇所 |
|---|---|
| VPN だけで接続する | `router-er`、`er-circuit`、`gw-er` とラベル、つながる線を消す。VPN の線を常用の実線(太さ 2.5)に替え、凡例から予備を消す |
| ExpressRoute だけで接続する | `router-vpn`、`gw-vpn` とつながる線、凡例の予備を消す。予備がないことを注記に書く |
| 拠点を増やす | `onprem` を複製して縦に並べ、それぞれからゲートウェイへ線を引く |
| Azure にドメインコントローラーを置かない | `subnet-identity` を消し、VNet の DNS サーバーを拠点側にする。回線が止まると Azure 側の認証と名前解決も止まるので、注記に書く |
| Microsoft Entra Connect の代わりに Microsoft Entra Cloud Sync を使う | `entra-connect` の名称をプロビジョニング エージェントに替える。線の向きはそのまま |
| Azure から拠点の名前も解決する | テンプレートは Azure 側の AD DS・DNS が拠点のドメインを解決する。ドメインコントローラーを置かないなら、DNS Private Resolver の送信エンドポイント用サブネットと転送ルールセットを足す |
| バックアップの対象を増やす | 拠点側は `segment-server` に足して `core-switch` へ線を引く。Azure VM は `backup-vault` へ線を引く |

## 通信経路の読み方

### ハブ&スポーク

枠は 2 種類ある。灰色のリソース グループの枠は、どのリソースがハブとスポークのどちらに属するかを示す。青の VNet とサブネットの枠は、ネットワークの境界を示す。
App Service と SQL Database はスポーク 1 に属するが、実体は VNet の外にある。そのため、スポーク 1 のリソース グループの中で、VNet の隣の PaaS の枠に置いてある。VNet の中にあるのは、それぞれの Private Endpoint である。WAF ポリシーも VNet に入らないリソースなので、ハブのリソース グループの中、VNet の外に置く。

線の色と太さの意味は凡例にある。次の順に追う。

1. **公開入口(青)**: 利用者 → Application Gateway → Private Endpoint → App Service。利用者の要求が App Service に届く主経路で、受信はこれだけである。App Service の公開アクセスは無効にする前提なので、入口は 1 つになる。WAF ポリシーの破線は関連付けで、通信は通らない
2. **DB(青)**: App Service → Private Endpoint → SQL Database。線は途中で `snet-integration` を横切る。ここが VNet 統合で VNet に入る場所で、終点ではない。VNet 統合は App Service が DB と外部 API へ送信するためだけに使い、利用者の要求は通らない
3. **外向き(紫)**: App Service と VM → Azure Firewall → 外部の接続先。App Service からの線は、DB への線と同じく `snet-integration` を横切る。スポークのルートテーブルで、`0.0.0.0/0` の次ホップを Azure Firewall のプライベート IP にする。App Service では、アプリの送信をすべて VNet へ流す設定も要る
4. **スポーク間(紫)**: VM → Azure Firewall → SQL Database の Private Endpoint。VNet ピアリングは推移しないため、スポークどうしは Azure Firewall を経由しないと届かない
5. **管理(灰)**: 運用管理者 → Azure Bastion → VM。VM にパブリック IP は付けない。この通信は Azure Firewall を通らない。スポークの既定ルート(`0.0.0.0/0`)は Azure Firewall へ向くが、Azure は宛先に合うルートのうち範囲が最も狭いものを選ぶ。ハブの CIDR 宛てには、ピアリングで自動的に作られるルートがあり、既定ルートより範囲が狭いので、VM から Azure Bastion への戻りもピアリングで直接届く。例外のユーザー定義ルートは要らない。スポークのルートテーブルに、ハブの CIDR やそれより狭い範囲を Azure Firewall へ向けるルートを足すと、戻りだけが Azure Firewall を通って往復の経路がずれる。管理通信は、VM のサブネットの NSG で、RDP と SSH の送信元を `AzureBastionSubnet` の CIDR に絞って制限する
6. **監視(灰)**: 各リソース → Log Analytics → Azure Monitor のアラート。診断設定はリソースごとにするので、Application Gateway、Azure Firewall、Azure Bastion、App Service(アプリ)、SQL Database(DB)から、線を 1 本ずつ引いてある。診断設定をしないリソースの線は消す

太い灰色の線はピアリング、つまり VNet どうしのつながりを示し、通信の向きは示さない。実際の通信は青、紫、灰の矢印で読む。

Azure Firewall から Private Endpoint への通信は、戻りが別の経路になることがある。送信元 NAT を使うか、Private Endpoint のサブネットでネットワーク ポリシー(ルートテーブル)を有効にし、往復とも Azure Firewall を通るかを確かめる。

### オンプレミス連携

拠点から Azure への通信は、次の 3 区間に分けて読む。

1. **拠点内(灰)**: サーバーと端末 → L3 スイッチ
2. **拠点と Azure の間(青)**: 実線が常用の ExpressRoute、破線が予備のサイト間 VPN。同じ宛先の経路が両方にあれば、Azure は ExpressRoute を優先する。拠点側のルーターでも同じ優先度にする
3. **VNet 内(灰)**: `GatewaySubnet` の枠から各サブネット。どちらのゲートウェイに着いても先は同じなので、線は枠から 1 本ずつ引いてある

用途ごとの経路は次のとおり。

| 用途 | 経路 | 回線が両方止まったとき |
|---|---|---|
| 業務通信 | 端末 → 回線 → 業務アプリの VM | 止まる |
| ID の同期 | Microsoft Entra Connect → インターネット → Microsoft Entra ID | 拠点のインターネット接続が生きていれば続く |
| 認証(AD DS) | 業務アプリの VM → Azure 側のドメインコントローラー | 続く。拠点との間の変更は、復旧後に複製される |
| 拠点からの名前解決 | 拠点の DNS → 回線 → DNS Private Resolver → プライベート DNS ゾーン | Private Endpoint の名前は解決できない |
| Azure 内の名前解決 | VM → Azure 側の DNS → DNS Private Resolver → プライベート DNS ゾーン | 続く |
| 拠点のバックアップ | ファイルサーバー → 回線 → Private Endpoint → Recovery Services コンテナー | 止まる。復旧後に再実行する |
| Azure VM のバックアップ | VM → Recovery Services コンテナー | 続く |

- Microsoft Entra ID はサブスクリプションに属さないため、枠の外に置く
- Azure VM のバックアップは Azure の基盤が取得する。VM から Private Endpoint を通る通信ではない
- DNS Private Resolver を参照するゾーンには、VNet のリンクが要る

## セキュリティと可用性の確認

満たさない項目があっても、図を理想の形に描き替えない。指摘として伝える。

### 共通

- [ ] 拠点とすべての VNet の CIDR が重なっていない
- [ ] Private Endpoint の接続先で、公開アクセスを無効にしたか、残す理由がある
- [ ] Private Endpoint を使う側の VNet が、対応するプライベート DNS ゾーンにリンクしている
- [ ] サブネットに NSG があり、許可する通信が図の線と一致している
- [ ] 社外へ出す図に、実環境の名称、IP アドレス、ID が残っていない

### ハブ&スポーク

- [ ] インターネットからの入口が、WAF を関連付けた Application Gateway だけになっている
- [ ] WAF ポリシーが検出モードのままになっていない
- [ ] すべてのスポークの既定ルートが Azure Firewall へ向いている
- [ ] Azure Bastion から接続するサブネットで、ハブの CIDR 宛てのルートがピアリングのままになっている
- [ ] Azure Firewall の許可規則が、宛先の FQDN かアドレスとポートで絞られている
- [ ] VM の管理ポート(RDP、SSH)がインターネットに開いていない
- [ ] Application Gateway、Azure Firewall、App Service、SQL Database のゾーン構成がそろっている。ゾーン冗長でない要素は、止まったときの扱いが注記にある
- [ ] Azure Firewall と Application Gateway の診断ログを集め、異常を通知する先が決まっている

### オンプレミス連携

- [ ] 常用と予備の経路が、拠点側の同じルーターや同じ引き込み口を通っていない
- [ ] L3 スイッチなど、両方の経路が通る機器の冗長化が分かる
- [ ] 予備の VPN の帯域で、続ける業務が収まる。収まらない通信を止める順番が決まっている
- [ ] 回線の切り替えを、実際に ExpressRoute を切って試す計画がある
- [ ] Azure 側のドメインコントローラーが 2 台以上あり、別のゾーンにある
- [ ] Microsoft Entra Connect が止まったときの復旧手順か、ステージング サーバーがある
- [ ] バックアップに論理的な削除と不変性を設定し、管理者の権限を分けている
- [ ] 復元の手順を試し、目標の時間に収まることを確かめている

## サンプルの要件

どちらも架空の会社で、名称、CIDR、接続先はすべて例示用である。要件を図のどこに書いたかを対応させた。

### あおば雑貨: EC サイト(ハブ&スポーク)

会員向け EC サイトと、夜間に在庫を更新するバッチを Azure で動かす。読み手は EC の運用とセキュリティの担当者で、外向き通信が Azure Firewall だけから出るかを判断する。

| 要件 | 図での書き方 |
|---|---|
| EC サイトは 1 つのゾーンが止まっても注文を受ける | Application Gateway と Azure Firewall はゾーン 1・2・3、App Service(P1v3 を 3 台)と SQL Database はゾーン冗長 |
| カード決済の通信先を決済代行会社だけに限る | `afw-hub-prod` から `pay.example.com` へ TCP 443 だけの線 |
| 在庫連携は EC サイトと分離する | `vnet-spoke-batch`(10.82.0.0/24)に分け、DB へは Azure Firewall 経由の TCP 1433 |
| 在庫連携は翌朝までに終わればよい | `vm-stock-01` はゾーン 1 に 1 台。止まったらゾーン 2 に作り直し、再実行する(注記) |
| 保守は社外からも行うが、VM は公開しない | `bas-hub-prod` から SSH |
| ログを 90 日残し、異常を当番に知らせる | `log-prod` 90 日と Azure Monitor の通知 |

### みなと精機: 生産管理(オンプレミス連携)

本社工場の生産管理システムを Azure へ移し、図面のファイルサーバーは工場に残す。読み手は情報システムの担当者で、回線が止まったときにどの業務が続くかを判断する。

| 要件 | 図での書き方 |
|---|---|
| 回線障害でも生産管理を続ける | `erc-factory`(200 Mbps)を常用、`RT-VPN01` からのサイト間 VPN を予備。拠点側のルーターも分ける |
| L3 スイッチの故障で両方の経路を失わない | 2 台のスタック |
| 1 つのゾーンが止まっても続ける | ゲートウェイはゾーン対応の SKU。生産管理の VM と Azure 側の AD DS・DNS は、ゾーン 1・2 に 1 台ずつ |
| 社員の ID を Microsoft 365 と共通にする | `SYNC01` の Microsoft Entra Connect で同期 |
| 回線が両方止まっても認証を続ける | 拠点に `DC01`・`DC02`、Azure に `DC11`・`DC12` |
| 図面を工場の被災に備えて残す | `FS01` から `rsv-prod` へ日次でバックアップ。GRS で 30 日保持 |
| バックアップを公開エンドポイントへ送らない(予備の VPN では、暗号化してインターネットを通る) | `pep-rsv-prod` を経由し、名前は backup・blob・queue のプライベート DNS ゾーンで解決 |
