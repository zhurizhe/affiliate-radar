# AffiliateRadar v0.3 执行记录

**当前接手点**　[2026-12-22 监测修订开发交接](handoff-monitoring-2026-12-22.md)。下列记录对应各自当时的源码或候选包。历史通过记录不覆盖后续修订。

计划：[development-plan.md](development-plan.md)。既有 04–25 的证据保留在 [progress.md](progress.md)。第 26–33 步为源码运行；第 34 步构建本地候选 0.2.0rc1，旧 0.1.0rc1 包保留。不发布。AC-28 真人对照保持未验证。

## 26 · PASS（契约与独立预期，不是软件监测验收）

2026-12-20。责任执行配置：GPT-6.1 Sol，high。按编号串行，仅执行 26；未另行委派。加载 `constitution-development` v1.0，核对计划 v0.3、契约 1、M2 用例、`tests/fixtures.py` 及现有规范化/存储去重规则。

交付：[契约 2](contract-v2.md)、[独立输入及预期](../tests/monitoring_cases.py)、[12 项预期自检](../tests/test_monitoring_contract.py)、[三期标准 JSON](../tests/data/monitoring/period-1.json)。均为合成数据，不指定行业。预期模块与自检无产品代码依赖；当前 CLI 导入验证单独执行，不拿它产生跨期预期。

| 推演范围 | 输入与固定预期 | 当前证据 |
| --- | --- | --- |
| AC-18 | 初见、20→30、请求失败、成功目录缺席、明确 CLOSED、重复 CLOSED；业务事件依次仅初见、变化、关闭 | LIFECYCLE / CLOSE_COUNTEREXAMPLES；故障、缺席无关闭，关闭必须有原文及出处 |
| AC-29 | 同名不同渠道/来源、等价时区重复、同刻多出处/多值 | CASES；两个独立计划，重复一条，同刻各版本保留；旧库升级恢复与新状态运行 NOT_TESTED |
| AC-30 | 20→30→25，正序/反序/重复/迟到；四个相邻左闭右开窗 | PERIODS / EXPECTED_PERIODS / ORDERS / WINDOWS；+10、−5 个百分点，各边界只一次；迟到将旧 +5 修订为 −5，新增 +10，保留旧版 |
| AC-31 | 币种、事件、循环期限、产品/条件、限制原文、Cookie 0→30、未知/估计/NA/混合、同刻冲突 | CASES；差异逐字段；不跨口径算涨跌；Cookie +30 天；无关标签冲突不屏蔽佣金 +10；双方未声明可选限定保留提示，单边缺失阻断 |
| AC-32 | +10 按上升阈值 10、11 及反向规则；空窗 | RULES / WINDOWS；依次命中、不命中、不命中；空窗与有事件零命中分开 |
| 后续接口反例 | 两页目录三项、详情两项，列表无佣金；六种整批故障、基线/范围扩展、重复检查 | COVERAGE / BATCH_FAILURES / BASELINES；未覆盖不清空详情、不推断关闭；初见不等于市场新上线 |

实际命令与结果：

1. `python3 -m unittest tests.test_monitoring_contract -v`：12 项通过（最终修改后复跑通过）。验证独立预期的数值、时点、半开窗口、阈值、证据、身份、重放集合与列表/详情覆盖一致性。这里只验证预期自洽，**没有运行产品的跨期引擎**。
2. `PYTHONPATH=src RADAR_OFFLINE=1 python3 -m tests.check_monitoring_samples`：标准库脚本在临时目录用 subprocess 调用 `affiliate_radar.cli.main`，逐个导入 `period-1/2/3.json`，再逐个精确重放；断言每次响应恰为 input=1、conflicts=0，首次 inserted=1/duplicates=0，重放 inserted=0/duplicates=1。6 次成功，临时库自动删除。此项验证样例可被旧 CLI 使用，不证明新增能力或系统级断网。

未改产品代码、旧库、旧验收记录或其他仓；未提交、打包或发布。M2 各 AC 仍为 NOT_TESTED，不能将上述推演记作整例通过。

## 27 · PASS（历史查询、证据入口与旧库兼容）

2026-12-20。责任执行配置：GPT-6.1 Sol，high；串行执行，无再委派。复用 Python/SQLite 与现有 import；未更换包版本、构建或发布。

可用入口：

```sh
radar --db work.sqlite3 history --id demo:A --start 2026-01-10T00:00:00Z --end 2026-01-13T00:00:00Z
radar --db work.sqlite3 upgrade --backup before27.sqlite3
radar --db work.sqlite3 import terms.json --batch batch.json
```

- `history` 按计划及 UTC 升序列出每个时点的全部版本，`--id` 可重复，时间窗左闭右开；无库为空且不建库。`versions` 分列原 `observation`、`program_status`、`status_evidence`、`observation_kind` 与批次 `batches`；同刻冲突按字段列出。只读旧库不自动升级，缺失状态/类型/批次保持 UNKNOWN/空列表。
- 标准 JSON/CSV 新增可选列 `program_status`、`status_evidence`、`observation_kind`。CSV 仍按契约 1 编码可选 JSON 值，空白 kind 等同缺省。状态示例为 `"program_status":"CLOSED"`，配 `status_evidence:{"quote":"The Pine program is closed.","url":"https://example.org/status","observed_at":"2026-01-11T00:00:00Z","version":"synthetic-1"}`；OBSERVED 状态必须有对应时点的明确原文与 URL。参考 [测试输入](../tests/test_history.py) 的 `status_row`。未知、估计、不适用仍保留状态盒。异常证据或嵌套凭据拒绝整批，诊断不回显原值。
- `--batch` 是独立成功批次 JSON，最小含 batch_id/source/scope/scope_revision/started_at/completed_at/outcome=SUCCESS；列表、详情实际 ID/complete 和 field_coverage 可分列。行显式 kind 为 list/detail 时必须有对应批次范围与字段覆盖。批次同 ID 异内容拒绝；精确重放不增加关联；失败批次不提交。当前只提供记录入口，没有开始第 30 步在线批量采集。
- 新 schema_version=2。监测扩展旁存于 observation_evidence、collection_batches、batch_observations；旧观察 body、旧 import 响应及 search 等 M1 行结构保持不变。新库原子创建；现存旧库写入前自动留 `.v0.backup`（重名时另用唯一后缀），显式 upgrade 的备份拒绝覆盖。升级校验旧表结构/主键/关系，拒绝无关 SQLite 和未来版本；迁移、扩展和业务写入在同一事务内。自动备份保留在事务外以供恢复，失败重试不会覆盖它。

实际验证：

1. `PYTHONPATH=src RADAR_OFFLINE=1 RADAR_LEGACY_TEST_DB=../research/v02/list13.sqlite3 python3.11 -m unittest tests.test_history -q`：10 项全部通过。真实 65 条旧库仅以只读连接复制到临时目录，验证迁移完成后注入中断仍完整回滚、备份恢复至 version=0、逐正文及旧 latest 结果一致、65 条重放 inserted=0/duplicates=65、原件字节未变；另测新旧库写入失败、备份拒覆/重试、无关库/未来版本拒绝、迟到/逆序、同名多渠道/来源、等价时区、同刻同值多出处及异值/状态冲突。
2. `PYTHONPATH=src RADAR_OFFLINE=1 python3.11 -m unittest discover -q`：56 项 OK，1 项因未指定仓外旧库路径跳过；该项已在命令 1 真实执行通过。其余 M1、26 与 27 自检通过。CSV/JSON 状态入口、跨进程历史 CLI、批次文件、空库读取、非法时窗及故障无半库亦已执行。

首次自检一项把 SQLite backup 后的文件头也要求与原文件相同；SQLite backup 保证逻辑快照，不保证文件头字节相同。修正为备份恢复字节与备份一致、原观察正文/快照及版本与原库一致；原件未改。未降低原数据兼容性断言。

AC-29 的本步时序/升级断言通过；AC-30 目前只验证历史顺序和精确重放，变化计算/修订尚未实现。M2 跨步骤整例仍待后续完成。在线采集、周期任务、事件引擎、真实系统断网均未因本步验证而声称通过。

恢复接口：在其他读写进程关闭后，以已保留的备份恢复到另一文件路径，再以 `--db` 指向恢复库核查；本步只在临时副本执行过恢复，没有替换用户原库。

## 28 · PASS（跨期变化、修订与撤销）

2026-12-20。责任执行配置：GPT-6.1 Sol，high；串行，无另行委派。依据第 26 步独立预期实现 [events.py](../src/affiliate_radar/events.py)，新增 [15 项实际测试](../tests/test_events.py)，同步历史/存储与 CLI；不修改独立预期来迁就实现。

入口：

```sh
radar --db work.sqlite3 events --id demo:A --start 2026-01-10T00:00:00Z --end 2026-01-13T00:00:00Z
radar --db work.sqlite3 events --revisions --since-seq 0
```

`events` 只读，默认返回有效事件；`--revisions` 查询保留的旧结论与修订，`--since-seq` 按全库单调修订位置查询。重复 ID 去重。查询返回 window、rows、last_seq；每行含事件、revision/status/change_kind、seq、recorded_at、historical、derived。旧版展示为 superseded，并另保留 conclusion_status；撤销版本为 retracted。时间窗仍按后值观测时点归窗，数值比较会取窗前历史而不漏掉边界事件。

- 逐计划首次观察、逐字段变更、明确关闭三类。条款字段明确列在 CHANGE_FIELDS；updated_at/verified_at/verified、版本与 raw 等元数据不当作业务条款变更。事件含前后状态/值、依赖口径、原文、出处、紧凑观察引用及差额/单位/方向/不可比原因，不复制整批元数据。
- 按字段覆盖逐时点合成；无关冲突不阻止佣金比较，已覆盖 UNKNOWN/估计/冲突不能跨过计算，未覆盖的列表字段可跳过。历史视图也按实际覆盖判冲突，列表未覆盖的佣金不再与详情制造假冲突。
- Decimal 按输入有效位数精确计算，比例单位为百分点，固定金额与门槛按原币种，Cookie 按天；不同事件、币种、产品/条件、循环或期限均不跨口径算涨跌。recurring=false 或双方未知也会核对显式期限变化/单边期限，不能直接忽略；循环疑点沿用原警告，不裁定实际条款。双方未声明可选限定允许同身份比较并给风险提示。
- 关闭只用明确 OBSERVED 状态及原文证据；缺席/失败/未知/估计/冲突不关闭。重复关闭不重复计数，UNKNOWN 不重置关闭阶段，明确 ACTIVE 后再关闭可再次记录。关闭尽量保留前次状态证据；首次观察已关闭时同时保留初见及关闭，不推算真实关停时间。
- schema_version=3（第 27 步当时为 2），新增 signal_revisions；旧库 0/2 在升级前安全备份。业务观察与受影响计划的事件复算/修订处在同一事务；不每次重算全库。稳定事件键仍为契约 2 的规范元组；观察扩展旁存，旧正文与 M1 输出不变。相同事件内容重放不增加修订。
- 20→25 先形成 +5，迟到补 30 后，原后值事件同 ID 修订为 −5，新增中间 +10；旧 +5 可追溯。更早初见撤销原初见；同刻证据冲突可撤销关闭或数值结论；撤销后重新成立保留同 ID 并追加 reinstated 版本。historical 通过事件时点与写入前该计划最大观察时点比较，帮助后续区分迟到修订与新观察。

