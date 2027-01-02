# 数据与命令契约

第 39 步冻结[同步契约](#同步契约-v04)。原契约 1 继续约束标准输入、身份、筛选及原命令。监测与按字段取证沿用[契约 2](contract-v2.md)，各阶段的联网入口和故障输出按对应章节解释。

## 04 · 数据与命令契约 1

对应[计划 v0.2](development-plan-v0.2.md)。输入示例 [JSON](../examples/contract.json) 和 [CSV](../examples/contract.csv) 等价。每行是完整观察，不是补丁。UTF-8 JSON 顶层为数组。CSV 有表头，五个必填列为原文，其余非空格均用 JSON 值编码（含文本的双引号）。拒绝重复键、未知列、坏值及空批次。保留输入标签大小写、顺序、重复和条款换行。

## 字典

| 字段 | 值及含义 |
| --- | --- |
| source, source_id | 必填，分别为来源和其内部稳定报价 ID。大小写敏感，首位 ASCII 字母或数字，其后也可用点、下划线、连字符。命令 ID 为两者以冒号连接 |
| merchant, source_url, observed_at | 必填非空名称、HTTP(S) 证据链接、ISO 日期加 T 与时分秒及 Z 或 ±HH:MM，最多六位小数。转 UTC 比较。链接禁用户信息、口令或令牌 |
| version, license, raw | 可选元数据，版本文本、含名称/许可链接/署名/修改说明的对象、允许留存的原始事实对象。适配器必须给出版本及许可，禁止执行来源文字 |
| product, category, tags, website, signup_url | 产品和类别文本，原始文本数组，官网和申请链接。目录名不自动当作产品名 |
| channel, market, promotion | 渠道、已确认目标市场代码（大写两字母）、已明确允许的推广方式数组。限制为空不推定允许 |
| commission | 单一比例 {"mode":"percent","amount":20} 表示 20%，固定 {"mode":"fixed","amount":15,"currency":"USD"} 为主要货币单位。tiered、hybrid、conditional 须带非空 rate 原文，可附 parts 数组，元素含单一费率及可选 event、condition、duration、product。不取最大值。金额和比例是非负有限十进制数 |
| event, recurring, duration, conditions | 计费事件文本、是否循环布尔值、期限原文、产品范围及其他条件原文。部分循环保留条件和未知原因。不同事件不折算 |
| cookie_days, payout, approval, refund, restrictions | 非负整数天、结算门槛对象（amount 和三位大写 currency）、审批、退款说明文本、限制文本数组。门槛与佣金分开 |
| updated_at, verified_at, verified | 来源更新、来源所列核验日期（日期或带时区时刻）、来源核验声明布尔值。均不代替采集时点或独立核验 |

除必填列及元数据外，每个字段可写值或对象 `{"state":"ESTIMATED","value":30,"reason":"推算","url":"https://example.org/x"}`。非空值默认 OBSERVED，零和 false 有效。空白、空数组、null 或缺列为 UNKNOWN。ESTIMATED 也需有值，UNKNOWN、NA 不得有值。reason、url 可选，未另给出处沿用 source_url。冲突是多版本计算结果，不是第五种输入状态。

## 身份与时间推演

| 输入变化 | 决定 |
| --- | --- |
| demo:A、other:A 均无市场，或 Pine 的 A/B/C 分属 N1 US、N2 US、N1 GB | 分别为两个、三个计划。M1 无跨源自动合并。不同报价必须另给 ID |
| 同 ID 未知市场或渠道后获明确 US/N1 | 保留旧观察，新观察可提供身份约束。后来的未知仍未知。迟到 GB、改渠道或不同商家名称与已确认身份矛盾，标准导入整批回滚（完整在线 sync 的单条冲突隔离见下文）。仅 OBSERVED 值约束身份，名称、渠道忽略大小写与首尾空白 |
| 00:00Z、08:00+08:00 内容与出处相同 | 规范化后只记一次。同日 00:01Z 更新。12 日未知、11 日迟到 25%，仍为未知 |
| 同时同值不同出处 | 两个版本，一个计划，无字段冲突。出处、说明、版本、原始元数据不单独构成值冲突 |
| 12 日同刻未知与 20% | 最新两版均保留，按字段的状态和值判冲突。佣金筛选待核，标签仍能匹配。数组依原顺序比较。输出 versions 为最新完整观察数组，按规范 JSON 排序，冲突字段列入 conflicts |

冻结反例按[来源台账](phase-0/sources.md)处理。S01 固定美元 4700 与条款 47.00 对照，按分换算且保留原数。上限或仅部分产品不按无条件费率筛。S02 的混合注册和升级条款保留 rate 与 conditions，不凭标签补事件。保留原始核验声明及日期。采集时点取 [03A](phase-0/03a-overlap.md) 列表时刻与同摘要历史归档落盘完成时刻（2026-12-19T10:58:23Z，文件修改时间代理）。历史重放复用这两个时点，不当作今天采集。

## 命令与结果

`radar [--db FILE] COMMAND`。标准输出单个 JSON 对象，帮助除外。诊断仅写 stderr，不回显原值或凭据。成功含零匹配退出 0，参数、输入、身份和权限错误 2，库、写盘、来源服务故障 3。整批失败没有部分输出。仅 fetch 联网，RADAR_OFFLINE=1 禁用。无库读取视为空集。默认按命令 ID 升序。

| 命令 | 参数和结果 |
| --- | --- |
| import FILE | .csv 或 .json。也可用 import PATH --source openaffiliate --version SHA 或 import FILE --source klibon（冻结列表）。返回 input、duplicates、inserted、conflicts（本批涉及且当前冲突的计划数） |
| fetch klibon --slug SLUG | 显式获取列表和指定详情，记录批次时刻和来源。列表完整后只导入指定项，详情须一致 |
| search [筛选] | counts 含 match、review、exclude，rows 含 id、status、reasons、conflicts、versions。--status match（默认）、review、exclude、all 选展示行 |
| compare ID ID … | IDs 至少两个且不重复，任一不存在即报错。rows 按给定顺序，保留所有条件，不排名 |
| stats [筛选] [--by category或commission] | 所选组不同计划数 total、分布及各字段状态计数。覆盖率为无冲突 OBSERVED / total，空集为 null，冲突独占一格 |
| group --by tag或category [--key 值] [筛选] | 按标签、类别或其与筛选条件的交集定义用途。每组列出成员、理由与缺口，按折叠大小写的键去重。缺失与冲突单列，指定空组保留。跨组总数按计划去重，需求 UNKNOWN |
| export (--ids ID,ID 或筛选) [--by tag或category] --format csv或json --output FILE | 返回行数。每计划一行，含筛选规则、理由、组别、当前版本及出处。JSON 数组，CSV 嵌套列编码为 JSON，危险起始文本前置单引号。空集 [] 或仅表头。原子创建，拒绝覆盖 |

筛选参数为 --name（商家不区分大小写的子串）、--category、--tag、--channel、--market、--promotion（其余文本忽略大小写精确匹配）、--mode、--percent-min、--fixed-min 数额 币种、--recurring、--payout-max 数额 币种、--cookie-min-days、--missing 字段。阈值含等号。默认无条件匹配全库。明确不符或 NA 优先排除，币种不可比、复合费率的单值比较、所选字段冲突、UNKNOWN 或 ESTIMATED 待核。仅 --missing 把无冲突 UNKNOWN 当作匹配。逐条件给出理由。未选冲突仍提示。标签 backup 匹配 A/B/E，D 待核，组内 E 一次，A 也可进 storage。Cookie 有效 4/5（含 E 的 0），仅 A 冲突时 3/5。

### 22 · 循环标记与原文的核对

同一观察的 recurring 和 conditions 均为 OBSERVED 时，用保守的英文文本规则提示两类疑点。一次性标记遇到 recurring 一词（忽略常见直接否定），或循环标记遇到 first payment 且未提及循环，都会生成 warnings.recurring。它只提示读者复查，不裁决条款，不改写原值。规则可能误报或漏报，不能替代原文核验。

--recurring 将疑点归入 review，其他明确不符仍优先排除。未查循环时保留提示，不改变匹配。--missing recurring 仍只查实际未知。stats 中 flagged 是有提示的计划数，与按原字段状态计算的覆盖率分列。相同时点的多版本差异照旧单列为 conflicts。导出的 warnings 列为 JSON 对象。

## 同步契约 v0.4

2026-12-26 设计冻结，源码基线 `d5a0ea9`。验收用[独立输入与预期](test-cases.md#同步用例-v04)。来源范围以[台账](phase-0/sources.md)为准，双源实测见[开发日志第 52 步](dev-journal-v0.4.md)。以下限额和时效判断是客户端策略。

### CLI 与准入

仓库根目录 `PYTHONPATH=src python3 -m affiliate_radar` 与已安装 `radar` 共用 `cli.main` 和退出码。沿用 `[--db FILE]` 在命令前，缺省 `radar.sqlite3`。新增 `sync`、`sync --source klibon`、`sync --source openaffiliate`、`sync --status` 及帮助。两选项互斥且各最多一次。同步写入本身即显式联网，状态和查询永不联网。原 fetch、collect、import、check 保持原格式和退出码。

| 条件（顺序判断） | 结果与副作用 |
| --- | --- |
| 帮助或参数错误，含未知源、缩写、重复、非法组合 | 帮助 0。错误 2，只有安全 stderr。均不请求、不建库 |
| --status | 只读成功 0，即使上次同步失败或离线。无库和有效旧库无同步记录均为 NEVER。非法库、损坏状态或读失败 3，不能降为从未同步 |
| RADAR_OFFLINE=1、显式源未启用或无可选源 | 2，stderr 报 offline、停用原因或 no_enabled_source。不建库、不取锁、不写尝试、不请求 |
| 默认选择 | 固定 Klibon → OpenAffiliate，选择准入时已启用且许可齐备者。停用源为 SKIPPED，给出原因，不计分母。单源命令另一源为 NOT_SELECTED |
| 争锁、建库、结构检查或备份失败 | 3，安全诊断，未启动轮次不发请求、不覆盖已有尝试。输出错误也返回 3，已提交事实以库为准 |
| 已启动 | 所选全部成功 SUCCESS 为 0。至少一源成功且有失败 PARTIAL、全失败 FAILED 均为 3。单源目录完整但存在局部身份冲突时，合格子集可提交为 PARTIAL；全拒绝为 FAILED。能继续安全写库时下一源照常执行 |

复用 [Grant](../src/affiliate_radar/sources.py)，按通道、版本、用途、有效期和在线许可判定。S01 用 LIVE。S03 独立在线授权 `LIVE_OPENAFFILIATE`，**默认启用**：依据官网 About 的数据可用于自有产品声明与 README 的 MIT 声明，授予读取、本地留存与本机研究（`read`/`retain`/`research`），不含再分发（`distribute` 未授予）。本项目只分发代码与合成示例，不随仓分发真实数据；每个使用者在自己的库中留存。授权缺失、版本不符、离线或撤回时仍拒绝。无命令行强制开关。测试授权仅限隔离合成输入。S02 ARCHIVE、S01 冻结文件许可均不能代替在线授权。

每次请求前（含等待后、重试前）、处理返回许可时、入库前和提交前复核。入选后失效记该源 FAILED，阶段 permission，停止后续请求，丢弃未提交内容。未入选来源的旧尝试和成功不变。准入失败不自动删除已有数据。

### 报告和时间

正常完成或逐源失败时 stdout 输出一个 UTF-8 JSON 对象。stderr 仅给安全诊断。启动前错误无结果 JSON。时间统一 UTC、六位小数和 Z，源日期保持日期。未知用 null，真实 0、false、空数组各有本义。以下为必含键。

| 对象 | 内容 |
| --- | --- |
| 顶层 | `format_version=1, mode, as_of, run_id, selected, outcome, sources`。mode 为 sync/status。status 取同库最近启动的一轮，selected 为该轮按序选中的通道名。无轮次时 run_id=null、selected 为空、outcome=NEVER |
| sources 的两项（顺序固定） | `source, plan_source, enabled, disabled_reason, result, skip_reason, last_attempt, last_success, stale`。source 为命令通道，plan_source 为计划前缀。启用情况按当前权限计算，与临时离线开关无关。result 为本轮该源结果，未有轮次为 NEVER。skip_reason 仅本轮跳过时非空。last_attempt 和 last_success 按本源实际尝试顺序取完整尝试摘要，无则 null |
| 尝试摘要 | `run_id, attempt_id, batch_id, source_version, scope, scope_revision, started_at, finished_at, observed_at, outcome, requests, bytes, total, received, unique, inserted, duplicates, conflicts, list_complete, detail_requested, field_coverage, absent_ids, http, failure`。scope=directory，scope_revision=1。每轮、每源尝试、每个已提交批次（完整或部分）各有独立 ID。观察取完整目录最后一页接收完成时间，整源一致，等于批次 completed_at。finished_at 为尝试终结时点。来源更新和核验时间随单项观察从 history 查询 |
| 计数与证据 | requests 含重试，bytes 为实际读取的正文字节。total 为首个有效总数，received 为已解码目录数组项数之和，unique 为其中合法不同 slug 数。未读到页时 total=null、received=unique=0。成功时三数相等且 inserted+duplicates=received，沿用正文计数和冲突定义。batch_id 关联 list_coverage.pages、实际 ID、字段覆盖和 history。detail_requested=0。空目录也保留完整批次，条目数均 0，无观察 |
| 失败 | `failure={stage,code,offset}`，阶段取 permission/request/response/cache/pagination/validation/identity/commit/interrupted，offset 无关时 null，code 为固定安全类别。成功时 failure=null。普通失败（非已提交全拒绝目录）时无成功 batch_id、observed_at 和 field_coverage，list_complete=false，inserted=duplicates=0，conflicts=null。保留已确认计数。中断无法复原的计数和终结时点用 null |

最近一轮的 result 取 SUCCESS、PARTIAL、FAILED、RUNNING、PENDING、NOT_STARTED、SKIPPED 或 NOT_SELECTED。仅 RUNNING、SUCCESS、PARTIAL 和 FAILED 构成实际尝试。RUNNING 的终结字段和未落库的计数为 null，failure 也为 null。运行中或留有未终结项时聚合 INCOMPLETE，不假称进程仍活着。每源 stale 仅衡量最后成功采集距 as_of 是否 **≥ 86400 秒**，无成功或时钟回退至采集前为 null。已有失败不改变 status 本身的退出码。

### 请求、完整性与缓存

- 只允许下表固定 HTTPS GET，无账户、Cookie、自定义目标或来自响应的后续 URL。拒绝全部重定向。要求 HTTP 200、UTF-8 JSON 对象，拒绝重复键、非有限数、截断、非 identity 内容编码及与声明长度不符。每次打开和读取超时 15 秒，单次正文上限 8,000,000 字节，读至上限加 1 即停。每源至多 100 页，首个 total 表明将超限时即失败。禁止逐条补抓。
- 同源请求开始至少相隔 0.51 秒，含重试。仅 429 可对该请求再试一次。Retry-After 支持非负整数秒或 HTTP 日期，按接收时刻算差并向上取整至秒，至少等 1 秒，缺省 1 秒。无效或需等超过 60 秒直接失败。再次 429、超时、连接失败、其他 HTTP 和校验异常均不重试。

| 通道 | 获取和成立条件 |
| --- | --- |
| klibon | `https://klibon.com/api/v1/open/programs?limit=100`，后页依已收量加 `&offset=N`。复用 [collect](../src/affiliate_radar/klibon.py) 的 directory 模式，slugs 为空。路径版本 v1，每页检查原 CC-BY-4.0 ID、链接及署名。offset 从 0 连续递增，返回 limit 如有须为 100。每页恰为 min(100, total−offset)，total 不漂移 |
| openaffiliate | `https://openaffiliate.dev/api/programs`，省略筛选和分页参数。请求与响应头 `API-Version: 1`，缺失或不匹配即失败。一次取全，要求 filters 对象，无有效筛选（空对象、空值或空筛选集合；`sort` 为默认值 `relevance` 视为未筛选，其他 sort 值拒绝）。若返回分页声明，offset、limit 须为 0，不接受下一页、截断或计数不符。存储版本 `api-v1` |

两源均要求非负整数 total（拒绝布尔）、programs 数组、非空合法且全局唯一的 slug。空页只在首个 total=0 时成功。重复、跳页、倒序偏移、结构或关键枚举不符均失败。颠倒页内条目顺序不影响结果。按 slug 排序保存范围，页请求和 HTTP 证据按实际先后。完整性只针对返回范围，无法保证多页来自同一瞬间。

`http` 为按请求顺序排列的数组，每项含 `offset, requested_at, received_at, status, bytes, api_version, date, age, ttl, freshness`。date 为 HTTP Date，age、ttl 用秒。未收到响应的值为空。只存允许的解析结果，禁止保存响应全文、任意错误文字、凭据或营销素材。时效按每次成功接收时算，优先 s-maxage，其次 max-age。年龄取有效 Age 与 max(0, 接收时刻−Date) 中较大者，缺一个用另一个。无有效期或无年龄依据为 UNKNOWN，可在其余校验通过时提交并明示未知。有效期内 FRESH，达到或超过为 STALE，含 stale-while-revalidate 区间，任一页已陈旧拒绝整源。no-store 拒绝留存，no-cache 未重验证、冲突或非法时效值拒绝。无本地响应缓存回退，304 不能刷新成功。HTTP 时效不改写条款、核验日期和每日逾期标记。

### 计划身份和字段映射

以下映射限于来源明确给出的值与已约定的格式。文本模式可提示待核，未匹配模式不证明报价无附加条件。多档报价不能截取一档当通用费率，包含 `lifetime` 的否定句也不能确认终身有效。无法通过确定性映射确认时保留获准原文，相关结论留为未知或待核。已知实现差距见[补充用例](test-cases.md#产品边界补充用例)。

沿用 `model.normalize`、TOKEN、日期、链接、有限十进制数和字段状态。已知键类型错误、负金额、非法日期、带凭据的证据链接、冲突别名导致整源失败。在线 sync 在整目录通过网络、结构及字段校验后，按下述隔离契约处理单条身份冲突；常规 import、fetch 等原严格契约不变。忽略新增的无关字段。raw 只保留允许的源事实和比较依据，保留空值、零、原单位及原条件，禁止整行透传、执行 agentPrompt、抓取 logo、营销页或外链。许可对象含名称、证据 URL、署名和修改声明。

| 范围 | 固定映射与覆盖 |
| --- | --- |
| S01 | 保持 `klibon:slug`、v1、channel=Klibon，name→merchant，url→source_url，website、join_url→signup_url、category、cookie_days、updated_at 为列表字段。旧 Klibon 计划接续须同 slug、同计划 URL、商家与已知渠道/市场相容。已知冲突整源回滚，不按名称猜测改名 |
| S01 佣金 | 按现有 convert，commission.type=percent 取 percent 百分点，fixed 取 amount 最小货币单位，按 major 支持的币种换算。terms→conditions，recurring 取布尔，duration_months→“N months”，无月份时仅接受 `N% lifetime` 这一明确约定格式才取终身，其余提及 lifetime 的句子保留原文并将期限留为 UNKNOWN。以 up to 开头或含 on some products 的保留 conditional 和原文，部分产品的循环为 UNKNOWN。不用 earnings_per_sale 代替费率。无明确计费事件，不推断 event |
| S01 覆盖 | 列表全有 commission 与 terms 时另覆盖 commission、recurring、duration、conditions。全无时这四项 NOT_COVERED，混杂拒绝。详情另走原命令，名单验证成功后按详情声明覆盖 approval、refund、payout、restrictions，具体产品佣金仅留许可范围内证据。同步的 detail_coverage.ids 和 field_coverage.detail 均为空，不宣称完成详情 |
| S03 | 通道 openaffiliate，Grant.source、批次和行的 source 均为 `openaffiliate-api`，source_id=slug，版本 api-v1。name→merchant，证据 source_url 为 `https://openaffiliate.dev/api/programs/{slug}`（定位条目，不代表取过详情）。url→website，signupUrl→signup_url，network→channel，category、tags 按原值。S02 仍为 `openaffiliate:slug`，commit、350 文件、Git 树及可选 PyYAML 校验不变。无经核实的逐项连接证据，不建映射表，不跨两条时间线比较 |
| S03 核验与时间 | verified 原布尔独立保留，lastVerifiedAt→verified_at，updatedAt→updated_at，createdAt 留 raw，不以本地采集时间补缺。verified 非 true 时保留允许的原始报价和条款，下面的业务条款字段全部 UNKNOWN，reason=unverified，不用核验日期反推布尔。身份、分类、状态和来源日期独立处理 |
| S03 费率 | commission 对象的 mode 决定报价形态。percentage 的 value 按百分点，flat 为主货币单位并要求 currency。tiered、hybrid 只按 mode 和非空 rate 原文入复合值；rate 为数字时（OpenAPI 允许 string|number）转为十进制文本保留。mode=unknown、单值缺数值、复合缺原文或固定额缺币种均为 UNKNOWN。type 为 tiered/hybrid 或原文有区间、上限、分档、附加门槛时，单值降为 conditional，保留 rate，无可用原文则 UNKNOWN。rate 文本为单值格式时必须与结构化 value 数值一致，不一致同样降为 conditional 保留原文，不采信冲突数值。不从 rate 提取最高值 |
| S03 条件 | commission.type 为 one-time/recurring 分别映射 false/true，tiered、hybrid、缺失为 UNKNOWN。duration、conditions 原文对应同名字段，缺期限不推终身。commissionDuration、commissionConditions 为顶层别名，主键缺失才回退，同在须一致。仅当 type 明确为 one-time 或 recurring 且 conditions 去首尾空白、忽略大小写后完整等于 `per sale` 时取 event=sale，保留原条件。其余 event=UNKNOWN，不能以 recurring 或网络名称推断 |
| S03 其他条款 | cookieDays→cookie_days，approval→approval，restrictions 按原顺序，空数组 UNKNOWN。payout.minimum 和 currency→payout 主单位，两项缺一为 UNKNOWN，0 有效。payout.conditions 非空时原文和金额留 raw、门槛为 UNKNOWN，不拿不同限制下的金额比涨跌。approvalTime、payout 的 methods/frequency/conditions 留 raw，payoutMethods 是 methods 别名，沿用同一回退和冲突规则 |
| S03 状态 | 只接受活动目录。status=active 取 OBSERVED ACTIVE，status_evidence 的 quote 为实际状态词，附条目 URL、同刻 observed_at 和版本。statusNote、statusCheckedAt 如有分存为证据，不从备注推断关闭。缺状态为 UNKNOWN，显式非活动或未知枚举视为范围/版本不符。缺席、404 和抓取失败均不生成 CLOSED。已有完整行有明确关闭证据时仍按契约 2 处理 |

**S03 固定额核对。** 单值文本含三位币种代码时须与结构化 `currency` 一致。明确的 €、£ 分别核对 EUR、GBP。原文无币种提示时仍要求结构化币种。数值相同但明示币种矛盾时保留原始两份证据，佣金降为 `conditional`，筛选待核，前后变化不可比。仅核对固定格式，不解释自由文本或换汇。历史比较见[契约 2](contract-v2.md#报价监测与历史比较)。

**第 61 步目标 AC-78。** 对 `$` 只做兼容性核对，不用它补币种或默认 USD。首批兼容代码约定为 USD、CAD、AUD、NZD、HKD、SGD。结构化币种缺失仍为 UNKNOWN。已有币种但不在兼容表中时保留原文，按 conditional 待核，不推断实际币种。符号、文本代码和结构化代码同时出现时须全部相容，例如 `$50 EUR` 与 EUR 仍待核，`$50 CAD` 与 CAD 可按加元比较。此表仅约束带 `$` 的固定额格式。新采和受支持的历史复核共用此规则。

S03 列表统一声明覆盖 merchant、website、signup_url、channel、category、tags、verified、verified_at、updated_at、commission、recurring、duration、conditions、event、cookie_days、approval、payout、restrictions、program_status。所列可选字段逐行缺失、空或未核时为 UNKNOWN。未列字段及详情为 NOT_COVERED。空目录保留请求配置与空 ID 集，不造字段事实。覆盖快照按实际种类进入 observation_occurrences，商家只作身份文本。旧 search 等仍取最新整行，history、events、signals、check 按契约 2 逐字段取证。

相同正文、同刻、同出处重放不增观察，完全相同的批次与关系重放也不增关系和修订。新抓取时间允许新观察，同值不增业务事件。可比佣金必须满足原有 event、产品、条件、循环与期限依据。两端无计费事件时只能报不可比，不能为了展示差额虚构 sale。只比较同源、同版本、同范围的相邻成功目录，`absent_ids` 为前次 ID 减本次 ID 的排序结果，使用完整计划 ID。无可比前批、失败或未完成返回 null。缺席不删行、不造未知观察或关闭事件。

### 单条身份冲突隔离（2027-01-02 修订）

- 仅已完成整目录获取、许可、分页、唯一标识及字段校验的在线 `sync` 启用隔离。标准输入、独立采集和旧导入维持严格身份约束；不放松 `store.add`。在同一 SQLite `BEGIN IMMEDIATE` 中读取既有身份，对商家、已知渠道、市场以及 Klibon 既有来源 URL 不一致的记录隔离。只隔离确定的身份冲突；其他校验失败、权限撤销、结构/分页不完整、提交或存储异常仍整源回滚。
- 隔离证据和合格观察、关系、修订、批次及运行回执同进同退。批次 `outcome=PARTIAL`，`list_coverage.complete=false`；`ids/count` 仅接受记录，`requested_count/total` 为完整返回数，`failed_count` 为隔离数，原始页信息保留。`rejected` 列表含完整 ID、固定 `identity_conflict` 原因、冲突字段旧/新值；不保存整行未许可原文或凭据，不覆盖旧观察。接受 + 拒绝构成完整返回 ID 集。
- 有合格行的源 `result=PARTIAL`，无合格行且有隔离记录的源 `result=FAILED`；均有已提交隔离批次引用、`last_attempt.rejected_count/rejected`、`inserted+duplicates+rejected_count=received`，`failure` 为安全身份分类。整轮存在部分成功则 PARTIAL/3；全拒绝或全失败为 FAILED/3；只有全量成功为 SUCCESS/0。普通失败仍无批次、无提交数据。
- 不推进该源最后完整成功、完整缺席比较基线或完整覆盖变化；`absent_ids=null`。合格记录真实更新，隔离记录保留上次可信值，状态不能被误判为关闭、下架或新商家。下一次完整成功仍与上一完整成功比较；部分批次同样按实际接受观察提供字段证据。拒绝记录可回查复核。外部导入不得创建部分批次；已有批次精确回放不凭空制造观察或隔离证据。
- Schema 4 表布局和历史完整批次不变，新增部分批次元数据与同步回执字段；旧版程序不能正确读取新部分回执。部署前备份数据库，回退旧代码须配套使用备份并保留新库作恢复证据。

### 每源事务、持久化和恢复

沿用 [Schema 4](schema-4.md) 和 [store.write_db](../src/affiliate_radar/store.py)。当前实现为修订规则 7（第 59 步为 6，第 60 步升至 7）。**成功事实只认已提交的 collection_batches。** [batch_metadata](../src/affiliate_radar/monitoring.py) 接受 SUCCESS 和仅在线同步产生的 PARTIAL 子集且限制顶层键，不能塞入未验证的失败批次。使用已有 `schema_meta(key,value)`，每轮一条 `sync.v1.run.<递增序号>` 规范 JSON。序号在写锁内按整数递增，作为 run_id，禁止按墙钟或随机 ID 判先后。

- 轮次记录选中/跳过及原因、尝试的通道和 ID、执行进度、请求统计、HTTP 摘要和安全失败。成功项以 batch_id 替代运行中标记；已提交的部分或全拒绝目录另带明确 result，另记批次无法提供的执行统计（含 inserted、duplicates、conflicts、finished_at）。成功范围、版本、时间、总数、覆盖和成员从被引批次读取。不另存最后成功、聚合结果或目录副本。读取时核对批次存在、attempt_id、源、版本、结果和范围相符。无对应轮次的 import、fetch、collect 和 check 批次不能伪装成同步。
- 准入后，按规范化库路径对相邻 `.sync.lock` 持有非阻塞独占 flock 至整轮结束，复用 [checks.locked](../src/affiliate_radar/checks.py) 的保留锁文件做法。符号链接解析到同一路径，已有多硬链接库拒绝写入。另一同步进程退出 3、零请求。只读 status 不取写锁，单个 SQLite 读事务返回同一已提交快照。
- 首次写尝试前复用 store 的建库和迁移路径。无库时在临时库建立有效空 Schema 4 和首轮记录再原子发布。旧 0/2/3 或需重算的 4 先在写锁内备份，再迁移并登记轮次，失败回滚。该准备事务独立于采集，故首次网络失败可留下有效空库或已备份升级的库和失败记录。原有完整 4 仅增元数据，无 DDL、无额外迁移。禁止用公开 import 空批伪造初始化。
- 所选项初始 PENDING。每源开始前短事务写 RUNNING 和新 attempt_id，网络等待不持 SQLite 写锁。响应整批验证后走 `ingest → save → write_db`。在现有 BEGIN IMMEDIATE 内增加仅供同步的提交前操作，在修订和计数得到后校验本次运行身份、权限并写入批次引用。观察、关系、有效修订、批次和引用同进同退。提交后才报告成功。不得先提交采集再补标成功，也不能用现有内存 _capture 代替持久写入。
- 请求或验证失败不进业务写事务。写入失败先回滚，再短事务写 FAILED，既有成功不动。提交结果不明时先重读引用核对，禁止用失败覆盖已提交成功。库不可写或无法核实时停止剩余请求，返回 3，未能终结的轮次保持 INCOMPLETE。进程崩溃后只读不修复。下一次取得独占锁的同步先将无成功引用的 RUNNING 记 FAILED/interrupted、PENDING 记 NOT_STARTED，再登记新轮，禁止代发请求。NOT_STARTED 不造尝试，旧轮聚合以未完成选中项作失败。已有成功引用保持有效。记录只需用追加的新轮和当前轮内的状态更新，历史轮次不得再改写。
- 状态随所指数据库备份和恢复。旧库无记录时不得从已有历史、文件时间或 check 的 last_seq 推断成功。check 的格式 1、规则指纹、数据库身份、pending 报告、游标和旧空目录兼容规则不变，sync 不读写这些文件。恢复须使用匹配的库和检查状态，沿用原身份检查，不自动清空游标。损坏或未知版本拒绝写入，保留备份和旧记录。
