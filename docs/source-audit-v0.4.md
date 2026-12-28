# Public v0.4 · 第 38 步来源审计

审计日期为 2026-12-26 UTC。基线是公开仓 `d5a0ea9577c64b2a7b9f21203cb39179dcead6e4`、AffiliateRadar 0.2.0rc1、Schema 4、修订规则 5。授权范围和历史许可见[来源权限台账](phase-0/sources.md)。

## 本轮 API 结果

| 来源 | 请求与版本 | 发起时间（UTC） | 实际结果 | 本轮目录 / 详情 / 重试 |
| --- | --- | --- | --- | --- |
| Klibon | `GET https://klibon.com/api/v1/open/programs?limit=100`，路径 v1，无筛选，起始偏移 0 | 2026-12-26 07:25:16 | 连接阶段 `PermissionError`（errno 1），0.015 秒。无 HTTP 状态、响应体或总数 | 1 / 0 / 0 |
| OpenAffiliate | `GET https://openaffiliate.dev/api/programs`，请求头 `API-Version: 1`，省略 `limit`（默认 0）及筛选 | 2026-12-26 07:25:16 | 连接阶段 `PermissionError`（errno 1），0.006 秒。无 HTTP 状态、响应体或总数 | 1 / 0 / 0 |

两次均使用 CPython 3.11.13 的 `urllib.request`，匿名、禁止重定向、连接超时 8 秒、响应上限 8,000,000 字节。目录次数以本地发起的调用计，源站收件无法证实。此前用于连通性检查的两个非目录请求分别针对 Klibon 接口说明和 OpenAffiliate OpenAPI，curl 返回 7（无法连接到配置的本地代理）。网站文档检索可用，浏览器文档连接尝试中止。没有瞬时故障的证据，也没有测到源站返回错误。实时目录结构、总数与来源当前响应头为 `BLOCKED`。

## 官方协议和权限证据

### Klibon