实际命令：

1. `PYTHONPATH=src RADAR_OFFLINE=1 python3.11 -m unittest tests.test_events -q`：15 项全部通过。逐例核对第 26 步全部 CASES，及三期正序/逆序/迟到/重复最终事件完全一致、相邻时间窗、修订/撤销/恢复、明确关闭及估计/未知反例、列表/详情、元数据不计条款变化、同事务失败回滚、schema 0/2 兼容与仅受影响 ID 复算。另实测 0.3−0.1=0.2、80 位整数差 1，保留精度。
2. `PYTHONPATH=src RADAR_OFFLINE=1 RADAR_LEGACY_TEST_DB="$PWD/../research/v02/list13.sqlite3" python3.11 -m unittest discover -q`：71 项全部通过，无跳过，含真实 65 条旧库临时副本升级/回滚/恢复/重放；旧库原件字节未变。

首轮三期断言仅因独立样例用秒精度、现有规范化输出用六位小数而失败；按 UTC 同刻规范化预期时间后重跑，其事件值及数量断言保持不变。此后新增期限反例和警告保留，再完成上述最终全量复跑。

AC-18、AC-30、AC-31 的本步事件/比较断言通过；规则筛选 AC-32 仍待第 29 步。未开始 29，不代表用户规则、周期检查或商业信号价值已验收。未构建、提交或发布。

## 29 · PASS（用户规则查询，第一阶段本地交付）

2026-12-20。责任执行配置：GPT-6.1 Sol，high；单步串行。新增 [signals.py](../src/affiliate_radar/signals.py)、CLI `signals` 与 [10 项测试](../tests/test_signals.py)，沿用第 26 步独立样例。未开始 30、未启用定时任务或外部通知。

`signals` 默认显示命中行；支持 `--start/--end`、可重复的 `--source/--id/--category/--tag/--event/--field`、`--direction up|down|flat`、`--minimum` 和 `--unit`。同维度多值取任一，不同维度同时满足；分类/标签不区分大小写，按事件后值范围。事件类型为 first_observed / field_changed / closed，字段是具体变化字段。阈值为包含等号的绝对差额，必须明确方向和单位；单位为 percentage_point / day / 三位大写币种，不跨单位比较。数值规则不把初见、关闭或纯文本事件当作数值变化。

返回规范 rules、outcome、event_counts、plan_counts、coverage、last_seq 和 rows；行保留 event_id/revision/seq、前后完整字段及出处、比较口径和每项规则理由。外层 status 是规则判定，event_status 保留原事件状态；撤销/旧版传入纯函数也不会变为有效命中。规则格式 version=1，不冒充第 31 步的已保存规则版本。

- MATCH 命中；NO_MATCH 为已知不满足；INCOMPARABLE 为选定数值变化证据/口径不足或单位不同；SCOPE_REVIEW 为所选类别/标签未知、估计或冲突。已知来源/ID等明确排除优先。EMPTY_WINDOW 表示时间窗内没有本地事件；有事件但阈值未中为 NO_MATCH。`--status all|match|no_match|incomparable|scope_review` 可查各类明细，计数不受展示行筛选影响。
- event_counts 按事件计数，plan_counts 按各判定中的不同 ID 计数；同一计划有多次事件时可同时出现在多个判定，因此计划分项不能简单相加。total 是该时间窗实际扫描的本地事件/计划，含被来源、ID、字段等规则明确排除的项，不代表全市场分母。
- coverage 列本地来源、时间窗、批次请求范围及列表/详情各自数量/完成状态；无批次证据为 UNKNOWN，市场覆盖完整性始终不推断。已留存批次可能属于其他采集时间，报告明确说明，不能当成所选事件窗口的完整采集证明。读取故障退出 3，非法规则退出 2；零命中退出 0，不将失败写成成功零命中。

可直接运行（项目根目录；只使用合成输入及新临时库）：

```sh
radar_demo_dir=$(mktemp -d)
radar_demo() { PYTHONPATH="$PWD/src" RADAR_OFFLINE=1 python3.11 -c 'from affiliate_radar.cli import main; raise SystemExit(main())' "$@"; }
radar_demo --db "$radar_demo_dir/two.sqlite3" import tests/data/monitoring/period-1.json
radar_demo --db "$radar_demo_dir/two.sqlite3" import tests/data/monitoring/period-2.json
radar_demo --db "$radar_demo_dir/two.sqlite3" signals --field commission --direction up --minimum 10 --unit percentage_point --status all
radar_demo --db "$radar_demo_dir/two.sqlite3" signals --field commission --direction up --minimum 11 --unit percentage_point --status all
```

前者 MATCH 一条：20%→30%，+10 个百分点，两个日期/出处均可回查；后者 NO_MATCH。可追加 `--source demo --id demo:A --category backup --tag backup --event field_changed`，不改变该命中。结果库在临时目录，未替换已有库。

同一段后继续核对计费事件和跨来源反例：

```sh
python3.11 - "$radar_demo_dir" <<'PYINPUT'
import json
from pathlib import Path
import sys
second = json.loads(Path('tests/data/monitoring/period-2.json').read_text())
for name, changes in [('billing', {'event': 'registration'}), ('cross', {'source': 'other'})]:
    rows = [dict(second[0], **changes)]
    Path(sys.argv[1], name + '.json').write_text(json.dumps(rows))
PYINPUT
for radar_case in billing cross; do
  radar_demo --db "$radar_demo_dir/$radar_case.sqlite3" import tests/data/monitoring/period-1.json
  radar_demo --db "$radar_demo_dir/$radar_case.sqlite3" import "$radar_demo_dir/$radar_case.json"
  radar_demo --db "$radar_demo_dir/$radar_case.sqlite3" signals --field commission --direction up --minimum 10 --unit percentage_point --status all
done
```

billing 为 INCOMPARABLE（event_changed），差额/方向为空；用 `signals --field event` 可查看 sale→registration 的文本差异。cross 为 NO_MATCH，两个来源各有单期初见，没有同一计划的前后变化，不能拼成涨佣。

实际验证：

1. `PYTHONPATH=src RADAR_OFFLINE=1 python3.11 -m unittest tests.test_signals -q`：10 项通过，含独立 10/11 阈值、反向、时间窗、事件后值范围、范围待核/不可比、单位不匹配、规则 JSON 往返/纯函数不改输入、不同计划数、批次覆盖、非法规则、跨进程 CLI 和两类反例。
2. `PYTHONPATH=src RADAR_OFFLINE=1 RADAR_LEGACY_TEST_DB="$PWD/../research/v02/list13.sqlite3" python3.11 -m unittest discover -q`：81 项全部通过，无跳过，含真实旧库副本回归。原库不变。
3. 主会话独立执行 `/usr/bin/sandbox-exec -p '(version 1)(allow default)(deny network*)' /opt/homebrew/bin/python3.11` 包装临时库 CLI，先验证回环连接 EPERM，再跑两期标准文件、第二期改 registration、第二期改 other 三库。10/11 阈值结果分别 MATCH/NO_MATCH、INCOMPARABLE/INCOMPARABLE、NO_MATCH/NO_MATCH，逐条核对前后 source_url 一致。本项为主会话报告的独立系统断网实测；与责任执行者的 RADAR_OFFLINE 单测证据区分。

AC-32 及第一阶段本地查询交付检查通过。只验证计算、用户条件与来源追溯；没有评价信号商业价值、商家实际上线时间或收益。

## 30 · PASS（批量采集、事务覆盖与获准小样本）

2026-12-20。责任执行配置：GPT-6.1 Sol，high；按编号串行，仅执行 30，无再委派。加载 `constitution-development` v1.0，核对计划、M2 AC-33/34、S01、契约 2 和现有权限/事务/单项采集。来源许可与接口现状由主会话实时复核；本责任执行者只运行本地模拟，没有发送网络请求。未改 Pro、旧数据，未构建、提交或发布。

新增 `radar --db work.sqlite3 collect klibon --directory --slug fernand`。`--directory` 保留完整目录，`--slug` 可重复，仅这些项目请求详情；仅指定 slug 时，完整列表仍只遍历一次作为身份核对，不把未请求的详情记作完整。`--page-size` 为 1–100，默认 100；`--scope-revision` 为用户声明的正整数范围版本，默认 1，不自动判断范围扩张。旧 `fetch klibon --slug` 复用同一采集路径，保持原输出键和退出码。

- 单批一次分页遍历、再串行获取指定详情，全部核对成功才写同一事务。目录与详情分别列出请求范围、ID、页偏移、数量、完整性和字段覆盖；批次有 UTC 起止、来源版本、scope、scope_revision、batch_id/attempt_id。实际观测行是每 ID 一行：有详情时用已核对的完整详情，同时证明其目录成员身份，避免同批列表缺字段造成旧 search/snapshot 同刻假冲突。
- 列表不含条款 schema 时，其 commission/recurring/duration/conditions 不在列表字段覆盖中；仅有部分项目缺条款 schema 属异常，整批失败，不静默丢弃其他记录。详情的 payout/approval/refund/restrictions 独立覆盖。后续仅目录观察不能在监测视图生成详情清空事件。旧 search 的完整行最新语义仍沿契约 1，不回填历史详情。
- `SUCCESS` 空目录允许持久保存空批次，input=0，并保留已有观察；标准文件空数组仍拒绝。断页、重复页、total/offset 异常、许可/权限失效、限流耗尽、连接中断、404、详情不符和提交错误均失败，无半批观察、成功覆盖或关闭事件。失败返回 3，stdout 有 FAILED 批次、已收数量、请求数、failure_count、安全原因与位置；不持久写失败尝试。调用方可保存诊断；本步未启用后台或自动重试整批。
- 沿用 0.51 秒串行请求间隔、429 最多再试一次和 Retry-After（超过 60 秒停止）；离线/权限检查在首个请求前、每页/详情前及提交前执行。许可字段保留 Klibon 署名、目录和 CC BY 4.0 链接及修改说明。404 不推断关闭。

实际验证：`PYTHONPATH=src RADAR_OFFLINE=1 RADAR_LEGACY_TEST_DB="$PWD/../research/v02/list13.sqlite3" python3.11 -m unittest discover -q`：89 项全部通过，无跳过。新增 8 项模拟测试覆盖两页目录三项/指定详情两项/恰好四请求、同批重放零插入、三行且 M1 无假冲突、后续列表无详情清空、仅详情、成功空目录新库/已有库、故障字节不变/恢复、真正开始写入后的事务回滚、离线/过期/撤销权限零请求、CLI 返回码和安全诊断、耗尽 429 与限速。已有单项和旧库副本回归通过。此段只为模拟及本地证据，真实小样本证据独立记录如下。

主会话获准线上验证（责任执行者未自行发起网络）：`PYTHONPATH=src RADAR_OFFLINE=0 python3.11 ../research/v03/live30.py`。初次沙箱网络限制导致退出 3，未将其视作成功空目录；获准联网后于 2026-12-20 UTC 07:00:36–41，在公开仓外 `research/v03/live30-ar3i920j/` 两个新库执行。

