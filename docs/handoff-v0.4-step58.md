# AffiliateRadar 开源版交接 · 第 58 步后

2026-12-28 · **第 53–58 步已完成：七组边界用例已自动化，四组缺陷与一组新要求已修复，全量离线回归 339/339，本地候选包已构建并离线安装核验。下一步是第 59 步：用真实多期数据验证价值。** 本页接替[第 52 步交接](handoff-v0.4-step52.md)。历史实测以[开发日志](dev-journal-v0.4.md)为准。

## 一、本轮结果

| 步骤 | 结果 |
| --- | --- |
| 53 固化复现 | 8 个测试方法落入既有五个测试文件；旧版上 AC-67a、AC-67b 通过，AC-67c、AC-68a、AC-63a、AC-58a、AC-56a 按预期失败；空目录与重放正例通过 |
| 54 离线开关与批次一致性 | `examples/sync-daily.sh` 继承调用者 `RADAR_OFFLINE`；`sync_state.success_batch` 核对声明 ID 与实际 `batch_observations` 成员及观察时点；README 双语提醒已更新 |
| 55 字段映射 | OpenAffiliate 单值格式校验（`50% then 20%` 保留原文并待核）；Klibon 无月数时否定句 `not lifetime` 不再确认终身 |
| 56 报价原文可查 | 事件新增 `quote` 字段，只比较 `raw.commission`、`raw.payout`、`raw.restrictions`；规范字段未变时才生成文本变化事件，无方向/单位/差额，冲突为 `quote_conflict`，不跨冲突计算 |
| 57 回归与验收 | 全量离线 **339/339 PASS**（133.627 秒），旧库 SHA-256 不变；macOS 与 Linux 源码树各完成双源首次/重复同步、离线筛选导出、每日脚本实跑与离线继承；Linux 另完成真实断网故障恢复 |
| 58 本地候选 | 构建脚本模块清单补 6 个、示例清单补 3 个；候选包构建两次一致，全新 venv 离线安装、入口、合成数据、状态查询与文件摘要均通过 |

## 二、候选物与回退

- 本地候选包：`../local-builds/step58/AffiliateRadar-0.2.0rc1-macos-arm64-py311.zip`，SHA-256 `e1575830803b750f2c59334df90dfc9e695ce9772efef126d38406c7cd3ba71c`，274,247 字节。版本仍为 `0.2.0rc1`，未发布。仅面向 macOS arm64 / CPython 3.11；Linux 只验证源码树。
- 旧包 `../local-builds/AffiliateRadar-0.2.0rc1-macos-arm64-py311.zip`（`e6953586…`）保留。本次改动均未提交、未推送；回退可对工作树执行 `git checkout -- .`，未跟踪文档需另行处理。
- 已知限制：macOS launchd 定时器实际触发未测；macOS 真实网络故障注入未测（`sandbox-exec` 被环境禁止，由合成超时用例与 Linux `unshare -rn` 实跑覆盖）；OpenAffiliate 实时计数随日期变化。

## 三、当前查询方式（离线）

```sh
cd affiliate-radar
export PYTHONPATH=src RADAR_OFFLINE=1
python3.11 -B -m affiliate_radar --db research.sqlite3 sync --status
python3.11 -B -m affiliate_radar --db research.sqlite3 signals --event field_changed
python3.11 -B -m affiliate_radar --db research.sqlite3 signals --field quote
python3.11 -B -m affiliate_radar --db research.sqlite3 signals --field commission --direction up --minimum 20 --unit percentage_point --status incomparable
```

`--field quote` 只显示规范字段未解释的报价原文文本变化；`--field commission` 仍只含规范佣金字段。两者都没有数值方向。

## 四、下一步（第 59 步）

用已有、获准的不同时间点真实样本，人工按原文列出变化，再与脚本结果对照，记录覆盖计划数、真实改动、漏报、误报、待核、重复提示、复核时间及是否改变后续研究选择。没有实际改动时只能验证采集与留存，不能据此认定监测有效；缺少多期证据时记录缺口，不自动启动长期采集。交付继续、调整或暂停的建议。真实资料与商业结论留在私有工作区，公开仓只保留合成回归与可公开汇总。
