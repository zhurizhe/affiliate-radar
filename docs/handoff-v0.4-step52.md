# AffiliateRadar 开源版交接与开发路线图 · 第 52 步后

> 第 53–58 步已完成，当前状态与下一步见[第 58 步交接](handoff-v0.4-step58.md)。

2026-12-28 · **双源同步已跑通。下一步从第 53 步开始，把 7 组反例和对照写成自动化测试。** 第 53–59 步均为计划。本页接替[第 45 步交接](handoff-v0.4.md)的执行指引，历史实测以[开发日志](dev-journal-v0.4.md)各步记录为准。

## 一、先明确要交付什么

用户再次同步后，应能找到**哪个项目的哪条报价或条件变了**，看到前后原文、时间和出处，再自行决定是否值得跟进。即使无法算出涨幅，变动也应可查。

| 脚本负责 | 使用者负责，可请 AI 辅助 |
| --- | --- |
| 采集获准字段，保存历史，核对身份、覆盖、缺失和冲突 | 理解自然语言，判断两段条款是否等价、适用于哪些客户 |
| 比对记录值和报价原文，按明确条件计算差额、筛选和导出 | 评估实际待遇、推广资格、预期收益及行动价值 |

例如，原文由“先 50%，后 20%”改为“先 50%，后 10%”，脚本应并列两版。不能仅凭首个数字相同就忽略变化，也不能替用户认定所有订单的佣金都降低了 10 个百分点。