- `collect klibon --directory --slug fernand`：2 次 GET，目录一页 total=65/list_received=65，指定详情 1，inserted=65/conflicts=0。目录/详情覆盖分开，未重复获取列表。
- `fetch klibon --slug fernand`：2 次 GET，扫描目录 65 项，仅导入指定详情 1 项。与批量结果的该详情逐字段比较，除 observed_at 外完全一致；许可 CC-BY-4.0；两库均无关闭事件。日志与数据库在上述仓外目录，未复制真实输入进公开仓。
- 这些是真实小样本的采集/身份/许可/覆盖检查，不证明全部真实详情可用，也不替代模拟断页、限流、撤权和回滚。AC-33/34 本步断言通过；保留单项、成功空批与失败区分，且无后台任务或外部通知。

## 31 · 未验收，已复现范围外命中

2026-12-20。GPT-6.1 Sol high 开始实现，执行期间触及用量上限。工作区保留了 `checks.py` 和 `cli.py` 的草稿。尚无专门的周期检查测试和定时调用示例。交接复跑已有 89 项测试全部通过，含真实旧库副本，不能据此认定 AC-35、AC-36 通过。

交接时另以临时库、合成输入和独立 CLI 进程做了三组探测。重复两次输出一致。基础流程可建立基线、识别 A/C、列出 B 缺席并在重放时返回零新增。仅声明 demo 文件范围时，另一命令导入的 other:D 被列为 MATCH。阈值 11 时也需区分新增事件与实际命中。详见[交接文档与复现命令](handoff-v03.md)。交接时未继续修改产品代码。

## 31 · PASS（规则版本、跨进程检查与失败恢复，AC-35/36）

2026-12-20。续做执行配置：DeepSeek-V4.1-Flash；按编号串行，仅执行 31，无再委派。加载 `constitution-development` v1.0，核对计划 v0.3、契约 2、AC-35/36、交接文档与 `probe31.py`。修复交接草稿并补齐 [checks.py](../src/affiliate_radar/checks.py)、[signals.py](../src/affiliate_radar/signals.py) 的汇总函数、[17 项测试](../tests/test_checks.py)及[定时调用示例](../examples/check-cron.sh)。未改 Pro、旧库、真实输入或旧证据；未构建、提交、发布或安装定时任务。

入口：

```sh
radar --db work.sqlite3 rule-save --name watch --revision 1 --input spec.json --output rule-watch-1.json
radar --db work.sqlite3 check --rule rule-watch-1.json --state state.json --output out-1.json --input snapshot.json
```

`rule-save` 保存不可变规则（规则、集合范围、名称、修订号与 SHA-256 指纹；拒绝覆盖，读取时重算指纹）。`check` 单次前台执行，不驻留、不外发；规则集合支持 `file`（含可选 `--batch` 批次覆盖）、`database`（全部本地观察）与显式 `--online` 的 `klibon`。每轮保存独立报告 JSON 到 `--output`（拒绝覆盖），状态写入 `--state`；另留 `*.lock` 文件锁与 `*.pending` 恢复日志。

- 范围隔离：按当前集合成员与已跟踪成员过滤事件；范围外来源（如另一命令导入的 `other:D`）不进入评估。已报告但暂离清单的项目只保留迟到修订/撤销，不丢历史修订；同源新清单新增项目的既有存量归入基线。`scope` 声明或批次 `scope_revision` 变化重建基线；首次出现的新来源单独列入 `baseline`（`baseline_reason=source_expansion`），既有来源的新变化仍按新增报告；未覆盖/新增范围不冒充市场新上线。
- 报告字段：`outcome`（`BASELINE`/`MATCH`/`NO_MATCH`/`INCOMPARABLE`/`SCOPE_REVIEW`/`EMPTY_WINDOW`；失败为 `FAILED` 退出 3）、`baseline_reason`、`baseline`、`new_events`、`historical_revisions`、`retracted`、`evidence_insufficient`、`event_counts`、`plan_counts`、`absence`、`collection`、`collection_failures`、`previous_success_at`、`successful_at`、`from_seq`、`through_seq`、`coverage`。`event_counts`/`plan_counts` 只统计本轮非基线评估行（新增+历史修订）；基线行不计入命中。`len(new_events)` 不是命中数（阈值 11 时两条新事件均 `NO_MATCH`，命中 0）。
- 修订与撤销：`revision>1`、`change_kind!=created` 或 `historical=true` 的评估行进 `historical_revisions`，不冒充新变化；此前已输出且本轮被撤销的结论单列 `retracted`（含 `previous_match`、修订号、seq 与撤销证据），状态 `matched` 置否；重放不重复产出。旧结论保留在 `signal_revisions` 供 `events --revisions` 查询。
- 成功位置与恢复：先计算报告并写 `*.pending`，再以硬链接不覆盖发布报告，最后原子替换状态并删除 pending。采集失败、锁占用、报告写入失败时状态不变、成功位置不推进；重试（同一输出路径）从 pending 发布原报告，不重复计算或交付；再次以新路径运行返回零新增。两进程同时触发由 `flock` 跨进程拒绝（退出 3，`failure=check already running`），报告仍带上一次成功时间。
- 规则版本：`name:revision` 为独立状态键；同规则换阈值须新建修订文件，各自基线/游标/命中互不污染；同 `name:revision` 不同指纹或篡改规则文件被拒绝（前者失败 3，后者输入错误 2）。报告/状态、`rule` 指纹、`from_seq/through_seq` 与 `last_seq` 对账一致。
- 退出码：成功含零命中/全部不可比/基线为 0；参数或规则/输出冲突为 2（含拒绝覆盖已有报告）；采集、存储或锁失败为 3 且 stdout 为 `FAILED` 报告、stderr 有诊断。

定时调用示例：[examples/check-cron.sh](../examples/check-cron.sh) 为单次前台脚本，默认 `RADAR_OFFLINE=1`，按 UTC 时间戳生成新报告路径，追加本地日志，失败原样传播退出码，不安装定时任务、不常驻、不外发。示例 crontab 行写在脚本注释中（每日 07:30 调用，路径由用户替换）；`RADAR_ONLINE=1` 仅用于显式启用的 Klibon 规则。脚本在临时目录用独立 `radar` 包装进程实测成功两轮及失败保留状态。

实际验证（源码运行，全部独立子进程，`RADAR_OFFLINE=1`；临时目录与合成输入）：

1. 修复前反例固定：`PYTHONPATH=src RADAR_OFFLINE=1 python3.11 -m unittest tests.test_checks -v` 首跑 1 项失败：第二轮 `new_events` 多出 `other:D first_observed`（期望仅 `demo:A` 变更与 `demo:C` 初见）。原输出保存在仓外 `../research/v03/step31-20261220/before-fix-scope-counterexample.log`；交接原目录未改。
2. `PYTHONPATH=src RADAR_OFFLINE=1 python3.11 -m unittest tests.test_checks -v`：17 项通过。覆盖 AC-35 生命周期/缺席/范围变更重建基线/同源不同清单保留修订、AC-36 迟到修订/撤销/新来源单独基线/阈值 11 计数/全部不可比与失败区分/采集失败重试一次交付/报告写入失败 pending 恢复/跨进程锁/规则版本隔离与篡改/数据库集合/旧库副本升级备份/Klibon 离线拒绝零请求/定时脚本。开发迭代中曾出现 8 项失败，包含测试断言/夹具问题与实现细节（报告 `collection` 应为规则集合而非导入摘要、拒绝覆盖退出码统一为 2、锁失败报告补上次成功时间、观测时区规范化、跨库状态隔离）；已分别修正并复测，无降低验收标准。
3. `PYTHONPATH=src RADAR_OFFLINE=1 RADAR_LEGACY_TEST_DB="$PWD/../research/v02/list13.sqlite3" python3.11 -m unittest discover -v`：106 项全部通过，0 跳过（含真实 65 条旧库临时副本升级/回滚/恢复/重放回归）；旧库原件未改。
4. 独立 CLI 验收脚本（仅标准库、不导入产品代码，逐场景新临时目录与子进程）`python3.11 ../research/v03/step31-20261220/acceptance31.py`：6 场景 116 项断言通过（生命周期与范围隔离、阈值计数、批次范围重建基线、修订/撤销/失败恢复/并发/版本、重放、定时脚本）。日志见仓外同目录 `acceptance31.log`。
5. 交接 `probe31.py` 原样复跑：`other-input` 第二轮由原先多出 `other:D MATCH` 变为 `EMPTY_WINDOW`、`new_events []`、命中 0；`lifecycle` 次轮 A/C、B 缺席，第三轮零新增；`threshold11` 次轮 2 条新事件均 `NO_MATCH`、命中 0。日志见 `probe31-recheck.log`。
6. 真实旧库临时副本检查：将 `../research/v02/list13.sqlite3` 只读复制到临时目录后以 `database` 规则运行两轮独立子进程。首轮 `BASELINE`、`baseline=65`、`new_events=0`、`through_seq=65`；次轮 `EMPTY_WINDOW`、`from_seq=through_seq=65`；升级后副本 `user_version=3` 保留 65 条观察，`legacy.sqlite3.check-backup-*` 为 `user_version=0` 的 65 条备份；原库 SHA-256 前后一致。日志见 `legacy-copy-check.log`。

差异与说明：`report.collection` 记录规则声明的采集集合（`kind/scope/complete` 等），导入/批次覆盖在 `coverage.batches` 查看；基线轮 `event_counts/plan_counts` 全零（基线行各自保留 `status`），避免把存量当命中。新来源按行单独进基线而非整轮重置，既有来源变化照常报告；`database` 集合无完整清单声明，`absence.state` 保持 `UNKNOWN`。`file` 规则缺少 `--input`、`--online` 用于非 Klibon 规则、路径冲突、已有报告拒绝覆盖为退出 2；快照读取/校验失败、Klibon 拒绝/离线、锁占用、状态冲突与写入失败为退出 3 的 `FAILED` 报告。

未测项：`NOT_TESTED`——真实联网 Klibon 周期检查（本步零网络请求，离线拒绝已测）、系统级断网（本环境 `sandbox-exec` 返回 `Operation not permitted`，仅用 `RADAR_OFFLINE=1` 与零请求断言）、真实 cron/launchd 注册与长时间运行（按边界不自动安装，只验证前台单次脚本调用）、M2 安装包运行（未构建，留第 34 步）、AC-28 真人对照（按已确认范围不阻塞）。本步只验证规则、检查、恢复与证据追溯，不评价信号商业价值。AC-35、AC-36 本步断言通过；后续 32–35 未开始。

## 32 · PASS（客观指标浏览、排序与下钻，AC-37/38）

2026-12-20。续做执行配置：DeepSeek-V4.1-Flash；按编号串行，仅执行 32，无再委派。加载 `constitution-development` v1.0，核对计划 v0.3、需求 AR-07/AR-12/AR-15/AR-22、用例 AC-17/AC-24–AC-26/AC-37/AC-38、契约 2 与交接文档。新增只读模块 [browse.py](../src/affiliate_radar/browse.py)、CLI `browse` 与 [7 项测试](../tests/test_browse.py)；复用 `query.select`、`reports.membership/state`、`events.query` 与 `store.history(latest=True)`。未改 Pro、旧库、真实输入或旧证据；未构建、提交、发布或安装任务。

