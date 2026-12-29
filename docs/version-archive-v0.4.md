# AffiliateRadar 开源版 v0.4 版本归档

归档日期：2026-12-29（UTC）。本页记录 v0.4 开发路线（第 53–64 步）完成后的源码、文档、测试与本地候选包归档状态。v0.4 是工作计划版本号，包版本仍为 `0.2.0rc1`，**未发布**（未上传 PyPI、未创建 GitHub Release）。

## 一、归档标识

| 项 | 值 |
| --- | --- |
| 分支 | `main` |
| 标签 | `v0.4-archive-20261229`（附注标签，指向本页所在提交） |
| 包版本 | `0.2.0rc1`（[pyproject.toml](../pyproject.toml) 未改） |
| 存储与规则 | Schema 4；修订规则 7（`store.RULE_VERSION == "7"`） |
| 代码基线 | 第 59–64 步对 `2b7b035` 的未提交改动，随本次归档提交纳入 |
| 候选包 | `../local-builds/step63/AffiliateRadar-0.2.0rc1-macos-arm64-py311.zip`，SHA-256 `9353d5419293a48700ed2f0497d8bdae0d102410139cb4debf08183f78bf0149`，277,949 字节；候选包内 24 个 Python 模块与归档源码逐字节一致 |

## 二、归档范围

- **源码**：`src/affiliate_radar/` 24 个模块。相对 `2b7b035`，本归档提交包含 `current.py`、`events.py`、`klibon.py`、`openaffiliate_api.py`、`store.py`、`tables.py` 的报价监测、证据与冲突判定修复，以及第 60 步新增的报价监测与历史比较实现。
- **测试**：`tests/` 38 个测试文件，其中新增 `test_quote_monitoring.py`（AC-72 至 AC-76）与 `test_quote_evidence.py`（AC-77 至 AC-81 及第 62–63 步回归），并在 `test_klibon_sync.py`、`test_openaffiliate_api.py`、`test_sync_v04_research.py`、`test_sync_v04_transactions.py` 补充边界用例。
- **文档**：`README.md`、`README.zh-CN.md` 状态与交接入口同步至修订规则 7、第 64 步交接；`docs/` 同步 `contract.md`、`contract-v2.md`、`schema-4.md`、`product.md`、`requirements.md`、`test-cases.md`、`test-plan.md`、`dev-journal-v0.4.md`，并纳入第 59–64 步交接页。
- **示例与脚本**：`examples/`、`scripts/build_candidate.py` 与第 63 步候选包一致，本归档未改动。

## 三、验证依据

- 全量离线回归（2026-12-29 归档前复跑）：`PYTHONPATH=src RADAR_OFFLINE=1 RADAR_LEGACY_TEST_DB="$PWD/../research/v02/list13.sqlite3" python3.11 -B -m unittest discover -s .` → **382/382 PASS**（206.862 秒，退出 0）。
- 旧库 `../research/v02/list13.sqlite3` SHA-256 前后均为 `bfaafb5863c80f2645f61d267797fd64825db4b984036e9e484dbda8185013c9`。
- `git diff --check` 通过；文档相对链接检查无缺失。
- 候选包一致性：候选包内 `affiliate_radar/` 24 个模块、`examples/`、`notices.md`、`LICENSE`、`docs/quickstart.md`（包内 README）均与归档源码逐字节一致（脚本核对，无差异）。
- 第 64 步真实多期样本评估结果（公开汇总）见[第 64 步交接](handoff-v0.4-step64.md)：7 个真实变化实例全部检出，漏报 0、误报 0，同日重跑无重复提示；真实资料与商业结论留在仓外私有工作区。

## 四、已知限制与未做事项

- macOS launchd 实际触发、macOS 真实网络故障注入仍为未测项（见[第 58 步交接](handoff-v0.4-step58.md)）。
- OpenAffiliate 两时点间既有计划无变更，其真实变更检出仅验证了采集、留存、新增与无误报。
- 本归档只冻结本地版本，不发布 PyPI、不创建 GitHub Release、不安装定时任务；真实数据库、原始响应与研究报告不进入公开仓。

## 五、回退方式

- 代码与文档：`git checkout v0.4-archive-20261229` 或回到上一提交 `2b7b035`。
- 候选包：`../local-builds/step63/`、`step62/`、`step61/` 等既有包均保留未删。

仓外归档物位于父工作区 `../archives/v0.4-20261229/`：归档记录、`git archive` 源码快照、候选包副本、跟踪文件 SHA-256 清单与全量回归日志。