依据依次见[产品分工](product.md#脚本与使用者的分工)、[需求边界](requirements.md#变化监测的职责边界)、[来源映射](contract.md#计划身份和字段映射)、[现行监测契约](contract-v2.md#字段变化与数值规则)和[补充用例](test-cases.md#产品边界补充用例)。保留既有严格数值规则。无需扩大自然语言模式库，也不引入模型依赖、外发、更多来源、GUI 或商业评分。

## 二、接手基线

- 在父工作区内进入公开仓 `affiliate-radar/`。分支 `main`，HEAD 为 `52fa5d9518ec688fd9d7f49f4ce428751350d130`。v0.4 是工作计划，[包版本](../pyproject.toml)仍为 `0.2.0rc1`，[Schema 4](schema-4.md)，修订规则 5。
- **仅检出 HEAD 会丢失本轮产品边界。** 交接前已有英中 README、product、requirements、contract、contract-v2、test-plan、test-cases 共 8 份未提交文档。本交接另增本页，并在旧交接顶部加入口。先查看工作树，保留已有改动。私有仓、真实库、原始响应、研究表格及本机辅助目录不进入公开交付。
- 第 52 步已启用 Klibon 和 OpenAffiliate 实时目录。按[来源台账](phase-0/sources.md)逐源检查，实时 OpenAffiliate 限读取、本地留存和本机研究。实时 `openaffiliate-api:SLUG` 与历史 `openaffiliate:SLUG` 分开。不要跨来源拼接同名项目。

| 已有证据 | 结论与局限 |
| --- | --- |
| 源码回归 | 同一源码此前全量 328/328，边界复审定向 92/92。两次有重叠。下列 7 组补充用例只做过一次性复核，尚未纳入套件 |
| 第 52 步 AC-69 | macOS 真实双源当次为 68 + 1,684 = 1,752 个计划，6 批共 5,256 条观察。重复同步未观察到符合阈值的涨佣。临时库已删除，数量不能当作下一次预期 |
| 调度及首次使用 | Linux cron 有实际触发记录，启用双源后另有同环境脚本实跑。macOS 验过脚本调用，launchd 实际触发未测。早期 macOS、Linux 干净副本计时只覆盖 Klibon，最终双源旅程仍需补验 |
| 本次交接核查 | 离线查不存在的库返回 NEVER，两源 enabled，未建库。临时源码副本可生成 wheel，但构建脚本校验失败，详见第 58 步。没有重跑全量或真实联网 |

**当前使用提醒。** [每日同步脚本](../examples/sync-daily.sh)会强制设置 `RADAR_OFFLINE=0`。第 54 步修复前，离线环境不要调用它。直接使用下列只读命令。把示例库路径换成已有研究库即可，无库时无法看到历史变化。

```sh
git status --short --branch
git rev-parse HEAD
git diff --stat HEAD
export PYTHONPATH=src RADAR_OFFLINE=1
python3.11 -B -m affiliate_radar --db research.sqlite3 sync --status
python3.11 -B -m affiliate_radar --db research.sqlite3 signals --event field_changed
python3.11 -B -m affiliate_radar --db research.sqlite3 signals --field commission --direction up --minimum 20 --unit percentage_point --status incomparable
```

第二条查询覆盖当前已跟踪的字段。最后一条专查数值不可比的候选。仅原始报价改动目前可能不产生事件，需用 `history --id ID` 回看两次记录。同步与保存规则的 `check` 分开运行。

## 三、开发路线图

按 53 → 54 → 55 → 56 → 57 → 58 → 59 串行推进。在当次委托范围内执行，每步记录版本、输入、命令、实测、剩余缺口与下一步。路线图本身不授权改库、安装定时任务、提交、推送或发布。

### 53 · 固化复现，先不改业务代码

复用[固定输入](../tests/sync_v04_fixtures.py)、[封闭传输与临时库](../tests/sync_v04_support.py)。按[测试计划](test-plan.md#变化监测复核)从命令输出、SQLite 和 CSV 独立核对。下表按用例组计数，单组可包含多个断言。

| 用例 | 现状 | 自动化验收重点 | 建议落点 |
| --- | --- | --- | --- |
| AC-67a | 符合 | 自由文本条件下 30% → 50%，普通查询和 CSV 保留变化，数值规则不可比 | [研究流程](../tests/test_sync_v04_research.py) |
| AC-67b | 符合 | 比例不变，期限从 12 个月改为 6 个月。期限变化一次，佣金数值变化零次 | [研究流程](../tests/test_sync_v04_research.py) |
| AC-68a | 缺陷 | 每日脚本继承离线设置，退出 2、零请求、不建库 | [每日调度](../tests/test_sync_daily.py) |
| AC-63a | 缺陷 | 临时库实收 A，批次声明换为 B。状态和同步均退出 3，不请求、不改记录、不造缺席 | [同步事务](../tests/test_sync_v04_transactions.py) |
| AC-58a | 缺陷 | 多档报价保留全文，单值筛选待核，不能命中 +20 个百分点 | [OpenAffiliate](../tests/test_openaffiliate_api.py) |
| AC-56a | 缺陷 | 无明确月数时，`not lifetime` 不得确认为终身，保留原文 | [Klibon](../tests/test_klibon_sync.py) |
| AC-67c | 新要求 | 已核多档报价只改后段、未核报价改数值，两组原文差异各可查，均无单值涨跌 | [研究流程](../tests/test_sync_v04_research.py) |

**完成条件**为两组对照通过、四组缺陷及一组新要求在旧版按预期暴露。记录实际失败断言。导入错误、环境异常、跳过或仅断言某个尚不存在的接口都不能证明复现。AC-67c 先确定用户从哪里查原文变化，再写对应断言。

### 54 · 先修离线开关，再修批次一致性

1. [sync-daily.sh](../examples/sync-daily.sh) 继承调用者设置，对照直接执行 `sync`。复测正常双源、超时恢复、日志留存、同库重叠。通过后同步更新两份 README 的临时提醒。
2. [sync_state.success_batch](../src/affiliate_radar/sync_state.py) 按批次核对声明 ID 与实际成员集合，覆盖数量相同但成员不同、合法空目录和相同观察重放。让只读状态与[启动前检查](../src/affiliate_radar/sync.py)一致拒绝损坏状态，保留原库证据。

验收 AC-68a、AC-63a 及原 AC-60 至 AC-64、AC-68。故障注入只在临时副本进行。

### 55 · 收紧字段映射

核对 [OpenAffiliate 的 normalize_fee](../src/affiliate_radar/openaffiliate_api.py) 和 [Klibon 的 convert](../src/affiliate_radar/klibon.py)。优先采用明确结构和约定格式。格式不能确认单值时保留原报价并待核，无法确认期限时保留未知。关键词只作疑点提示，不靠添加几个特例代替证据。

验收 AC-58a、AC-56a。沿用原有明确单值、零、币种、明确期限、混合费率和未核样例，检查筛选、比较、CSV 与信号一致。区分旧观察和新映射产生的差异，避免把解析规则变化报成商家改价。不得静默改写已有观察。

### 56 · 让报价原文改动可查

按第 53 步确定的查询方式落实 AC-67c。建议先复用已有历史及两端证据，只比较获准留存的报价字段。原始响应、营销文字和采集元数据不参与。两次报价相同或重放时不重复提示，未核报价保持未核，原文差异没有数值方向。

先检查 [events.derive 与 revise](../src/affiliate_radar/events.py)、[signals](../src/affiliate_radar/signals.py)、[check](../src/affiliate_radar/checks.py) 和 [CSV](../src/affiliate_radar/tables.py)。若选择新增事件字段，先验证对默认规则、既有事件键、修订、检查游标与旧库的影响。若需改变现有规则含义或迁移用户数据，先列出兼容方案和回退办法再决定。

验收 AC-67a 至 AC-67c，并复测 AC-31、AC-66、AC-67。必须同时证明能发现文本改动、可比变动仍只报一次、未知或冲突不跨期计算。

### 57 · 全量回归和双平台验收

先在公开仓根目录执行离线回归。以下命令沿用已有本地旧库样本，测试使用副本。缺样本时单列未覆盖项。安装入口测试需要本地 pip、setuptools ≥77 和 wheel。

```sh
PYTHONPATH=src RADAR_OFFLINE=1 RADAR_LEGACY_TEST_DB="$PWD/../research/v02/list13.sqlite3" \
  python3.11 -B -m unittest discover -s . -v
git diff --check
```

核对旧库原件摘要不变。用相同候选树在 macOS、Linux 分别按[双语指南](../README.zh-CN.md)完成 AC-69、AC-70 受影响路径。真实同步前核对来源准入，另开允许联网的环境和独立空库。记录首次与重复同步、筛选导出、断网复查、定时示例、故障恢复。首次旅程目标 ≤600 秒，恢复另计。平台、网络或权限缺失时单列受阻项。区分脚本实跑和定时器触发。

### 58 · 准备本地候选，单独核验打包

冻结通过第 57 步的源码、文档、示例与测试清单。记录候选版本、摘要、已知限制和回退方法。版本号待定，不按路线图编号自动改包版本。

**已确认的打包问题。** [build_candidate.py](../scripts/build_candidate.py) 的 `project_wheel()` 在临时副本报 `unexpected wheel contents`。模块清单缺少 `__main__`、`directory_http`、`klibon_sync`、`openaffiliate_api`、`sync`、`sync_state`。旧 ZIP 样例清单也未包含每日同步脚本和两平台配置。普通源码运行不受该清单影响。

如本步包含离线包，保留严格清单校验，修正清单并核对指南、许可与依赖。现有脚本仅面向 macOS arm64、Python 3.11。用全新环境离线安装，验证 `radar` 和模块入口、合成数据、状态查询及文件摘要。未实际构建和安装的包标为未验，不能沿用旧包代表新源码。候选整理到此结束，发布另行决定。

### 59 · 用真实多期数据验证价值

先用已有、获准的不同时间点样本。人工按原文独立列出变化，再与脚本结果对照。记录覆盖计划数、真实改动、漏报、误报、待核、重复提示、复核时间及是否改变后续研究选择。没有实际改动时只能验证采集和留存，不能据此认定监测有效。缺少多期证据时记录缺口，不自动启动长期采集。

交付一份继续、调整或暂停的建议。真实资料与商业结论留在私有工作区，公开仓只保留合成回归和可公开的汇总。完成后再决定是否增加功能。

## 四、下一轮可直接使用的任务

> 只执行第 53 步。先核对公开仓 HEAD 和未提交文档，按本交接及补充用例将 7 组场景自动化。使用封闭网络替身和临时库，保留已有测试。逐组报告预期、实测、失败位置和复现命令。不要修改业务实现、联网、提交或推送。完成后停在第 54 步之前。