入口：

```sh
radar --db work.sqlite3 browse --by tag --start 2026-01-10T00:00:00Z --end 2026-01-13T00:00:00Z --sort changed_plans
radar --db work.sqlite3 browse --by category --sort coverage --field cookie_days --order asc
radar --db work.sqlite3 browse --by tag --group backup --metric changed_plans
radar --db work.sqlite3 browse --by tag --unassigned --metric plan_count
radar --db work.sqlite3 browse --by tag --metric coverage --field cookie_days
radar --db work.sqlite3 browse --by tag --key absent
```

`browse` 默认 `--status match`，筛选语义与 `search`/`stats`/`group` 一致，全库无筛选时全部计划匹配。返回 `by`、`rules`、`status`、`window`、`total`、`counts`、`sort`、`overall`、`groups`、`unassigned`、`pending`、`coverage`、`notes`。分组沿用最新观察的标签/类别归属（组内按计划去重，可跨组，缺标签进 `unassigned` 并标原因）；`overall` 按计划 ID 全库去重。窗口仅过滤事件指标，计划数、字段覆盖率与冲突使用各计划最新观察，`notes.population` 明示。`first_observed` 标明是本地首次观察、不是市场新上线。

- 指标：`plan_count`；`first_observed_plans`/`first_observed_events`；`changed_plans`/`change_events`（逐字段变更事件）；`closed_plans`/`close_events`（明确关闭，与变更分列）；`incomparable_events`（数值字段变更但不可比）；`conflict_plans`（最新观察同刻冲突）；`coverage` 逐字段 `numerator`/`denominator`/`ratio` 与 `counts`（OBSERVED/UNKNOWN/ESTIMATED/NA/CONFLICT）。分母为零时 `ratio` 为 null。`--sort` 支持 `plan_count`、`first_observed`、`changed_plans`、`closed_plans`、`coverage`（需 `--field`），默认 `plan_count desc`；覆盖率用精确分数比较，同值按键升序，零分母组始终排最后。
- 下钻：`--metric` 配 `--group KEY`、`--unassigned` 或无目标（全选 `overall`）。返回与汇总行一致的 `value`、完整成员行 `members` 与带证据的事件行 `events`；`coverage` 另列 `non_observed` 及状态。空组/不存在组返回零值、空成员与空事件，覆盖率为 null；`--key` 可在汇总中单列空组。
- 待核分列：`pending.topic` 为分组字段（category/tag）未确认的待核成员，`pending.scope` 为其他筛选条款待核成员，两者按 ID 分开列出，同时命中者两边都出现；`--status review` 下可按 `unassigned`/`group` 分别下钻查回。
- 覆盖变化：`coverage` 列出所选来源的本地采集批次（范围、范围版本、列表/详情数量与完成状态、字段覆盖）并识别 `source_added`、`scope_revision_changed`、`scope_changed`、`field_coverage_changed`、`list_coverage_changed`、`detail_coverage_changed`（含增删 ID）。`notes` 与 `coverage.note` 提醒批次时点可能与事件窗不同，扩容可增加本地首次观测，不应当作业务增长；两期比较通过分别以不同 `--start/--end` 运行并核对窗口与覆盖变化完成。
- 只读与退出码：缺失库返回空结果且不建库；旧库只读不升级；参数、规则、窗口或组合错误退出 2，存储错误退出 3。

实际验证（源码运行，`RADAR_OFFLINE=1`，临时目录与合成输入）：

1. `PYTHONPATH=src RADAR_OFFLINE=1 python3.11 -m unittest tests.test_browse -v`：7 项通过。覆盖 AC-37 一项两次变更（组内 1 个变更计划/2 条变更、跨组各计一次、全库去重 1 个计划/2 条事件、E 关闭 1 计划/1 事件、D 缺标签可找回）、逐指标下钻与汇总一致、类别分组与 AC-17 成员/覆盖率、排序升降序/并列/覆盖率精确比较/空组最后/零分母无比例、AC-38 标签已确认后筛条款与待核主题/条款分开查回、全库默认语义与 `group`/`stats` 对账、仅未知值筛选、两期窗口与采集扩容覆盖变化、冲突与不可比单列、旧库只读字节不变。
2. `PYTHONPATH=src RADAR_OFFLINE=1 RADAR_LEGACY_TEST_DB="$PWD/../research/v02/list13.sqlite3" python3.11 -m unittest discover -v`：113 项全部通过，0 跳过（含真实 65 条旧库临时副本回归）；旧库原件未改。
3. 独立验收脚本（仅标准库、不导入产品代码，逐场景独立子目录/库与子进程，从原始输入独立计算期望）：`python3.11 ../research/v03/step32-20261220/acceptance32.py`：4 场景 195 项断言通过（AC-37 116、AC-38 43、排序 20、冲突/不可比 16）。日志见仓外同目录 `acceptance32.log`。
4. 真实旧库只读副本：将 `../research/v02/list13.sqlite3` 复制到临时目录运行 `browse --by category --sort plan_count`，65 条计划、15 个类别组共 58 条加 7 条缺类别共 65，`user_version=0` 未升级，副本与原件 SHA-256 前后一致。日志见仓外同目录 `legacy-copy-browse.log`。

差异与说明：新增命令不改动旧命令默认输出；`browse` 组行包含逐字段完整状态计数，汇总体积大于旧 `stats`。组归属与事件归属均以计划最新观察标签为准（事件自身仍保留事件后值 `scope` 供复核）；窗口只作用于事件指标。`source_added` 仅在来源首批完成时点严格晚于已有批次时记录，同一时点新增来源不猜测顺序。`pending` 为 review 判定拆分，不改变 `counts` 语义。

未测项：`NOT_TESTED`——大规模真实数据的交互性能、真实用户研究任务与表格软件展示（第 33/34 步）、安装包运行（第 34 步）、联网采集（本步纯本地只读、零网络请求）。AC-37、AC-38 本步断言通过；后续 33–35 未开始。

## 33 · PASS（易读计划表、信号明细与范围导出，AC-39 及相关回归）

2026-12-20。续做执行配置：DeepSeek-V4.1-Flash；按编号串行，仅执行 33，无再委派。加载 `constitution-development` v1.0，核对计划 v0.3、需求 AR-09/AR-19/AR-23、用例 AC-13–AC-15/AC-38/AC-39、契约 2 与交接文档。新增只读模块 [tables.py](../src/affiliate_radar/tables.py)、CLI `export-plans` 与 `export-signals`、[9 项测试](../tests/test_tables.py)，在 [export.py](../src/affiliate_radar/export.py) 增加 `table_cell` 与原子 `write_table`。旧 `export` 的列、格式与默认行为未改；未改 Pro、旧库、真实输入或旧证据；未构建、提交、发布或安装任务。

入口：

```sh
radar --db work.sqlite3 export-plans --by tag --group backup --output plans.csv
radar --db work.sqlite3 export-plans --by tag --tag backup --status review --pending topic --output topic.csv
radar --db work.sqlite3 export-plans --by tag --group backup --cookie-min-days 30 --status review --pending scope --output scope.csv
radar --db work.sqlite3 export-signals --field commission --direction up --minimum 10 --unit percentage_point --output signals.csv
radar --db work.sqlite3 export-signals --rule rule-watch-1.json --status all --output signals.csv
radar --db work.sqlite3 export --format json --output full.json
```

- **易读计划表**（`export-plans`，CSV，一计划一行）：扁平列含 id/商家/来源/日期/出处、状态与待核、组别与组别状态、佣金/单位/模式/状态、计费事件、循环与期限、条件与限制、Cookie 与状态、结算门槛与单位/状态、渠道/市场/推广/类别/标签/产品/官网/申请入口/审批/退款、入选理由、字段缺口、提醒、冲突、范围、规则和筛选状态。佣金百分比显示 `20%`、固定金额 `15 USD`、多档/混合保留 `rate` 原文不取最高值；真实零显示 `0%`/`0`，UNKNOWN/NA 留空并由 `commission_state`/`cookie_days_state`/`payout_state` 与 `gaps`（如 `cookie_days=UNKNOWN`、`commission=CONFLICT`）区分，ESTIMATED 保留值并标状态，冲突并列各版本 `20% | 30%`。`--group KEY` 先按 `--by` 取已确认成员再应用筛选（计数基于该范围），`--unassigned` 单列组别未确认成员，`--pending topic|scope` 按待核原因筛选（未给 `--status` 时默认 review，仅 review/all 可用）；`--ids` 与筛选/范围/待核互斥。`pending` 列按 review 原因标 `topic`、`scope` 或 `topic;scope`；主题待核（标签/类别未知）与范围待核（其他条款未知）可用 `--tag ... --status review` 与 `--group ... --status review` 分开查回。`--pending` 为展示筛选，`counts` 仍按筛选范围全部判定计数。
- **信号明细**（`export-signals`，CSV，一事件一行）：复用 `signals.query` 规则与退出码，支持内联规则或 `rule-save` 保存的规则文件（校验指纹，`--rule` 不与内联规则并用）。列含 event_id/revision/seq/事件状态/change_kind/historical、规则判定 `status`、计划与商家、事件类型/字段/观测时点、前后值（含状态与冲突并列）、delta/unit/direction/comparable/reason/warnings、前后观测时点与出处 URL、关闭原文 `status_quote`、事件后值 scope 类别/标签、可读规则原因、规范化规则 JSON、保存规则的 collection 与 `rule_source`（`inline` 或 `name:revision`）。默认 `--status match`；`--status all` 列出全部被评估事件（含规则不匹配的 NO_MATCH），与 `signals` 一致：`event_counts`/`plan_counts` 统计全部被评估事件/计划，不随展示筛选变化。
- **安全与兼容**：两张表均先写同目录临时文件并 `fsync`，再以硬链接不覆盖发布，失败清理临时文件且不动已有文件；输出与数据库或规则文件同路径拒绝。CSV 所有单元格按需加 `'` 防公式前缀（含前导空白、制表符及全角符号），纯数字（如负差额 `-5`）保持数值不被加前缀；换行、逗号、双引号按标准 CSV 引用。旧 `export` CSV/JSON 与 `signals`/`events` 输出保持不变。缺库返回空表（仅表头）且不建库；旧库只读不升级。

实际验证（源码运行，`RADAR_OFFLINE=1`，临时目录与合成输入）：

