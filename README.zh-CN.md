# AffiliateRadar（联盟商机雷达）

**采集并筛选联盟项目，发现机会，监测项目条款变化。**

[English](README.md) · 简体中文

AffiliateRadar 是一个开源、本地优先的研究工具。你决定跟踪哪些项目、比较哪些条款、关注哪些变化。它只需 Python 3.11+ 与 SQLite，直接从源码运行；本地命令不需要账户、密钥、大模型或付费服务。

## 快速开始（干净源码）

已实测环境：macOS 27.3 arm64、CPython 3.11.13、SQLite 3.54.1；Linux（Ubuntu 24.04 x86_64，WSL2）、CPython 3.12.3、SQLite 3.45.1。定时示例里的 Python 请填你自己机器上 3.11+ 的绝对路径（用 `command -v python3` 确认），不一定叫 `python3.11`。

```sh
python3 --version                      # 须为 3.11 或更高
PYTHONPATH=src python3 -B -m affiliate_radar --help
PYTHONPATH=src python3 -B -m affiliate_radar --db research.sqlite3 sync --status
```

第二条列出全部真实命令。第三条只读：没有数据库时报告 `outcome: "NEVER"`，不建文件、不联网。若已安装软件包，`radar` 是同一入口，下文命令都可去掉 `PYTHONPATH=src python3 -B -m affiliate_radar` 前缀。

为少打字可设别名：

```sh
alias radar='PYTHONPATH=src python3 -B -m affiliate_radar'
```

### 首次同步、状态与离线研究

`sync` 会访问已启用的公开目录。除显式 `fetch`、`collect` 与 `check --online` 外，它是唯一的联网动作。`RADAR_OFFLINE=1` 会阻止联网。

```sh
radar --db research.sqlite3 sync
radar --db research.sqlite3 sync --status
radar --db research.sqlite3 search --percent-min 30 --status all
radar --db research.sqlite3 stats --by category
radar --db research.sqlite3 export-plans --percent-min 30 --status all --output shortlist.csv
```

- `sync` 向 stdout 输出一个 JSON 报告，仅当全部选中来源成功时退出 0。不打印敏感信息，不保存原始响应。
- `sync --status` 永远只读本地，即使上次失败也退出 0。它显示每个来源的最近尝试、最近成功、是否逾期（距最近成功 `>= 86400` 秒）、失败阶段以及是否启用。
- 默认顺序为 Klibon、OpenAffiliate，**两源均已启用**。OpenAffiliate 的授权只含读取、本地留存与本机研究，不含再分发：官网 About 说明数据可用于自有产品（署名受欢迎但非必需），README 写 MIT。本项目只分发代码与合成示例，真实数据由每个使用者抓到自己本机库中。每条观察记录许可名 `MIT`，并保留署名 `OpenAffiliate https://openaffiliate.dev`。
- 默认 `sync` 仅在两个选中来源都成功时退出 0。
- 2026-12-28 UTC 当次观测（只是一天的值，不是承诺）：Klibon 返回 68 个项目，单页 48,183 字节；OpenAffiliate 返回 1,684 个项目，单页 4,525,560 字节；两源各 1 次请求、0 次详情请求、`FRESH`；插入 68 与 1,684，重复 0。数量会随时间变化。
- `search` 默认只列 `match`。`--status all` 同时列出 `review`（证据缺失或附条件）与 `exclude`。导出不会覆盖已存在的文件。

### 再次观察、历史与信号

```sh
radar --db research.sqlite3 sync
radar --db research.sqlite3 history --id klibon:activitysmith
radar --db research.sqlite3 events --id klibon:activitysmith
radar --db research.sqlite3 signals --event field_changed
radar --db research.sqlite3 signals --field commission --direction up --minimum 20 --unit percentage_point
RADAR_OFFLINE=1 radar --db research.sqlite3 search --percent-min 30
```

首次观察建立本地基线。先用 `signals --event field_changed` 看哪些字段变了，包括期限或条件单独变化。规范字段未解释的报价原文变化可用 `--field quote` 查，它没有方向或数值差额。再按需筛选数值差额。给数值查询追加 `--status incomparable` 可查看无法计算的原因。目录缺席只记为 `absent_ids`。

脚本展示记录值和出处。实际待遇是否改善由你判断。分档报价或无法确认单一费率的原文保持待核；仅报价原文的改动列为 `quote` 文本变化。请用 `history --id ID` 对照前后原文。

保存的规则与同步分开运行：

```sh
radar --db research.sqlite3 rule-save --name watch --revision 1 --input examples/watch.json --output rule-watch-1.json
radar --db research.sqlite3 check --rule rule-watch-1.json --state watch-state.json --output check-1.json --input examples/period-1.json
```

### 离线合成示例

`examples/` 内是合成记录（虚构商家、`example.org`），全程不联网：

```sh
radar --db demo.sqlite3 import examples/demo.csv
radar --db demo.sqlite3 search --tag backup
radar --db demo.sqlite3 compare demo:B demo:A
radar --db monitor.sqlite3 import examples/period-1.json
radar --db monitor.sqlite3 import examples/period-2.json
radar --db monitor.sqlite3 import examples/period-3.json
radar --db monitor.sqlite3 signals --field commission --direction up --minimum 10 --unit percentage_point
```

