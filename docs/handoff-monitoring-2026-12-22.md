# AffiliateRadar 监测修订开发交接

**历史快照。** 2026-12-22 的监测修订已执行。后续复审核实了旧版信息丢失，当前请读 [Schema 4 工作交接](handoff-schema-4.md)。以下保留原交接内容。

**先核对工作树，再按第 4 节固定测试预期。** 当前最重要的错误是同一份佣金数据会因补充运营状态而改变判定。先解决字段取证，再处理旧库修订和空目录状态。检查与历史导出分别验收。第 26–35 步的候选包验收已结束，无需重做原计划。

## 1. 接手基线与边界

在 `/Volumes/main/code/affiliate-radar/affiliate-radar` 运行下列命令。父目录只是容器。交接时分支为 `main`，HEAD 为 `a8eb01712d175f80a72c7985c743263d13fc7c6c`。开发基线是包含未提交修改的工作树。特别保留尚未跟踪的 [test_monitoring_regressions.py](../tests/test_monitoring_regressions.py)。只检出 HEAD 会丢掉现有修复和复现条件。

```sh
git status --short --branch
git rev-parse HEAD
git diff HEAD -- src | shasum -a 256
git diff HEAD -- tests | shasum -a 256
shasum -a 256 tests/test_monitoring_regressions.py
```

| 交接对象 | SHA-256 |
| --- | --- |
| 相对 HEAD 的源码差异 | `581cb3ac13d3c81080c8b0e56941c9e750f953f1703df460d6835f957f0de87e` |
| 相对 HEAD 的已跟踪测试差异 | `54e59c0679fccf3ece8dc03756730c93369ab54be7dd2baae845125d2721a9ee` |
| 单列的未跟踪测试文件 | `6e2ac7205888d03c6f936c566927a6648eb13966a8dec8e44204a27b4d6312bc` |

摘要用于定位当时版本。若不同，核对后续变更并重新记录基线，勿回退他人工作。保留真实旧库、原始输入、旧 ZIP 和既有状态，迁移和故障测试只用临时副本。仓外证据建议存到 `../research/v03/` 下的新目录。无需联网、修改 Pro、安装定时器或发布。当前 ZIP 早于这些修复，不能用其验收结果替代新源码验证。

## 2. 已知结果及优先级

CPython 3.11.13，离线，带真实 65 条旧库副本。原 146 项通过。加入 10 项回归测试后共 156 项，152 通过、4 失败。以下失败都是**修订自动化预期之前**的基线，不代表完成新设计后仍应保留相同断言。

| 路径 | 修复前实测 | 处理 |
| --- | --- | --- |
| F01 · 旧批次后直接追加或显式升级后追加 | `test_distinct_evidence_after_legacy_batch`、`test_distinct_evidence_after_explicit_upgrade` 失败。首次看不到 CLOSED，还误报 +10。重放甲才恢复 | 先修字段和归属。不能要求用户重放旧数据才能得到正确结论 |
| F01 · 只读旧库 | `test_read_only_view_cannot_reuse_a_revision_for_different_content` 失败。同一修订在有效查询和日志中内容不同 | 重做旧数据夹具，分别验证内容相同和不同两条路径 |
| F03 · 旧空目录状态 | `test_first_member_reported_once_after_legacy_empty_baseline` 失败。首个成员被归入来源扩展基线，随后重放仍零新增 | 恢复相同目录已检查过的来源 |
| F02 · 规则导出 | 先前将历史 CSV 与单轮 JSON 的名单差异直接判为 P1，已撤回。明确 ID 导出及动态名单检查各自通过 | 按各自输入验收，禁止为追求两张表相同而扩大或缩小名单 |
| F04、F05 | 同显示文本的冲突版本、超大指数输入的原反例已通过 | 只做回归保护，不重开功能设计 |

原先暂缓的两项仍单列，即旧状态升级后出现历史命中，以及失败检查在输入校验前升级库。不得混入本次修复，也不得宣称已解决。

## 3. 先看这个对照

沿用 [BatchEvidence](../tests/test_monitoring_regressions.py) 的 `demo:A`。T1 佣金 20%，T3 为 30%。T2 的甲、乙两份列表正文相同，佣金为空。甲只覆盖分类和标签。对乙固定声明状态字段，分别调整佣金覆盖和状态证据。每格用全新临时库，分别跑 AB、BA、ABB、BAA，A 代表甲，B 代表乙。

| 乙覆盖佣金 | 乙的状态证据 | 当前源码实测 | 修订后应得 |
| --- | --- | --- | --- |
| 否 | 无 | +10，MATCH | 保持 |
| 是 | 无 | +10，MATCH | 两条不可比，INCOMPARABLE |
| 是 | ACTIVE | 两条不可比 | 保持 |
| 是 | CLOSED | 两条不可比，关闭一次 | 保持 |
| 否 | CLOSED | +10，关闭一次 | 保持 |

五种输入下四种顺序的结论各自稳定。单测若只比较顺序，会让稳定的错误通过。按[契约 2](contract-v2.md)先判断每条记录对每个字段是否有覆盖，再比较该字段相邻的有效观察时点。甲不提供佣金，乙的明确未知仍然有效。状态证据不能决定佣金是否被采集。

## 4. 开发顺序与完成条件

按 [产品](product.md) → [需求](requirements.md) → [契约 2](contract-v2.md) → [用例](test-cases.md) 核对预期。以下步骤串行执行。