1. `PYTHONPATH=src RADAR_OFFLINE=1 python3.11 -m unittest tests.test_tables -v`：9 项通过。覆盖 AC-39 同一计划两次变化（20→30→25）计划表/信号表/完整 JSON 读回与 10/11 阈值、关闭事件原文与出处、冲突/零/UNKNOWN/ESTIMATED/NA、多档佣金原文与混合模式冲突、换行/中文/引号/公式前缀与负差额数值、空集仅表头、拒绝覆盖、模拟磁盘写满退出 3 且无残件、缺目录退出 3、输出与库/规则同路径拒绝、保存规则与篡改拒绝、不可比与范围待核信号行、AC-38 已确认组内成员/主题待核/范围待核分开查回、`--unassigned`、仅未知值、全库默认、大小写组名、旧库只读字节与 `user_version=0` 不变。
2. `PYTHONPATH=src RADAR_OFFLINE=1 RADAR_LEGACY_TEST_DB="$PWD/../research/v02/list13.sqlite3" python3.11 -m unittest discover -v`：122 项全部通过，0 跳过（含真实 65 条旧库临时副本回归与旧 `export` 全部用例）；旧库原件未改。
3. 独立验收脚本（仅标准库、不导入产品代码，逐场景独立临时目录/库与子进程，从原始输入独立计算期望）：`python3.11 ../research/v03/step33-20261220/acceptance33.py`：6 场景 233 项断言通过（AC-39 88、AC-38 55、状态与冲突 27、保存规则与阈值 25、覆盖/故障 28、真实旧库副本 10）。日志见仓外同目录 `acceptance33.log`。
4. 真实旧库只读副本：将 `../research/v02/list13.sqlite3` 复制到临时目录，`export-plans` 得 65 行（65 个不同 ID），`export-signals --field commission --status all` 得 65 条派生初见事件（revision/seq 为空），`user_version=0` 未升级，副本与原件 SHA-256 前后一致。日志并入 `acceptance33.log`。

差异与说明：两张新表为 CSV，完整嵌套 JSON 仍由旧 `export --format json` 提供；`--group` 先收窄范围再判定，因此 `counts` 是确认组内的计数；`--pending` 只筛展示行，不改 `counts`；信号表 `--status all` 的 `written` 为展示行数，`event_counts`/`plan_counts` 为全部被评估数；同一时点多版本出处 `source_url` 以 `; ` 并列。旧命令默认输出未改。

未测项：`NOT_TESTED`——具体图形表格软件（Numbers/Excel/LibreOffice）中的交互筛选与公式显示未在本环境实际打开验证，仅以独立 `csv` 解析器读回、按列筛选与原始文本核对；大规模真实数据的性能、安装包运行（第 34 步）、联网采集（本步纯本地只读、零网络请求）。AC-39、AC-38 本步导出断言及 AC-13–AC-15 回归通过；后续 34–35 未开始。

## 34 · PASS（构建与回归，AC-40 及相关回归）

2026-12-21。续做执行配置：DeepSeek-V4.1-Flash；按编号串行，仅执行 34，无再委派。加载 `constitution-development` v1.0，核对计划 v0.3、需求 AR-02/AR-10/AR-11/AR-17/AR-20/AR-21、用例 AC-40 及回归范围、契约 1/2 与交接文档。本步把软件版本定为本地候选 0.2.0rc1（M2 里程碑；计划未指定版本号，旧 0.1.0rc1 保留）。未改 Pro、旧库原件、真实输入或旧证据；未提交、发布、安装定时任务或联网。

交付：

- [quickstart.md](quickstart.md) 更新为 0.2.0rc1 离线教程：保留 M1 五条合成记录和状态示例，新增第 4 节多期观察、变化、信号、浏览与导出，第 5 节保存规则与单次检查，第 6 节可选来源补 `collect`，第 7 节退出码与离线边界。教程 7 个代码块中 32 条为本地离线命令（安装命令、`/path/to/` 占位与 `RADAR_OFFLINE=0` 联网示例除外）。
- [notices.md](notices.md) 更新版本与打包样例清单（含新增合成样例和 `check-cron.sh`），说明核心功能无第三方依赖；许可正文、依赖版本与来源声明不变。
- 新增合成样例 [period-1.json](../examples/period-1.json)、[period-2.json](../examples/period-2.json)、[period-3.json](../examples/period-3.json)、[watch.json](../examples/watch.json)：source 为 demo，仅 example.org，4 个计划 3 个时点；A 佣金 20→30→25，C 第二批初见，E 第二批带 quote/url/version 明确关闭且第三批重复关闭不重复计，B 第二批缺席。`watch.json` 是规则输入而非保存后的用户规则。
- [cli.py](../src/affiliate_radar/cli.py) 仅补新命令参数帮助文本；[pyproject.toml](../pyproject.toml) 版本改为 0.2.0rc1；[build_candidate.py](../scripts/build_candidate.py) 模块清单补 6 个 M2 模块至 18 个、样例清单 9 项、`.sh` 保留可执行位、ZIP 时间戳固定 2026-12-21；[README.md](../README.md) 与 [product.md](product.md) 状态同步。
- 新增 [test_examples.py](../tests/test_examples.py) 2 项：教程多期样例的 history/events/signals/browse/三表导出，以及保存规则四轮检查与规则信号导出。

实际验证（源码、新包、干净环境分别记录；安装包与模拟/离线证据分开）：

1. 源码测试：`PYTHONPATH=src RADAR_OFFLINE=1 RADAR_LEGACY_TEST_DB="$PWD/../research/v02/list13.sqlite3" python3.11 -m unittest discover -v`：124 项全部通过，0 跳过（原 122 项加新增 2 项）。
2. 构建：`python3.11 scripts/build_candidate.py ../research/v02/wheels ../local-builds` 生成 `../local-builds/AffiliateRadar-0.2.0rc1-macos-arm64-py311.zip`，SHA-256 为 `e6953586c82f6631b97a4a34fdbf8c84ad3056b77a818bb91881c9ab512c4def`，同目录写入 `.sha256` 并校验通过。另在临时目录独立重建一次，`cmp` 一致。旧包 `AffiliateRadar-0.1.0rc1-macos-arm64-py311.zip` 保留，SHA-256 仍为 `094fc36b71d52e399ed506de8e8fbe40dda8a96bb72ca63fedc57f3b50613eb5`。
3. 包内容独立核查 `python3.11 ../research/v03/step34-20261220/check34.py`：19 个文件、18 项 SHA256SUMS、18 个模块与 wheel 内源码逐字节一致、wheel 元数据版本 0.2.0rc1/MIT/`Requires-Python>=3.11`、PyYAML 6.0.5 哈希与依赖行一致、9 份 examples、`check-cron.sh` 模式 0755、17 个命令均出现在教程、notices 版本与样例一致；文本文件不含 `/Volumes/`、`/Users/`、旧库名、Pro 或研究目录标记。
4. 干净环境离线回归 `python3.11 ../research/v03/step34-20261220/acceptance34.py`：系统 `unzip` 解压新包并核对 SHA256SUMS；分别用 `core.txt` 和 `requirements.txt` 各建全新 venv，以 `--no-index --no-cache-dir --require-hashes` 离线安装；core 无 yaml，requirements 含 yaml 6.0.5。两个 venv 都从安装后的 `radar` 逐条执行教程 32 条本地命令（共 64 次），核对关键结果：
   - M1：导入 5 条/再导入重复 5 条，严格检索 match 2、review 1、exclude 2，compare 顺序 `demo:B,demo:A`，Cookie 覆盖率 4/5，分组 backup 3、storage 2，candidates.csv 为 A/B、review.json 为 D、selected.json 为 A/F。
   - M2：三批各导入 4 条；A 历史 3 个时点；A 事件为初见、+10、−5 个百分点；阈值 10 命中 1、阈值 11 命中 0；browse 得 backup 3 计划（1 变更计划/2 事件/1 关闭）、storage 2 计划（1 变更）、D 未分组，下钻 backup 变更得 1 计划 2 事件；plans.csv 3 行 A/B/E、signals.csv 1 行 A +10、full.json 5 行。
   - 保存规则：四轮依次 BASELINE（基线 4）、MATCH（新增 3、命中 1、缺席 `demo:B`）、NO_MATCH（新增 1、命中 0）、EMPTY_WINDOW（新增 0）；rule-signals.csv 8 行且 rule_source 均为 `watch:1`；无残留 pending。
   - 离线拒绝：`fetch` 退出 2、stderr 含 offline mode、不建库；`collect` 退出 3、stdout 为 FAILED 报告（failure.reason=offline mode、requests=0）、不建库。
   - 断网核对：向两个 venv 注入 `sitecustomize` 拦截 `socket.connect/connect_ex/create_connection/getaddrinfo` 并记录；全部运行期间 0 次连接尝试。系统级 `sandbox-exec` 在本环境返回 Operation not permitted，不能作为断网证据，已单独标明。
   - 授权批次元数据：`import examples/period-1.json --batch batch.json` 得 inserted 4，`history --id demo:A` 可查批次 `synthetic-batch-1`。
   - 真实旧库副本：复制 `../research/v02/list13.sqlite3` 到临时目录（原件 SHA-256 前后一致；user_version 0、65 条观察）。只读 `search --status all`（65 match）、`stats`（total 65）、`browse`（65 计划、15 组、7 未分组）、`history --id klibon:activitysmith`（1 时点）后副本仍 user_version 0。`upgrade --backup` 后副本 user_version 3、备份 user_version 0，两者均 65 条；`events` 得 first_observed，`export-plans` 65 行 65 个不同 ID；`database` 规则两轮：首轮 BASELINE（baseline 65、new 0、through_seq 65），次轮 EMPTY_WINDOW（from_seq 65、new 0）。
   - 安装包上的全量测试：将 tests 复制到干净目录（无 src），`RADAR_LEGACY_TEST_DB` 指向真实旧库运行 `python -m unittest discover -v`：124 项通过、0 跳过。
5. 证据位置（仓外 `../research/v03/step34-20261220/`）：`acceptance34.py`、`acceptance34.log`、`check34.py`、`package-check.log`、`build-rebuild.log`、`unittest-source.log`、`unittest-installed.log`、`environment.log`、`artifacts.sha256`（10 项校验，含新旧候选包）。

差异与说明：版本号 0.2.0rc1 为本步选择，计划未规定版本。`check-cron.sh` 以 0755 写入 ZIP，系统 `unzip` 解压保留可执行位；Python `zipfile.extractall` 不恢复该位，验收脚本初跑因此改用系统 `unzip`（属解压工具行为，非产品缺陷）。验收脚本迭代中还修正了几处教程命令分类断言（M1 导出计数、states 库 `search --status all`、`--ids` 导出、历史占位块跳过），均为脚本断言问题，未改产品或降低验收标准。新包只含软件、合成样例、示例脚本、教程、许可与依赖；保存后的规则文件、研究库和运行输出不入包。

未测项：`NOT_TESTED`——真实联网 Klibon `fetch`/`collect`/`check --online` 本步未重跑（沿用第 30 步仓外真实小样本证据 `../research/v03/live30-ar3i920j/`，与模拟和离线证据分开）；系统级断网（仅应用层离线开关与 socket 守卫零请求）；其他操作系统、架构或 Python 版本；cron/launchd 实际注册与长时间运行；图形表格软件交互；AC-28 真人对照；第 35 步独立复核（AC-41）尚未执行。AC-40 及本步适用回归断言通过。

## 35 · PASS（独立复核三个目标，AC-41 及全流程）

2026-12-21。续做执行配置：DeepSeek-V4.1-Flash；按编号串行，仅执行 35，无再委派。加载 `constitution-review` v1.0，核对计划 v0.3、需求 AR-13/AR-18/AR-19/AR-22/AR-23、用例 AC-41、契约 2、测试计划与交接文档。本步只做独立复核，未修改产品代码、未重建候选包、未提交、发布或安装定时任务。

