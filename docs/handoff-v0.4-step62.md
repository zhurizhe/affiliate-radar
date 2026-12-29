# AffiliateRadar 开源版交接 · 第 62 步后

2026-12-29 · **第 62 步已完成：第 61 步复核指出的五类问题在边界输入下的残余缺陷已修复，补充 7 个回归方法，`test_quote_evidence.py` 20/20 通过，全量离线回归 378/378 PASS。** 本页接替[第 61 步交接](handoff-v0.4-step61.md)。规则号保持 7，未迁移数据。

## 一、本轮补充修复

| 问题 | 结果 |
| --- | --- |
| 历史重算错误提升证据可信度 | `reinterpret` 仅在来源、版本、核验与原文结构均可识别时复核，不可识别原文保留导入状态；事件证据 `field_evidence` 报告复核后的有效字段盒；最新视图 `current()` 同样应用复核，`search`/`stats`/`compare` 与事件结论一致 |
| `$50` 与 EUR 冲突仍参与计算 | 历史 `$10` EUR 与旧 `50% then 20%` 报价在 `search` 等最新视图中归入待核，不再命中筛选；新采与事件路径规则不变 |
| 条件变化导致独立报价变化漏报 | `quote_explained` 要求每个变化的原文子键由后值规范字段完整呈现；条件变化使规范值降为 conditional 时仍保留被隐藏的 `percent`/`value` 等原文变化；状态降级事件保持原有去重 |
| 无关字段冲突阻断正常数值比较 | 逐字段冲突隔离保持；补充验证冲突侧合并证据不影响其他字段与后续恢复 |
| 多字段历史证据时间标注错误 | 合并冲突侧按版本保留各键值；CSV 对冲突侧同样输出 `_evidence_by_key`，与 JSON 逐键引用一致 |

## 二、验证与交付

- `PYTHONPATH=src RADAR_OFFLINE=1 python3.11 -B -m unittest -v tests.test_quote_evidence` → **20/20 PASS**（13.385 秒）。
- 相关模块定向：`tests.test_current test_tables test_checks test_events test_history test_compare test_signals test_quote_monitoring test_quote_evidence` → **116/116 PASS**（38.530 秒，1 个既有跳过）。
- 全量离线：`PYTHONPATH=src RADAR_OFFLINE=1 RADAR_LEGACY_TEST_DB="$PWD/../research/v02/list13.sqlite3" python3.11 -B -m unittest discover -s .` → **378/378 PASS**（171.627 秒）；旧库 SHA-256 不变（`bfaafb58…`）。
- 候选包：`../local-builds/step62/AffiliateRadar-0.2.0rc1-macos-arm64-py311.zip`，SHA-256 `21476d3fe86f509395ba21904e2eb7b938e12d5cb1b39326c4c0cd14bd095938`，277,631 字节；全新 venv 离线安装核验通过（`store.RULE_VERSION == "7"`，`radar --help` 正常）。未发布。
- 源码改动位于 `events.py`、`openaffiliate_api.py`、`klibon.py`、`current.py`、`tables.py`，测试补充在 `tests/test_quote_evidence.py`；改动未提交、未推送。

## 三、下一步

按第 60 步交接所列，用已有、获准的不同时间点真实样本核对修复后的监测结果，记录覆盖计划数、真实改动、漏报、误报、待核、重复提示、复核时间及是否改变后续研究选择；真实资料与商业结论留在私有工作区。
