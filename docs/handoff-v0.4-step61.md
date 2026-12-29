# AffiliateRadar 开源版交接 · 第 61 步后

2026-12-29 · **第 61 步已完成：五类报价证据与冲突缺陷已修复，新增 AC-77 至 AC-81 全部通过，全量离线回归 371/371 PASS。** 本页接替[第 60 步交接](handoff-v0.4-step60.md)。规则号保持 7，未迁移数据。

## 一、本轮结果

| 问题 | 结果 |
| --- | --- |
| 历史重算错误提升证据可信度 | `reinterpret` 仅复核存储状态为 OBSERVED 且版本可识别的记录（OpenAffiliate `api-v1`；Klibon `v1` 或冻结快照），ESTIMATED/UNKNOWN/NA 保留原状态与证据 |
| `$` 与 EUR 冲突仍参与计算 | `$` 仅核对兼容币种集合（USD、CAD、AUD、NZD、HKD、SGD），不补造币种；`$50`/`$50 EUR` 与 EUR 矛盾时保留原文降为 `conditional`，筛选待核且不可比 |
| 条件变化导致独立报价变化漏报 | `quote_explained` 按来源逐项核对变化的原文子键，只有规范事件完整呈现的子项才可消除；条件变化不再掩盖 `rate` 原文改动 |
| 无关字段冲突阻断正常数值比较 | 冲突按字段隔离：`raw.commission` 只阻断佣金、`raw.payout` 只阻断门槛、`raw.restrictions` 不阻断数值，恢复后下一对时点可正常计算 |
| 多字段历史证据时间标注错误 | 合并 `quote` 各侧按实际时点与证据分组：共用同一组时保持原格式；出处不同时 `observed_at` 为 null 并附 `evidence_by_key`，CSV 对应侧 JSON 增加 `_evidence_by_key` |

## 二、验证与交付

- 定向复测：45/45 PASS（32.195 秒），含新增 AC-77 至 AC-81 共 13 个方法。
- 全量离线：`PYTHONPATH=src RADAR_OFFLINE=1 RADAR_LEGACY_TEST_DB="$PWD/../research/v02/list13.sqlite3" python3.11 -B -m unittest discover -s .` → **371/371 PASS**（162.296 秒）；旧库 SHA-256 不变（`bfaafb58…`）。
- 候选包：`../local-builds/step61/AffiliateRadar-0.2.0rc1-macos-arm64-py311.zip`，SHA-256 `2e8be4fa7430573971ecd8d48da07219e298cbb8bc0c6007b20779cfbe009cd4`，276,537 字节；全新 venv 离线安装核验通过（`store.RULE_VERSION == "7"`，`radar --help` 与 `demo.csv` 导入检索正常），未发布。
- 改动未提交、未推送；源码改动位于 `events.py`、`openaffiliate_api.py`、`klibon.py`、`tables.py`，回退可对工作树执行 `git checkout -- .`（未跟踪文档与测试需另行处理）。

## 三、下一步

按第 60 步交接所列，用已有、获准的不同时间点真实样本核对修复后的监测结果，记录覆盖计划数、真实改动、漏报、误报、待核、重复提示、复核时间及是否改变后续研究选择；真实资料与商业结论留在私有工作区。
