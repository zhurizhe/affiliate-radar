# 25 · AffiliateRadar 0.1.0rc1 本地交付复核

2026-12-20 UTC，依据[计划 v0.2](development-plan-v0.2.md)、[用例](test-cases.md)、[分步证据](progress.md)和用户对第 21 步的范围决定。

**软件可在已验证平台本地交付，尚未发布。** macOS 27.3 Apple Silicon，CPython 3.11.13，SQLite 3.54.1。核心版仅用标准库，完整版另有 PyYAML 6.0.5。24 项适用用例通过，AC-28 的真人对照仍未验证。阶段 0 的 AC-01、AC-02 不重计，AC-18 后续再做。

**研究增量未证实。** 415 条快照中，按写作标签及循环和窗口条件可初选 5 项，6 项需要补查。没有一项能同时确认美国受众、内容推广和至少 30 天归因窗口。两种程序输出相符，无法据此判断对真人的帮助。39 条循环疑点来自已有反例的规则化检查，尚无独立新样本证明该规则的准确率。

**建议** 保留本地版，优先取得同题人工记录、核查循环疑点。暂不扩充来源、采集规模或后续功能。

## 候选物与核查方法

- 本地文件 `local-builds/AffiliateRadar-0.1.0rc1-macos-arm64-py311.zip`，SHA-256 为 `094fc36b71d52e399ed506de8e8fbe40dda8a96bb72ca63fedc57f3b50613eb5`。两次构建相同。程序和四份合成样例采用[MIT](../LICENSE)。[安装教程](quickstart.md)与[来源及依赖说明](notices.md)随包提供。
- 查验 ZIP 全部 14 项、清单及两个 wheel 的 RECORD，逐文件比较实际安装的 Python 代码。只有合成样例、许可、文档、依赖与软件。无研究快照、历史库、用户清单或 Pro 内容。仅显式 fetch 联网，OpenAffiliate 导入限指定历史树。
- 复核脚本使用独立的系统 Python 和 YAML 解析器，从原件重算 ID、标签、费率及限制，在新库按相反来源顺序运行安装后的 CLI。未导入产品函数或仓库测试代码。由同一会话执行，未另请第三方复审。
- 仓外证据根为 `research/v02/acceptance/`。23 见 build23.log 和 check23.py。24 见 regress24.py、offline24.log、live24.json 和 live24.sqlite3。25 见 independent25.py 与 independent25.log。保留逐项证据摘要 SHA256SUMS。公开仓不收原始研究记录。

## 逐例证据

下表中的 test_ 名称对应 [tests](../tests) 下的模块，均从干净环境中的安装包执行。其他脚本位于仓外 research/v02 或其子目录。

| 用例 | 结果 | 核查摘要 |
| --- | --- | --- |
| AC-03 | PASS | regress24 在操作系统禁止联网的两个 venv 中安装，帮助未建库，跨进程运行两组教程 |
| AC-04 | PASS | test_cli 正序 CSV、等价时区逆序 JSON，5 新增、5 重复 |
| AC-05 | PASS | test_files、test_cli、test_store 验证坏行位置、解析、回滚和重试 |
| AC-06 | PASS | test_model、test_stats 检查真实零、未知、估计、NA 和期限 |
| AC-07 | PASS | test_query、test_store 检查同名三项，身份变更整批拒绝 |
| AC-08 | PASS | test_current、test_query 检查 24 种时序、两个出处及非目标字段冲突 |
| AC-09 | PASS | test_query 与两次教程导出均为 A/B 匹配，D 待核，C/E 排除 |
| AC-10 | PASS | test_query 组合查询 50 USD 只得 A，49 USD 为空 |
| AC-11 | PASS | test_query 区分估计、NA 和空结果，负阈值退出 2 |
| AC-12 | PASS | test_compare 比较 B、A，保留事件和期限，非法 ID 无部分输出 |
| AC-13 | PASS | test_export 独立读回 CSV 和 JSON，文本与单位完整，排序 A、D |
| AC-14 | PASS | test_export 校验空表、拒绝覆盖，注入磁盘写满返回 3 且没有残件 |
| AC-15 | PASS | test_export、test_review 验证 CSV 公式前缀、原文和凭据拒绝。未逐款运行表格应用 |
| AC-16 | PASS | check23、independent25 查归档、MIT、第三方声明、入口、示例及依赖 |
| AC-17 | PASS | test_group 换序、空组和 US 组的 A/B/D/E，需求保持未知 |
| AC-19 | PASS | test_query、independent25 检查未知身份字段、缺标识回滚和跨来源同号 |
| AC-20 | PASS | test_sources、test_klibon 模拟权限拒绝、过期、中断、重放，复核打包范围 |
| AC-21 | PASS | test_klibon 模拟分页、限流和错配。native.py 回放冻结列表；同包另实测一个在线项目 |
| AC-22 | PASS | native.py、independent25 对照 350 个原文件，入口和标签各 350，条件 347，限制 33；拒绝异版和破损输入 |
| AC-23 | PASS | check.py、native.py 验证两条路径；independent25 原生导入后标准文件重放 415 项全重复 |
| AC-24 | PASS | test_query 查标签、叠加循环和主动查缺；test_review 验证疑点不影响无关查询 |
| AC-25 | PASS | test_stats 默认覆盖 4/5，变体 2/5 与 3/5，零分母无比例 |
| AC-26 | PASS | test_export、test_group 核对跨组、组内去重、缺标签和两种格式 |
| AC-27 | PASS | recheck.py 重跑 R1–R5，复算 830 项判断，核对原始证据、5 条候选及 6 条补查 |
| AC-28 | 未验证 | 程序对照可复算。缺同题人工答案，真人时间及人工漏项为 NOT_MEASURED，按用户决定不阻塞软件交付 |
