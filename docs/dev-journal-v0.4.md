# AffiliateRadar 公开版开发日志 v0.4

## 第 38 步 · 基线冻结与来源审计

| 项目 | 实际记录 |
| --- | --- |
| UTC 时间 | 2026-12-26 07:13:23 至 07:29:27，耗时 16 分 4 秒 |
| 责任模型 | GPT-6.2 Sol，high。串行执行 |
| 开始版本 | `d5a0ea9577c64b2a7b9f21203cb39179dcead6e4`，0.2.0rc1，Schema 4，修订规则 5 |
| 开始工作区 | 无已跟踪文件改动。已有未跟踪项是系统元数据、一条工具记忆及 `docs/development-plan-v0.4.md` |
| 交付版本 | 同一 HEAD 的未提交文档改动。[权限台账](phase-0/sources.md)、[来源审计](source-audit-v0.4.md)、本日志 |
| 验收结果 | **BLOCKED（实时目录及 OpenAffiliate 持久留存权限）**。基线冻结、全套离线回归、官方协议复核、历史快照复算与文档交付均 PASS |

### 基线实测

在 macOS 27.3、CPython 3.11.13 下，以源目录直接加载，并提供一份获准的仓外旧 SQLite 样本。测试从只读原件复制临时数据库，验证迁移、回滚、恢复和重放。实际执行命令采用以下形式，其中 `LEGACY_DB` 指向获准旧库文件。

```sh
PYTHONPATH=src RADAR_OFFLINE=1 RADAR_LEGACY_TEST_DB="$LEGACY_DB" python3.11 -B -m unittest discover -q
```

203/203 通过，0 跳过，退出码 0，unittest 报告耗时 59.214 秒。此次无业务代码修复，未产生修复前后两个代码版本。

### 连接、复算与授权

- 两个匿名目录 GET 均在 2026-12-26 07:25:16 UTC 进入连接错误。`urllib.request` 返回 `PermissionError`（errno 1），两个调用均无 HTTP 状态或正文。另两个文档端点的 curl 连通性检查先前都报告无法连接当前配置的本地代理。该环境能查阅官方网页，浏览器文档探测中止。证据足以定位为当前测试路径在建立连接阶段受阻，具体由沙箱还是代理配置引起尚未证实，源站响应未知。
- 目录请求预算按客户端调用计，Klibon 1、OpenAffiliate 1。详情 0、重试 0。连接错误缺少明确瞬时故障依据，结束联网探测。采用独立 JSON 汇总核对已保存的 2026-12-25 快照，零外网请求、零新增响应文件。两源的 total、实收、唯一 slug 对账分别均为 67 和 1,671。Klibon 已有 67 条列表和 1 条旧详情通过当期源码行转换与校验。详细的 endpoint、版本、响应头、计数、哈希、字段矩阵及代码入口见[来源审计](source-audit-v0.4.md)。
- 官网及 OpenAPI 优先用于确认读权限和现行协议，旧提交许可单独核对。Klibon 公开目录事实适用 CC BY 4.0。OpenAffiliate 当前 API 允许临时读取与自用分析，持久留存和再分发证据不足，保留 `UNKNOWN`。未发送维护者询问。此次使用本地 Python/Git、公开资料检索和有界 HTTP 探测。发布材料只含聚合、字段名及来源链接。
- 实时响应计数、现行响应头与详情均未验证。若继续验证联网，需要可访问公开端点的执行环境。启用 OpenAffiliate 默认持久导入前，仍需明确的当前 API 留存授权。用户本轮停止点为第 38 步，第 39 步未启动。

### 可公开摘要

公开文档可以确认接口版本与授权范围。目录完整性需要在同一个响应里对照 `total`、实收和唯一条目数。本轮在指定 HEAD 全量离线回归 203/203 通过，两份历史快照的上述三个计数分别一致为 67 和 1,671。

## 第 39 步 · 冻结产品契约、架构及验收

| 项目 | 实际记录 |
| --- | --- |
| UTC 时间 | 2026-12-26 21:40:51 至 21:52:11，耗时 11 分 20 秒 |
| 责任模型 | GPT-6.3 Astra，xhigh。串行执行 |
| 开始版本 | `d5a0ea9577c64b2a7b9f21203cb39179dcead6e4`，0.2.0rc1，Schema 4，修订规则 5。保留第 38 步工作区与原计划 |
| 目标与交付 | 核定计划第 3 节，在[需求](requirements.md)、[产品流程](product.md)、[同步契约](contract.md)、[测试计划](test-plan.md)和[独立用例](test-cases.md)冻结命令、权限、字段、事务、状态、恢复和验收。本日志追加记录，均未提交 |
| 交付版本 | 按上一行五文件列出顺序直接拼接文件字节的 SHA-256 为 `f024e3c1ea172439f256dda6eb59abbdad0428a7d917a40424c4f2d375cdfc63` |
| 结果 | **PASS（一次设计审查及文档验证）**。统一同步实现和新增业务用例均 NOT_TESTED。第 38 步的真实连接及 S03 留存授权仍 BLOCKED |

### 审查依据与取舍

1. 在该 HEAD 用 `git grep -n -E 'def batch_metadata|def write_db|def set_meta|def comparison|def convert' -- src/affiliate_radar` 定位写入与比较边界。已有批次校验只接受成功批次，直接写入失败会违反原约束。若在采集提交后另写成功文件，进程中断会留下两种结论。选用现有 schema_meta 记轮次和尝试，逐源在同一个写事务内写成功批次及引用，原检查状态保持独立。代价是保留每轮少量元数据，首次请求失败也可能留下有效空库与诊断。
2. 旧 Klibon 转换保留 terms，未给 event。事件比较要求明确计费事件，直接比较两个百分数可能只有不可比记录。AC-66 用已核、明确按销售计费、条件一致的合成记录固定 30→50→50，AC-67 单列缺事件、缺期限和中间未知。未将受控上涨作为真实市场事实。
3. 依据第 38 步记录，S02 固定提交无法证明与 S03 同 slug 连续，也不能证明实时留存获准。保留独立实时前缀，默认跳过 S03，显式指定时拒绝。同步成功只描述选中范围。没有重复联网探测、联系维护者或调取私有记录。

### 验证与停止点

通过本地 Git、文本检索与一次性 Python 标准库检查，核对五文件及日志的相对链接、标题锚点、表格列数、AR-24 至 AR-32 到 AC-49 至 AC-70 的双向映射及四种双源结果。9 条需求、22 个用例均有唯一对应的责任需求，四组批次和观察计数对得上。可用以下命令复核冻结版本和改动范围。

```sh
cat docs/requirements.md docs/product.md docs/contract.md docs/test-plan.md docs/test-cases.md | shasum -a 256
git diff --check -- docs/requirements.md docs/product.md docs/contract.md docs/test-plan.md docs/test-cases.md
git diff --exit-code HEAD -- src tests scripts pyproject.toml
```

文档差异检查通过，业务和测试目录无本步改动。未运行产品测试，无代码修复前后数据。203/203 仅属于第 38 步。下一步是第 40 步编写独立合成测试，本次停在设计冻结。

**可公开摘要。** 单独记录尝试，就能在不改旧成功批次定义的前提下表达失败。冻结用例把两源全成功、两种部分成功和全失败分别对应到 3、1、2、0 条新观察。以上为合成预期。

## 第 40 步 · 独立合成测试与对照基线