复核对象：本地候选包 `AffiliateRadar-0.2.0rc1-macos-arm64-py311.zip`，SHA-256 `e6953586c82f6631b97a4a34fdbf8c84ad3056b77a818bb91881c9ab512c4def`（与第 34 步一致）；旧包 `0.1.0rc1` 保留，SHA-256 `094fc36b71d52e399ed506de8e8fbe40dda8a96bb72ca63fedc57f3b50613eb5` 未变。复核脚本 `../research/v03/step35-20261221/review35.py` 位于公开仓外，仅用 Python 标准库、不导入产品代码、不调用产品内部函数；在全新临时目录用系统 `unzip` 解压候选包并校验 `SHA256SUMS`，以 `--no-index --find-links wheels --require-hashes` 离线安装 `requirements.txt` 到新 venv，只通过安装后的 `radar` CLI 子进程执行。独立预期由脚本内单独实现的推导（事件、比较、分组指标、规则判定、计划表单元格）从原始输入复算，再与命令输出和导出的 CSV/JSON 对账。独立性限制：执行者与 26–34 步为同一模型、同一项目会话的延续，不是第三方盲审；复核未调用产品内部函数，但同一实现者仍可能共享原有理解偏差。

复核结果（三项结果，均为 PASS）：

1. **采集与筛选 PASS**（46 项断言）。合成样例 CSV 首次导入 5 条、等价 JSON 再导入 5 条重复 0 新增；严格筛选独立复算 `match 2 / review 1 / exclude 2`，`review` 仅 `demo:D` 且原因为 `cookie_min_days` 未知；`--missing cookie_days` 只返回 D；`compare demo:B demo:A` 的差异字段集合与独立字段比较一致，无排名/评分字段；`stats` 得 Cookie 覆盖 4/5（E 的 0 天计为已观察）；`group` 得 `backup` 3（A、B、E，E 重复标签去重）、`storage` 2（A、C）、D 未分组；旧格式 CSV/JSON 导出读回与独立预期一致；授权批次元数据导入 4 条且批次 ID 在 `history` 可查；坏批（第 2 条固定佣金缺币种）整批退出 2 且不建库，修正后恰好导入 3 条；离线 `fetch` 退出 2、`collect` 退出 3 且报告 `FAILED / offline mode / requests=0`，均不建库。
2. **全库探索 PASS**（405 项断言）。不指定行业导入三期共 12 条观察；独立推导 8 个事件（5 次初见、A 佣金 +10/−5 两次变更、E 一次关闭；重复 CLOSED 不再产生事件；B 缺席不推断关闭）。`browse --by tag` 按 `changed_plans` 排序：`backup` 3 计划/1 变更计划/2 变更事件/1 关闭计划，`storage` 2 计划/1 变更计划/2 首次观测，D 未分组（`UNKNOWN`）；分组、未分组与全库的全部指标及字段覆盖率与独立复算逐项相等；A 在两组各计一次、全库按 ID 去重为 1。下钻 `changed_plans` 得 A 及 20→30、30→25 两条事件与前后出处 URL；下钻 `closed_plans` 得 E 与原文 `The Elm program is closed.`、`https://example.org/status/E`；下钻 `first_observed`、`plan_count`、`unassigned`、`coverage conditions`（1/3，非观察项单列）均与独立预期一致。改变时间窗（T2–T3）与排序指标（`closed_plans`、`first_observed`、`coverage`）后重新复算仍一致。`export-plans --group backup` 3 行（A 25%、B 15 USD、E 10%，E Cookie 为真实 0），逐列与独立单元格复算相等；`--unassigned` 1 行 D；`export-signals` 1 行 A +10 百分点并含前后值、出处、规则原因，计数与独立判定一致；`export --format json` 5 行完整嵌套格式不变；拒绝覆盖（退出 2，原文件字节不变）与写入失败（退出 3，无残件，换新文件名重试成功）通过。全流程 86 个 JSON 结果与 5 张 CSV 的键名/列名/文本值扫描未见评分、评级、排名、推荐、预测或收益类字段与措辞。
3. **信号监测 PASS**（133 项断言）。`rule-save` 保存 `watch:1` 不可覆盖；四轮跨进程 `check`：首轮 BASELINE（基线 A、B、D、E，`new_events` 空，位置 0→4）→ 次轮 MATCH（新增 A +10 命中、C 初见与 E 关闭不命中，`match 1 / no_match 2`，缺席单列 `demo:B`，位置 4→7）→ 第三轮 NO_MATCH（仅 A −5，阈值原因 `direction=down`、`minimum=-5<10`，位置 7→8，零命中可说明检查范围与原因）→ 第四轮 EMPTY_WINDOW（0 新增，位置 8→8），各轮与独立复算一致。保存规则导出 8 行 `rule_source=watch:1`，1 条 MATCH 与独立判定一致，关闭行保留原文与出处；篡改规则文件退出 2 且状态不变。复核方自建输入独立复算：有命中集（H1 12%→22%，阈值 10 含等号命中 +10）、零命中集（Z1 +2 低于阈值、Z2 初见，`NO_MATCH` 后重放 `EMPTY_WINDOW`，报告含 collection 范围与游标区间）、不可比集（计费事件 sale→registration，佣金变化标 `INCOMPARABLE`、`delta=null`，与 `NO_MATCH` 分列）。范围隔离：库内存在 `other:X` +20 事件时，demo 文件规则仍只报告 demo 的 3 条新增，`other:X` 不命中。失败恢复：输出目录缺失时退出 3、报告 `FAILED`、`success_position_advanced=false`、状态文件字节不变，保留 `<state>.pending`；改用其他输出路径被拒（退出 3，原因为需按原输出路径重试）；建目录后以同一命令重试成功一次并清理 pending，重放为 `EMPTY_WINDOW` 不重复交付。锁占用时退出 3 且不推进位置，释放后重试成功。规则修订 `watch:2` 独立建立基线（7 条，其中 A +10 在阈值 5 下命中）与游标，互不污染。迟到补录（A 在 T1.5 补 25%）后下一轮无新增业务事件：新增 T1.5 +5 与 T2 +5 标为历史修订，T2 事件保留原 `event_id` 修订为 revision 2，旧 +10 版本以 `superseded` 保留可查，状态中原命中标记转为未命中。

**安装包与用户数据检查 PASS**（293 项断言）。候选包 19 个文件与清单完全一致、18 项 SHA-256 全部匹配、`check-cron.sh` 为 0755；包内无 SQLite/状态/锁/pending 文件、无保存规则指纹；JSON/CSV 仅 6 个样例（demo、contract、period-1/2/3、watch）且所有 URL 仅 `example.org`、来源仅 `demo`、无真实 Klibon ID；文本文件与 18 个 wheel 模块不含 `/Users/`、`/Volumes/`、`list13`、`affiliate-radar-pro`、`research/v0` 等标记，无邮箱、无凭据；wheel 仅 18 个模块与 6 个元数据文件，版本 0.2.0rc1、MIT、`Requires-Python>=3.11`，PyYAML wheel 哈希与锁定一致；`notices.md` 声明未打包研究数据库；`--help` 不建库。

**恢复方法（已实测）**：损坏批次整批拒绝后修正重导；重复导入幂等；导出不覆盖已有文件、写入失败无残件并换新文件名重试；检查失败或锁占用不推进成功位置，按原命令与原输出路径重试即可发布一次并清理 pending；规则文件不可改，换条件须另存新修订号；迟到补录保留旧版本（`superseded`）并以历史修订单列；旧库只读命令不修改也不升级副本（`user_version` 保持 0），`upgrade --backup` 生成 `user_version=0`、65 条观察的备份，备份复制回可用库后 `search` 得 65 条，与独立从原始 `observations` 复算的 65 计划/15 类别组/7 未分组一致；原件 SHA-256 前后不变。

复核证据（仓外 `../research/v03/step35-20261221/`）：`review35.py`、`review35.log`（895 项断言通过、86 个 JSON 与 5 张 CSV 扫描 0 违规、socket 守卫 0 次连接）、`environment.log`、`artifacts.sha256`。复跑：`python3.11 ../research/v03/step35-20261221/review35.py`（离线，约 1 分钟）。

差异与说明：复核脚本迭代中修正了 9 处脚本自身的预期写法（规则名 `cookie_min_days`、旧 CSV `groups` 为 JSON 数组、`history` 版本位于 `versions[].observation`、A 最新佣金为 25%、初见事件原因为 `fields`、关闭行出处含观察 URL 与状态 URL、空窗成功后 `last_success_at` 更新、迟到补录使 T2 事件修订而非撤销、扫描正则 `grade` 误匹配 `upgraded`），均属复核脚本问题，未发现产品缺陷，未修改产品代码或重建候选包。观察到一项使用限制并已实测：检查失败留下 pending 后若改用不同输出路径会被拒（退出 3），恢复时须重跑原命令与原输出路径；若原路径确定不可用，需在确认放弃该轮后手工移除 `<state>.pending`（状态未推进，不会重复交付）。`check` 成功但零新增（`EMPTY_WINDOW`）也会更新 `last_success_at`。

未测项：`NOT_TESTED`——真实联网 Klibon `fetch`/`collect`/`check --online`（本步全程离线；沿用第 30 步仓外真实小样本证据 `../research/v03/live30-ar3i920j/`，与模拟/离线证据分开）；系统级断网（仅应用层 `RADAR_OFFLINE=1` 与 socket 守卫零请求）；OpenAffiliate 固定提交 350 条真实历史导入（需仓外原件，本步未重跑）；旧库升级中断的故障注入（本步验证了备份与恢复副本，未注入升级中途失败）；其他操作系统、架构或 Python 版本；cron/launchd 实际注册与长时间运行；图形表格软件交互（Numbers/Excel/LibreOffice）；大规模数据性能；AC-28 真人对照仍未验证（不阻塞软件验收）。AC-41 及全流程独立复核断言通过，未发现需要退回 26–34 步的失败项。

## 后续队列

35 已完成并验收；v0.3 计划（26–35）全部步骤完成，无剩余步骤。停在本地交付：未发布、未上传、未安装定时任务。后续发布、联网复测或新功能不在本轮范围。

## 审核修复（2026-12-21，8 项）

发布前审核（范围：0.2.0rc1 当前工作区源码；离线测试与独立反例；未做真实联网采集，未改代码）报告 8 项问题：4 项高优先级、4 项中低优先级。本轮仅修复源码、补充回归测试并同步文档；未联网、未重建候选包、未发布。

