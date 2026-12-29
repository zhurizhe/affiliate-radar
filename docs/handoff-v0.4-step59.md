# AffiliateRadar 开源版交接 · 第 59 步后

2026-12-28 · **第 59 步已完成：复核提出的 4 项 P1、2 项 P2 缺陷已修复，规则版本升至 6，全量离线回归 347/347 PASS。** 本页接替[第 58 步交接](handoff-v0.4-step58.md)。历史实测以[开发日志](dev-journal-v0.4.md)为准。

## 一、本轮结果

| 问题 | 结果 |
| --- | --- |
| 报价变化漏报 | 只有 `commission`/`payout`/`restrictions` 规范字段变化才抑制 `quote` 事件；分类等其他字段变化不再吞掉同时发生的原文变化 |
| 采集范围变化误报 | `quote` 只比较双方实际覆盖的键；Klibon 详情切回列表不再误报门槛或限制变化 |
| 冲突数据参与数值计算 | 原文单值必须与结构化 `value` 数值一致，否则保留原文降为 `conditional`；同刻 `quote` 冲突阻断后续 `commission`/`payout` 数值计算 |
| 升级虚假佣金变化 | 原始来源事实相同、仅映射规则版本不同的规范值差异不生成变化事件 |
| Klibon 否定句语义 | 无结构化月数时只接受 `N% lifetime` 明确格式，其余保留原文、期限 UNKNOWN |
| 历史报价变化迁移 | 修订规则 6；旧库首次升级重算全部修订，历史 `quote` 变化进入初始基线 |

## 二、验证与回退

- 全量离线：`PYTHONPATH=src RADAR_OFFLINE=1 RADAR_LEGACY_TEST_DB="$PWD/../research/v02/list13.sqlite3" python3.11 -B -m unittest discover -s .` → **347/347 PASS**；旧库 SHA-256 不变。
- 新增回归：AC-67d、AC-67e、AC-67f（既有用例补充）、AC-58b、AC-56b、AC-71a/b。
- 本地候选包：`../local-builds/step59/AffiliateRadar-0.2.0rc1-macos-arm64-py311.zip`，SHA-256 `abe8a1d076ab1c45aab0bac681245bfd9e7caa13e7a93c5600ea9e0b2e9cf8fb`，299,755 字节；全新 venv 离线安装核验通过，未发布。
- 源码改动集中在 `events.py`、`openaffiliate_api.py`、`klibon.py`、`store.py`，未提交、未推送；回退可对工作树执行 `git checkout -- .`（未跟踪文档需另行处理）。

## 三、下一步

**复审更新。** 第 59 步的通过数仅对应当时套件。后续先按[第 60 步设计](contract-v2.md#报价监测与历史比较)修复 [AC-72 至 AC-76](test-cases.md#第-60-步报价监测回归)，完成[定向与全量回归](test-plan.md#第-60-步定向复测)后再进行下列工作。本轮仅更新设计和测试。

用已有、获准的不同时间点真实样本核对修复后的监测结果，记录覆盖计划数、真实改动、漏报、误报、待核、重复提示、复核时间及是否改变后续研究选择；真实资料与商业结论留在私有工作区。