### 第 1 步 · 在动源码前锁定预期

- 先跑第 5 节命令保留旧基线。将上一节对照和 AC-29a、AC-30a、AC-31a、AC-31b、AC-35a、AC-39a、AC-41a 写成可重复断言。用固定输入和手工列出的结果判定，不调用被测算法生成期望。
- [test_events.py](../tests/test_events.py) 的 `test_batch_coverage_stays_with_the_batch_that_introduced_evidence` 和 `test_batch_coverage_is_deterministic_across_import_orders_and_legacy_databases` 把“乙明确覆盖佣金但值为空”也断言为 +10。拆分用例。保留只有甲或两者均未覆盖时的 +10；乙已覆盖时改验两段不可比。仍须验证甲的归属没有被乙改写。
- [test_monitoring_regressions.py](../tests/test_monitoring_regressions.py) 的 `legacy_revisions` 模拟旧并集，`assert_revision_consistency` 固定期待 +10。新规则下旧并集的结果可能已正确。另构造旧交集留下的 +10 和一份内容相同的对照，按各自输入核对派生内容、序号与原日志。保留原日志可追溯断言。
- 完成条件为已记录旧断言为何改变、新用例在当前实现下哪些失败、哪些对照已满足。此时允许已知缺陷使测试失败。不得为通过测试删除反例、跳过旧库或下调验收标准。

### 第 2 步 · 修正字段取证和旧库归属

从 [store.py](../src/affiliate_radar/store.py) 的 `record_evidence_batch`、`ensure_evidence_batches`、`timeline`、`write_db`、`upgrade` 以及 [events.py](../src/affiliate_radar/events.py) 的 `point`、`derive` 入手。当前将未归属批次拼到每个版本后取交集，扩展字段变化会影响其他字段。先识别旧关联，再接纳本次新增证据。无归属表、旧单归属表和新表都要有对照。保留完整行语义及旧去重键。

完成条件为 AC-31a、AC-31b、AC-29a 通过。除了新写入的记录，也要验证修复前已有多归属表且保留旧计算结果的库。识别是否需要重算时不得只看表是否存在。检查备份、回滚、旧命令、精确重放和重复升级。

### 第 3 步 · 核对修订身份

复用第 2 步的字段事实。检查 [events.query 与 revise](../src/affiliate_radar/events.py)。当前旧库只读分支会替换正文却保留旧修订信息。内容不一致时按契约返回派生行，不能写库。迁移写入时保留原修订，只追加变化。完成条件为 AC-30a 通过，`events`、`events --revisions`、`signals` 与 CSV 的每一个持久引用都能对账。

### 第 4 步 · 恢复已成功检查的空目录

核对 [checks.acquire 与 check](../src/affiliate_radar/checks.py) 中上次来源和本轮来源的比较。仅在旧状态能证明是同一成功的 Klibon 全目录时恢复来源。保留首次运行、真实扩围、数据库身份校验、待发布报告恢复和失败不推进游标。完成条件为 AC-35a 通过，同时复跑 [test_checks.py](../tests/test_checks.py) 的范围隔离、基线与失败恢复测试。

### 第 5 步 · 对账并收尾

检查 [signals.collection_ids 与 evaluate](../src/affiliate_radar/signals.py)、[tables.export_signals](../src/affiliate_radar/tables.py) 和 CLI 实际输出。AC-39a 与 AC-41a 独立核对 ID、事件、状态和数量。若已符合，保留实现。无需新增“导出某轮报告”命令。复跑原场景、全量测试并解释所有非预期差异。

## 5. 可复现命令

从公开仓根目录运行。第一条测试命令只跑当前新增的回归文件，第二条包含相关调用方，最后一条全量运行。修复前第一条预期为 6 通过、4 失败，最后一条预期为 152 通过、4 失败。各自保留退出码和失败名称。真实旧库通过只读连接复制，运行前后核对摘要。若接手环境缺少旧库，取消 `RADAR_LEGACY_TEST_DB` 环境变量并略过两条旧库摘要命令，保留合成测试，将真实副本验证标为 `NOT_TESTED`。

```sh
export PYTHONPATH=src RADAR_OFFLINE=1 PYTHONDONTWRITEBYTECODE=1
export RADAR_LEGACY_TEST_DB="$PWD/../research/v02/list13.sqlite3"
shasum -a 256 "$RADAR_LEGACY_TEST_DB"
python3.11 -B -m unittest -v tests.test_monitoring_regressions
python3.11 -B -m unittest -v tests.test_events tests.test_history tests.test_checks tests.test_signals tests.test_tables
python3.11 -B -m unittest discover -v
shasum -a 256 "$RADAR_LEGACY_TEST_DB"
git diff --check
```

## 6. 交付与停止

交付修改范围、版本标识、每例修复前后结果、全量测试通过/失败/跳过数、独立 CLI 对账、备份恢复证据和未测项。程序自测通过后，按[测试计划](test-plan.md)做正式审核。首轮通过即结束。若有差异，先核对设计依据再决定修正；同一范围只再复审一次。第二次仍不通过则停止当前方案，说明剩余反例、共同原因和需要重新决定的事项。不得通过变更判据取得通过。

本轮目标是源码修订与离线验收。候选包重建和安装包复核另行记录。源码通过不能代替安装包验收。
