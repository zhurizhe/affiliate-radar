# AffiliateRadar 工作交接 · Schema 4

> 2026-12-26 更新。以下为设计阶段记录。当前源码已实现 Schema 4，旧库复核和修订完整性处理见[计算规则 5](schema-4.md)，新增回归见[审核用例](../tests/test_schema4_audit.py)。此更新不代表已重建或发布候选包。

2026-12-23 · **第 1–4 步已完成，第 5 步业务重构尚未开始。** 当前 CLI 仍写 Schema 3。本轮交付需求、存储设计、验收用例和可复现的失败测试。未升级用户数据库、重建候选包或发布。

## 接手先看

工作目录为 `/Volumes/main/code/affiliate-radar/affiliate-radar`。父目录存放多个项目。使用当前公开仓工作树，分支 main，HEAD `a8eb01712d175f80a72c7985c743263d13fc7c6c`。工作树中已有多轮未提交修复。**只检出 HEAD 会丢失当前实现和新增测试。** 先检查未跟踪文件，不能清理或回退已有修改。历史交接和旧包验收只适用于当时的版本。

| 已完成 | 依据与交付 |
| --- | --- |
| 1 · 定义产品行为 | [产品](product.md)、[需求](requirements.md)、[契约 2](contract-v2.md)。区分未覆盖、已覆盖但未知、归属未决和真实冲突 |
| 2 · 确定存储与迁移 | [Schema 4](schema-4.md)。一条采集关系明确关联批次、正文、扩展、种类及实际覆盖。保留旧正文与逻辑事件键 |
| 3 · 固定验收 | [AC-42 至 AC-48](test-cases.md)、[测试计划](test-plan.md)。原有 AC-29a 至 AC-41a 的适用要求继续生效 |
| 4 · 自动化测试 | [16 个专项方法](../tests/test_schema4.py)、[输入](../tests/schema4_cases.py)、[旧库构造](../tests/legacy_layout.py)、[旧版来源核对](../tests/verify_schema4_fixtures.py)、[四份合成旧库 SQL](../tests/data/monitoring)。调整原有升级和归属断言 |

### 最容易误判的两种旧库

- **AC-44，有独立证据。** 批次 X 关联的 30% 正文只有详情版本。另一份空正文同时有列表与详情，Y 的详情只采分类。不能把 X 的佣金覆盖套给 Y。预期 T1 的 20% 到 T2 的 30% 命中 +10，默认 CSV 一行。还要识别旧迁移已经写错归属的情况。
- **AC-45，信息已经丢失。** 两种输入对调批次 X 的列表与详情后，新库分别得到 +10 和未知。用 a8eb017 实际写入，再比较七张表的全部逻辑行，仅排除本地 recorded_at，两组完全相同。不能要求旧库自动选择某一种答案。先标记待核，阻断跨期计算，保留未决依据。重放原件后按 AC-46 分别恢复。不要把所有歧义都处理成不可比事件，也不要把所有不确定证据丢掉。

## 可复现基线

在公开仓根目录按顺序运行。设计阶段专项和全量命令预期退出 1，应分别执行并核对失败名称。来源核对命令需要本地 Git 对象 a8eb017，正常测试只读合成 SQL。真实 65 条旧库仅通过只读连接复制到临时目录。没有该原件时取消对应环境变量，记录真实副本测试跳过，并略去两次原件校验。

```sh
git status --short --branch
git rev-parse HEAD
git diff HEAD -- src | shasum -a 256
git diff HEAD -- tests | shasum -a 256
shasum -a 256 tests/test_schema4.py tests/schema4_cases.py tests/legacy_layout.py tests/verify_schema4_fixtures.py
shasum -a 256 tests/test_monitoring_boundaries.py tests/test_monitoring_regressions.py tests/data/monitoring/*.sql

export PYTHONPATH=src RADAR_OFFLINE=1 PYTHONDONTWRITEBYTECODE=1
export RADAR_LEGACY_TEST_DB="$PWD/../research/v02/list13.sqlite3"
shasum -a 256 "$RADAR_LEGACY_TEST_DB"
python3.11 -B -m tests.verify_schema4_fixtures
python3.11 -B -m unittest -v tests.test_schema4
python3.11 -B -m unittest discover -v
shasum -a 256 "$RADAR_LEGACY_TEST_DB"
git diff --check
```

| 标识 | SHA-256 |
| --- | --- |
| 相对 HEAD 的源码差异，工作前后相同 | `fc1e3f2568034bbfa8b8591f48015cba68a9767a3be1e1f403815360d69611f4` |
| 相对 HEAD 的已跟踪测试差异，交接时 | `723807af437b4aa1b0d18141ceb7e517bc1300ee01eef2c6c99f99e1aee78a2d` |
| 未跟踪 tests/test_schema4.py | `1a8b9793bbca5591393ce186be334fb8d58ad7c8cbde2585a1dced0e1cf03e0e` |
| 旧库原件，前后相同 | `bfaafb5863c80f2645f61d267797fd64825db4b984036e9e484dbda8185013c9` |