| 项目 | 实际记录 |
| --- | --- |
| UTC 时间 | 从 2026-12-26 21:53:14 核对计划起，至 2026-12-27 01:27:24。墙钟耗时 3:34:10，含额度中断。恢复核验起点为 2026-12-27 01:22:30，未把中断时间算成测试耗时 |
| 责任模型 | GPT-6.2 Sol / high 完成初始回归及套件主体。执行额度中断后由当前 Codex（GPT-6，具体档位与推理级别不可见）接续修正测试、补充独立对照、复跑和记录 |
| 版本 | 公开仓 d5a0ea9577c64b2a7b9f21203cb39179dcead6e4。第 39 步五份文档合并摘要复核一致。新增 7 个 Python 文件及本节，未提交。按相对路径字典序直接拼接 tests/*sync_v04_*.py 的 SHA-256 为 ed1e2d106737ac40a829c1a7270a339ea6225e0011689faef5279d1a64655588 |
| 目标 | [AC-49 至 AC-67](test-cases.md#同步用例-v04) 有独立输入与固定预期。已有测试保持通过，新增功能能在现有 HEAD 得到可定位的预期失败 |
| 结果 | **PASS（第 40 步基线交付）**。旧回归 PASS，新增同步契约 RED。尚未通过统一同步验收 |

### 测试构成与复现

[夹具](../tests/sync_v04_fixtures.py)独立定义 K、O、U、T1 至 T4、原始 HTTP 正文和规范字段集合。[运行器](../tests/sync_v04_support.py)在临时目录启动隔离解释器，独立解析用户输出、CSV、SQLite 和文件摘要。[子进程](../tests/sync_v04_worker.py)通过 HTTPSHandler 替身记录实际请求、超时、读量、等待和顺序。宿主拒绝额外 sandbox-exec，改用 Python 审计钩子阻断套件子进程中的 socket、DNS 和派生进程，另对未列入脚本的请求做反例。该措施仅针对本测试路径，不代表安装了操作系统级沙箱。构建控制使用本地 pip、setuptools 和 wheel，禁用索引、依赖下载及构建隔离。源码入口不加载 PyYAML。

| 验收编号 | 测试组与独立证据 |
| --- | --- |
| AC-49 至 AC-55 | [准入和传输](../tests/test_sync_v04_requests.py)。源码与安装入口、两种权限、撤权时点、分页与版本、缓存年龄与采集逾期、重试和超长响应。等待按下限验证，观察时点与替身实际接收时刻对账 |
| AC-56 至 AC-59 | [字段和覆盖](../tests/test_sync_v04_fields.py)。货币单位、循环与条件、未核报价、别名冲突、状态和详情，含原 collect 与明确关闭对照 |
| AC-60 至 AC-64 | [事务与兼容](../tests/test_sync_v04_transactions.py)。双源四种结果、失败恢复、缺席、锁竞争、异常和进程中断、旧库与 pending、独立身份和精确重放。用真实临时 SQLite 与现有 import 验证提交前后中断及重放 |
| AC-65 至 AC-67 | [离线研究](../tests/test_sync_v04_research.py)。成员、统计、CSV、连续三轮观察与已保存规则。原标准行导入独立验证 30→50→50 仅一次 +20 pp，阈值 21 无命中。事件未明、循环缺期限、中间未知、同刻冲突均无数值涨幅命中 |

在公开仓根目录运行。LEGACY_DB 指已批准的历史 SQLite 原件，按旧测试方式只读复制。下列旧套件命令固定读取本步基线的模块名，后续加入新测试也不会改变旧组范围。第二条测试命令在本 HEAD 应退出 1。

```sh
export PYTHONPATH=src RADAR_OFFLINE=1 RADAR_LEGACY_TEST_DB="$LEGACY_DB"
git ls-tree -r --name-only d5a0ea9 tests | grep -E '^tests/test_[^/]+\.py$' | sed 's|/|.|g;s|\.py$||' | xargs python3.11 -B -m unittest -q
python3.11 -B -m unittest discover -p 'test_sync_v04_*.py' -v
```

### 实测与修正

- CPython 3.11.13。原有 203 项首跑 59.018 秒，最终复跑 53.976 秒，均退出 0、跳过 0。旧库原件 SHA-256 前后一致。AC-64 另用已核摘要的本地 PyYAML 6.0.5 和获准的历史目录调用原 load，在仓外临时库内验证固定版本首次插入 350、重放重复 350、错误版本拒绝。测试集原有 test_archive 用 350 个合成文件验证错误树拒绝。没有复制真实目录进仓。
- 接续初跑 47 个方法，155 个失败记录中有一项是测试自身的 CSV 断言错误。既有表格契约把未知金额留空，用 commission_state=UNKNOWN 表示状态。改为同时核对金额和状态。补充原导入路径对照，按既有事件格式核验 commission_conflict，校准详情的第二次请求时点。重复键和超长输入均从有效正文构造，避免由其他无关结构错误提前拒绝。未修改产品逻辑或冻结预期。
- **最终新增 51 个测试方法，12 个通过、39 个预期失败、0 异常、0 跳过，用时 17.339 秒。** unittest 把子用例单列，共 154 条失败记录。逐条归类为 5 条缺少 affiliate_radar.__main__（退出 1），149 条现有 CLI 拒绝 sync（退出 2，包含缺少应有诊断）。例如离线 sync --status 预期 0 和 NEVER，实际为参数错误 2。19 组编号都有目标失败。12 个通过项包含 5 项运行器与传输自检和 7 项既有功能对照。
- **未测范围**。入口拒绝后的新适配器、持久状态、并发和恢复断言暂未执行到。测试授权注入点 sources.LIVE_OPENAFFILIATE 只在子进程内建立。后续对接时需核对授权注入及 SQLite 写入屏障是否实际触发。测试不会为真实 S03 开启权限。第 38 步的联网与留存授权限制未解除。本步没有联网、修改原有测试、执行第 41 步或发布。

**可公开摘要**。先用旧命令验证测试工具和业务预期，能区分测试自身的失误与新功能尚未实现。本次 154 条预期失败记录归为两个入口问题，原有 203 项回归全部通过。

## 第 41 步 · OpenAffiliate REST API v1 适配器

| 项目 | 实际记录 |
| --- | --- |
| UTC 时间 | 2026-12-27T05:20:54Z 至 2026-12-27T05:33:44Z，耗时 12 分 50 秒 |
| 责任模型 | GPT-6.2 Sol，high。串行执行 |
| 基线 | 公开仓 `d5a0ea9577c64b2a7b9f21203cb39179dcead6e4`，0.2.0rc1、Schema 4、修订规则 5。第 39 步五份冻结文档与第 40 步七个测试文件复核原摘要一致 |
| 交付版本 | 按相对路径字典序拼接本步四个源码文件及两个测试文件的 SHA-256 为 `5dbfb4b916619d1b326a8250a12f3c27c675d4b52ca8dc09ad2a8962a6cd0ceb`。工作树未提交 |
| 结果 | **PASS（合成适配器和实际 SQLite 回归）**。S03 的真实 API 持久留存授权 **BLOCKED**。真实目录、详情与后续统一同步入口 **NOT_TESTED** |

[适配器](../src/affiliate_radar/openaffiliate_api.py)固定读取活动全目录，逐项校验版本、范围、计数和合法唯一 slug。空目录有一个完整批次、空成员和空字段事实。覆盖使用 Schema 4 原有批次和 occurrence。条目定位证据用 `openaffiliate-api:slug`，历史固定提交仍按 `openaffiliate:slug` 追溯。核验声明、来源更新日、核验日、创建日和本地接收时刻分别处理。未核条款保留允许的原报价和限制，业务值为 UNKNOWN。未知、分档、混合、门槛与期限依据不足的报价按各自证据落库。状态备注与核验时点单列。测试实际核对未知键、agentPrompt、logo、营销内容和带凭据 URL 的处理，真实详情调用数为零。

[目录 HTTP](../src/affiliate_radar/directory_http.py)用固定 GET、15 秒超时、有界正文和严格 UTF-8 JSON。合成对照覆盖 429 重试上限、重定向、304、截断、错误编码与长度、重复键、超时和版本不符。接收时记录 Age、Date、TTL 与时效。过期、禁止存储及未重验证响应拒绝整批。原[许可边界](../src/affiliate_radar/sources.py)增加独立 S03 准入和按时点复核，生产授权为空，理由 `retain_unknown`。入库采用原 ingest 和 [store](../src/affiliate_radar/store.py) 事务，只加可选的提交前操作。选择这一做法是因为授权可在响应接收后变化，事务末复核才能让已写观察、覆盖关系、修订和批次一起回滚。

### 实证与复现

初跑 9 个适配器方法在执行入口失败。新测试入口用错了 `runpy` 模块名，导致子进程提前返回 0 且请求轨迹为空。按原隔离运行器的 `__main__` 入口修复后，9 项均通过。最终[适配器测试](../tests/test_openaffiliate_api.py)复用第 40 步合成夹具、实际 urllib HTTPSHandler 请求替身、Python 审计钩子及独立 SQLite、历史、筛选和 CSV 断言，由[适配器入口](../tests/openaffiliate_api_worker.py)驱动。生产授权、离线、过期、版本或范围错配、撤权均有反例。请求前、重试等待时、正文后和 SQLite 实际写行后的拒绝均验证过，既有成功批次保留。

| 证据 | 实测 |
| --- | --- |
| 适配器专项 | **20/20 PASS**，19.229 秒，退出 0。反转顺序的全目录三项计数为 2/2/2，短缺为 3/2/2，重复为 2/2/1。合成首写 2、同批重放 0 插入和 2 重复、关系和修订各保持 2。新采集时刻的同值行各取新观察，第二行身份冲突整批回滚 |
| 现有研究命令 | 真实临时 SQLite 中，30%→50%→50% 产生一条 +20 个百分点的事件。未明计费事件、未明期间、两次观察之间有未知及同刻冲突均无数值涨幅信号。搜索、分组、统计、比较及两份 CSV 独立核对 |
| 原有 203 项 | **203/203 PASS**，69.305 秒，退出 0，零跳过。用[旧库交接](handoff-schema-4.md#可复现基线)所列样本的只读副本，原件前后 SHA-256 为 `bfaafb5863c80f2645f61d267797fd64825db4b984036e9e484dbda8185013c9`。历史 importer、Klibon 与 CLI 无源码差异。获准的 350 条 YAML 原件留用第 40 步成功写入与重放证据 |
| 第 40 步冻结套件 | 25.131 秒，退出 1。51 个方法为 **12 PASS、39 预期 RED**，154 个失败记录中 5 个止于缺源码模块入口、149 个止于现有 CLI 拒绝 `sync`。新增业务验收依据为本步独立适配器套件 |
| 环境与工作树 | CPython 3.11.13、SQLite 3.54.1。git diff --check 通过，新增文件自行核查末尾换行与尾随空白。无实采 API 请求 |

```sh
export PYTHONPATH=src RADAR_OFFLINE=1
python3.11 -B -m unittest -v tests.test_openaffiliate_api
# RADAR_LEGACY_TEST_DB 按旧库交接配置后运行原有测试
rg --files tests -g 'test_*.py' -g '!test_sync_v04_*.py' -g '!test_openaffiliate_api.py' | sort | xargs python3.11 -B -m unittest -v
python3.11 -B -m unittest discover -p 'test_sync_v04_*.py' -v
```

S03 的真实版本响应、真实目录总数和当前许可需另行验证。缓存每日逾期、跨源状态、崩溃恢复与 CLI 集成属于后续步骤。第 41 步完成后停下。

### 可公开摘要

目录抓取完成只说明响应完整，持久化仍受许可约束。在 SQLite 已写入观察之后撤销合成授权，整批回滚且上一次成功事实保持一致。

## 第 42 步 · Klibon 接入统一同步层

| 项目 | 实际记录 |
| --- | --- |
| 执行及验收时间 | 2026-12-27T11:39:17Z 至 11:51:57Z，北京时间 19:39:17 至 19:51:57，耗时 12 分 40 秒。首次读取工作区晚于约定的 19:33 |
| 责任模型 | GPT-6.2 Sol / high。ChatGPT Work 的模型清单确认该档位可用，实际启动参数为 `model=gpt-6.2-sol, reasoning_effort=high, fork_turns=none`，调度返回执行任务且收到运行回执。平台无独立后端模型标识回读。全步串行执行 |
| 治理依据 | 本机 2026-12-26 20:48:54（北京时间）的已安装记录及部署后原件，与当前总宪法和调度协议 v1.2、软件开发子宪法 v1.3（试行）逐字节一致。沿用该落地版本 |
| 工作树基线 | 公开仓 `d5a0ea9577c64b2a7b9f21203cb39179dcead6e4`，0.2.0rc1、Schema 4、修订规则 5。开始已有 8 个跟踪改动、16 个未跟踪文件，已逐文件记摘要。第 39 步五份冻结文档、第 40 步七个测试文件、第 41 步六个交付文件的合并 SHA-256 与对应日志一致。确认第 41 步专项和 SQLite 回归为 PASS，S03 实时留存仍 BLOCKED |
| 交付版本 | 同一 HEAD 的未提交工作树。按路径字典序拼接本步三个源码文件、两个测试文件，SHA-256 为 `8bd1129d1a521e5114578cb90ea7a588ad208837002ab5deb8a4b25cac087c4f`。既有文件只有 `sources.py` 的 Klibon LIVE 研究动作和本日志按本步范围增改，其余既有文件摘要一致 |
| 结论 | **PASS（第 42 步本地实现、合成 HTTP 对账及实际 SQLite 验收）**。**BLOCKED（Klibon 实时验收）**，本轮实际目录、详情与重试请求均为 0。停在第 42 步 |

### 触发问题、取舍与改动

原 `collect` 已验证名单和指定详情，并在一个事务中写入。它允许返回短页后继续，由累计条数推进偏移。对照输入为 `total=2`、页长请求 100、第一页实收 1 项、第二页偏移 1 再收 1 项。原命令成功写 2 项，冻结同步契约要求首个短页立即失败。新适配器复用原分页和转换，独立启用严格页长和 100 页上限。原详情继续走 `collect`，因此保留原调用行为。目录层复用第 41 步的 HTTP 逻辑，同源请求开始至少相隔 0.51 秒，15 秒超时，只有 429 可按 `Retry-After` 有界重试一次。通过正文边界检查后按响应时效决定能否留存。详见[Klibon 原采集](../src/affiliate_radar/klibon.py)及[目录适配器](../src/affiliate_radar/klibon_sync.py)。

S01 仍使用 `klibon:slug`、v1 和原 CC BY 4.0 许可。目录每页检验许可与署名，请求前、等待后、收到正文、处理授权和入库前复审本机研究权限，并在原 SQLite 写事务提交前再核对。Klibon 既有条目的同 slug 计划 URL 检查使用同一事务中的原观察证据。测试分别在改 URL、改商家、撤权和实际写入后抛出 SQLite 错误时核对原计划、批次、观察、覆盖、修订均保留。仍用原 Schema 4 和写入路径。参见[来源权限](../src/affiliate_radar/sources.py)。

固定金额按最小货币单位转换，USD 4700 得 47 USD，JPY 4700 得 4700 JPY。比例保留百分点，`up to` 和 `on some products` 保留条件原文，部分产品循环为 UNKNOWN。明确的循环月份或 lifetime 分开保留，无明确计费事件时 event 为 UNKNOWN。忽略列表的估算单次收益以及未获覆盖的详情字段。全目录缺 `commission` 与 `terms` 时两键对应的四个字段为 NOT_COVERED，部分行缺两键或只缺一个时拒绝全批。列表详情覆盖为空，旧详情的门槛及原始产品佣金可追溯，后续列表缺门槛时，最新整行的 25 EUR 上限筛选为 review，未生成门槛清空事件。

### 合成请求和持久化对账

用[专项测试](../tests/test_klibon_sync.py)和[隔离入口](../tests/klibon_sync_worker.py)驱动实际 urllib 请求路径。HTTPSHandler 仅接受剧本 URL，Python 审计钩子封闭真实网络和派生进程。下表时点来自受控替身，两个场景各用独立临时 SQLite 库。

| 场景 | 替身请求启动与范围（UTC） | 对账 |
| --- | --- | --- |
| `klibon_sync` 全目录 | 2026-01-10T00:00:00.000000Z 请求列表 `?limit=100`。00:00:00.510000Z 请求 `?limit=100&offset=100` | 两次 HTTP 200，正文分别 23,182 和 414 字节。批次页范围 100 + 1，total / received / unique / inserted 均为 101，详情 0。最后一页接收时点与批次结束和 101 条 SQLite 观察时间一致 |
| 原 `collect --slug A` | 同日 00:00:00.000000Z 请求 `?limit=100`。00:00:00.510000Z 仅请求详情 `/A` | 名单范围 A、U，详情范围 A，正文分别 627 和 541 字节。SQLite 仅写 A，时点与详情接收的 00:00:00.510000Z 一致。请求缺席详情时只发列表请求，详情 slug 错配时整批失败 |
| 第二页超时 | 列表偏移 0 成功，偏移 100 连接超时 | 2 次调用，total 101、received 和 unique 100，失败阶段 request，offset 100，无新批次或观察 |
| 许可与重放 | 对照等待、正文读取、入库前和实际 SQLite 写行后撤权，另对照精确重放和后续空目录 | 写入钩子观察到 1 次实际 insert 后撤权或抛错，前次成功的八张逻辑表不变。首写 1，精确重放插入 0、重复 1，覆盖关系仍为 1。空目录成功只增加一个空批次，未产生关闭事件 |

### 执行结果与限制

CPython 3.11.13、SQLite 3.54.1。下列命令在公开仓根目录执行，`LEGACY_DB` 指[旧库交接](handoff-schema-4.md#可复现基线)列出的获准旧库样本，测试用只读原件生成临时副本。原件前后 SHA-256 同为 `bfaafb5863c80f2645f61d267797fd64825db4b984036e9e484dbda8185013c9`。

```sh
export PYTHONPATH=src RADAR_OFFLINE=1 RADAR_LEGACY_TEST_DB="$LEGACY_DB"
python3.11 -B -m unittest -v tests.test_klibon tests.test_collect tests.test_sources
python3.11 -B -m unittest -v tests.test_klibon_sync
git ls-tree -r --name-only d5a0ea9 tests | rg '^tests/test_[^/]+\.py$' | sed 's|/|.|g;s|\.py$||' | xargs python3.11 -B -m unittest -v
python3.11 -B -m unittest -v tests.test_openaffiliate_api
python3.11 -B -m unittest discover -p 'test_sync_v04_*.py' -v
git diff --check
```

| 证据 | 实测 |
| --- | --- |
| 原 Klibon、collect、权限 | **13/13 PASS**，0.393 秒，退出 0 |
| 新 Klibon 专项 | 初次 11/11 PASS，6.046 秒。补充旧接口短页对照、后页超时、详情时点和筛选后，最终 **13/13 PASS**，6.202 秒，退出 0 |
| 原有全套 | **203/203 PASS**，54.660 秒，退出 0，零跳过 |
| 第 41 步专项 | **20/20 PASS**，14.750 秒，退出 0。S03 默认停用与历史来源保持原有行为 |
| 第 40 步冻结套件 | **12 PASS、39 预期 RED**，共 51 个方法，18.173 秒，退出 1。154 个失败记录中 5 个缺源码模块入口、149 个现有 CLI 拒绝 `sync`，含参数诊断和请求屏障。适配器专项目标由上列实测核对，协调器和 CLI 验收留给第 43、44 步 |

来源台账的公开读取与研究许可有据。本轮范围内未核实独立明确的实时请求授权，因此未发起真实 GET，也未复测当前环境连通性。真实 HTTP 状态、时间、正文大小、目录总数及指定详情均为 NOT_TESTED。第 38 步的连接失败与历史快照只归属当时版本。没有新增真实来源数据、购买额度、提交或推送。

### 可公开摘要

目录完整性可以逐页核对，同时保留指定详情的独立覆盖。合成双页的 101 个唯一条目全部持久化，另一个合成详情批次只写 1 项。在真正写入 SQLite 观察后撤销许可，整个批次回滚。

### 第 42 步联网补验 · 2026-12-27

用户随后明确授权尝试实时 Klibon 目录和单项详情。仍由 ChatGPT Work 已启动的 GPT-6.2 Sol / high 责任任务执行。命令为 `RADAR_OFFLINE=0 PYTHONPATH=src python3.11 -B -`，标准输入脚本调用 `klibon_sync.collect(Path(temp) / "directory.sqlite3")`。目录放在仓外的 `tempfile.TemporaryDirectory` 内。Python 审计钩子记录 socket 事件，urllib opener 包装器只记录固定目标、开始及返回时点、HTTP 状态和底层异常类型，实际 HTTP 打开由原 opener 执行。

| 项目 | 实测 |
| --- | --- |
| 时间与范围 | 2026-12-27T11:57:17.486855Z（北京时间 19:57:17.486855），本地发起 1 次公开目录 v1 的 `GET https://klibon.com/api/v1/open/programs?limit=100`，偏移 0，无筛选。urllib 在 11:57:17.506237Z 返回错误，距实际打开起点 19.368 毫秒 |
| 失败位置 | urllib 的底层异常为 `socket.gaierror(8)`。同一解释器的 `socket.EAI_NONAME` 值为 8。审计观察到 1 次 `socket.getaddrinfo`、0 次 `socket.__new__`、0 次 `socket.connect`，因此请求在取得可连接的地址之前中止。仅据本次记录无法定位解析失败源于本机、上游解析服务或执行环境策略 |
| 对账与结果 | 适配器阶段为 `request`、代码 `connection_failed`、偏移 0，进程退出 3。HTTP 状态、接收时间及 total 均为空，读取字节、实收、唯一项计数均为 0。SQLite 文件未创建，临时目录已清理。目录尝试 1、详情 0、重试 0 |

真实目录与指定详情验收仍为 **BLOCKED**。目录没有 HTTP 响应，单项详情缺少已验证的名单依据，未发详情请求。`EAI_NONAME` 未提供临时故障的证据，本次在首个请求后停止。无代码、测试或 OpenAffiliate 权限改动，停在第 42 步。

### 第 42 步第二次联网补验 · 2026-12-27

用户再次授权尝试。原 GPT-6.2 Sol / high 责任任务继续执行，命令仍为 `RADAR_OFFLINE=0 PYTHONPATH=src python3.11 -B -`，用标准输入诊断脚本经原 `klibon_sync.collect` 请求目录，使用仓外临时库、同一 urllib 请求审计和同一安全范围。

| 项目 | 实测 |
| --- | --- |
| 目录第二次尝试 | 2026-12-27T12:00:24.765208Z（北京时间 20:00:24.765208），发起 `GET https://klibon.com/api/v1/open/programs?limit=100`，偏移 0，无筛选。urllib 于 12:00:24.774764Z 返回 `socket.gaierror(8)`（`EAI_NONAME`），距实际打开起点 9.544 毫秒。与 11:57:17Z 的尝试在相同阶段失败 |
| 调用、响应与范围 | 目录 1、详情 0、重试 0。审计观察到 1 次 `socket.getaddrinfo`、0 次 socket 创建、0 次 socket connect。无 HTTP 状态、接收时间或 total，读取正文 0 字节，实收与唯一项均为 0。适配器为 `request/connection_failed`，偏移 0，退出 3。SQLite 未创建，临时目录已清理 |
| 本机地址解析对照 | 同一进程在 2026-12-27T12:00:24.774955Z 单独调用一次 `socket.getaddrinfo("example.org", 443, type=socket.SOCK_STREAM)`，于 12:00:24.775113Z 返回相同的 `EAI_NONAME(8)`。审计仅记录 1 次地址解析，未向对照站点建立连接 |

目录及指定详情仍为 **BLOCKED**。两个域名都出现地址解析失败，现有证据只覆盖本次执行进程的两个查询，仍无法确定解析服务或执行环境中哪一层导致失败。目录没有可验证的成员，未请求详情。仅追加本节，业务代码、测试和 OpenAffiliate 授权保持原样，停在第 42 步。

### 第 42 步网络权限生效后补验 · 2026-12-27

用户开启 ChatGPT Work 网络权限后要求再试。使用新启动的 GPT-6.2 Sol / high 责任任务，启动参数为 `model=gpt-6.2-sol, reasoning_effort=high, fork_turns=none`。12:07:57Z（北京时间 20:07:57）检查子进程环境，`CODEX_SANDBOX_NETWORK_DISABLED` 未设置。两次真实运行均为 `RADAR_OFFLINE=0 PYTHONPATH=src python3.11 -B -`，使用 CPython 3.11.13 和 SQLite 3.54.1。临时数据库位于仓外，目录调用原 `klibon_sync.collect(Path(temp) / "directory.sqlite3")`，指定详情调用原 `klibon.collect(Path(temp) / "detail.sqlite3", slugs=[selected])`。按 slug 排序选取通过新目录校验的第一项。脚本透传原 urllib opener 和正文读取，只记录公开范围、时点、状态和字节数。新目录按原配置直连，旧入口保留环境 HTTPS 代理配置。

| GET 范围 | 请求开始（UTC / 北京时间） | 正文收完（UTC / 北京时间） | HTTP / 正文字节 |
| --- | --- | --- | --- |
| 首轮新目录 `/api/v1/open/programs?limit=100` | 12:09:20.784030Z / 20:09:20.784030 | 12:09:22.535534Z / 20:09:22.535534 | 200 / 47,505 |
| 复跑新目录，同一范围 | 12:10:28.384161Z / 20:10:28.384161 | 12:10:30.303251Z / 20:10:30.303251 | 200 / 47,505 |
| 旧入口必要的名单校验，同一范围 | 12:10:30.557132Z / 20:10:30.557132 | 12:10:32.096040Z / 20:10:32.096040 | 200 / 47,505 |
| 旧入口单项详情 `/api/v1/open/programs/<已验证 slug>` | 12:10:32.097200Z / 20:10:32.097200 | 12:10:33.583578Z / 20:10:33.583578 | 200 / 4,107 |

4 次请求合计读取 146,622 字节，目录 3 次、详情 1 次、HTTP 重试 0 次，最短相邻请求开始间隔 1.540048 秒。两次新目录均为偏移 0、页长上限 100、单页 67 项，total、实收、唯一 slug、SQLite 新增均为 67。两次均核对了 1 个批次、67 条观察和 67 条覆盖关系。复跑另核对 67 条 `list` 类型的直接来源记录，适配器记载的接收时点 12:10:30.303301Z 与 SQLite 观察时点逐项一致。两次新目录响应均为 FRESH（TTL 300 秒）。

旧入口重新校验了 67 个名单成员，所选项通过名单与详情的身份一致性校验。原入口报告详情实收 1、写入 1，SQLite 只有该项的批次、观察、覆盖关系和 `detail` 类型的直接来源记录，各 1 条。两类库的完整性检查与外键检查均通过，批次覆盖、所选 ID 和数据库关联一致。

首轮真实目录已落库，核验脚本误在观察正文中读取另表存储的类型，断言后退出 1，未访问详情。脚本用临时目录清理了本轮数据，因此修正查询后只复跑一次目录，再完成指定详情。复跑的详情批次报告完成时点为 12:10:33.583652+00:00（北京时间 20:10:33.583652），比详情读完晚 74 微秒。脚本对旧入口返回的 `+00:00` 字符串和 SQLite 的规范化时间直接比较，退出 5。真实详情库按计划已清理，未保存该条观察的原始查询值供复核。随后以同一命令和已记录的完成时点，用合成详情驱动旧入口、由审计钩子封闭 socket，确认报告时点 `2026-12-27T12:10:33.583652+00:00` 与 SQLite 批次及观察存储时点 `2026-12-27T12:10:33.583652Z` 为同一时刻，退出 0。该对照复现了脚本的字符串差异。

**PASS（Klibon 真实全目录、单项详情及 SQLite 写入）**。目录时点经真实数据库逐项核对，详情时点的表示差异经离线复现。临时数据库均已清理。本次只续记第 42 步。

## 第 43 步 · 同步协调器与持久状态

**PASS（本步协调器、受控合成来源、真实 SQLite 和进程退出结果）**。未实现第 44 步 CLI。真实双源同步 NOT_TESTED，S03 仍因 `retain_unknown` 默认禁用，本步外网请求 0。

| 项目 | 核对结果 |
| --- | --- |
| UTC | 2026-12-27T16:45:31Z 至 2026-12-27T16:53:48Z，含开工核对、实现及验收，共 8 分 17 秒 |
| 责任模型 | GPT-6.3 Astra / high。当前线程配置和本轮执行记录均为 `gpt-6.3-astra`、`high` |
| 基线 | main，`d5a0ea9577c64b2a7b9f21203cb39179dcead6e4`，原工作树保留。最新部署快照与生效文件逐字节一致，总宪法 v1.2、调度协议 v1.2、软件开发子宪法 v1.3。第 42 步末次补验 PASS，真实 Klibon 目录 67、指定详情 1，本步沿用该记录 |
| 本地版本 | CPython 3.11.13、SQLite 3.54.1。下方 cat 命令所列八个文件依序拼接的 SHA-256 为 `e0ca1adef11b66587b1bc0c85f2036d34fa68bec0f17d933a2baf6e64b2cd499` |

### 实现与恢复

[协调器](../src/affiliate_radar/sync.py)按 Klibon、OpenAffiliate 的顺序选源。准入后锁定规范化库路径，网络等待期间不持 SQLite 写锁。[轮次记录](../src/affiliate_radar/sync_state.py)写入 `schema_meta` 的 `sync.v1.run.N`。只读查询在一个快照中按整数序号还原各源尝试，通过已提交批次核对身份、版本、范围和成员，计算上次成功、缺席及逾期。只读不修复。下次持锁启动先终结旧 RUNNING 和 PENDING，已提交的源保留，不代发旧请求。

两适配器复用 ingest 和 store 的提交前操作，写入引用、回读核对后再次检查许可。观察、归属、修订、批次和引用同时提交或回滚。提交后报错先核对实际引用，失败记录无法写入则停止后续请求。沿用 Schema 4、修订规则 5，不增表。首轮随临时新库原子发布。旧 0/2/3 和需重算的 4 仍走写锁内备份与升级，必要时以匹配的备份和检查状态恢复。现行完整 4 无额外迁移。测试核对旧正文、备份、规则文件与待恢复报告。

### 命令和实测

在公开仓根目录执行。LEGACY_DB 沿用[旧库交接](handoff-schema-4.md#可复现基线)的只读样本，前后 SHA-256 均为 `bfaafb5863c80f2645f61d267797fd64825db4b984036e9e484dbda8185013c9`。冻结用例和传输替身未改。[测试桥](../tests/coordinator_worker.py)把已知测试输入直接交给 `sync.synchronize` 或 `sync.status`，用返回码退出。其余既有命令仍通过原 CLI 调用。

```sh
export PYTHONPATH=src RADAR_OFFLINE=1 RADAR_LEGACY_TEST_DB="$LEGACY_DB"
python3.11 -B -m unittest -v tests.test_sync_v04_transactions.Transactions.test_ac60_both_partial_results_full_failure_and_persisted_status
python3.11 -B -m unittest -v tests.test_coordinator
python3.11 -B -m unittest discover -p 'test_sync_v04_*.py' -v
python3.11 -B -m unittest -v tests.test_openaffiliate_api tests.test_klibon_sync
git ls-tree -r --name-only d5a0ea9 tests | rg '^tests/test_[^/]+\.py$' | sed 's|/|.|g;s|\.py$||' | xargs python3.11 -B -m unittest -v
cat src/affiliate_radar/{sync.py,sync_state.py,klibon_sync.py,openaffiliate_api.py,sources.py,store.py} tests/{coordinator_worker.py,test_coordinator.py} | shasum -a 256
git diff --check
```

| 范围 | 结果 |
| --- | --- |
| 开工前 AC-60 原入口 | 0.432 秒，unittest 退出 1。四种组合均被原 CLI 拒绝，子进程退出 2 |
| [协调器](../tests/test_coordinator.py) | 最终 33/33 PASS，18.879 秒，退出 0。27 项复用冻结方法，6 项补充。子进程封闭 socket、DNS，使用真实 urllib 请求构造、合成 HTTP 响应和临时库 |
| 第 40 步冻结套件原入口 | 17.619 秒，退出 1。51 个方法中 12 PASS、39 预期 RED。154 个失败记录中 5 个缺模块入口、149 个 CLI 拒绝 sync（含 3 个诊断、1 个屏障），与第 42 步一致。未验证第 44 步实际命令可用 |
| 两适配器专项 | 33/33 PASS，20.531 秒，退出 0 |
| HEAD 原回归 | 203/203 PASS，52.934 秒，退出 0，零跳过 |

| K / O 合成响应 | 本轮结果 / 退出 | 批次 / 观察 / 修订 |
| --- | --- | --- |
| 成功 / 成功 | SUCCESS / 0 | 2 / 3 / 3 |
| 成功 / 超时 | PARTIAL / 3 | 1 / 1 / 1 |
| 超时 / 成功 | PARTIAL / 3 | 1 / 2 / 2 |
| 超时 / 超时 | FAILED / 3 | 0 / 0 / 0 |

四组均在新进程离线重读，状态退出 0，除 mode 外与同一时钟的同步报告一致。单源首次空目录各为 SUCCESS / 0、1 批 0 观察。O 成功、失败、空、再空的缺席数为 null、null、2、0，历史保留，无关闭事件。

- 强制退出 71 分别发生在 O 观察写后未提交、K 提交后、O 提交后。重读依次为 INCOMPLETE、INCOMPLETE、SUCCESS。再次启动后旧 O 分别为 FAILED/interrupted、NOT_STARTED、已提交成功。并发竞争者退出 3 且零请求，读者看到 RUNNING / PENDING。符号链接共用锁，多硬链接拒绝写入。
- 开始尝试后、429 等待中、读完正文后、写引用时分别撤权。O 均为 FAILED / 3，请求数依次为 0、1、1、1，旧成功和业务表不变。另验提交后抛错不重复采集、忽略引用写入时整批回滚、失败记录写入受阻时停在 INCOMPLETE。
- 补测首次误将时钟回退后的有效事件数当成修订数。以 T2、T2、T1 重现，查询 signal_revisions 见 T2 初见、T1 补入、T2 撤回共 3 条，当前仅 T1 初见 1 条，符合[迟到修订契约](contract-v2.md#事件标识迟到与修订)。只修正新增测试，十轮对照另验序号、完整性和外键。

本步到此停止。未修改用户 CLI、未提交、未推送。

## 第 44 步 · CLI 与源码启动入口

**PASS（CLI、无安装源码入口和离线回归）**。已安装的 `radar` 与 `PYTHONPATH=src python3 -m affiliate_radar` 共用 `cli.main`。通过这两个入口可执行 `sync`、`sync --source klibon`、`sync --source openaffiliate` 及只读 `sync --status`。

| 项目 | 实际记录 |
| --- | --- |
| UTC | 2026-12-27T21:51:17Z 开始，至 21:57:44Z 完成测试和变更核对，耗时 6 分 27 秒 |
| 责任模型 | 执行线程两条 `turn_context` 均为 `gpt-6.2-sol` / `medium`。串行执行 |
| 基线 | 公开仓 main，`d5a0ea9577c64b2a7b9f21203cb39179dcead6e4`。总宪法 v1.2、调度协议 v1.2、软件开发子宪法 v1.3 和最新部署快照逐字节一致。已核对第 43 步 PASS、第 39 步五份冻结文档和第 40 步七个冻结测试文件的摘要 |
| 环境 | macOS arm64，CPython 3.11.13、SQLite 3.54.1。离线安装使用本机 pip 25.1.1、setuptools 80.9.0、wheel 0.45.1 |
| 实现 | [CLI](../src/affiliate_radar/cli.py)校验互斥、重复和缩写，调用现有协调器处理同步或状态。stdout 输出单个 UTF-8 JSON，stderr 输出安全诊断。[源码入口](../src/affiliate_radar/__main__.py)转交同一主函数。新增[三项边界测试](../tests/test_sync_cli.py)。三文件按此顺序拼接的 SHA-256 为 `b9f55b8015682f231ba538486bb40919b190a58bf170ff1e6e883099fd04ec7d` |

### 命令与实测

在公开仓根目录执行。LEGACY_DB 为[旧库交接](handoff-schema-4.md#可复现基线)中的样本，原件用于只读测试及临时副本。前后 SHA-256 均为 `bfaafb5863c80f2645f61d267797fd64825db4b984036e9e484dbda8185013c9`。

```sh
export PYTHONPATH=src RADAR_OFFLINE=1 RADAR_LEGACY_TEST_DB="$LEGACY_DB"
python3.11 -B -m unittest -v tests.test_sync_v04_requests.Admission.test_ac49_no_install_source_help
python3.11 -B -m unittest -v tests.test_sync_v04_requests.Admission tests.test_sync_v04_transactions.Transactions.test_ac60_both_partial_results_full_failure_and_persisted_status
python3.11 -B -m unittest -v tests.test_sync_cli
python3.11 -B -m unittest discover -s . -p 'test_sync_v04_*.py' -v
python3.11 -B -m unittest discover -s . -v
git diff --check
```

| 核验 | 实际结果 |
| --- | --- |
| AC-49 修复前 | 0.096 秒，模块入口退出 1，缺 `affiliate_radar.__main__` |
| 准入与双源组合定向 | 9/9 PASS，5.963 秒，退出 0 |
| 三项 CLI 边界 | 3/3 PASS，0.847 秒，退出 0。重复参数在建库前退出 2。真实断开的 stdout 管道退出 3，独立状态查询读回已提交的 SUCCESS、一批一观察。安装脚本在 K 成功、O 合成超时后返回 PARTIAL、退出 3，只读状态同轮且库摘要不变 |
| 第 40 步冻结套件 | 51/51 PASS，32.692 秒，退出 0，零跳过。包括两源成功退出 0，两种部分成功及全失败各退出 3。逐轮核对真实 SQLite、报告、状态、请求轨迹和退出码。七个冻结文件字节不变 |
| 全量回归 | 323/323 PASS，139.932 秒，退出 0，零跳过。含 HEAD 原 203 项、冻结 51 项、协调器 33 项、Klibon 13 项、OpenAffiliate 20 项和新增 CLI 3 项 |

另复制公开仓当前源码和测试到仓外临时目录，含本地未提交成果。使用 `python3.11 -m venv --without-pip`，确认无项目安装、安装元数据和 PyYAML。原生执行 `PYTHONPATH=src python3 -B -m affiliate_radar`，附加命令与结果如下。合成运行复用冻结 HTTP 夹具与 HTTPSHandler 替身，审计钩子封闭 socket、DNS 及子进程。

| 附加命令 | 退出 / 耗时 / 实际结果 |
| --- | --- |
| `--help` / `sync --help` | 0 / 0.078 秒、0.065 秒。帮助列出真实命令、目录范围、两个源名及只读模式 |
| 无库离线 `sync --status` | 0 / 0.068 秒。NEVER、空选源、无 run_id。工作目录无新数据库或锁 |
| 无效源、缩写、互斥组合 | 各 2 / 0.062 至 0.063 秒。stdout 为空，未回显输入值 |
| 离线 `sync` | 2 / 0.068 秒。stdout 为空，stderr 报 offline，未建库 |
| 合成 `sync` | 0 / 0.100 秒。写入默认 `radar.sqlite3`，K 合成 GET 一次，成功一批一观察，SQLite 完整性检查通过。真实 O 默认跳过，原因为 `retain_unknown` |
| 同库只读 `sync --status` | 0 / 0.088 秒。再次读回同一成功轮次，请求 0，库和相邻文件字节不变 |

同一源码离线构建到仓外临时安装目录，pip 使用 `--no-index --no-deps --no-build-isolation`。直接执行该安装脚本的 `radar --help` 与 `radar sync --status` 均退出 0，后者读回同轮，零请求。原工作树已有文件逐字节保留，本日志仅追加。

本步外网请求 0，真实双源同步 **NOT_TESTED**，真实 OpenAffiliate 留存仍 **BLOCKED**。本机验证；Linux 和发布候选环境留待后续步骤。第 45 步未启动，未提交、未推送。

## 第 45 步 · 同步后的研究与监测流程

**PASS（AC-65 至 AC-67，合成双源、实际 CLI、SQLite、保存规则与 CSV）**。现有查询与数据库规则可直接消费同步结果。交付为本节验收记录。

| 项目 | 实际记录 |
| --- | --- |
| UTC | 2026-12-27T22:00:00Z 至 22:02:58Z，开工核对至验收用时 2 分 58 秒 |
| 责任模型 | 当前执行子任务 `turn_context` 实际为 `gpt-6.2-sol` / `high`。串行执行 |
| 基线 | 公开仓 main，HEAD `d5a0ea9577c64b2a7b9f21203cb39179dcead6e4`。总宪法及调度协议 v1.2、软件开发子宪法 v1.3 与最新已安装快照逐字节一致。第 39、40 步冻结文档及测试摘要、第 44 步三文件交付摘要均与日志一致 |
| 验收版本 | macOS 27.3 arm64，CPython 3.11.13、SQLite 3.54.1、项目 0.2.0rc1、Schema 4、修订规则 5。同一 HEAD 的原地工作树，`src`、`tests`、`scripts`、`pyproject.toml` 中 Git 已跟踪及未忽略文件去重后按相对路径排序拼接，83 个文件的 SHA-256 为 `778dd7ed6bd8045010c6ebb19f9912842698fe3a3ea13b219aba1db2a0055b23` |

### 实测与复现

```sh
PYTHONPATH=src RADAR_OFFLINE=1 python3.11 -B -m unittest -v \
  tests.test_sync_v04_research \
  tests.test_sync_v04_transactions.Transactions.test_ac61_failed_directory_does_not_set_absence_and_empty_keeps_history \
  tests.test_sync_v04_transactions.Compatibility.test_ac64_historical_and_live_identities_replay_and_same_value_refresh \
  tests.test_sync_v04_requests.Harness.test_audit_denies_socket_dns_and_subprocess
git diff --check
```

定向复跑 **10/10 PASS**，11.883 秒，退出 0，零跳过。首跑将 AC-64 误指到 `Transactions`，已通过正确的 `Compatibility` 类复跑。第 44 步同一交付版本的 323 项全量回归沿用其日志证据。

另从标准输入以 `PYTHONPATH=src RADAR_OFFLINE=1 python3.11 -B -` 运行一次性验收，复用 [冻结夹具](../tests/sync_v04_fixtures.py) 与封闭的 [CLI 运行器](../tests/sync_v04_support.py)。单库顺序执行源码模块入口的 `sync`、`rule-save`、`check`、`compare`、`history`、`events`、`signals`、`search`、`export-plans`、`export-signals`、`sync --status`。19 次 CLI 子进程均退出 0，4 轮同步共 8 次合成目录 GET，详情 0，查询、检查及导出请求 0。验收耗时 2.525 秒，SQLite `PRAGMA quick_check` 返回 `ok`。T1 至 T4 为 2026-01-10 至 13 日 UTC 零点。

| 验收面 | 实测证据 |
| --- | --- |
| 离线研究与名单 CSV | T1 的 `search --percent-min 30 --status all` 命中、待核、排除各 1，对应 `openaffiliate-api:A`、`openaffiliate-api:U`、`klibon:A`。统计总数 3，佣金、Cookie 覆盖均 2/3，backup 分组 3 个成员。两个 Pine 各自保有完整 ID 和出处，比较为 15% 与 30%。命中及待核 CSV 各一行，ID、状态、观察时点、原因与查询一致。待核佣金列为空，`commission_state=UNKNOWN` |
| 基线、变更与去重 | T1/T2/T3 批次、观察、修订数分别为 2/3/3、4/6/4、6/9/4。同一持久数据库规则 `commission:1` 固定向上且阈值为 20 个百分点。独立进程读写同一规则和状态文件，依次得 BASELINE、MATCH、EMPTY_WINDOW，游标分别为 0→3、3→4、4→4。T2 同时点用新报告路径再次 `check` 得 EMPTY_WINDOW（4→4）。同步前后状态文件一致，`check` 持久写报告及游标，数据库字节一致 |
| 历史、事件与信号 CSV | 历史为 30%→50%→50%，仅 `openaffiliate-api:A` 于 T2 产生一次佣金事件，`delta="20"`、`direction="up"`、`unit="percentage_point"`。前后有 sale、per sale 与对应 URL、观察时点及 API 版本。报告、`events`、`signals` 同一条变更，信号 CSV 的 ID、事件类型、字段、时点、差额、方向和单位逐项一致。阈值改为 21 后查询和 CSV 数据行均为 0 |
| 缺席与不可比 | T4 仅从 O 的目录去掉 A，状态列出 `absent_ids=["openaffiliate-api:A"]`，库累计 8 批、11 观察、4 修订，历史仍为 T1/T2/T3，最新有据状态 ACTIVE，关闭事件 0。T4 的 50% 名单查询和 CSV 同为 A 的 T3 观察，历史涨佣信号保持一条。计费事件未明、循环期限未明、中途未知、同刻冲突四组无数值命中，差额、单位、方向均为空。原 Klibon 详情门槛可追溯，后续列表使最新筛选待核，门槛清空事件 0 |

本步外网请求 0。真实双源同步 **NOT_TESTED**，真实 OpenAffiliate API 在默认配置中仍为 `retain_unknown`、留存 **BLOCKED**。本日志为本步唯一仓内改动，保留既有工作树，停在第 45 步。未提交、未推送。

## 第 46 步 · 每日本机同步与 AC-68

**PASS（AC-68 合成调度环境、macOS 实际脚本调用）**。新增一次性入口、两平台示例与回归测试，未安装系统任务，未改业务源码。Linux 本机无可用环境，其调用命令与系统定时器均为 **NOT_TESTED**。

| 项目 | 实际记录 |
| --- | --- |
| UTC | 2026-12-28T03:17:14Z 开始实现，至 03:28:51Z macOS 实测完成。墙钟约 12 分钟 |
| 基线 | 公开仓 main，HEAD `d5a0ea9577c64b2a7b9f21203cb39179dcead6e4`。总宪法 v1.2、调度协议 v1.2、软件开发子宪法 v1.3。第 45 步 83 文件工作树摘要复核为 `778dd7ed6bd8045010c6ebb19f9912842698fe3a3ea13b219aba1db2a0055b23` |
| 实现 | [一次性入口](../examples/sync-daily.sh)、[cron 示例](../examples/affiliate-radar-sync.cron)、[launchd 示例](../examples/com.affiliateradar.daily-sync.plist)。直接调用 `python -B -m affiliate_radar --db D sync`，不另造同步逻辑。四个绝对路径环境变量缺一或为相对路径时退出 2；`RADAR_SOURCE` 可选，与 `sync --source` 相同。日志每轮新建 `sync-<UTC>-<pid>.log`，写入开始/结束 UTC、同步 JSON、stderr 诊断与原退出码，不覆盖旧日志。脚本自身 `cd /`、`umask 077`，不重试、不驻留、不安装任务。`check-cron.sh` 原样保留 |
| 新增测试 | [tests/test_sync_daily.py](../tests/test_sync_daily.py) 4 项：示例静态约束；T1 成功 → T2 首请求超时 → T3 恢复，含独立保存的数据库规则状态前后字节不变；同库重叠；相对路径拒绝 |
| 测试结果 | `PYTHONPATH=src RADAR_OFFLINE=1 python3.11 -B -m unittest -v tests.test_sync_daily`：**4/4 PASS**，1.481 秒，退出 0，零跳过。首轮 4 项失败均为测试自身问题（shim 参数偏移、规则检查在空库无观察、日志时间戳与报告时间戳混用），修正后通过，产品逻辑未改 |

### AC-68 实测（合成传输替身、独立进程、同一临时库）

子进程用最小环境 `PATH=/usr/bin:/bin`、`TZ=UTC`，无 HOME 与继承的 RADAR 变量，工作目录为仓外空目录。`RADAR_PYTHON` 指向包装隔离 worker 的 shim，HTTP 只走冻结夹具的 HTTPSHandler 替身，审计钩子封闭 socket/DNS/子进程。

| 场景 | 退出码 | 核对结果 |
| --- | --- | --- |
| T1 目录成功 | 0 | 报告 SUCCESS、run_id 1，最近成功 T1，1 请求，日志 1 个文件，退出码行 0 |
| T2 首个请求超时 | 3 | 报告 FAILED，`failure={request,timeout,0}`，最近成功仍 T1，stderr 指向当轮日志，T1 日志字节不变 |
| T3 恢复成功 | 0 | run_id 3，最近成功 T3，三份日志并存且 T2 仍为退出码 3 |
| 同库已有同步在运行 | 3 | 屏障停在首请求处，后到进程零请求，日志写 `sync: sync_busy` 与退出码 3，在先轮次保持 RUNNING 并最终 SUCCESS、run_id 1，T1 成功不变 |
| 规则状态 | — | 规则文件与 check 状态文件前后字节相同，工作目录无新增文件 |
| 相对路径配置 | 2 | 运行前拒绝，无 worker 轨迹、无日志、无库 |

### macOS 实际调用（非系统定时器）

以真实 `python3.11`（`/opt/homebrew/bin/python3.11`）与真实 Klibon 公开目录，在仓外临时目录生成填好绝对路径的 plist 副本，`plutil -lint` 通过。按 plist 的 `ProgramArguments`、`EnvironmentVariables`、`WorkingDirectory=/` 直接执行，模拟 launchd 的调用环境；未 `launchctl bootstrap`，系统定时器是否触发为 **NOT_TESTED**。

| 项目 | 实测 |
| --- | --- |
| 命令调用 | 两次前台调用均退出 0，stderr 空。首次耗时 2.22 秒 |
| 结果 | run_id 1：klibon SUCCESS，`retain_unknown` 的 openaffiliate SKIPPED；total/实收/唯一/插入均为 68，重复 0，请求 1，48,183 字节，`FRESH`，age 1.548 秒，ttl 300 秒，observed_at `2026-12-28T03:28:51.669862Z` |
| 日志 | 每轮一个文件，首行 `started_at=2026-12-28T03:28:49Z`，末两行 `finished_at=2026-12-28T03:28:51Z`、`exit_code=0`；第二次调用新增第二个文件，库大小 1,572,864 字节 |
| 未验证 | launchd 实际按日程触发、Linux cron 实际调用与 Linux 定时器。未安装任何系统任务 |

**可公开摘要。** 同步入口只做一次前台调用并把每轮输出与退出码留在独立日志中。合成连续三轮的退出码为 0、3、0，重叠进程退出 3 且零请求；真实 Klibon 目录当日 68 项，单页一次请求。

## 第 47 步 · 全量回归与真实来源验收

**PASS（全量离线回归 327/327，Klibon 真实目录 AC-69 部分）**。**BLOCKED（双源真实同步）**：S03 OpenAffiliate 当前 API 的持久留存仍无明确许可，默认停用、零请求。

| 项目 | 实际记录 |
| --- | --- |
| UTC | 2026-12-28T03:28:52Z 至 03:33:23Z，约 4.5 分钟 |
| 基线 | 同 HEAD。旧库原件 `../research/v02/list13.sqlite3` 前后 SHA-256 均为 `bfaafb5863c80f2645f61d267797fd64825db4b984036e9e484dbda8185013c9` |
| 全量回归 | `PYTHONPATH=src RADAR_OFFLINE=1 RADAR_LEGACY_TEST_DB=$PWD/../research/v02/list13.sqlite3 python3.11 -B -m unittest discover -s . -v`：**327/327 PASS**，unittest 150.982 秒，退出 0，零失败零跳过。组成：HEAD 原 203、冻结同步 51、协调器 33、Klibon 13、OpenAffiliate 20、CLI 3、新增每日同步 4 |

### S03 许可复核（2026-12-28 UTC）

- `openaffiliate.dev/about` 仍写 “Source code — MIT licensed”，数据用途答 “Can I use this data in my own product? Yes”，并注明 attribution appreciated but not required；`/docs/api` 未新增数据许可条款。
- GitHub `main` 根目录 2026-12-28 仍无 LICENSE 文件（raw 返回 404，API `license: null`），README 末尾写 “License MIT”。issue #74（2026-08-14 创建）仍 open，0 条评论，无维护者回复。
- 结论：官网与 README 支持临时读取与自用分析；完整 API 响应的本地持久留存与再分发仍缺少可核对的明确条款，台账保持 `retain_unknown`，`LIVE_OPENAFFILIATE` 仍为 `None`。未联系维护者。

### AC-69 实测（独立新库，真实 Klibon）

仓外临时目录新建库，`RADAR_OFFLINE=0`，源码模块入口。2026-12-28T03:33:02Z 至 03:33:09Z。

| 命令 | 退出 | 结果 |
| --- | --- | --- |
| `sync`（默认双源） | 0 | SUCCESS，run_id 1；klibon SUCCESS，openaffiliate SKIPPED `retain_unknown`。total=实收=唯一=插入=68，重复 0，请求 1，48,183 字节，单页 offset 0，HTTP 200，`FRESH`，age 1.548 秒，ttl 300 秒，无逐项详情。耗时 2.546 秒，库 1,572,864 字节 |
| `sync --source klibon` | 0 | run_id 2，另一源 NOT_SELECTED；1 请求 48,183 字节，total/实收/唯一 68，插入 68、重复 0（新观察时点） |
| `sync --source openaffiliate` | 2 | stderr `sync: retain_unknown`，零请求，未建轮次 |
| `sync` 重复 | 0 | run_id 3，同前；三次批次 3、观察 204、修订 68 |
| `sync --status` | 0 | SUCCESS，run_id 3，stale=false，只读 |
| `search --percent-min 30 --status all` | 0 | match 35、review 15、exclude 18，共 68 |
| `stats --by category` | 0 | total 68，16 个类别 |
| `compare klibon:activitysmith klibon:agentclick` | 0 | 30% 与 20%，两列出处分别为各自计划 URL |
| `export-plans --percent-min 30 --status all` | 0 | 写入 68 行，CSV 48,982 字节，全部 klibon 来源 |
| `export-signals ... --minimum 20` | 0 | 写入 0 行（仅一次观察时点，无变化信号，符合预期） |

核对：三次批次的 `list_coverage` total/count 均为 68、页数 1、`detail_coverage.ids=[]`、`field_coverage.detail=[]`、列表字段 11 个；`PRAGMA integrity_check=ok`，`foreign_key_check` 为空。临时库与导出已清理，未写入公开仓。**双源真实同步、OpenAffiliate 真实响应计数为 NOT_TESTED/BLOCKED**，不据此判 AC-69 整体通过。

**可公开摘要。** 全量离线 327 项通过，旧库原件摘要不变。真实 Klibon 目录当日 68 项，单页 48,183 字节，默认双源命令退出 0 但只写入了获准的 Klibon；双源交付仍因 OpenAffiliate 留存许可未知而受阻。

## 第 48 步 · 英中首次使用指南

**PASS（文档交付与链接核对）**。`README.md` 重写，新增 `README.zh-CN.md` 双向链接；`docs/quickstart.md` 顶部加指针，`docs/notices.md` 增补三个定时示例、源码入口与 S03 停用说明。

| 项目 | 实际记录 |
| --- | --- |
| UTC | 2026-12-28T03:34:25Z 至 03:36:55Z，约 2.5 分钟 |
| 改动 | `README.md`（8,442 字节）、`README.zh-CN.md`（7,976 字节）、`docs/quickstart.md` 首段、`docs/notices.md`。旧 README 的阶段表和中文简介迁入双语指南的状态与范围段；历史文档链接保留在 `docs/` 内不再从根 README 重复列出 |
| 覆盖项 | 支持平台、源码启动、离线合成示例、来源开关、同步与状态、筛选与导出、历史与信号、定时、日志、备份恢复、故障排查；英文与中文逐节对应 |
| 核对 | 四份文档相对链接 42 条全部存在（英文 14、中文 14、notices 11、quickstart 3）。在仓外临时目录复制 `src/` 与 `examples/` 后用 bash 实跑 README 合成命令：`sync --status` 得 NEVER 且两源启停正确；`import demo.csv` 得 5 条；`search --tag backup` 得 match 3 / review 1 / exclude 1；`signals` 命中 `demo:A +10`；`rule-save` 与 `check` 退出 0；离线 `sync` 退出 2 并报 `sync: offline` |
| 标注 | 真实数量写明为 2026-12-28 UTC 当次观测（68 项、48,183 字节）并注明会变化；合成示例与真实同步分开描述；未测平台 Linux 明确写出 |

**可公开摘要。** 中英文指南给出一致的源码入口、首次同步、离线示例、每日同步与排错步骤；默认 `sync` 退出 0 只代表已启用的 Klibon 成功。

## 第 49 步 · 干净环境首次使用验收（AC-70）

**PASS（macOS 本机干净副本）**。**NOT_TESTED / BLOCKED（Linux 平台）**：本机无 Linux 环境（无 docker、podman、lima、multipass、qemu、UTM），不宣称跨平台通过。**双源真实同步**仍 BLOCKED。

| 项目 | 实际记录 |
| --- | --- |
| UTC | 2026-12-28T03:36:55Z 冻结候选，03:46:09Z 至 03:46:16Z 执行旅程，约 7 秒墙钟（不含人工阅读） |
| 时间说明 | 本机 shell 时钟显示为 GMT+8 的 11:36–11:47，与记录的 UTC 03:36–03:47 相差 8 小时；测试内冻结时钟（T1–T4）与此无关 |
| 候选树 | 150 个文件（`git ls-files --cached --others --exclude-standard`，排除 `.DS_Store`、`.workbuddy/`），按路径排序的 `sha256sum` 清单文件 SHA-256 为 `beb65ed0ef2edd446f40fd886b994e210f9971c293ddc034506e2e24284c7113`。复制到仓外 `/tmp/radar-ac70-clean`，逐文件摘要复核一致 |
| 干净条件 | 副本无 `.git`、无 `__pycache__`、无 `.venv`、无 `*.sqlite3`、无安装的 `affiliate_radar`（`import affiliate_radar` 失败）、无 PyYAML；工作目录 `/tmp/radar-ac70-work` 为空 |
| 环境 | macOS 27.3 arm64（Darwin 27.3.0），`/opt/homebrew/bin/python3.11` CPython 3.11.13、SQLite 3.54.1。注意本机默认 `python3` 为 3.13.12，指南要求先确认 `python3 --version >= 3.11` |

按英文 README 顺序，`PYTHONPATH=/tmp/radar-ac70-clean/src`，`alias radar='python3.11 -B -m affiliate_radar'`，真实网络：

| 步骤 | 命令 | 退出 | 结果与累计耗时（秒） |
| --- | --- | --- | --- |
| 帮助 | `--help` | 0 | 列出 19 个子命令，0.09 |
| 空库状态 | `sync --status` | 0 | NEVER；klibon enabled，openaffiliate disabled `retain_unknown`，0.20 |
| 首次真实同步 | `sync` | 0 | SUCCESS，run_id 1；klibon 68 项、1 请求、48,183 字节；openaffiliate SKIPPED，1.89 |
| 状态 | `sync --status` | 0 | SUCCESS，stale=false，2.00 |
| 筛选与统计 | `search --percent-min 30 --status all`；`stats --by category` | 0 | match 35 / review 15 / exclude 18；total 68、16 类别，2.18 |
| 导出 CSV | `export-plans ... --output shortlist.csv` | 0 | 68 行，2.29 |
| 再次同步与历史 | `sync`；`history --id klibon:activitysmith`；`events` | 0 | run_id 2，插入 68、重复 0、absent_ids 空；历史 2 点；事件 1 条（首次观察），4.24 |
| 断网查询 | `RADAR_OFFLINE=1 search --percent-min 30` | 0 | match 35 / review 15 / exclude 18，4.35 |
| 定时示例 | `examples/sync-daily.sh` 绝对路径四变量，真实 Klibon | 0 | run_id 3；日志 1 个，含 `exit_code=0`，6.95 |
| 离线合成 | `import examples/demo.csv` | 0 | 5 条，7.07 |

另用 `search --status all --missing cookie_days` 得 exclude 68（当前 Klibon 列表不含 Cookie 字段，属预期），`browse --by category` 得 15 组。整段旅程自动执行 7.07 秒，远低于 600 秒目标；未等待次日定时触发。库文件 4,403,200 字节（三次同步后）。未测：故障恢复计时、Linux 平台、真实双源（S03 停用）、系统定时器实际触发。

**可公开摘要。** 在无旧库、无安装、无缓存的干净副本上，按中英文 README 从帮助到真实 Klibon 同步、筛选、导出、再次同步、断网查询、定时脚本与离线示例全部退出 0，累计 7.07 秒；Linux 与双源真实数据仍待环境与许可。

## 第 50 步 · 研发记录整理与验收矩阵

**PASS（记录整理草稿，不发布）**。本步只追加本日志与汇总表，不改代码、测试、示例或候选文件。第 46–49 步记录已按步即时写入上文。

| 项目 | 实际记录 |
| --- | --- |
| UTC | 2026-12-28T03:46:41Z 至 03:47:30Z |
| 候选版本 | 150 文件清单 SHA-256 `beb65ed0ef2edd446f40fd886b994e210f9971c293ddc034506e2e24284c7113`（第 49 步冻结）；本步只改本日志，该摘要不覆盖 `docs/` |
| 脱敏核对 | 公开记录只含聚合计数、字段名、版本、UTC、摘要与公开 URL。无账户、凭据、私有路径、原始响应正文或数据库文件。真实库建在仓外临时目录，测后已删除 |

### 验收矩阵（第 46–51 步范围）

| 验收面 | 状态 | 证据 |
| --- | --- | --- |
| AC-68 本机每日同步（合成调度环境） | PASS | 第 46 步 4/4 测试：退出 0/3/0/3，日志分轮不覆盖，重叠零请求，规则状态不变 |
| AC-68 macOS 调用 | PASS（脚本实跑，非系统定时器） | 第 46 步：按 plist 字段实跑两次，退出 0，日志 2 个 |
| AC-68 Linux cron 调用 | PASS（脚本实跑，非系统定时器） | 第 51 步补充：Ubuntu 24.04 + Python 3.12.3 最小环境按示例命令行退出 0，run_id 1、68 项；示例原样 `python3.11` 路径退出 127 后已改示例并复测 |
| AC-68 系统定时器实际触发（macOS launchd / Linux cron） | NOT_TESTED | 未安装任何定时器 |
| AC-69 全量离线回归 | PASS | 第 47 步 327/327，零跳过，旧库原件摘要前后一致 |
| AC-69 Klibon 真实目录 | PASS（单源） | 第 47 步：68 项、1 请求、48,183 字节、三项计数一致、无详情请求；状态、筛选、比较、导出均退出 0 |
| AC-69 双源真实同步 | BLOCKED | S03 留存许可 `UNKNOWN`，默认停用零请求；台账与运行时未改 |
| AC-70 macOS 干净副本旅程 | PASS | 第 49 步：7.07 秒，全部退出 0 |
| AC-70 Linux 干净副本旅程 | PASS | 第 51 步补充：Ubuntu 24.04 + Python 3.12.3，150 文件干净副本，帮助到规则保存累计 6.08 秒，全部退出 0 |
| AC-70 故障恢复计时、次日定时触发 | NOT_TESTED | 第 49 步未等待触发；恢复路径由第 46 步合成覆盖 |
| 文档双语一致与链接 | PASS | 第 48 步：42 条相对链接存在，命令实跑通过 |

### 中文纪实草稿

本轮（第 46–51 步）在已有 Python 3.11+ 源码上补齐"每天自动跑一次"的能力，并把首次使用文档与验收证据整理到可复核状态。新增 `examples/sync-daily.sh` 作为单次前台入口，直接调用已有 `sync`，不复制业务逻辑；日志每轮新建一个文件，记录起止 UTC、JSON 报告、诊断与原退出码，失败不会覆盖旧日志；同库并发由已有文件锁拒绝，后到进程退出 3、零请求。Linux cron 与 macOS launchd 各给一份绝对路径示例，均不自动安装。

测试先用合成传输、独立进程和最小环境固定 AC-68 的四个场景：首日成功退出 0，次日首请求超时退出 3 且最近成功仍是首日，第三日恢复退出 0 且失败日志仍可查，重叠进程退出 3 且零请求；另核对独立保存的规则状态字节不变。实现过程中出现的问题全部在测试自身（shim 参数偏移、规则检查前置数据、日志时间戳来源），修正后 4/4 通过，未改产品代码。

全量离线回归 327/327，旧库样本前后摘要不变。联网复核 OpenAffiliate 的许可：官网与 README 仍写 MIT，但仓库主分支根目录仍无 LICENSE，issue #74 仍开放且无回复，因此其当前 API 的本地持久留存继续标为未知并停用。真实 Klibon 同步在独立新库得到 68 项、单页 48,183 字节，计数三项一致且无逐项详情；默认 `sync` 退出 0 只代表已启用的 Klibon。随后重写英文 README、新增中文 README 并同步 quickstart 与 notices，最后把 150 个文件冻结到仓外干净副本，只按 README 走完从帮助到真实同步、筛选、导出、再次同步、断网查询、定时脚本与离线示例，累计 7.07 秒。Linux 与双源真实同步因缺环境与缺许可保留为未测/受阻。

### English abstract draft

Steps 46–51 add a single-shot daily sync entry and bring first-use documentation and acceptance evidence to a reviewable state. `examples/sync-daily.sh` wraps the existing `sync` command, writes one non-overwriting log per run (UTC start/end, JSON report, diagnostics, original exit code), and relies on the existing file lock so a second process on the same database exits 3 with zero requests. Cron and launchd examples use absolute paths and never install themselves. Synthetic regression covers success, first-request timeout, recovery, and overlap (exit codes 0, 3, 0, 3) and confirms saved-rule state is untouched. The full offline suite passes 327/327 with the legacy database digest unchanged. Live Klibon returned 68 programs in one 48,183-byte page; OpenAffiliate stays disabled (`retain_unknown`) because its main branch still has no LICENSE file and issue #74 remains unanswered, so the dual-source real acceptance is BLOCKED. A clean 150-file copy completed the documented macOS journey in 7.07 seconds; Linux remains untested.

## 第 51 步 · 独立复核与交付结论

> 本段为 2026-12-28T03:52Z 当时的记录。Linux 平台随后已补验（见下文“第 51 步补充 · Linux 平台补验”）；S03 已于第 52 步启用并完成双源真实验收（见文末“第 52 步 · 启用 S03 与双源真实验收”）。

**交付结论：BLOCKED**。第 46–50 步的已测项有证据且无影响目标的已知缺陷，但第 51 步 PASS 条件要求"两源和两平台达到要求"：OpenAffiliate 真实同步因许可未知未通过（BLOCKED），Linux 平台未实测（NOT_TESTED），故整体不判 PASS，也不判 FAIL（无已复现的验收偏差）。

| 项目 | 实际记录 |
| --- | --- |
| UTC | 2026-12-28T03:47:12Z 至 03:52Z 左右，约 5 分钟 |
| 复核方式 | 新上下文独立只读复核（不写仓库、不联网、不安装任务），另由本人对其结论中一条争议点做复核 |
| 候选树 | 150 文件清单 SHA-256 `beb65ed0ef2edd446f40fd886b994e210f9971c293ddc034506e2e24284c7113`，独立重算一致（带或不带末尾换行结果相同）；相对冻结时只有本日志变化 |
| 独立复跑 | 全量 `unittest discover -s .` 327 项通过（复核人实测约 125 秒）；`tests.test_sync_daily` 4/4；`sh -n`、`plutil -lint` 通过；`git diff -- examples/check-cron.sh` 为空 |

### 复核核对项

| 验收面 | 复核结果 | 依据 |
| --- | --- | --- |
| 第 46 步入口 | 通过 | `examples/sync-daily.sh:15-44` 绝对路径校验、`cd /`、单次前台、`set -C` 新建日志、原退出码；cron/plist 绝对路径、无 `KeepAlive`；只调用 `-m affiliate_radar sync` |
| 日志数字 | 一致 | README 8,442 / 7,976 字节；42 条相对链接；19 个子命令；327/327；68 项 / 48,183 字节 |
| 文档 | 通过 | 双语双向链接；临时目录离线复跑 `sync --status`、`import`、`search`、离线 `sync` 退出 2、`rule-save`、`check`、`signals` 均与文档一致 |
| 许可边界 | 通过 | `sources.py:54` `LIVE_OPENAFFILIATE=None`；台账与 notices 一致；未把双源写成通过 |
| 回退 | 通过 | README 备份恢复段；`check-cron.sh` 未改 |

### 复核提出的两点与处理

1. 复核人认为 `radar --db old.sqlite3 upgrade --backup old.backup.sqlite3` 参数顺序错误。本人实测：该写法解析正常并进入业务判断（库不存在时退出 2 报 `upgrade: database does not exist`）；复核人建议的 `radar upgrade --db old.sqlite3 ...` 反而报 `invalid arguments` 退出 2。README 与中文版写法正确，不修改。
2. `sync-daily.sh` 日志名含秒级 UTC 与 PID，同一 PID 同一秒内重复运行会被 `set -C` 拒绝并退出 3，不会覆盖旧日志；属可接受边缘，不改。

### 未执行的门禁与理由

- Linux 平台（cron 调用、干净副本旅程）：本机无 Linux 环境，未安装虚拟机或容器。
- 系统定时器实际触发（launchd / cron）：未安装系统任务，只按 plist 字段前台实跑。
- 双源真实同步与 OpenAffiliate 真实响应：留存许可仍为 `UNKNOWN`，保持停用、零请求；未联系维护者。
- 故障恢复计时：第 49 步未单独计时，恢复路径由第 46 步合成测试覆盖。

### 解除条件与补验入口

| 阻塞项 | 解除条件 | 应从哪一步补验 |
| --- | --- | --- |
| OpenAffiliate 当前 API 持久留存 | 取得可核对的明确许可（如主分支出现 LICENSE 覆盖数据、或 issue #74 获维护者答复），更新台账并改 `LIVE_OPENAFFILIATE` | 第 47 步双源真实同步，再复跑第 48 步文档与第 49 步旅程 |
| Linux 平台 | 在 Linux + Python 3.11+ 环境用同一候选树执行 | 第 49 步 Linux 独立记录；第 46 步 Linux cron 调用 |

到此停止。未提交、未推送、未发布、未安装系统任务、未迁移用户库。

## 第 51 步补充 · Linux 平台补验（2026-12-28）

**Linux 平台由 NOT_TESTED 转为 PASS（部分）**。经 `ssh vardnox-test` 得到一台 Linux 主机，按同一候选树补验第 46 步 cron 调用与第 49 步干净副本旅程。**双源真实同步仍 BLOCKED**，交付结论仍为 BLOCKED。

| 项目 | 实际记录 |
| --- | --- |
| UTC | 2026-12-28T05:32:50Z 至 05:45Z 左右 |
| 环境 | Linux 6.18.58.1-microsoft-standard-WSL2 x86_64，Ubuntu 24.04.5 LTS，CPython 3.12.3，SQLite 3.45.1，2 vCPU，cron 服务 active；非 root 用户 vardnox（uid 1000），`sudo` 需密码未用 |

### Linux 补验

| 项目 | 实际记录 |
| --- | --- |
| 候选树 | 从本机 `git ls-files --cached --others --exclude-standard`（排除 `.DS_Store`、`.workbuddy/`）得 150 文件，用 `COPYFILE_DISABLE=1 tar --no-xattrs` 传到远端，除 `docs/dev-journal-v0.4.md` 外逐一 SHA-256 与冻结清单一致（该文件为本轮追加日志所致） |
| 第 46 步测试 | `PYTHONPATH=src RADAR_OFFLINE=1 RADAR_LEGACY_TEST_DB=/tmp/radar-legacy/list13.sqlite3 python3 -B -m unittest -v tests.test_sync_daily`：**4/4 PASS**（1.78 秒） |
| 全量离线回归 | 同命令 `unittest discover -s . -v`：**327/327 PASS**，unittest 177.363 秒，退出 0，零跳过；旧库样本 SHA-256 前后均为 `bfaafb58…13c9` |
| 首次失败与归因 | 首轮 2 项 ERROR：`test_installed_script_dispatches_partial_sync_and_read_only_status`、`test_ac49_both_entrypoints_reject_illegal_options_without_leaking_values`，均因 `tests/sync_v04_support.py:318` 的离线 `pip install` 需要本机 `pip` 与 `setuptools>=77`/`wheel`，而系统 `/usr/bin/python3` 无 `pip`（`No module named pip`）。属环境缺构建工具，非产品缺陷；在 `/tmp/radar-venv` 建 venv 并从清华镜像装 setuptools 84.2.1、wheel 0.48.0（首次从默认索引下载校验和不符、换镜像后成功）后 327/327 全过。未装系统包、未改系统 Python |
| 干净副本 | 150 文件复制到 `/tmp/radar-ac70-linux-src`，无 `.git`、无 `__pycache__`、无 `.venv`、无 `*.sqlite3`，系统 Python 无 `affiliate_radar` 可导入；工作目录 `/tmp/radar-ac70-linux-work` 为空 |
| cron 示例实跑 | 用 `env -i SHELL=/bin/sh PATH=/usr/bin:/bin`、`cd /` 按示例命令行执行。按示例原样 `RADAR_PYTHON=/usr/bin/python3.11` 首次退出 **127**，日志显示 `/usr/bin/python3.11: not found`（本机只有 `/usr/bin/python3`）；改为 `/usr/bin/python3` 后退出 0，日志 `exit_code=0`，run_id 1，klibon 68 项、1 请求、48,183 字节、`observed_at=2026-12-28T05:42:08.712008Z`。未安装 crontab 条目（未使用 `crontab` 写入），系统定时器是否实际触发仍 **NOT_TESTED** |

### Linux 干净副本旅程（AC-70）

`PYTHONPATH=/tmp/radar-ac70-linux-src/src`，`alias radar='python3 -B -m affiliate_radar'`，真实网络：

| 步骤 | 命令 | 退出 | 结果与累计耗时（秒） |
| --- | --- | --- | --- |
| 帮助 | `--help` | 0 | 首行 `usage: radar [-h] [--db DB]`，0.09 |
| 空库状态 | `sync --status` | 0 | NEVER；klibon enabled，openaffiliate disabled `retain_unknown`，0.21 |
| 首次真实同步 | `sync` | 0 | SUCCESS，run_id 1；klibon 68 项、1 请求、48,183 字节；openaffiliate SKIPPED，1.60 |
| 状态 | `sync --status` | 0 | SUCCESS，stale=false，1.71 |
| 筛选与统计 | `search --percent-min 30 --status all`；`stats --by category` | 0 | match 35 / review 15 / exclude 18；total 68、16 类别，1.92 |
| 导出 CSV | `export-plans ... --output shortlist.csv` | 0 | 68 行，2.04 |
| 再次同步与历史 | `sync`；`history --id klibon:activitysmith`；`events` | 0 | run_id 2，插入 68、重复 0；历史 2 点；事件 1 条，3.91 |
| 断网查询 | `RADAR_OFFLINE=1 search --percent-min 30` | 0 | match 35 / review 15 / exclude 18，4.02 |
| 定时示例 | `sync-daily.sh` 绝对路径四变量 | 0 | 日志 1 个，含 `exit_code=0`；run_id 3，68 项、1 请求、48,183 字节、`observed_at=2026-12-28T05:41:42.783062Z`，5.68 |
| 离线合成 | `import examples/demo.csv` | 0 | 5 条，5.81 |
| 保存规则 | `rule-save` 与 `check` | 0 | 均退出 0，6.08；随后误设 `RADAR_OFFLINE=1` 的 `sync` 退出 2 `sync: offline`，7.98 |
| 离线缺失查询 | `search --status all --missing cookie_days` | 0 | exclude 71 / match 1 / review 0（含真实库中缺 cookie_days 的记录，属预期） |

整段自动执行至 S10 约 6.08 秒，远低于 600 秒目标；库文件 5,902,336 字节（三次同步后），含 `research.sqlite3.sync.lock` 锁文件。未等待次日定时触发，未装定时器。

### 本轮修改（3 个文件）

| 文件 | 改动 | 原因 |
| --- | --- | --- |
| `examples/affiliate-radar-sync.cron` | 命令行 `RADAR_PYTHON=/usr/bin/python3.11` 改为 `/usr/bin/python3`；注释补充“填你自己 Python 3.11+ 的绝对路径（`command -v python3`），很多系统只有 `/usr/bin/python3`” | 原示例在 Ubuntu 24.04 上退出 127（无 `python3.11`），属可复现的示例缺陷 |
| `README.md` | 首段环境句补充 Linux（Ubuntu 24.04 x86_64，WSL2）、CPython 3.12.3、SQLite 3.45.1 实测，并提示 `RADAR_PYTHON` 用 `command -v python3` 的绝对路径 | 第 49 步时写“Linux 未实测”，现已有实测 |
| `README.zh-CN.md` | 同上，中文对应改法 | 双语一致 |

修改后核对：`PYTHONPATH=src RADAR_OFFLINE=1 python3.11 -B -m unittest tests.test_sync_daily tests.test_examples` **6/6 PASS**（4.97 秒）；README.md 8,547 字节、README.zh-CN.md 8,111 字节；42 条相对链接仍全部存在；`git diff --check` 通过。第 49 步冻结的 150 文件清单 SHA-256 `beb65ed0…` 因上述 4 个文件（含本日志）变更而不再适用；当前 149 个非日志文件的清单 SHA-256 见下文“候选树复核”。

### 解除条件与剩余阻塞

| 阻塞项 | 状态 | 说明 |
| --- | --- | --- |
| OpenAffiliate 当前 API 持久留存 | **BLOCKED** | 2026-12-28 复核：主分支 3,850 个路径无 LICENSE 文件，GitHub `license: null`，README 写 MIT，issue #74 仍 open、0 条评论；台账保持 `retain_unknown`、运行时 `LIVE_OPENAFFILIATE=None`、零请求 |
| Linux 平台 | 已补验（PASS 部分） | 仅 Ubuntu 24.04 x86_64 WSL2 + CPython 3.12.3；未测其他发行版/裸机 |
| 系统定时器实际触发 | **NOT_TESTED** | 未安装 cron 条目或 launchd 任务；仅按最小环境前台执行命令行 |
| 故障恢复计时 | **NOT_TESTED** | 恢复路径由第 46 步合成测试覆盖 |

### 候选树复核（修改后）

按路径排序的 150 文件清单中排除 `docs/dev-journal-v0.4.md` 后的 149 文件清单 SHA-256 为 `e04720cb45be4b50986c22def068599c61c7535b196360e76e7440b598eecd43`（清单算法同第 49 步：每行 `sha256  路径`，对整份清单求 SHA-256）。排除本日志是因为本日志在记录后仍会增长，纳入会产生自指；本日志的具体字节数随审计追加而变化，不以摘要锚定。三份修改文件已单独同步到远端并复测。

## 第 51 步补充二 · Linux cron 系统定时器实跑与故障恢复计时（2026-12-28）

**系统定时器由 NOT_TESTED 转为 PASS（Linux cron，Ubuntu 24.04）**；**故障恢复计时已实测**。主机为 `ssh vardnox-test`（Ubuntu 24.04.5 LTS，WSL2，CPython 3.12.3，cron 服务 active，时区 Asia/Shanghai，非 root 用户）。

| 项目 | 实际记录 |
| --- | --- |
| UTC | 2026-12-28T05:56:13Z 至 06:00Z 左右 |
| 部署 | 150 文件候选树（`COPYFILE_DISABLE=1 tar --no-xattrs`）传到远端用户家目录 `~/affiliate-radar`，逐文件 SHA-256 与清单一致；清单 SHA-256 `20dcd14a4dc138d2c613e2c9e5a932ece068e54fbee0c1524eadbd9fee0850ad`。数据库与日志目录 `~/radar-data`、`~/radar-data/logs` |
| 安装 | 用 `examples/affiliate-radar-sync.cron` 渲染 `/ABSOLUTE/PATH` 为真实绝对路径后 `crontab` 安装为用户级每日 07:30 任务（`RADAR_PYTHON=/usr/bin/python3`）；`crontab -l` 确认仅此一条命令。未装 `/etc/cron.d`，未改系统文件 |
| 触发验证 | 临时在用户 crontab 追加同一命令行、改为每分钟触发；cron 实际执行两轮，各生成一个日志：`sync-20261228T055702Z-49657.log`（started 05:57:02Z，finished 05:57:04Z，exit_code=0，run_id 1，klibon 68 项、1 请求、48,183 字节）与 `sync-20261228T055904Z-50024.log`（started 05:59:04Z，finished 05:59:05Z，exit_code=0，run_id 2）。随后删去每分钟条目，`crontab -l` 仅剩 `30 7 * * *`。两次日志并存、互不覆盖；库 `PRAGMA integrity_check=ok`，observations 136、collection_batches 2，库文件 2.9 MiB |

### 故障恢复计时（真实网络失败，非替身）

在远端临时库 `/tmp/radar-fault2`，以 `examples/sync-daily.sh` 连续三轮，用 `unshare -rn`（无网络命名空间）制造真实连接失败：

| 轮次 | 条件 | 退出码 | 耗时（秒） | 核对 |
| --- | --- | --- | --- | --- |
| T1 成功 | 正常联网 | 0 | 1.89 | 最近成功写入，run_id 1 |
| T2 失败 | `unshare -rn env ... sync-daily.sh` | 3 | 0.11 | `sync: failed`；`--status` 为 FAILED，`failure={request, connection_failed, 0}`，最近成功仍为 T1，stale=false；日志仍写 `exit_code=3` |
| T3 恢复 | 正常联网 | 0 | 1.32 | run_id 3，最近成功更新；三份日志并存（0/3/0） |

另在空库用同一无网络命名空间单独跑一次，退出 3、`connection_failed`，日志 `exit_code=3`。测试目录 `/tmp/radar-fault*` 已删除，未写入 `~/radar-data` 的库。

### 验收矩阵更新（仅本段相关行）

| 验收面 | 状态 | 证据 |
| --- | --- | --- |
| AC-68 系统定时器实际触发（Linux cron） | PASS | 本段：cron 服务实际触发两轮，日志 2 个、退出码 0、库完整 |
| AC-68 系统定时器实际触发（macOS launchd） | NOT_TESTED | 未安装 launchd 任务 |
| AC-70 故障恢复计时 | PASS（Linux） | T1 1.89 秒、T2 失败 0.11 秒、T3 恢复 1.32 秒；状态与日志核对如上 |
| AC-70 其他 Linux 发行版与裸机 | NOT_TESTED（不阻塞） | AC-70 只要求 macOS 与 Linux 两平台；本机与远端均为 Linux（Ubuntu 24.04，远端为 WSL2），其他发行版与裸机未测 |

### 遗留唯一阻塞

OpenAffiliate 当前 API 持久留存许可仍为 `UNKNOWN`，台账 `retain_unknown`、`LIVE_OPENAFFILIATE=None`。主机上 cron 运行时的默认 `sync` 也只写入已启用的 Klibon，OpenAffiliate 行显示 `SKIPPED retain_unknown`。双源真实验收仍 **BLOCKED**。

## 第 52 步 · 启用 S03 与双源真实验收（AC-69）

**PASS（双源真实同步 AC-69、全量离线回归 328/328）**。项目所有者决定启用 OpenAffiliate 当前 API 同步；公开仓只分发代码与合成示例，真实数据由使用者本机抓取，不存在随仓再分发。S03 的 grant 只含 `read`/`retain`/`research`，不含 `distribute`。

| 项目 | 实际记录 |
| --- | --- |
| UTC | 2026-12-28T06:10Z 至 06:31Z 左右 |
| 授权变更 | `src/affiliate_radar/sources.py`：`LIVE_OPENAFFILIATE = Grant("openaffiliate-api", "api-v1", "MIT", frozenset({"read", "retain", "research"}), online=True)`。依据官网 About「数据可用于自有产品，署名受欢迎但非必需」与 README 的 MIT 声明；每条观察记许可名 `MIT`、About URL、署名 `OpenAffiliate https://openaffiliate.dev` 与修改说明 |
| 适配器修正 1 | 真实响应 `filters={"q":null,"category":null,"type":null,"sort":"relevance"}` 被 `unexpected_filters` 拒绝（`sort` 为 OpenAPI 默认值，不是有效筛选）。新增 `no_effective_filter`：空值或 `sort=relevance` 视为未筛选，其他 sort 值仍拒绝；补合成测试 |
| 适配器修正 2 | 4 个真实项目（`markty`、`lazy-ads`、`postnitro-ai`、`aifetchly`）的 `commission.rate` 为数字（OpenAPI 允许 string 或 number），被 `invalid_program` 拒绝。`offer()` 将数字 rate 转为十进制文本；补合成测试 |
| 测试调整 | `tests/test_sync_v04_requests.py`：AC-51 改为默认双源成功（`selected=[klibon, openaffiliate]`），无授权场景用 `grant="none"`；AC-52 预选撤权与状态断言改用 `grant="none"`。`tests/test_sync_daily.py`：AC-68 合成线改为双源（T1/T3 两源成功，T2 两源超时）。`tests/test_sync_cli.py`：关闭 stdout 用例改为双源。`tests/test_openaffiliate_api.py`：缺授权/离线失败用例改 `grant="none"`，新增默认授权成功与 MIT 许可断言、数字 rate 与 `sort=relevance` 用例 |
| 全量回归 | `PYTHONPATH=src RADAR_OFFLINE=1 RADAR_LEGACY_TEST_DB=$PWD/../research/v02/list13.sqlite3 python3.11 -B -m unittest discover -s . -v`：**328/328 PASS**（unittest 163.567 秒），零失败零跳过 |

### 首次真实同步的两次失败（均如实保留）

1. 第一次：klibon SUCCESS（68 项），openaffiliate FAILED `{stage: pagination, code: unexpected_filters}`，total/received/unique 均 1,684，4,525,560 字节。修正 `sort=relevance` 后重试。
2. 第二次：klibon SUCCESS，openaffiliate FAILED `{stage: validation, code: invalid_program}`，逐条转换定位到上述 4 个数字 rate 项目。修正后第三次成功。

### AC-69 实测（独立新库，两源真实目录，macOS）

仓外临时目录新建库，`RADAR_OFFLINE=0`，源码模块入口，2026-12-28T06:25:38Z 起：

| 命令 | 退出 | 耗时（秒） | 结果 |
| --- | --- | --- | --- |
| `sync`（默认双源，run 1） | 0 | 10.34 | SUCCESS；klibon 68 项、1 请求、48,183 字节；openaffiliate 1,684 项、1 请求、4,525,560 字节、`API-Version: 1`、`FRESH`（age 3,220 秒，ttl 3,600 秒）；两源 total=实收=唯一=插入，重复 0，冲突 0，详情请求 0，单页；库 44,691,456 字节 |
| `sync --source klibon`（run 2） | 0 | 3.07 | SUCCESS；klibon 68 项、1 请求、48,183 字节，新观察时点插入 68、重复 0；openaffiliate NOT_SELECTED |
| `sync --source openaffiliate`（run 3） | 0 | 14.48 | SUCCESS；openaffiliate 1,684 项、1 请求、4,525,560 字节，插入 1,684、重复 0；klibon NOT_SELECTED |
| `sync` 重复（run 4） | 0 | 22.35 | SUCCESS；两源同前，各 1 请求，新观察时点插入 68 与 1,684、重复 0 |
| `sync --status` | 0 | 0.56 | SUCCESS，run_id 4，两源 enabled=true、stale=false |
| `search --percent-min 30 --status all` | 0 | 0.33 | match 204 / review 1,335 / exclude 213，共 1,752 行 |
| `stats --by category` | 0 | 0.14 | total 1,752，27 个类别 |
| `compare klibon:activitysmith openaffiliate-api:10web` | 0 | 0.12 | 两列出处分别为各自来源 URL |
| `export-plans --percent-min 30 --status all` | 0 | 0.22 | 写入 1,752 行，CSV 1,962,938 字节；source 列 klibon 68、openaffiliate-api 1,684 |
| `export-signals --field commission --direction up --minimum 20 --unit percentage_point` | 0 | 18.72 | 写入 0 行（各源仅首次观察后同值重复，无变化信号） |

对账：`PRAGMA integrity_check=ok`，`foreign_key_check` 为空；collection_batches 6（klibon 3 批、openaffiliate 3 批），observations 5,256，signal_revisions 1,752；每批 `list_coverage.total=count=ids`（68 或 1,684）、页数 1、`detail_coverage.ids=[]`、`field_coverage.detail=[]`、列表字段 11 与 19；plans 来源 klibon 68、openaffiliate-api 1,684；库 129,331,200 字节。临时库与导出测后已删除。

### Linux 主机复验

远端 `vardnox-test` 的 `~/affiliate-radar` 已更新为当前 150 文件树（含上述两处适配器修正）。以 cron 同款最小环境（`env -i SHELL=/bin/sh PATH=/usr/bin:/bin`）执行 `examples/sync-daily.sh`：退出 0，run_id 3，SUCCESS，selected=[klibon, openaffiliate]；klibon 68 项 1 请求 48,183 字节，openaffiliate 1,684 项 1 请求 4,525,560 字节；日志 `sync-20261228T063042Z-50360.log`（started 06:30:42Z，finished 06:30:57Z，exit_code=0）。

### 文档同步

`README.md`（8,848 字节）与 `README.zh-CN.md`（8,380 字节）改为两源均启用、记录当次双源观测值与 AC-69 结果；`docs/contract.md` 更新 S03 默认启用、grant 范围、`sort=relevance` 与数字 rate；`docs/requirements.md`、`docs/test-cases.md`（AC-51、AC-69）、`docs/test-plan.md`、`docs/notices.md` 同步；`docs/phase-0/sources.md` 新增「2026-12-28 · S03 启用决定」并更新总表 S03 行；`docs/handoff-v0.4.md` 顶部加更新注记。相对链接检查无缺失，`git diff --check` 通过。

### 候选树复核

150 文件清单中排除本日志后的 149 文件清单 SHA-256 为 `e735b4fc26c1ab175fc7ad6756dc6825886f81ffca08d511ddf16db9c683bede`（算法同前：每行 `sha256  路径`，对整份清单求 SHA-256）。

### 仍为 NOT_TESTED / 范围外

- macOS launchd 系统定时器实际触发（未安装）；Linux cron 已于第 51 步补充二实际触发两轮。
- 其他 Linux 发行版与裸机（AC-70 只要求 macOS 与 Linux 两平台；Ubuntu 24.04 WSL2 已测）。
- OpenAffiliate 许可的后续澄清（若维护者回复，按新条款重新评估）。

## 第 53–58 步 · 固化边界用例、修复并准备本地候选（2026-12-28）

**PASS。** 七组产品边界用例已纳入自动化套件；四组缺陷与一组新要求在旧实现上按预期失败后修复通过。全量离线回归 **339/339 PASS**，旧库原件摘要不变。本段未提交、未推送、未发布。

### 第 53 步 · 先写测试复现（未改业务代码）

新增 8 个测试方法（含 1 个冲突补充），复用[固定输入](../tests/sync_v04_fixtures.py)、[封闭传输与临时库](../tests/sync_v04_support.py)，落点与[路线图](handoff-v0.4-step52.md)一致：

| 用例 | 测试落点 | 旧版实测 |
| --- | --- | --- |
| AC-67a | `tests.test_sync_v04_research.Research.test_ac67a_free_text_conditions_change_is_queryable_but_numeric_rule_is_incomparable` | 通过 |
| AC-67b | `...test_ac67b_duration_change_is_one_change_without_commission_numeric_change` | 通过 |
| AC-67c | `...test_ac67c_quote_text_only_changes_are_queryable_without_single_value_rises` | 失败：`AssertionError: 0 != 1`（U 无原文事件；O 因旧映射把两版都当 50% 也无事件） |
| AC-68a | `tests.test_sync_daily.SyncDaily.test_ac68a_daily_script_inherits_offline_setting_without_requests_or_database` | 失败：`AssertionError: 0 != 2`（脚本强制联网） |
| AC-63a | `tests.test_sync_v04_transactions.Transactions.test_ac63a_declared_batch_members_must_match_stored_batch_observations` | 失败：状态期望退出 3 实际 0 |
| AC-63a 正例 | `...test_ac63a_empty_directory_and_identical_replay_remain_valid` | 通过（合法空目录与相同观察重放不被误拒） |
| AC-58a | `tests.test_openaffiliate_api.OpenAffiliateAPI.test_ac58a_multi_tier_quote_is_kept_in_full_and_never_hits_single_value_rules` | 失败：`{'mode':'percent','amount':50}` 而非 conditional 待核 |
| AC-56a | `tests.test_klibon_sync.KlibonSync.test_ac56a_negated_lifetime_without_months_keeps_duration_unknown_and_terms` | 失败：duration 为 `OBSERVED` 而非 `UNKNOWN` |

复现命令（旧版）：`PYTHONPATH=src RADAR_OFFLINE=1 python3.11 -B -m unittest -v` 加上述 8 个测试名，结果 `Ran 8 tests ... FAILED (failures=5)`。

### 第 54 步 · 离线开关与批次一致性

| 文件 | 改动 | 验证 |
| --- | --- | --- |
| `examples/sync-daily.sh` | 删除命令行前缀 `RADAR_OFFLINE=0`，继承调用者设置；未设置时仍为联网默认 | AC-68a：继承 `RADAR_OFFLINE=1` 时退出 2、日志 `sync: offline`、零请求、不建库；直接 `sync` 对照一致 |
| `src/affiliate_radar/sync_state.py` | `success_batch` 核对批次声明 `list_coverage.ids` 与 `batch_observations` 实际成员集合及观察时点；损坏状态由只读状态与启动前检查共同拒绝，事务回滚保留原库 | AC-63a：数量相同但成员不同的篡改使状态和同步均退出 3、零请求、事实与 `schema_meta` 不变；空目录与重放正例通过 |
| `README.md`、`README.zh-CN.md` | 删除“脚本强制 `RADAR_OFFLINE=0`”的临时提醒，改为继承说明 | 双语一致 |

`PYTHONPATH=src RADAR_OFFLINE=1 python3.11 -B -m unittest tests.test_sync_daily tests.test_sync_v04_transactions -q`：**22/22 PASS**（10.386 秒）。

### 第 55 步 · 收紧字段映射

| 文件 | 改动 | 依据 |
| --- | --- | --- |
| `src/affiliate_radar/openaffiliate_api.py` | `normalize_fee` 增加 `single_value`：percentage/flat 的 `rate` 文本必须是约定单值格式（单个数，可带 `%` 或货币符号/代码）；含 `then` 等额外文字时不再取首个数字当单一费率，改为 `conditional` 保留原文待核；原有条件关键词、tiered/hybrid、缺币种与未核语义不变 | AC-58a：`value=50, rate=50% then 20%` 完整保留在 raw，规范化值为 `conditional`，`search --percent-min 50` 为 review，不命中 +20 个百分点；既有精确小数等样例仍通过 |
| `src/affiliate_radar/klibon.py` | 无 `duration_months` 时仅对未被否定词（`not/no/never/non`）修饰的 `lifetime` 确认为终身，其余保留原文并让期限为 UNKNOWN | AC-56a：`15% recurring, not lifetime` 期限 UNKNOWN，terms 原文保留 |

`PYTHONPATH=src RADAR_OFFLINE=1 python3.11 -B -m unittest tests.test_openaffiliate_api tests.test_klibon_sync tests.test_sync_v04_fields -q`：**46/46 PASS**（28.082 秒）。

### 第 56 步 · 报价原文变化可查

| 文件 | 改动 | 兼容性 |
| --- | --- | --- |
| `src/affiliate_radar/events.py` | `CHANGE_FIELDS` 新增 `quote`；`quote_box` 仅取 `raw` 中获准留存的 `commission`、`payout`、`restrictions`，不比较响应元数据、状态说明或营销文字；`point` 支持 `quote` 及同刻 `CONFLICT`；`derive` 在规范字段未产生变化的观察才生成 `quote` 事件，`comparable=false`、`reason=text_only`（冲突为 `quote_conflict`），无方向、单位或差额；数值计算不跨冲突 | 新事件键含字段 `quote`，不改既有事件键、数值阈值、默认规则含义或已保存规则；未核报价规范字段仍为 UNKNOWN |
| `src/affiliate_radar/tables.py` | CSV 中 `quote` 值显示规范化原文子集 | 仅新增字段展示分支 |
| `docs/contract-v2.md`、`docs/product.md`、`docs/test-cases.md`、两份 README | 记录 `quote` 契约、移除“仅原文改动仍会漏报”的旧限制说明、补充自动化落点 | 双语一致 |

验收：`PYTHONPATH=src RADAR_OFFLINE=1 python3.11 -B -m unittest tests.test_sync_v04_research tests.test_signals tests.test_events tests.test_checks -q` **68/68 PASS**（22.568 秒）；新增 `...test_ac67c_quote_conflict_never_becomes_a_numeric_direction_or_bridges_periods` **1/1 PASS**。AC-67a/b/c 全过，AC-31、AC-66、AC-67 原用例全部保留通过（可比变动仍只报一次，未知/冲突不跨期计算）。

### 第 57 步 · 全量回归与双平台验收

**全量离线回归。** 命令 `PYTHONPATH=src RADAR_OFFLINE=1 RADAR_LEGACY_TEST_DB="$PWD/../research/v02/list13.sqlite3" python3.11 -B -m unittest discover -s . -v`：**339/339 PASS**（unittest 133.627 秒，零失败零跳过）；`git diff --check` 通过；旧库 `../research/v02/list13.sqlite3` SHA-256 前后均为 `bfaafb5863c80f2645f61d267797fd64825db4b984036e9e484dbda8185013c9`。

**真实双源旅程（相同候选树，独立空库，允许联网；仅源码运行，非候选包）。**

| 项目 | macOS 27.3 arm64 / CPython 3.11.13 / SQLite 3.54.1 | Linux Ubuntu 24.04 WSL2 x86_64 / CPython 3.12.3 |
| --- | --- | --- |
| 来源准入 | 两源 enabled；`sync --status` 空库 NEVER，不建库 | 同左 |
| 首次同步 | 退出 0，SUCCESS，run 1，10.41 秒；Klibon 68 项/1 请求/48,183 字节，OpenAffiliate 1,684 项/1 请求/4,525,560 字节，重复 0 | 退出 0，SUCCESS，run 1，12.11 秒；两源计数与字节数同上 |
| 重复同步 | 退出 0，SUCCESS，run 2，16.69 秒；插入 68 与 1,684，重复 0 | 退出 0，SUCCESS，run 2，22.99 秒；插入 68 与 1,684，重复 0 |
| 离线状态/筛选/导出 | status SUCCESS、stale=false；search `match 196 / review 1,360 / exclude 196`（共 1,752）；stats 27 类；export-plans 写入 1,752 行、1,963,737 字节；`signals --event field_changed` 0 行 | 同左（导出 1,752 行、1,963,737 字节） |
| 每日脚本实跑 | 退出 0，run 3，日志 `sync-20261228T091845Z-69314.log` 记 `exit_code=0`（耗时 21.90 秒） | 退出 0，日志 `sync-20261228T092013Z-59602.log`，started 09:20:13Z / finished 09:20:46Z，`exit_code=0` |
| 每日脚本离线继承 | 新库 + `RADAR_OFFLINE=1`：退出 2，日志 `sync: offline`，库不存在 | 同左，退出 2，库不存在 |
| 真实网络故障恢复 | 未注入（本机 `sandbox-exec` 被环境禁止；以合成超时用例与 Linux 实跑覆盖） | `unshare -rn`：退出 3，FAILED，两源 `{stage: request, code: connection_failed, offset: 0}`，0.18 秒；恢复同步退出 0，SUCCESS，run 5 |
| 库核对 | `integrity_check=ok`，外键空；batches 6、observations 5,256、plans 1,752；库 87,019,520 字节 | `integrity_check=ok`，外键空；batches 8、observations 7,008；库 171,610,112 字节 |

说明：本日两源实际内容较第 52 步未变，`signals --event field_changed` 为 0 行；筛选分布变化来自第 55 步把无法确认单值的报价改为待核。首次旅程从空库到导出约 30 秒内，低于 600 秒目标。未安装任何定时器；Linux cron 触发见第 51 步补充二。

### 第 58 步 · 本地候选与打包核验

| 项目 | 结果 |
| --- | --- |
| 构建脚本 | `scripts/build_candidate.py` 的 `MODULES` 补齐 `__main__`、`directory_http`、`klibon_sync`、`openaffiliate_api`、`sync`、`sync_state` 共 24 个模块；ZIP 样例清单补 `sync-daily.sh`、`affiliate-radar-sync.cron`、`com.affiliateradar.daily-sync.plist` 共 12 个示例；保留严格清单校验与 `.sh` 可执行位 |
| 候选包 | `../local-builds/step58/AffiliateRadar-0.2.0rc1-macos-arm64-py311.zip`，SHA-256 `e1575830803b750f2c59334df90dfc9e695ce9772efef126d38406c7cd3ba71c`，274,247 字节；版本仍为 `0.2.0rc1`；第二次独立构建 `cmp` 一致 |
| 包内容 | ZIP 22 项；`SHA256SUMS` 逐项 OK；wheel 含 24 个模块与 6 个 dist-info 文件；旧包 `../local-builds/AffiliateRadar-0.2.0rc1-macos-arm64-py311.zip`（`e6953586…`）保留未覆盖 |
| 全新环境离线安装 | `python3.11 -m venv` 新建环境，`pip install --no-index --find-links wheels --require-hashes -r requirements.txt` 成功（affiliate-radar 0.2.0rc1、PyYAML 6.0.5）；`radar --help` 与 `python -m affiliate_radar --help` 均列出 19 个子命令 |
| 安装后功能与摘要 | `demo.csv` 导入 5 条、`search --tag backup` 为 match 3 / review 1 / exclude 1；`period-1/2.json` 各导入 4 条，`signals` 命中 1；空库 `sync --status` 为 NEVER 且不建库；已安装 24 个模块字节与 wheel 完全一致 |
| 已知限制 | 候选包仅 macOS arm64 / CPython 3.11；Linux 只验证源码树；macOS launchd 实际触发与 macOS 真实网络故障注入未测；OpenAffiliate 实时计数随日期变化；包未发布 |
| 回退方法 | 未提交、未推送；源码基于 `52fa5d9` 的工作树，可 `git checkout -- .` 回退本次改动（保留未跟踪文档需另行处理）；旧候选包仍在 `../local-builds/` 原路径 |

### 候选树清单摘要

清单算法同前：按路径排序，每行 `sha256  路径`，对整份清单求 SHA-256。清单范围：`git ls-files` 的 150 个跟踪文件加未跟踪的 `docs/handoff-v0.4-step52.md`，排除本日志（会继续增长）后共 150 个文件。清单 SHA-256：`446b96e5dc955ae0b3c50464f0bd662ae49501fdd08ca8d6ea02f6321a087853`。新增的 `docs/handoff-v0.4-step58.md` 不在清单内。

## 第 59 步 · 复核缺陷修复与规则 6 迁移（2026-12-28）

**PASS。** 复核提出的 4 项 P1 与 2 项 P2 缺陷均已修复并补回归测试。全量离线回归 **347/347 PASS**（unittest 177.294 秒），旧库 `../research/v02/list13.sqlite3` SHA-256 前后均为 `bfaafb5863c80f2645f61d267797fd64825db4b984036e9e484dbda8185013c9`。改动未提交、未推送。

| 问题 | 修复 | 回归 |
| --- | --- | --- |
| 报价变化漏报（同时分类变化） | `events.derive` 只在本期 `commission`/`payout`/`restrictions` 规范字段也变化时抑制 `quote` 事件；无关字段变化不再吞掉并永久跳过原文变化 | AC-67d：未核报价 80%→70% 与分类同时变化，两条事件均可查 |
| 采集范围变化误报（Klibon 详情→列表） | `quote_box` 仅取实际覆盖且非空的报价键；`quote_differs` 只比较双方共同覆盖的键，覆盖缩小或恢复不当作变化 | AC-67f：详情含门槛与限制，切回列表后无 `payout`/`restrictions`/`quote` 事件 |
| 冲突数据参与数值计算 | `single_value` 要求原文单值数值与结构化 `value` 一致，不一致降为 `conditional` 保留原文；同一时点 `quote` 冲突（`CONFLICT`）阻断后续 `commission`/`payout` 数值计算，原因 `quote_conflict` | AC-58b：原文 30%、value=50 待核不命中 50% 筛选与 +20 个百分点；AC-67e：同刻 `30%`/`30` 冲突后 30%→50% 不计算 |
| 升级产生虚假佣金变化 | `source_signature` 对数值字段比较原始来源事实（`raw.commission`/`raw.payout` 与 conditions 规范值）；原始报价相同而仅因映射规则版本不同导致规范值不同的，不生成变化事件 | AC-71a：规则 5 旧库升级后重采相同多档报价，无 `commission` 变化，规则不转 MATCH |
| Klibon 否定句仍判终身 | 取消否定词正则；无 `duration_months` 时仅接受 `N% lifetime` 这一明确约定格式，其余保留原文并让期限为 UNKNOWN | AC-56b：`not a lifetime commission` 与 `lifetime commissions are not available` 均 UNKNOWN 且保留 terms |
| 历史报价变化未迁移 | `store.RULE_VERSION` 由 `"5"` 升至 `"6"`，规则 5 旧库首次升级时重算全部修订，历史 `quote` 变化进入修订日志并成为监测规则初始基线 | AC-71b：旧库升级后首次检查基线包含历史 `quote` 事件，下一次相同采集无历史修订提醒 |

定向验证：`PYTHONPATH=src RADAR_OFFLINE=1 python3.11 -B -m unittest -v` 加 6 个新增测试方法与相关既有用例全部通过；`tests.test_openaffiliate_api` 原有精确小数样例改为让 `rate` 文本与结构化 `value` 一致，以符合新的一致性约束。文档同步：`contract-v2.md`、`contract.md`、`schema-4.md`、`test-cases.md`、`README.zh-CN.md`（规则 6）。

候选包：`../local-builds/step59/AffiliateRadar-0.2.0rc1-macos-arm64-py311.zip`，SHA-256 `abe8a1d076ab1c45aab0bac681245bfd9e7caa13e7a93c5600ea9e0b2e9cf8fb`，299,755 字节；全新 venv 离线安装成功，`radar --help` 正常，安装模块 `store.RULE_VERSION == "6"` 且包含 `events.quote_point`。版本仍为 `0.2.0rc1`，未发布。

## 第 60 步 · 报价监测与历史比较实现（2026-12-28）

**PASS。** 按[报价监测与历史比较](contract-v2.md#报价监测与历史比较)实现按键覆盖、逐项去重、证据保留、来源变化过滤和历史数值复核，修订规则升至 **7**。新增 11 个 AC-72 至 AC-76 用例在实现后全部通过；全量离线回归 **358/358 PASS**（unittest 175.319 秒），旧库 `../research/v02/list13.sqlite3` SHA-256 前后均为 `bfaafb5863c80f2645f61d267797fd64825db4b984036e9e484dbda8185013c9`。

| 问题 | 实现 | 验证 |
| --- | --- | --- |
| 币种冲突仍参与计算 | `openaffiliate_api.single_value` 同时核对单值数值与明示币种：三位代码须等于结构化 `currency`，`€`/`£` 分别核对 EUR/GBP，裸 `$` 不补造币种；矛盾时保留原文降为 `conditional` | AC-72：`50 EUR`、`€50`、`£50` 对结构化 USD 均待核不可比；`€10`→`50.00 EUR` 正常 +40 EUR |
| 升级兼容逻辑误吞真实变化 | 删除按单个 raw 键的签名过滤，改为按当前来源规则从原始事实重算两端；门槛同时核对 `raw.payout` 与 `raw.payout_currency`，OpenAffiliate 核对核验状态、报价及条件 | AC-73：23 EUR→23 USD 保留 `payout` 变化 `currency_changed`；核验撤回/恢复逐字段产生 OBSERVED↔UNKNOWN，原因 `unknown` |
| 旧版错误解析数据仍参与计算 | `openaffiliate_api.reinterpret` 按当前规则重算已核记录的佣金；`klibon.reinterpret` 按当前期限规则重算期限；只读查询与比较在内存使用复核值，不改写旧正文 | AC-74：旧 `50% then 20%` 存作 50% 时，接续同原文无变化，接续 70% 为 `composite_rate` 不可比；旧单值 50%→70% 仍 +20 个百分点；规则 6 库升级补回缺失门槛事件且正文/旧日志不变 |
| 多报价字段同时变化漏报 | `quote` 逐键比较与逐项去重：规范事件只解释同一差异；payout 仅金额/币种可由 `payout` 事件解释，条件、支付方式等仍进入 `quote`；剩余差异合成一条 `field_changed/quote`，只列待核键并保留各自证据与时间 | AC-75：佣金 30%→50% 与门槛条件 `US only`→`EU only` 同时变化，两条事件均可查且导出 1 条；门槛金额与支付方式同时变化时分别报 +10 USD 与支付方式原文变化 |
| 未核报价清空后无法追踪 | `quote_states` 按键合成同刻版本；覆盖且显式 `null` 保留空值并更新基线，值→空、空→值各一次，空→空不报；缺失原文键与未覆盖列表字段跳过并保留上次证据 | AC-76：80%→null→null→70% 仅 T1→T2、T3→T4 两条原文事件；80%→无原文键→70% 仅 T1→T3 一条 |

迁移：`store.RULE_VERSION` 由 `"6"` 升至 `"7"`，规则 6 库首次升级备份并重算存量计划，仅为结论变化追加历史修订；`AC-63`、`AC-71a/b` 版本断言统一引用 `TARGET_RULE = "7"`。文档同步 `contract-v2.md`、`contract.md`、`schema-4.md`、`product.md`、`requirements.md`、`test-cases.md`、`test-plan.md`、`README.zh-CN.md`。

候选包：`../local-builds/step60/AffiliateRadar-0.2.0rc1-macos-arm64-py311.zip`，SHA-256 `93f075a78a150ae04937cd9e1dc8e5d075f432160040a0a48a6b044e4eb1841d`，275,938 字节；全新 venv 离线安装核验通过（`store.RULE_VERSION == "7"`，三个模块含 `reinterpret`）。版本仍为 `0.2.0rc1`，未发布。

## 第 61 步 · 报价证据与冲突判定实现（2026-12-29）

**PASS。** 按[第 61 步证据与冲突判定](contract-v2.md#第-61-步证据与冲突判定)修复五类缺陷。新增 13 个方法（AC-77 至 AC-81）在实现前复现 16 处断言失败，实现后全部通过；定向复测 **45/45 PASS**（32.195 秒），全量离线回归 **371/371 PASS**（162.296 秒），旧库 `../research/v02/list13.sqlite3` SHA-256 前后均为 `bfaafb5863c80f2645f61d267797fd64825db4b984036e9e484dbda8185013c9`。规则号保持 7，未迁移数据。

| 问题 | 实现 | 验证 |
| --- | --- | --- |
| 历史重算错误提升证据可信度 | `openaffiliate_api.reinterpret` 仅对 `api-v1` 且存储佣金状态为 OBSERVED 的记录复核；`klibon.reinterpret` 仅对 `v1` 或冻结快照且存储期限为 OBSERVED 的记录复核。ESTIMATED、UNKNOWN、NA 保留原状态与证据 | AC-77：已核验来源下三段状态均不误命中，保存规则报 INCOMPARABLE，Klibon 未知期限不被 raw 月数补齐，缺版本/自定义版本按标准导入算 +15 个百分点 |
| `$` 与 EUR 冲突仍参与计算 | `single_value` 对 `$` 只做兼容性核对（USD、CAD、AUD、NZD、HKD、SGD），不补造币种；文本代码与结构化代码须同时相容，矛盾降为 `conditional` 并保留原文 | AC-78：`$50`、`$50 EUR` 对 EUR 均待核不可比，六种兼容币种正常比较，缺币种保持 UNKNOWN，旧 `$10` EUR 记录不再成为 +40 EUR 基线 |
| 条件变化掩盖独立报价变化 | `quote_explained` 按来源逐项比较原文子键，每个变化子键须由对应规范字段变化完整解释；条件只解释条件，不消除 `rate` 的独立改动 | AC-79：未知模式 `Invite only`→`Contact partner` 同期改条件时 `quote` 与条件事件均可查，仅改条件不重复报原文 |
| 无关字段冲突阻断数值比较 | `derive` 按 `QUOTE_CONFLICTS` 逐字段隔离冲突：`raw.commission` 只阻断佣金、`raw.payout` 只阻断门槛、`raw.restrictions` 不阻断数值；上一时点冲突仅阻断相邻比较 | AC-80：限制冲突不阻断佣金与门槛，支付方式冲突只阻断门槛，佣金原文冲突只阻断佣金，T3→T4 正常恢复 |
| 多字段历史证据时间标注错误 | `quote_side` 按各键实际时点与证据分组：共用同一组时保留原格式，出处不同时 `observed_at` 为 null 并增加 `evidence_by_key`；CSV 在对应侧 JSON 增加 `_evidence_by_key`，原键值不变 | AC-81：混合旧值佣金引用 T2、门槛引用 T1，公共旧时间为空，JSON 与 CSV 一致；同一时点仍沿用原格式 |

文档同步 `test-plan.md`、`test-cases.md`、`product.md`、`requirements.md`。候选包：`../local-builds/step61/AffiliateRadar-0.2.0rc1-macos-arm64-py311.zip`，SHA-256 `2e8be4fa7430573971ecd8d48da07219e298cbb8bc0c6007b20779cfbe009cd4`，276,537 字节；全新 venv 离线安装核验通过（`store.RULE_VERSION == "7"`，模块含兼容币种表与逐项去重）。版本仍为 `0.2.0rc1`，未发布。

## 第 62 步 · 第 61 步复核缺陷修复（2026-12-29）

**PASS。** 复核指出五类问题在边界输入下仍可复现。本轮补充修复并新增 7 个回归方法，`tests/test_quote_evidence.py` 共 20 个方法全部通过；相关模块定向 **116/116 PASS**（38.530 秒，1 个既有跳过），全量离线 **378/378 PASS**（171.627 秒），旧库 `../research/v02/list13.sqlite3` SHA-256 前后均为 `bfaafb5863c80f2645f61d267797fd64825db4b984036e9e484dbda8185013c9`。规则号保持 7，未迁移数据。

| 问题 | 补充修复 | 回归 |
| --- | --- | --- |
| 历史重算错误提升证据可信度 | `openaffiliate_api.reinterpret` / `klibon.reinterpret` 仅在原文结构可识别时复核，原始结构不可识别或仅含无关键时保留导入的规范字段与状态；`events.reference` 的证据 `field_evidence` 使用内存复核后的有效字段盒；`current.effective_row` 使 `search`、`stats`、`compare` 等最新视图与 `events`/`signals` 使用同一复核结论 | AC-77 补充：不可识别原文保留 OBSERVED 并正常计算 +20 个百分点；旧多档记录事件证据报告 conditional |
| `$50` 与 EUR 冲突仍参与计算 | 同上，`current()` 在最新视图应用复核，历史 `$10` EUR 与旧多档报价在 `search` 中归入待核，不再命中固定额/百分比筛选 | AC-78 补充：旧 `$10` EUR 搜索为 review，接续 `€50` 后为 match；旧 `50% then 20%` 搜索为 review |
| 条件变化导致独立报价变化漏报 | `quote_explained` 逐项核对变化的原文子键是否被**后值**规范字段完整呈现：OpenAffiliate 按 `single_value`/金额/币种核对，Klibon 按 percent/fixed 金额与币种核对，payout 按金额/币种核对；条件变化使规范值降为 conditional 时不再掩盖被隐藏的原文变化；状态变为 ESTIMATED/UNKNOWN/NA 的佣金事件仍保留原有去重 | AC-79 补充：Klibon 部分产品条款与 percent 同变仍报 quote；OpenAffiliate `value` 变化被 conditional 隐藏时仍报 quote |
| 无关字段冲突阻断正常数值比较 | 沿用逐字段冲突隔离；新增回归确认冲突侧合并引用不影响其他字段恢复与导出 | AC-80 原 2 个方法及定向回归保持通过 |
| 多字段历史证据时间标注错误 | `quote_side` 冲突分支合并各键值到每个版本，不再拆散同一版本；`tables.event_side_text` 对含 `evidence_by_key` 的冲突侧同样在 CSV JSON 中输出 `_evidence_by_key` | AC-81 补充：冲突侧混合时点 `observed_at=null`，JSON/CSV 逐键证据一致 |

文档同步 `test-cases.md`、`test-plan.md`。候选包：`../local-builds/step62/AffiliateRadar-0.2.0rc1-macos-arm64-py311.zip`，SHA-256 `21476d3fe86f509395ba21904e2eb7b938e12d5cb1b39326c4c0cd14bd095938`，277,631 字节；全新 venv 离线安装核验通过（`store.RULE_VERSION == "7"`，`radar --help` 正常，包含 `effective_box` 与更新后的 `quote_side`）。改动未提交、未推送。

## 第 63 步 · 验收反例补修（2026-12-29）

**PASS。** 第 62 步验收指出 3 类残余反例：历史数值型费率 `value=70、rate=50` 重算误命中 +40 个百分点、非法数值触发异常；条件报价恢复普通报价时原始金额 50→30 漏报 `quote`；同刻两条真实报价被交叉组合成四个版本。本轮修复并补充 4 个回归方法，`tests/test_quote_evidence.py` 共 24 个方法全部通过；相关模块定向 **120/120 PASS**（51.199 秒，1 个既有跳过），全量离线 **382/382 PASS**（211.490 秒），旧库 `../research/v02/list13.sqlite3` SHA-256 前后均为 `bfaafb5863c80f2645f61d267797fd64825db4b984036e9e484dbda8185013c9`。规则号保持 7，未迁移数据。

| 问题 | 修复 | 回归 |
| --- | --- | --- |
| AC-77 历史重算与新采校验不一致 | `openaffiliate_api` 抽出 `offer_terms` 共用校验与费率数值文本化；`reinterpret` 对可识别结构走同一校验，数值型费率按文本核对单值，非法数值降为 `UNKNOWN` 且不抛异常；不可识别原文仍保留导入状态 | AC-77 补充：历史 `value=70、rate=50` 判 `composite_rate` 不可比，涨幅筛选零命中；四类非法数值均无异常且不可用 |
| AC-79 原文去重只核对后值 | `events.quote_explained` 对 `value`/`rate`/`currency`/`percent`/`amount` 及 payout 金额币种同时核对前后值的规范呈现；条件报价恢复普通报价时保留两端原始金额 | AC-79 补充：`up to $50`→`$30` 产生 `quote`，前后原始金额 50 与 30 均保留 |
| AC-81 冲突版本被交叉组合 | `quote_states` 记录各键的逐版本原文映射 `by_version`；`quote_side` 冲突分支按实际观察版本组装，不再做跨键笛卡尔积 | AC-81 补充：两条真实报价保留两个真实版本组合，JSON 与 CSV 一致 |

文档同步 `test-cases.md`、`test-plan.md`。候选包：`../local-builds/step63/AffiliateRadar-0.2.0rc1-macos-arm64-py311.zip`，SHA-256 `9353d5419293a48700ed2f0497d8bdae0d102410139cb4debf08183f78bf0149`，277,949 字节；全新 venv 离线安装核验通过（`store.RULE_VERSION == "7"`，`radar --help` 正常）。改动未提交、未推送。

### 第 61 步遗留问题关闭（2026-12-29）

**复验通过，按用户确认关闭 AC-77 至 AC-81 的遗留问题。** AC-78、AC-80 已在上轮通过。第 63 步复验确认，AC-77 的矛盾费率不再误报涨幅，非法数值归为 UNKNOWN。AC-79 正向和反向变化均保留未被规范字段表达的原始金额。AC-81 在两种导入顺序下均只输出实际观察到的两组报价，JSON 和 CSV 一致。

新增 4 个回归方法在第 62 步候选包上全部失败，在第 63 步候选包上全部通过。另跑 13 个相关模块，190/190 通过，无跳过，旧库原件摘要不变。候选包 24 个 Python 模块与工作树源码逐字节一致。382/382 为上文开发自测记录，复验未重跑全量。此次关闭仅覆盖上述缺陷，跨时点真实样本评估和发布另行处理。

## 第 64 步 · 真实多期样本监测评估（2026-12-29）

**PASS（私有工作区真实样本评估，无代码改动）**。按第 60 步交接完成第 59 步路线图中的真实多期样本价值验证。真实样本、逐计划对照与商业判断留在仓外私有工作区；本节只保留可公开汇总。

| 项目 | 实际记录 |
| --- | --- |
| UTC | 2026-12-29T01:22Z 至 01:35Z 左右（含真实同步、同日重跑与全量回归） |
| 样本时点 | Klibon 三个时点：2026-12-19 冻结快照（65）、2026-12-25 已存快照（67）、2026-12-29 实时目录（69）；OpenAffiliate API 两个时点：2026-12-25 已存快照（1,671）、2026-12-29 实时目录（1,685）。共 1,755 个去重计划、5,311 条观察、1,802 个可对比计划-时点对 |
| 方法 | 2026-12-25 快照经产品转换与持久化路径按原时点写入；2026-12-29 用 CLI `sync` 实时双源同步（每源 1 请求，48,902 / 4,530,406 字节）。另存当日原始响应，人工按原文逐字段列出变化后与 `events`、`signals`、`history`、CSV 对照；同日再次 `sync` 核对重复提示 |
| 结果 | 真实监测字段变化 7 个计划-时点实例（6 个计划），产品输出 18 条 `field_changed`（conditions 7、commission 5、duration 2、recurring 2、cookie_days 1、quote 1）；漏报 0、误报 0；新增 19 个计划均在首次出现时点生成 `first_observed`；同日重跑新增 0 条变化事件、0 条修订 |
| 待核与复核 | 数值规则 `commission up ≥20pp`：match 0、incomparable 5 事件 / 4 个计划（计费事件未明 2、复合费率 3）；13 条文本类事件按设计无数值方向。人工原文对照归类约 3.5 分钟；全库 `events`/`signals` 单次查询约 25 秒，单计划历史 3.4 秒 |
| 结论与建议 | **继续使用监测**。真实变化全部可查、无误报、重跑不重复提示；Klibon 无明确计费事件导致数值规则不可比属既定契约，变化通过字段与原文事件人工复核。OpenAffiliate 两时点间既有计划无变更，只能验证采集、留存、新增与无误报，其真实变更检出留待更长时点窗。本轮不修改业务代码或新增测试 |
| 验收 | 全量离线回归 **382/382 PASS**（191.651 秒，退出 0），旧库 `../research/v02/list13.sqlite3` SHA-256 前后均为 `bfaafb5863c80f2645f61d267797fd64825db4b984036e9e484dbda8185013c9`；`git diff --check` 通过；`PRAGMA integrity_check=ok`、外键为空。候选包沿用第 63 步，源码未变 |

**可公开摘要。** 在三个真实时间点上评估监测：真实字段变化 7 个实例全部检出，无漏报、无误报，同日重跑无重复提示；数值规则因来源缺少明确计费事件按契约归为不可比。真实资料与商业结论留在私有工作区。
