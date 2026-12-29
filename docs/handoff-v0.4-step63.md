# AffiliateRadar 开源版交接 · 第 63 步后

2026-12-29 · **第 63 步已完成：第 62 步验收指出的 3 类残余反例已修复，新增 4 个回归方法，`test_quote_evidence.py` 24/24 通过，全量离线回归 382/382 PASS。** 本页接替[第 62 步交接](handoff-v0.4-step62.md)。后续状态见[第 64 步交接](handoff-v0.4-step64.md)。规则号保持 7，未迁移数据。

## 一、本轮修复

| 验收项 | 修复结果 |
| --- | --- |
| AC-77 历史证据 | `openaffiliate_api` 抽出 `offer_terms`，历史重算与新采共用校验和数值费率文本化；历史 `value=70、rate=50` 判 `conditional` 不可比，不再命中 +40 个百分点；非法数值降为 `UNKNOWN` 且不抛异常；不可识别原文仍保留导入状态 |
| AC-79 原文变化 | `quote_explained` 对费率/金额/币种等子键同时核对前后值的规范呈现；条件报价恢复普通报价时原始金额 50→30 仍保留 `quote` 事件 |
| AC-81 证据归属 | `quote_states` 记录逐版本原文映射，`quote_side` 冲突分支按实际观察版本组装，JSON 与 CSV 不再出现交叉组合的虚假报价 |

AC-78、AC-80 保持不变并回归通过。

## 二、验证与交付

- `PYTHONPATH=src RADAR_OFFLINE=1 python3.11 -B -m unittest -v tests.test_quote_evidence` → **24/24 PASS**（19.024 秒）。
- 相关模块定向：`tests.test_current test_tables test_checks test_events test_history test_compare test_signals test_quote_monitoring test_quote_evidence` → **120/120 PASS**（51.199 秒，1 个既有跳过）。
- 全量离线：`PYTHONPATH=src RADAR_OFFLINE=1 RADAR_LEGACY_TEST_DB="$PWD/../research/v02/list13.sqlite3" python3.11 -B -m unittest discover -s .` → **382/382 PASS**（211.490 秒）；旧库 SHA-256 不变（`bfaafb58…`）。
- 候选包：`../local-builds/step63/AffiliateRadar-0.2.0rc1-macos-arm64-py311.zip`，SHA-256 `9353d5419293a48700ed2f0497d8bdae0d102410139cb4debf08183f78bf0149`，277,949 字节；全新 venv 离线安装核验通过（`store.RULE_VERSION == "7"`，`radar --help` 正常）。未发布。
- 源码改动位于 `openaffiliate_api.py`、`events.py`，测试补充在 `tests/test_quote_evidence.py`；改动未提交、未推送。

## 三、第 61 步遗留问题已关闭

2026-12-29，AC-77 至 AC-81 均已通过验收。新增 4 个回归方法在第 62 步候选包上均失败，在第 63 步均通过。独立复验相关模块 190/190 通过，无跳过。详见[研发日志](dev-journal-v0.4.md#第-61-步遗留问题关闭2026-12-29)。

## 四、下一步

按第 60 步交接所列，用已有、获准的不同时间点真实样本核对修复后的监测结果，记录覆盖计划数、真实改动、漏报、误报、待核、重复提示、复核时间及是否改变后续研究选择；真实资料与商业结论留在私有工作区。