带预期结果的完整合成教程见[快速入门](docs/quickstart.md)。

### 每日本机同步

**离线注意**　`examples/sync-daily.sh` 继承调用者的 `RADAR_OFFLINE`。在定时器环境或命令行设置 `RADAR_OFFLINE=1` 时，脚本内的同步会退出 2、零请求且不建库；正常定时同步保持不设置即可。

`examples/sync-daily.sh` 是同一 `sync` 命令的单次前台包装。它每轮保留一个日志（开始/结束 UTC、JSON 报告、诊断、原退出码），不覆盖旧日志，也不安装定时任务。所有路径必须为绝对路径：

```sh
RADAR_PYTHON=/opt/homebrew/bin/python3.11 \
RADAR_SRC=/ABSOLUTE/PATH/affiliate-radar/src \
RADAR_DB=/ABSOLUTE/PATH/radar-data/radar.sqlite3 \
RADAR_LOG_DIR=/ABSOLUTE/PATH/radar-data/logs \
/ABSOLUTE/PATH/affiliate-radar/examples/sync-daily.sh
```

- `examples/affiliate-radar-sync.cron` 是 Linux 用的 crontab 行（每日 07:30）。
- `examples/com.affiliateradar.daily-sync.plist` 是 macOS 用的用户级 LaunchAgent（每日 07:30）。填好绝对路径，用 `plutil -lint` 校验；确需启用时由你自己执行 `launchctl bootstrap gui/$(id -u) <路径>` 加载（`launchctl bootout` 卸载）。
- 同一数据库的两次同步不会重叠：后到者退出 3，在它自己的日志写入 `sync: sync_busy`，且零请求。
- 同步与规则检查是两个独立动作。`examples/check-cron.sh` 仍按自己的定时器运行 `check`，行为不变。

**单条身份冲突隔离（仅线上 `sync`）。** 完整目录通过校验后，冲突身份单独隔离并保留旧值/新值证据，合格记录与隔离证据同事务提交。`PARTIAL` 仍退出 3，`last_attempt.rejected_count/rejected` 说明缺口，`last_success` 保持上次完整成功，不产生虚假的下架或关闭。全拒绝为 `FAILED` 但保留隔离证据。其他校验及存储错误仍整源回滚，标准导入维持严格约束。升级前备份库，旧程序无法正确读取新部分回执。

### 备份、恢复与故障排查

- 复制前先停止同步，然后复制单个 `research.sqlite3` 文件（一次运行后不会遗留 `-wal`/`-shm` 边车文件）。恢复时复制回去即可。同步状态就在同一个库内。
- `radar --db old.sqlite3 upgrade --backup old.backup.sqlite3` 会先备份旧库再原地升级。
- 退出码：0 成功；2 参数错误、离线、来源停用或输入缺失；3 存储、网络、校验或锁失败。stderr 只输出安全的诊断标识。
- `sync: offline` 表示设置了 `RADAR_OFFLINE=1`。`sync: sync_busy` 表示另一个同步正持有数据库锁。`sync: retain_unknown` 表示该来源未启用。退出 3 且出现 `sync: failed` 或 `sync: partial` 时，查看 JSON 报告的 `failure.stage` 与 `failure.code`，再运行 `sync --status` 看最近一次成功。
- 失败不会替换上次成功；距最近成功满 24 小时后状态会标为逾期。

## 范围与状态

- **本地候选 0.2.0rc1，尚未发布。** 源码使用 [Schema 4](docs/schema-4.md) 与修订规则 7。v0.4 是工作计划版本号，包版本未变。
- 支持：macOS 与 Linux，Python 3.11+，本地 SQLite，定时示例使用 POSIX shell。不承诺原生 Windows，不提供后台服务、游标增量同步或云同步。
- 双源真实数据验收（AC-69）已于 2026-12-28 UTC 在独立新库对两个真实目录执行：默认双源、各自单源、重复双源、状态、筛选、比较、导出均退出 0，逐源计数一致。见[权限台账](docs/phase-0/sources.md)与[开发日志](docs/dev-journal-v0.4.md)。
- 设计与证据：[需求规格](docs/requirements.md)、[产品流程](docs/product.md)、[同步契约](docs/contract.md)、[测试计划](docs/test-plan.md)、[测试用例](docs/test-cases.md)、[v0.4 交接（第 64 步）](docs/handoff-v0.4-step64.md)。

本工具不是共享的生产级联盟数据库、付费情报源或个人投资组合。它不会替你申请项目、产生销售、发布推广或管理付款。公开可访问不等于允许抓取或再分发；启用来源前请阅读[来源与许可说明](docs/notices.md)。

## 贡献与许可

欢迎通过 GitHub Issues 反馈来源可用性、字段标准化与数据质量问题，并提供可复现的研究。请勿提交密钥、凭据或受限数据。

AffiliateRadar 软件与合成示例采用 [MIT 许可](LICENSE)。第三方数据与依赖保留各自条款，见[来源与依赖声明](docs/notices.md)。