- [Open data and API](https://klibon.com/docs/open-data) 说明 `GET /api/v1/open/programs`（列表）、`GET /api/v1/open/programs/{slug}`（详情）、`GET /api/v1/open/categories` 和 `GET /api/v1/open`（机器可读说明）。公开 GET 无账户，档位 1–100，默认 24。全目录需核对 `total`、`offset` 和唯一 slug。配额每个地址 120 次/分钟，429 提供 `Retry-After`。官方说明正文允许缓存数分钟，列出许可正文及 `Link` 响应头。
- 官方文档给出字段、单位和示例。历史机器说明（2026-12-25 12:31:45 UTC，1,095 字节，SHA-256 `33a26d44eea973877e3fae7831c5a332bc1a942c0066b4ca34bbba20bbf26552`）列出接口、参数、`CC-BY-4.0` 和限速，没有 `openapi` 键。此次未找到该公开 API 的独立官方 OpenAPI 规范，合同证据为 v1 路径、官方字段说明及历史机器说明。
- 公开目录数据采用 CC BY 4.0。许可要求署名并附原目录或计划和许可链接，改动须注明。商家设置条款，目录纳入启用、列出且由 Klibon 跟踪的计划。相关说明见[一般条款](https://klibon.com/legal/terms)、[商家条款](https://klibon.com/legal/terms-merchant)与 [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)。

### OpenAffiliate

- [REST API](https://openaffiliate.dev/docs/api) 链接 [OpenAPI 3.1.0](https://openaffiliate.dev/openapi.json)（`info.version=1.0.0`）。`GET /api/programs` 返回 `programs[]`、分页前 `total`、`filters`。`limit=0` 或省略表示全部，正数上限 500，默认 `offset=0`。官方允许固定请求头 `API-Version: 1`，响应带同名版本头。历史 OpenAPI 副本为 23,796 字节，SHA-256 `8650057b209b9035114667d36f2860355e208166b51fb239b25cf3ac928d9f8c`。此次在线打开官网规范并核对主要版本和目录契约。
- [REST 文档](https://openaffiliate.dev/docs/api)列明目录搜索只含活动计划。暂停、终止或无计划可在 `GET /api/programs/{slug}` 取得，文档示例含状态说明；本轮详情为 `NOT_TESTED`。未查到官方对目录 GET 的数字限额。OpenAPI 对提交 POST 的限速规定属于另一接口。
- [About](https://openaffiliate.dev/about) 明确支持产品使用，[Quick Start](https://openaffiliate.dev/docs/quickstart) 说明 API 无鉴权。官网同时使用 MIT 介绍目录及代码，[当前仓库](https://github.com/Affitor/open-affiliate) 根目录未见许可证文件，其 README 许可节仅写 MIT。2026-12-25 的公开 GitHub 元数据 `license=null`，归档的主分支原始 LICENSE 查询正文为 `404: Not Found`。[旧许可证提交](https://github.com/Affitor/open-affiliate/commit/6401a95b53aca875c1090d530bff574ecf5557f4) 区分 MIT 代码与 CC BY-SA 4.0 的 `programs/`，[后续提交](https://github.com/Affitor/open-affiliate/commit/85a94bba1589c5f58dcb66abc2473539e498bfb5) 移除了该文件。[issue #74](https://github.com/Affitor/open-affiliate/issues/74) 仍开放，未见维护者回答。由此认可无认证临时读取与自用分析，当前实时记录的持久留存及再分发标为 `UNKNOWN`。历史 YAML 导入仍以原固定授权为准。

## 2026-12-25 已存快照的只读复算

本轮只在仓外读取既有快照并计算汇总，两个复算均为零请求，也未持久化新 API 记录。以下均为 2026-12-25 的观察。

| 来源及原观察时间（UTC） | 响应证据 | total / 实收 / 唯一 slug | 无效 / 重复 slug | 正文大小与 SHA-256 |
| --- | --- | --- | --- | --- |
| Klibon 12:43:52 | 列表正文含 `license.id=CC-BY-4.0`、`limit=100`、`offset=0`。该全目录快照没有配套响应头证据 | 67 / 67 / 67 | 0 / 0 | 47,511 字节，`e4c722a57d4b7a8ce6d5fbdb59a898fe6e50270905f035b75e70e4e5770dbe22` |
| OpenAffiliate 12:33:24 | 历史头 HTTP 200、`Date: Fri, 25 Dec 2026 12:33:25 GMT`、`API-Version: 1`、`Age: 0`、`Cache-Control: public, s-maxage=3600, stale-while-revalidate=86400` | 1,671 / 1,671 / 1,671 | 0 / 0 | 4,477,595 字节，`4b06cff82f9538da3c31234f171d6bec7d58f79d74616f5392e4da4f85909627` |

复算口径是 `total` 为非负整数，与 `len(programs)` 和非空字符串 slug 的去重数相等。Klibon 偏移为 0 且返回在 100 条上限内。字段覆盖分别统计键存在及非 null。空字符串和空数组不保证有可用条款。缓存年龄、抓取时点、商家更新时点及条款核验日期各作独立证据。

### Klibon 字段覆盖及当前转换

| 范围或源字段 | 历史实测 | 当前源码映射或证据限制 |
| --- | --- | --- |
| `slug`、`name`、`url`、`join_url`、`website`、`category` | 列表各 67/67 | `source_id`、`merchant`、`source_url`、`signup_url`、`website`、`category`，渠道为 Klibon |
| `commission.type/percent/amount/currency` | 65 个 percent、2 个 fixed | 比例以百分点计。固定额为货币最小单位，按受支持币种转为主单位 |
| `commission.recurring/duration_months`、`terms` | recurring 48 true、19 false，期限数值 29 条。`terms` 含 `on some products` 10 条、`up to` 20 条、`lifetime` 19 条 | `recurring`、`duration`、`conditions`。当前转换将部分产品循环置为 UNKNOWN，对部分产品或以 `up to` 起首的计划保留 conditional 条款。期限取数值月份或条款明确的 lifetime |
| `cookie_days`、`updated_at` | 非空均为 67/67，最新来源更新时间 `2026-12-24T15:40:56.800Z` | 原字段映射。`observed_at` 由采集时间产生 |
| `approval_mode`、`refund_window_days`、`min_payout_amount` 和 `payout_currency`、`promotion_rules`、`products` | 列表均 0/67。另核一个既有详情样本，具备这些键 | 详情转为 `approval`、`refund`、`payout`、`restrictions`，产品佣金留为证据。目录本身对这些字段无覆盖，无法推断详情缺失或空值 |
| `earnings_per_sale`、`processors` | 估算收益键 67、非 null 63。支付处理器键 67 | 估算收益包括 `estimated` 和 `up_to`，独立于实际佣金。当前产品转换不用这些字段计算佣金 |

将已存 67 条列表和 1 条已存详情送入当期 `convert` 加 `normalize`，68 条均通过，未写入数据库。列表输出 49 条 percent、16 条 conditional、2 条 fixed，10 条部分产品循环状态为 UNKNOWN。该验证覆盖行转换，未在线验证整个采集事务。

### OpenAffiliate API v1 字段观察

以下映射记录事实来源和现有模型中的对应字段，实时 API 路径尚无适配器。括号内为历史样本的非 null 记录数，分母 1,671。

| 当前 API 字段 | 历史实测与对应证据字段 |
| --- | --- |
| `slug`、`name`、`url`、`signupUrl`、`category`、`network`、`tags` | 身份、名称、网站、加入链接、分类、渠道和标签。slug 为本源候选键。来源证据可定位官方 slug 条目。旧 YAML 同 slug 的历史连续性仍需证据 |
| `commission.mode/value/currency`、`commission.rate` | 模式为 percentage 1,106、flat 132、tiered 141、hybrid 31、unknown 261。`value` 非 null 1,410，flat 132 条均有 currency。结构化金额与原费率描述分开，tiered、hybrid、unknown 无法当作一个可比费率 |
| `commission.type/duration/conditions` | type 为 recurring 803、one-time 766、tiered 62、hybrid 40，分布与 mode 不同。对应 `recurring`、`duration`（772）、`conditions`（1,598）；历史快照中后两字段与 `commissionDuration`、`commissionConditions` 别名完全一致 |
| `verified`、`lastVerifiedAt` | 837 true、834 false，只有 837 条记录提供核验日期。对应核验状态与来源核验日期；未核记录可携带未确认佣金，不能当作已核条款 |
| `cookieDays`、`approval`、`approvalTime`、`payout` | cookie（501）、审批方式（451）、审批时长（98）、最低付款金额 `payout.minimum`（414）。最低金额中 8 条缺币种；已验证提供字段也可能因商家未公开而缺失。834 条未核记录均缺 cookie、审批、付款方法和最低金额，且无 `payout.minimum` 可转换 |
| `payout.methods/frequency/conditions`、`payoutMethods`、`restrictions` | 付款方式和周期属于付款证据，限制为列表。付款方式两个入口在未核记录都不出现。限制键 1,671 条均存在，空列表不代表商家没有限制 |
| `updatedAt`、`createdAt`、`lastVerifiedAt` | `updatedAt` 有 1,596 条，`createdAt` 1,671 条，较新更新日与核验日均为 2026-12-24。来源创建或更新、核验和本地观察有独立含义 |
| `status`、`statusNote`、`statusCheckedAt`、`oas` | 历史目录全为 active，statusNote 全为 null，末两字段均未在此目录出现。详情行为依据官方文档，本轮没有实测。目录缺席不足以判定计划关闭 |
| `agentPrompt`、logo、描述、营销素材 | 不属于本项目条款事实。审计只统计结构与计数 |

旧 YAML 例程使用 `cookie_days`、`last_verified_at`、`signup_url`、`updated_at`，根据佣金 `type/rate` 解析并使用 `payout.minimum/currency`。API 结构包含验收所需的大部分列表条款，部分字段按来源核验状态省略。两种格式须分别留证，不能以旧例程直接读取实时响应。

## HEAD 的实际调用入口

| 入口 | 调用与权限 |
| --- | --- |
| `radar --db research.sqlite3 collect klibon --directory` | [CLI](../src/affiliate_radar/cli.py) → [klibon.collect](../src/affiliate_radar/klibon.py)。默认页长 100，完整列表可组合指定 `--slug`，详情与列表共用一致性校验。请求、观察和覆盖由批次记录 |
| `radar --db research.sqlite3 fetch klibon --slug SLUG` | 同模块 `fetch` 复用 `collect(slugs=[slug])`。可仅取详情 |
| `radar --db research.sqlite3 check --rule RULE --state STATE --output REPORT --online` | 已保存的 Klibon 规则由 [checks.acquire](../src/affiliate_radar/checks.py) 调用同一 `collect`；需显式 `--online`，`RADAR_OFFLINE=1` 时在线授权检查拒绝请求 |
| `radar --db research.sqlite3 import LIST_JSON --source klibon` | 离线重放仅接收 [sources.LIST_SHA](../src/affiliate_radar/sources.py) 固定哈希版本，此处复算的 2026-12-25 快照不走该入口 |
| `radar --db research.sqlite3 import PROGRAMS_DIR --source openaffiliate --version 6401a95b53aca875c1090d530bff574ecf5557f4` | [openaffiliate.load](../src/affiliate_radar/openaffiliate.py) 按固定授权检查 350 个 YAML、Git 树 `1ecddfcd325d3a321bf0614a300778c5386702b7` 及 slug。PyYAML 为可选依赖。HEAD 不提供 OpenAffiliate 实时 API 适配器或统一 `sync` 命令 |

Klibon 实时授权、Klibon 冻结文件与 OpenAffiliate 历史提交分别由 [sources.py](../src/affiliate_radar/sources.py) 的 `LIVE`、`FROZEN`、`ARCHIVE` 检查。完成本步仅更新文档。