| 审核问题 | 原因与修复 | 回归测试 |
| --- | --- | --- |
| 旧库自动升级遗漏历史事件（高） | `store.write_db` 自动迁移 v0/v2（或缺少修订的旧库）时只为本次触碰的计划调用 `revise`；现回填所有有观察但无修订的计划（`historical=1`），`upgrade` 同步按历史事件回填 | `test_checks.LegacyDatabase.test_import_auto_upgrade_backfills_all_plans_before_check` |
| 新增列表证据改变原有观察的覆盖范围（高） | 原完整行观察无 evidence 行，后补同刻 `list`/`detail` 证据时 `extras or [{}]` 退化为列表覆盖；`store.add` 为既有完整观察补 `{}` 哨兵，完整行后补到批量观察时同样补哨兵 | `test_events.ObservedEvents.test_later_list_evidence_keeps_plain_observation_coverage`、`test_plain_row_after_list_evidence_adds_full_coverage` |
| 并发导入导致重复报告（高） | `events.query` 的 `last_seq` 与修订行读取不在同一事务快照；现显式 `BEGIN` 并在同一读事务内完成全部读取 | `test_events.ObservedEvents.test_revision_query_reads_consistent_snapshot` |
| 暂时缺席的计划可能永久漏报（高） | `checks.check` 非基线分支丢弃了已跟踪但暂离清单计划的新增事件，同时推进游标；现按已跟踪成员保留其 `seq > cursor` 的活跃事件，缺席仍单列 | `test_checks.ScopeIsolation.test_tracked_plan_absent_from_manifest_still_reports_other_import_changes` |
| 定时脚本无法自动恢复待写报告（中低） | `examples/check-cron.sh` 每次生成新输出路径，与 pending 记录的原路径不符；现检测 `$RADAR_STATE.pending` 并复用其中 `output`，读取失败时回退原逻辑 | `test_checks.CronExample.test_cron_script_recovers_pending_report_after_write_failure` |
| 批次空值处理异常（中低） | `checks.acquire` 对 `list_coverage: null` 调用 `.get` 抛出 `AttributeError`；现按未声明覆盖处理（`or {}`） | `test_checks.Baselines.test_null_batch_coverage_is_treated_as_unspecified` |
| 十进制精度提前丢失（中低） | `files.decode` 未指定 `parse_float`，`29.999999999999999` 先变为浮点 30；现以 `Decimal` 解析，`model.number`/`canonical`、存储与事件读取、规则阈值、检索过滤与 JSON 导出均保持精确十进制 | `test_signals.SignalRules.test_decimal_amounts_and_thresholds_are_exact`、`test_query.Search.test_decimal_filter_thresholds_are_exact` |
| CSV 导出丢失冲突状态（中低） | `tables.point_text`/`plan_text` 冲突分支按显示文本去重，估计值与观察值同为 30% 时合并为 `30%`；现冲突内保留状态标记（如 `ESTIMATED: 30% \| 30%`） | `test_tables.Tables.test_conflict_keeps_estimated_and_observed_same_value_distinct` |

实际验证（离线，2026-12-21）：

1. 源码测试：`PYTHONPATH=src python3.11 -m unittest discover` → 134 项通过、1 项跳过（未配置外部旧库）；带真实旧库副本 `PYTHONPATH=src RADAR_OFFLINE=1 RADAR_LEGACY_TEST_DB="$PWD/../research/v02/list13.sqlite3" python3.11 -m unittest discover` → 134 项通过、0 跳过。原 124 项全部保持通过，新增 10 项回归。
2. 真实 65 条旧库副本（临时副本，原件未改）复测审核场景：重放 1 条后自动升级并回填 65 个计划的 65 条修订；首轮检查基线 65 行/65 个计划；再次重放全部 65 条后次轮 `EMPTY_WINDOW`、`new_events` 0、历史修订 0、无撤回。
3. 数值阈值端到端（rule-save + 两轮 check）：`minimum` 为 JSON 数值 `30.000000000000001`、实际涨幅 30 时输出 `NO_MATCH`，规则文件保留 `30.000000000000001`；`29.999999999999999` 入库后仍小于 30。
4. 未测项：`NOT_TESTED`——候选 ZIP 未重建（`local-builds/AffiliateRadar-0.2.0rc1-macos-arm64-py311.zip` 仍为修复前构建，发布前需按新源码重建并复核）；真实并发进程压测（本次以单连接事务快照与代理注入反例验证）；真实联网采集、系统级断网、其他操作系统/Python 版本同第 35 步。

## 审核修复（2026-12-21，扩展检查 4 项）

发布前扩展检查（范围：0.2.0rc1 当前工作区源码；离线测试与独立反例；未改代码）在前一轮 8 项修复之上又报告 4 项问题：3 项高优先级、1 项中优先级。本轮同样只修复源码、补充回归测试并同步文档；未联网、未重建候选包、未发布。

| 审核问题 | 原因与修复 | 回归测试 |
| --- | --- | --- |
| 已升级至 v3 的旧库无法自动修复（高） | 前一轮只在导入写事务中回填缺失修订；修复前已由旧版自动升级到 v3 的库（仅个别计划有修订）在 `check` 时被 `upgrade` 的 `version == 3` 早退跳过，首轮基线只含 1 个计划，再导入后其余计划的历史修订以新 seq 被报为历史命中。现 `store.upgrade` 对 v3 库检测有观察但无修订的计划，先备份（`check-backup-*`）再按 `historical=1` 回填；`check` 在读取事件前完成自愈 | `test_history.HistoricalStorage.test_v3_upgrade_heals_plans_missing_revisions`、`test_checks.LegacyDatabase.test_already_v3_database_missing_revisions_is_healed_before_baseline` |
| 并发新增计划仍会漏报（高） | 原 `check` 先读成员清单再单独读修订日志，两次读取之间提交的新计划进入游标却不在成员中，下一轮成为新成员时 `seq <= cursor` 被归入基线。现 `upgrade` 提前到采集之前；`database` 集合在同一只读事务内读取计划清单与修订日志；`file`/`klibon` 在导入写事务内捕获修订快照（`save(..., _capture=...)`），写事务之后提交的修订不推进本轮游标 | `test_checks.FailuresAndConcurrency.test_database_plan_added_during_check_is_reported_not_baselined`、`test_checks.FailuresAndConcurrency.test_file_plan_added_after_import_is_reported_when_it_enters_manifest` |
| 不同批次的字段覆盖相互污染（高） | 原 `timeline` 对同一观察正文的所有关联批次取 `field_coverage` 并集，B 批重复导入同一行时其更宽的列表覆盖被套到 A 批证据上，A 的佣金上涨 10 个百分点变成 UNKNOWN 不可比。现新增 `evidence_batches` 归属表（`CREATE TABLE IF NOT EXISTS`，新建/升级/写入时创建；旧库无归属的证据回退原并集逻辑），每条 evidence 只采用引入它的批次的字段覆盖；重复行不改变既有证据的归属 | `test_events.ObservedEvents.test_batch_coverage_stays_with_the_batch_that_introduced_evidence` |
| Decimal 改造破坏旧数据去重兼容性（中） | 旧库正文由 `json.dumps(float)` 生成（如 `1e-05`、`1.0`），精确十进制改造后同值新正文为 `0.00001`、`1`，重复导入会新增观察。现 `model.decimal_text` 在 float 文本能无损还原该十进制值时沿用旧文本，无法无损表示（如 `29.999999999999999`、超大指数）时保留精确十进制文本 | `test_model.Validation.test_decimal_text_reuses_lossless_legacy_float_format`、`test_history.HistoricalStorage.test_legacy_float_bodies_stay_deduplicated_with_exact_decimals` |

实际验证（离线，2026-12-21）：

1. 源码全量测试：`PYTHONPATH=src RADAR_OFFLINE=1 RADAR_LEGACY_TEST_DB="$PWD/../research/v02/list13.sqlite3" python3.11 -m unittest discover` → 141 项通过、0 跳过；不配置外部旧库时 141 项通过、1 跳过。新增 7 项回归。
2. 四个反例逐一复测：① 真实 65 条旧库副本模拟旧版 v3 仅 1 条修订 → 首轮 `BASELINE` 65 行/65 计划并生成 `check-backup-*`，重放全部 65 条后次轮 `EMPTY_WINDOW`、历史修订 0；② 数据库规则在 `upgrade` 钩子中并发导入新计划 → 当轮以 `new_events` 报出 `first_observed`；文件规则在保存提交后并发导入新计划 → 当轮游标不推进，计划进入清单的下一轮报出；③ 批次 B 重复导入同一列表行（更宽列表覆盖）→ A 的 +10 佣金事件保持 `comparable`，B 引入的新证据版本仍用 B 的覆盖；④ 旧正文含 `1e-05` 与 `1.0` 的库重导同一文件 → `inserted=0, duplicates=1`，观察与修订不变。
3. 未测项：`NOT_TESTED`——候选 ZIP 未重建（`local-builds/AffiliateRadar-0.2.0rc1-macos-arm64-py311.zip` 仍为修复前构建，发布前需按新源码重建并复核）；真实多进程并发压测（本次以事务内快照与钩子注入反例验证）；真实联网采集、系统级断网、其他操作系统/Python 版本同第 35 步。

## 审核修复（2026-12-22，本轮 5 项，冻结范围）

按复审建议冻结本轮范围：修复 F01–F05；另 2 项（旧库升级产生历史命中、检查失败仍升级数据库）按要求暂不纳入。本轮只修改源码、补充回归测试并同步记录，未重建候选包、未发布。

| 编号 | 问题与修复 | 回归测试 |
| --- | --- | --- |
| F01 P1 | 批次覆盖受导入顺序影响：`evidence_batches` 改为按（证据, 批次）记录多条归属关系；`store.timeline` 对同一证据取所有归属批次字段覆盖的交集，旧库无归属时按 `batch_observations` 关联批次同样取交集，正序/逆序/重复导入一致。旧库缺少归属表时 `events.query` 按新规则派生有效事件，`store.upgrade`/`write_db` 在备份后补表并按新规则重算修订 | `test_events.ObservedEvents.test_batch_coverage_is_deterministic_across_import_orders_and_legacy_databases` |
| F02 P1 | 保存规则导出超出监测范围：`signals.query` 增加 `collection` 范围过滤（`database` 全库、`file` 按 `scope.source`、`klibon` 按目录或 slugs），`export-signals --rule` 透传保存规则的 `collection` | `test_tables.Tables.test_saved_rule_export_respects_collection_scope` |
| F03 P1 | 空目录基线漏报：`checks.acquire` 返回成功采集声明的来源（`klibon` 固定声明、`file` 含行与批次来源、`database` 由计划推导），`checks.check` 不再仅从成员列表推断来源 | `test_checks.Baselines.test_empty_directory_check_baselines_declared_source_and_reports_first_member` |
| F04 P2 | CSV 冲突信息丢失：`tables` 冲突文本按（状态, 原始值 canonical）去重；显示文本相同时附加原始结构 JSON 以区分版本 | `test_tables.Tables.test_conflict_keeps_different_structures_with_same_display_text` |
| F05 P3 | Decimal 异常未捕获：`files.decode` 捕获 `decimal.InvalidOperation` 并转换为 `Invalid`，`import` 退出 2、`check` 退出 3，无异常堆栈 | `test_checks.InputErrors.test_extreme_decimal_is_reported_as_input_error` |

实际验证（离线，2026-12-22）：

1. 源码全量测试：`PYTHONPATH=src RADAR_OFFLINE=1 python3.11 -m unittest discover` → 146 项通过、1 跳过（原 141 项 + 新增 5 项回归）；带真实旧库副本 `RADAR_LEGACY_TEST_DB="$PWD/../research/v02/list13.sqlite3"` → 146 项通过、0 跳过。旧库原件 SHA-256 前后一致 `bfaafb5863c80f2645f61d267797fd64825db4b984036e9e484dbda8185013c9`。
2. 上轮复现脚本 `repro.py` 复跑：F01 正序、逆序、重复导入及旧库（旧库双批次、旧库 A + 新代码 B）最终有效事件均为 `[["10","comparable"]]`；F02 保存规则导出仅含 `demo:A`，`other:X` 不再出现；F03 空目录首轮基线 `sources=["klibon"]`，次轮新增 A 报 `MATCH` 1 条；F04 冲突 `after`/`scope_tags` 同时保留 `["alpha","beta"]` 与 `["alpha; beta"]` 两种结构；F05 `import` 退出 2、`check` 退出 3 且无堆栈。原复现中“检查失败仍升级数据库”（`version_after=3`）按要求暂缓，行为保持原样。
3. 未测项：`NOT_TESTED`——候选 ZIP 未重建（`local-builds/AffiliateRadar-0.2.0rc1-macos-arm64-py311.zip` 仍为修复前构建，发布前需按新源码重建并复核）；真实联网采集、系统级断网、其他操作系统/Python 版本同第 35 步。