CPython 3.11.13，SQLite 3.54.1，应用离线。仓外证据目录 `../research/v03/schema4-design-20261223/`。最终结果取 schema4.log 和 full.log，另有 fixtures.log、ddl.log、version-ids.txt。摘要只用于识别基线，不匹配时先核对后续变更。

| 套件 | 测试方法 | 通过 | 失败 | 跳过 | unittest 失败记录 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 调整前，沿用上轮相同源码和测试的实测结果 | 178 | 178 | 0 | 0 | 0 |
| 调整后的原有方法 | 178 | 165 | 13 | 0 | 17 |
| 新增 Schema 4 专项 | 16 | 4 | 12 | 0 | 43 |
| 当前全量 | 194 | 169 | 25 | 0 | 60 |

失败记录包含子用例。多个断言可以属于同一方法或同一根因。原有 13 个失败方法中，12 个因目标版本从 3 改为 4，另一个是无状态普通完整行未与 ACTIVE、CLOSED 分别保留。旧库备份版本仍按原值检查。原测试里模拟旧布局时去除新表，防止直接读取未来的已知归属。没有跳过、放宽版本或标记预期失败。

新专项已通过的四个对照是新库的跨正文判定、两组原始输入各自的结果、非法重放回滚及修订后注入中断回滚。测试以首次未满足的条件为准，后续尚未到达的 Schema 4 断言仍待验证。另在 SQLite 内存库验证文档增量 DDL，四条合法关系共存，八组重复、外键或取值异常被拒绝，回滚后零新增。这些证据只覆盖表约束及当前程序行为。

## 第 5 步 · 后续实施顺序

| 顺序 | 主要位置与修改 | 完成条件 |
| --- | --- | --- |
| 5.1 写入 | [store.py](../src/affiliate_radar/store.py) 的 add、record_evidence_batch、write_db、migrate。先保证新库、无扩展完整行和无批次去重，按种类保存字段快照 | AC-42 的新库排列、AC-45 的直接记录和 AC-47 的存储约束通过 |
| 5.2 旧库 | 在接纳新增输入前，按计划和 UTC 时点联合处理全部正文。替换 resolve_body_attributions 的局部猜测。读路径与 recover_legacy_attributions 共用判定，保留未决候选，区分标量 merchant。显式与自动升级共用备份和事务 | AC-42 旧版、AC-43、AC-44、AC-47。备份可恢复，中断回滚，升级两次不重复。核对真实 65 条副本 |
| 5.3 判定与补证 | [events.py](../src/affiliate_radar/events.py) 的 point、derive、revise 与 timeline。明确证据和共同事实优先。未决主字段断开比较，重放原件只补有据关系。核对撤回及再生效的历史版本 | AC-45、AC-46 通过。旧事件保留，补证后写入一次，重放不增修订。AC-29 至 AC-31 回归通过 |
| 5.4 同一快照 | [signals.py](../src/affiliate_radar/signals.py)、[tables.py](../src/affiliate_radar/tables.py)、[checks.py](../src/affiliate_radar/checks.py)。捕获成员、日志和游标时一并捕获覆盖与待核项，移除检查结束时第二次读库 | AC-48 的两类受控提交均通过，AC-39b 和原有空目录、跨来源、pending 恢复、导出范围保持通过 |

可按类缩小复跑范围。若重构改变注入位置，测试必须继续触发同一事务边界的真实提交或故障，不允许模拟最终返回值。

```sh
python3.11 -B -m unittest -v tests.test_schema4.Occurrences
python3.11 -B -m unittest -v tests.test_schema4.InformationLoss
python3.11 -B -m unittest -v tests.test_schema4.StorageAndChecks
python3.11 -B -m unittest -v tests.test_monitoring_boundaries tests.test_monitoring_regressions
python3.11 -B -m unittest -v tests.test_history tests.test_events tests.test_checks tests.test_signals tests.test_tables
```

## 第 6 步 · 复核与边界

当前停在实现前。实施后先复跑全量，再用独立 CLI 输入对账历史、修订、状态文件、信号结果和 CSV。检查有命中、零命中、归属未决、撤回、补证和精确重放。尤其要确认实际提交的证据被保留，不能仅比数量。旧版反例脚本在仓外 `../research/v03/monitoring-reaudit-20261223/`，其中并发用例只做观察，新的 AC-48 已有明确断言。正式审核按[测试计划](test-plan.md)执行。

继续暂缓旧状态升级后历史命中的展示策略、检查失败与校验前升级的先后顺序。本次未进行第 5、6 步，未测试真实联网采集、其他平台、长时间压力或新安装包。保留旧包、旧库、用户状态和 Pro 项目。公开仓只放合成输入与通用测试。
