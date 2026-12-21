# 04 · 数据与命令契约 1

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
| 同 ID 未知市场或渠道后获明确 US/N1 | 保留旧观察，新观察可提供身份约束。后来的未知仍未知。迟到 GB、改渠道或不同商家名称与已确认身份矛盾，整批回滚。仅 OBSERVED 值约束身份，名称、渠道忽略大小写与首尾空白 |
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