## 2026-12-22 · 监测设计复核与下轮基线

上轮 5 个原始反例已在当时源码通过。新增 [10 项回归测试](../tests/test_monitoring_regressions.py) 后，带旧库副本的离线全套共 156 项，152 通过、4 失败、0 跳过。两项为旧批次追加独立证据，一项为旧库只读修订引用，一项为旧空目录状态。F02 曾将历史导出和单轮名单直接比较，P1 定级已撤回。F04 与 F05 保留回归。

进一步对照在临时库执行了 5 组输入，每组跑 AB、BA、ABB、BAA。批次覆盖声明相同，乙覆盖佣金但金额为空时，仅补充 ACTIVE 证据就让佣金从 +10 命中变为不可比。原先“所有关联批次取交集”的规则不能保证无关字段互不干扰。修订目标是两种状态均不可比。预期、旧断言调整依据及命令见[开发交接](handoff-monitoring-2026-12-22.md)。

本次只修订产品、需求、契约、验收及交接文档。新设计尚未实施，补充用例尚未整体验收，未重建候选包或发布。

## 2026-12-22 · 监测修订实施与离线验收（本轮）

按[开发交接](handoff-monitoring-2026-12-22.md)完成第 1–5 步，仅修改源码、测试与记录；未联网、未重建候选包、未发布。原先暂缓的“旧状态升级后出现历史命中”和“失败检查在输入校验前升级库”两项仍单列，未纳入本次修复，不宣称已解决。

| 步骤 | 实现 | 结果 |
| --- | --- | --- |
| 1 预期锁定 | 按 §3 对照表（5 组输入 × AB/BA/ABB/BAA）与 AC-29a/30a/31a/31b/35a/39a/41a 新增/改写断言；拆分 `test_events` 两处旧断言；重做旧库修订夹具（旧并集、旧交集 +10、内容相同对照） | 修复前新回归 22 项中 10 个方法失败（含 4 个子测试），`test_events` 2 项失败；AC-39a/41a 已满足 |
| 2 字段取证与旧库归属 | `store.timeline` 按每个证据版本的归属批次合并字段覆盖（不再对整条正文取交集或把旧批次拼到所有版本）；`resolve_body_attributions` 在接纳新证据前恢复唯一可判归属，多候选记入 `attribution_reviews` 并保守参与冲突判断；`schema_meta.revision_rule=2` 标记旧交集结果，首次写入/升级先备份再重算 | AC-31a/31b、AC-29a 通过；无归属表、旧单归属表、多归属表及歧义、备份恢复、中断回滚、精确重放均有断言 |
| 3 修订身份 | `events.query` 有效视图始终由字段事实重算，仅当内容与最新活跃修订完全一致才复用 `revision/seq/recorded_at`，否则 `derived=true` 且持久字段为空；升级保留旧修订只追加变化 | AC-30a 内容相同/不同、只读不改库、升级两次幂等、迟到同值撤回可追溯通过 |
| 4 空目录旧状态 | `checks.check` 仅在旧状态可证明为同一成功的 Klibon 全目录（规则/库/范围匹配、`members=[]`、`tracked=[]`、`sources=[]`）时恢复来源 `klibon` | AC-35a 新旧状态、首次失败、范围变化均通过；原范围隔离与恢复测试保持通过 |
| 5 导出对账 | 核对 `signals.collection_ids/evaluate`、`tables.export_signals` 与 CLI，未改实现 | AC-39a/41a 按固定 ID、来源范围、实际监测轮次与阈值分别对账通过 |

验证结果（离线 CPython 3.11.13）：

1. 修复前基线：`tests.test_monitoring_regressions` 10 项 6 通过 4 失败；相关测试 81 项通过；全量 156 项 152 通过 4 失败。
2. 修复后：`tests.test_monitoring_regressions` 22 项全通过；相关测试 82 项全通过；全量 **169 项通过、0 失败、0 跳过**（带真实 65 条旧库副本 `RADAR_LEGACY_TEST_DB="$PWD/../research/v02/list13.sqlite3"`，旧库原件 SHA-256 前后一致 `bfaafb5863c80f2645f61d267797fd64825db4b984036e9e484dbda8185013c9`）。`git diff --check` 无输出。
3. 独立 CLI 对账（仅调用 `radar` CLI 与标准 json/csv/sqlite3 模块，期望手工列出）：20 组 AC-31 组合、AC-29a 三路径、AC-30a 只读/升级/幂等/备份恢复/迟到撤回、AC-39a 固定名单与来源范围、AC-41a 四轮监测与阈值 21、真实旧库副本只读与升级后基线/重放/导出全部通过。证据：仓外 `../research/v03/monitoring-revision-20261222/`（`reconcile.py`、`reconcile.log`、`reconcile-result.json`、`pre-fix-*.log`、`post-fix-*.log`、`version-ids.txt`、`review-notes.md`）。
4. 正式审核（自审，非独立第三方；依据产品/需求/契约 2/用例/测试计划逐条核对并复跑独立对账）：未发现违反验收条款的差异，首轮通过。审核边界见证据目录 `review-notes.md`。

未测项：`NOT_TESTED`——候选 ZIP 重建与安装包复核（本轮范围明确不含，旧 ZIP 早于修复，不能替代新源码验收）；真实联网 Klibon 采集/检查（本轮离线）；其他操作系统或 Python 版本；大规模数据性能；AC-28 真人对照仍未验证（不阻塞软件验收）。

## 2026-12-23 · 监测组合回归修复（本轮）

按 12 月 23 日六组组合回归（AC-31c、AC-29b、AC-29c、AC-29d、AC-30b、AC-39b）修复源码，未改动文档判据与测试预期，未联网、未重建候选包、未发布。原先暂缓的“旧状态升级后出现历史命中”和“失败检查在输入校验前升级库”仍未处理。

| 问题 | 根因与修复 | 对应用例 |
| --- | --- | --- |
| P1 旧库完整行覆盖丢失 | `store.timeline` 与 `recover_legacy_attributions` 对“旧库仅存列表扩展、但关联了无分种类覆盖的成功批次”的正文补回完整行版本及归属（迁移时写入 `{}` 证据与 `evidence_batches`，只读在内存同规则处理），佣金为空按 UNKNOWN 阻断跨期涨跌；仅有列表批次或无完整行批次时不推断 | AC-31c |
| P1 旧批次歧义干扰新增明确证据 | 未决归属不再把候选批次的覆盖并入每个候选版本；仅当某未决批次覆盖字段且所有可行候选版本状态和值一致时，以行级 `certain` 字段事实参与取值与冲突判断；候选不一致时只保留候选与原因，不报关闭/涨跌、不制造冲突，也不抵消后来明确归属的证据 | AC-29b |
| P2 完整行批次归属错误 | 无分种类覆盖的完整行版本优先采用自身 `evidence_batches` 归属（新库 D/E 各自版本只列自己的批次）；仅在无显式归属时回退到关联的完整行批次 | AC-29c |
| P2 自动升级撤回证据错误 | `events.revise` 撤回证据改为引用不晚于被撤回结论时点的观察（含迁移恢复的观察），不再只列触发本次导入的新观察 | AC-30b |
| P2 并发读取不一致 | `store.timeline` 显式 `BEGIN` 单读事务；`signals.query` 在同一只读事务内读取范围名单、事件、修订与批次覆盖（`collection_ids`/`collection_coverage` 支持复用连接）；`tables.export_signals` 在同一事务内读取事件与计划商户字段 | AC-39b |
| P3 schema 2 升级不完整 | `store.upgrade` 的 schema 2 路径在首次升级事务内调用 `recover_legacy_attributions` 后再重算修订，首次提交即持久保存归属；第二次升级返回 `upgraded=false` 且不创建备份 | AC-29d |

补充：`RULE_VERSION` 升至 `"3"`，`pending_attribution` 同时识别“旧库仅存列表扩展且完整行批次尚未归属”的待迁移库，使上一版已升级的库也能复核。旧库原件 SHA-256 前后一致 `bfaafb5863c80f2645f61d267797fd64825db4b984036e9e484dbda8185013c9`。

验证结果（离线 CPython 3.11.13，带真实 65 条旧库副本）：

1. 修复前基线：`tests.test_monitoring_boundaries` 9 项方法中 8 项失败（报告 17 条子测试失败）；全量 178 项 170 项通过（8 个方法失败，0 跳过）。
2. 修复后：`tests.test_monitoring_boundaries` 9 项全通过；`tests.test_monitoring_regressions` 22 项全通过；相关调用方 82 项全通过；全量 **178 项通过、0 失败、0 跳过**（退出码 0）。`git diff --check` 无输出。
3. 独立 CLI 对账（仅调用 `radar` CLI 与标准 json/csv/sqlite3，期望手工列出）：AC-31c 只读/自动/显式升级与重放、AC-29b 自动/显式与后续 ACTIVE 冲突、AC-29c 正反顺序与重放、AC-29d 显式/自动首次升级与二次幂等、AC-30b 显式/自动撤回证据与重放均通过。AC-39b 由 `test_monitoring_boundaries.ReadSnapshots` 用真实 SQLite 写事务在读取之间提交验证。证据目录（仓外）：`../research/v03/monitoring-boundaries-20261223/`（`reconcile.py`、`reconcile.log`、`post-fix-tests.log`、`version-ids.txt`）。
4. 未测项：`NOT_TESTED`——候选 ZIP 重建与安装包复核（本轮范围不含）；真实联网采集；其他操作系统或 Python 版本；大规模数据性能；AC-28 真人对照仍未验证（不阻塞软件验收）。

## 2026-12-23 · Schema 4 设计与测试基线

完成需求和契约修订、[存储与迁移设计](schema-4.md)、AC-42 至 AC-48 及自动化测试。第 5 步业务实现待开始，后续直接阅读[工作交接](handoff-schema-4.md)。保留前述各轮结果，仅适用于记录时的输入和版本。

- 实测 a8eb017 的五组输入与四份合成旧库快照一致。AC-45 两组输入的旧记录逐表一致（排除 recorded_at），新库按实际采集分别得 +10 和未知。缺少原件的旧库保留待核。
- 现有源码差异摘要未变。CPython 3.11.13 离线运行，含 65 条真实旧库副本。专项 16 个方法，4 通过、12 失败。全量 194 个方法，169 通过、25 失败、零跳过。60 条失败记录含子用例。调整前原 178 项通过。
- 本轮没有实施 Schema 4、修改用户库或重建候选包。增量 DDL 仅在内存中验证。仓外证据位于 `../research/v03/schema4-design-20261223/`。
