# 阶段 0 · 来源权限台账

复核于 2026-12-19 UTC。**首轮采用 Klibon 公开目录 JSON，备用来源为 OpenAffiliate 有明确数据许可的历史版本。** 原始许可和实测结果见下文，模拟权限检查见 [AC-02](ac-02.md)。

## 2026-12-26 · Public v0.4 第 38 步复核

| 来源和范围 | 当前 API 读取 | 本地持久留存 | 用户自用研究 | 对外再分发 |
| --- | --- | --- | --- | --- |
| S01 Klibon 公开目录 v1 | 允许，无认证、只读 GET。每个地址每分钟 120 次，遇 429 遵守 `Retry-After` | 允许，限获许可的目录事实，本项目保留出处与许可 | 允许，含商业研究 | 允许，须署名 Klibon、附目录或计划及许可链接、注明修改。本项目此次不分发响应原文 |
| S03 OpenAffiliate 公开 REST API v1 | 允许，无认证、只读 GET | `UNKNOWN`。当前 API 记录的持久化与再利用条件没有明确凭据 | 允许临时读取、在内存比对和产出汇总。涉及持久本地副本仍为 `UNKNOWN` | `UNKNOWN`，停用 |

Klibon 的 [开放数据说明](https://klibon.com/docs/open-data)明确给公开目录数据授权 [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)。授权范围是商家启用、列出并由 Klibon 跟踪的公开计划。第三方商标、logo 和营销素材不纳入本项目取用范围。

OpenAffiliate 的 [About](https://openaffiliate.dev/about) 确认可在自有产品中使用数据，[Quick Start](https://openaffiliate.dev/docs/quickstart) 确认 REST API 无需认证。这些依据支持本次临时读取和事实分析。About 没有单列完整 API 响应的本地持久留存或再分发条件，当前 [GitHub 主分支根目录](https://github.com/Affitor/open-affiliate) 未见 `LICENSE`，[issue #74](https://github.com/Affitor/open-affiliate/issues/74) 仍开放且未见维护者回复。历史 `programs/` 的 CC BY-SA 4.0 仅适用于下文 S02 的固定提交，软件 MIT 声明不能为当前 API 数据代定许可。实时 OpenAffiliate 持久导入应默认停用，双源本地同步的授权验收为 `BLOCKED`。

两源本轮各发起一次全目录连接，均在返回 HTTP 响应前失败。真实计数、字段映射、现有入口及 2026-12-25 已存快照的独立复算见[第 38 步来源审计](../source-audit-v0.4.md)。

## 2026-12-28 · Public v0.4 第 47 步复核

| 来源和范围 | 本次核对 | 结论 |
| --- | --- | --- |
| S01 Klibon 公开目录 v1 | 真实同步一次：HTTP 200，单页 68 项，48,183 字节，`FRESH`（age 1.548 秒，ttl 300 秒）。许可依据仍为[开放数据说明](https://klibon.com/docs/open-data) | 维持允许读取、留存与自用研究，默认启用 |
| S03 OpenAffiliate 当前 API v1 | [About](https://openaffiliate.dev/about) 仍写源码 MIT、数据可用于自有产品、署名非必需；`/docs/api` 未新增数据许可条款。GitHub `main` 根目录仍无 LICENSE（raw 404，API `license: null`），README 仅写 License MIT；[issue #74](https://github.com/Affitor/open-affiliate/issues/74) 仍开放、0 条评论、无维护者回复 | 读取与临时分析可用；完整响应的本地持久留存与再分发仍 `UNKNOWN`，保持 `retain_unknown` 停用、零请求 |

本次未联系维护者，未改动运行时授权。双源真实同步仍为 `BLOCKED`。

## 2026-12-28 · S03 启用决定

项目所有者决定启用 S03 实时同步。依据：[About](https://openaffiliate.dev/about) 明确「Can I use this data in my own product? Yes… Attribution is appreciated but not required」，README 写 License MIT。本项目只分发代码与合成示例，不随仓分发真实目录数据；真实数据由每个使用者在自己的本机数据库抓取，因此只授予读取、本地留存与本机研究（`read`/`retain`/`research`），**不授予再分发**（`distribute` 不在 grant 中）。每条观察记录许可名 `MIT`、来源 About URL、署名 `OpenAffiliate https://openaffiliate.dev` 与修改说明。已知不确定性保留：主分支无 LICENSE 文件（`85a94bb` 移除了区分代码 MIT / `programs/` 数据 CC BY-SA 4.0 的旧 LICENSE），issue #74 仍无回复；若维护者后续澄清，按新条款重新评估。

| 来源和范围 | 本次核对 | 结论 |
| --- | --- | --- |
| S03 OpenAffiliate 当前 API v1 | 真实同步两次：HTTP 200，单页 1,684 项，4,525,560 字节，`FRESH`（age 3,220 秒，ttl 3,600 秒），`API-Version: 1`，`filters` 回显 `{"q":null,"category":null,"type":null,"sort":"relevance"}`（默认排序，视为未筛选） | 允许读取、本地留存与本机研究，默认启用；不含再分发 |

## 权限判断

`允许*` 表示必须满足下文条件。`UNKNOWN` 表示本次没有充分授权证据，该用途停用。下表的“访问”限指定渠道，不包括账户或网站批量抓取。

| ID / 来源与版本 | 访问 | 留存 | 商用 | 再分发 | 本次决定 |
| --- | --- | --- | --- | --- | --- |
| S01 Klibon 开放目录 | 允许，无认证 GET | 允许* | 允许* | 允许* | **可用。优先授权文件输入** |
| S02 OpenAffiliate `6401a95b53aca875c1090d530bff574ecf5557f4` 的 `programs/` | 允许，公开仓文件 | 允许* | 允许* | 允许* | 历史备用。树已核实，数据内容尚未逐条核实 |
| S03 OpenAffiliate 当前网站 / `main` 与 API v1 | 允许，无认证只读 GET | 允许*（本机自用，不含再分发） | 允许*（自用研究） | 未授予（本项目不随仓分发数据） | **可用，默认启用**（2026-12-28 决定） |
| S04 BestAffiliatePrograms 官方文件 / Hugging Face 镜像 | 允许公开访问与署名引用 | UNKNOWN（用于本项目目录） | UNKNOWN（竞争目录用途） | UNKNOWN（目录复用） | 停用下载、导入与分发。未下载数据文件 |
| S05 Awin Publisher API / 导出候选 | 仅授权账户及 token | UNKNOWN | UNKNOWN（独立研究产品） | UNKNOWN | 不接入。无账户访问、无导出文件 |
| S06 harmenx/awesome-passive-income | 允许，公开 README | 允许* | 允许* | 允许* | CC0 目录补充线索。内容以网络/工具为主，不作为首轮计划样本框 |

## S01 · Klibon · 可用

- 依据[开放数据说明](https://klibon.com/docs/open-data)、[一般条款](https://klibon.com/legal/terms)、[商家条款](https://klibon.com/legal/terms-merchant)、[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)。开放说明明确覆盖公开目录数据及商用复制、再发布。商家条款确认商家设置计划条款并负责准确性。
- 可用渠道有[JSON 列表](https://klibon.com/api/v1/open/programs?limit=100)、[目录 Markdown](https://klibon.com/programs.md)、[网页目录](https://klibon.com/programs)。JSON 无需 key 或账户。详情为 `/api/v1/open/programs/{slug}`。
- 官方列明每 IP 120 请求/分钟。超限 429，遵守 `Retry-After`。本次只读复核，不进行持续抓取。
- 留存、商用与分发时需署名 Klibon，链接原目录和许可证，注明修改。保留已有声明，不暗示背书。名称、商标及第三方素材权利不随目录许可转授。本次输入限定计划事实字段、出处及必要许可元数据，不复制 logo、图片或营销描述。
- 已打开文档、真实 Markdown 目录及 [Fernand 详情](https://klibon.com/programs/fernand)。网页检索工具未能读取 JSON，使用 curl 直连返回 HTTP 200，`total=65`、实收 65，响应 `license.id=CC-BY-4.0`，最新 `updated_at=2026-12-17T17:26:06.163Z`。HTML 缓存曾显示 61，不能混作冻结版本。
- 平台公开计划页是平台声称由商家设置的条件。例如 Fernand 有实际条款和推广规则。03 核对商家在平台或自有网站发布的原文，无法核对的字段保留 `UNKNOWN`。Klibon 许可不授权复制商家网站全文，也不证明 US 资格、佣金真实性或可获批准。

## S02 / S03 · OpenAffiliate · 历史版本与当前版本分开

- 已打开固定提交的 [LICENSE](https://raw.githubusercontent.com/Affitor/open-affiliate/6401a95b53aca875c1090d530bff574ecf5557f4/LICENSE)、[README](https://raw.githubusercontent.com/Affitor/open-affiliate/6401a95b53aca875c1090d530bff574ecf5557f4/README.md)、[提交记录](https://github.com/Affitor/open-affiliate/commit/6401a95b53aca875c1090d530bff574ecf5557f4)。两份文件明确 `programs/` 数据 **CC BY-SA 4.0**，代码许可为 MIT。
- 历史数据须署名 OpenAffiliate 并链接原始版本和 [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/)，注明修改。改编数据继续按相同许可分发，不使用其 logo/品牌作本项目标识。不得把数据混入未标注许可的示例包。该许可只覆盖发布者有权许可的材料，第三方网页、logo 不随之开放。
- 访问方式为 GitHub 固定提交文件或归档，不运行仓内软件。[GitHub REST 限速](https://docs.github.com/en/rest/using-the-rest-api/rate-limits-for-the-rest-api)未认证通常 60 次/小时，另有次级限制。该数值不适用于 raw/归档。raw/归档未找到统一数值，使用少量串行请求，遇限制停止并遵守响应头。
- 当前 [About](https://openaffiliate.dev/about) 宣称目录 MIT 且可用于产品；公开 [issue #74](https://github.com/Affitor/open-affiliate/issues/74) 报告数据/代码许可分离、LICENSE 后被移除，仍未见澄清回复，当前 `main/LICENSE` 不存在。2026-12-28 起按官网数据可用声明与 README MIT 启用当前 API 的读取、本地留存与本机研究（不含再分发），见上文「S03 启用决定」；历史 `programs/` 仍按固定提交的 CC BY-SA 4.0 处理。
- 另行核对 [固定提交 Git 树](https://api.github.com/repos/Affitor/open-affiliate/git/trees/6401a95b53aca875c1090d530bff574ecf5557f4?recursive=1)，`truncated=false`，`programs/` 下 350 个 blob，目录树 SHA 为 `1ecddfcd325d3a321bf0614a300778c5386702b7`。尚未逐条核验数据内容。不要以当前 API 的记录替代这个固定提交。

## S04 · BestAffiliatePrograms 的自定义条款

- 已打开 [官方数据页](https://bestaffiliateprograms.cc/data)与 [Hugging Face 数据卡](https://huggingface.co/datasets/bestaffiliateprograms/affiliate-programs/blob/main/README.md)。数据卡标记 `license: other` / `bestaffiliateprograms-data-terms`。
- 官方提供无 key JSON 和 CSV 镜像，允许署名引用单项事实，但禁止将批量副本用于重建竞争目录。AffiliateRadar 的目录导入/比较用途不据此视为获准。留存、商业研究产品及再分发范围未确认，全部停用。未下载 JSON、CSV、JSONL。
- 本次未查到限速数值，按 `UNKNOWN` 处理，不启用自动访问。官方还说明部分 CJ 来源记录排除出文件。不绕到网页取回这些被排除记录。

## S05 · Awin 账户接口

- 已打开 [计划详情接口](https://help.awin.com/apidocs/get-program-information-details-for-publisher)、[广告主条款接口](https://help.awin.com/apidocs/list-advertiser-terms)、[官方 API 概览](https://help.awin.com/docs/awins-apis-overview)。接口面向有 publisher account 权限及 token 的用户。本次没有获准文件。
- 新版默认 5 请求/秒/用户，旧版 20 次/分钟/用户。条款接口每次最多 50 advertiser ID，实际限制还看响应头。
- 未申请账户、未调用私有接口、未下载 feed。文档未提供适用于本项目的独立目录留存、商用或再分发许可。账户合同和商家条款均待核。因此三项 `UNKNOWN` 并停用。官方接口说明不能充当数据开放许可证。

## S06 · CC0 Awesome 列表 · 权限可用，样本适配不足

已打开 [README](https://github.com/harmenx/awesome-passive-income)与 [CC0 LICENSE](https://raw.githubusercontent.com/harmenx/awesome-passive-income/main/LICENSE)。根目录 CC0 与 README 的目录内容相符，未发现单列排除。可在发布者权利范围内留存、商用、再分发，第三方商标和链接目标不包含在内。访问及限速同 GitHub 公共文件渠道。其 Affiliate Programs 部分混合 Amazon Associates、网络与追踪平台，缺少具体计划条件，不以工具名补充首轮样本数量。如以后使用须先固定提交版本。

## 交给 03 的可复现输入规则

1. **首轮只采用 S01**。冻结一次无条件完整 JSON 响应，保留 UTC 获取时刻、实际请求 URL、HTTP/许可元数据、原始字节校验值、总数与实收数。若总数超过一页，按 `offset` 完整分页并检查重复/变化。全部获取成功前不抽样。此处未冻结文件或选定样本。
2. 依次按来源名称、计划名称、来源原始顺序排序。名称按 Unicode 大小写折叠后的字典序，同名用响应原始下标稳定排序。保留 slug/渠道标识，不把同商家不同渠道误并。取前 5 个不同真实计划，不按 US、推广方式、Cookie 或佣金预筛。
3. S02 仅作为另一次明确记录原因的替代样本框。使用上述完整提交号的 `programs/`，先验证完整文件清单与 LICENSE。不临时混入本轮以挑选更易通过的记录。S03–S05 保持停用。
4. 原商家站点逐站单独核查访问与数据用途。当前目录授权不传递到外链。允许公开阅读也不自动允许整页留存或打包。未核实的权限禁止相应用途，原文无法回查的记录仍留在样本分母中。

本文件只存审计结论和证据链接，未保存受限记录、整段条款、凭据或账户数据。
