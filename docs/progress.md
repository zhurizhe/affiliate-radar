# v0.2 · 串行验收记录

起点 main 113ac8c 加工作区 v0.2 文档。以[计划](development-plan-v0.2.md)各行作为本步预期和 AR/AC 范围。PASS 只覆盖本步断言。04–22 使用 0.1.0.dev0，23–25 使用 0.1.0rc1，Darwin 27.3 arm64，时刻 UTC。沿用当前主会话，未委派，无法核实模型档位。未注明联网的步骤均使用本地文件。真实数据在工作区仓外 research/，不进软件包。

### 04 · PASS

复读 02、03H 及范围变更。按[契约表](contract.md)逐行推演身份、等时冲突、迟到、筛选、分母与七个命令。Python csv.DictReader 解析示例与 json.load 逐值相等。用 inputs.zip 的两个固定金额、部分产品循环、混合事件、未知渠道回查表示能力，历史归档摘要与 03A 相同。此处未测软件。

### 05 · PASS

macOS 27.3 arm64，CPython 3.11.13，SQLite 3.54.1。src/ 布局，tests/ 测试，默认当前目录 radar.sqlite3，--db 可改。运行仓外 v02/install.sh，以 pip wheel --no-build-isolation --no-deps 构建，无索引新 venv 安装，空目录 radar --help 为 0，--illegal 为 2，均未建库。测试启动器第一次缺 sys，改为 SystemExit 后 PYTHONPATH=src python3.11 -m unittest discover -v 通过。后文 unittest 沿用此环境。未测其他系统和最终包。

### 06 · PASS

python3.11 tests/fixtures.py 生成 examples/demo.*，variants() 覆盖时区逆序、五种坏行、缺项、估计和 NA。仓外 /usr/bin/python3 -B ../research/v02/freeze.py 直接读取 inputs.zip，核查 SHA256 和 Git 树，冻结正序 CSV、逆序 JSON、逐 ID 原始事实和规范值预期。独立读回两种编码相等，65+350 个 ID，S02 标签、入口、条件、限制分别 350/350/347/33，ai-writing 六项，两条短窗口未丢弃。预期 SHA256 见仓外 v02/frozen.sha256，无产品代码参与。完整 AC-23 待两路径实测。

### 07 · PASS

unittest tests.test_model -v 三项通过。A–E 的期限、零、NA、估计、缺口、混合事件、字段出处和等价时区均符合契约。非法日期、单位、布尔天数、负数、带凭据链接拒绝，诊断不含测试口令。对标准 JSON 的 415 行逐行 normalize 成功，全程无库。尚未测试批次和命令层。

### 08 · PASS

unittest tests.test_files -v 两项通过，公开两对文件及仓外 415 条 CSV 与 JSON（逆序还原）规范结果相等。第三项错误报 CSV 第 4 行或 JSON 下标 2。截断、重复键、错列、非 UTF-8 和空批拒绝。读取阶段不接触数据库。

### 09 · PASS

unittest tests.test_store -v 三项通过。重开、反序重放、跨源同号、同名多渠道、未知转已知及商家/市场/渠道矛盾均符合身份表。向新库及已有库注入第三条 SQLite 故障，没有部分写入，修正重试五项齐全。

### 10 · PASS

unittest tests.test_current tests.test_store -v 五项通过。四条观察的 24 种顺序结果一致。等价时区保留冲突，两份出处同值无冲突，迟到旧值不补空缺，新一微秒取代冲突且五次历史可回查。AC-08 的查询断言留至 15。

### 11 · PASS

unittest tests.test_cli -v 及仓外 v02/install.sh、check.py <新环境的 radar>。shasum -a 256 -c frozen.sha256 四项相符（expected.json 为 a2ba9e3334c9dc69a7c3f42dc83ff0d4c78996f89a74e866de10ec35997c8b72）。两空库各跨进程按相反格式顺序导入，均 415 新增、重放 415 重复、0 冲突。独立 SQLite 读回逐 ID 对照元数据、状态、值和时间四次一致。A–E 跨进程重放、冲突计数、坏批、脱敏、拒绝身份变更、存储故障与重试符合预期。AC-23 原生输入待 14。

### 12 · PASS

2026-12-19 UTC 对照[S01 开放接口](https://klibon.com/docs/open-data)、[一般条款](https://klibon.com/legal/terms)和[S02 固定许可](https://raw.githubusercontent.com/Affitor/open-affiliate/6401a95b53aca875c1090d530bff574ecf5557f4/LICENSE)，沿用[台账](phase-0/sources.md)的渠道、标注和版本范围。unittest tests.test_sources tests.test_cli -v 通过。拒绝未获准读取、仅查询、禁止分发、过期和离线网络操作；版本、许可、字段错误和中断不落库。成功重试 5 项，重放 5 重复，离线重开可读。未打包。

### 13 · PASS

unittest tests.test_klibon tests.test_sources tests.test_cli -v。冻结 list.json 的 65 条离线回放佣金及原值逐项一致。模拟多页、空规则、详情错配、许可变更、中断、429 等待与长等待停止均符合。首次沙箱连接失败，放行后默认客户端 403，公开列表 curl 200。给 opener 声明 AffiliateRadar 和 Accept JSON 后重建安装包，重跑 Klibon 单测和在线命令。

2026-12-19T23:55:33.779751Z，radar --db live13.sqlite3 fetch klibon --slug fernand 成功，2 次 GET，间隔下限 0.51 秒，列表实收 65，库内仅 1 项，0 冲突。另一次列表诊断的原始 SHA256 恰与历史一致。核对[项目出处](https://klibon.com/programs/fernand)、条款、产品、规则、更新时间和 CC BY 4.0 标注。在线事实只存仓外 v02/live13.sqlite3，不补入历史样本。限流与错配仅模拟。

### 14 · PASS

unittest tests.test_archive tests.test_sources tests.test_klibon -v，仓外 v02/native.py <新环境的 radar>，RADAR_OFFLINE=1。CPython 3.11 的本地缓存用 wheel pack 还原 PyYAML 6.0.2 可选依赖，离线安装。固定提交及完整 Git 树校验后才 safe_load，不访问 main。另一空库 65+350，反序重放 350+65 全重复。独立读库对 06 逐 ID 核对全部预期，含原标签、条件、限制、期限、申请入口、核验声明和许可。破损与异常 YAML 在解析前均因树不符被拒，原库复查一致。AC-22、AC-23 两路径通过。

### 15 · PASS

unittest tests.test_query -v，安装包离线运行仓外 v02/q10.py。AC-08–11、19、24 适用断言通过。严格查询 A/B 匹配、D 待核、C/E 排除，NA 与估计变体零匹配，主动查缺只得 D，未选冲突不阻止标签匹配。历史 Q10 与 screening-results.csv 逐 ID 一致，0/413/2。

### 16 · PASS

unittest tests.test_compare -v。B、A 按输入顺序给出逐字段并列值、差异和完整观察。首单、期限、事件、限制、申请、日期和来源逐项核对。无排名，单项、重复、不存在 ID 均为 2 且 stdout 为空。

### 17 · PASS

unittest tests.test_stats -v。默认及重放后为 backup 5，固定 1、百分比 4，Cookie 4/5。估计与 NA 变体 2/5，仅 A 冲突时 3/5。未知与冲突各 1。空集无比例，所有分母按计划计。

### 18 · PASS

unittest tests.test_group -v。换序及等价时区后分组一致。US 与 backup 类别为 A/B/D/E，无样本保留指定空组。标签 backup A/B/E、storage A/C，D 未分组且原因 UNKNOWN，E 去重，A 跨组，总分母 5。需求标为 UNKNOWN。AC-26 导出待 19。

### 19 · PASS

首次导出测试继承了空目录帮助用例，预先导入导致该断言失败。拆出独立 Help 测试，保留原断言。unittest discover -v 全 32 项通过。独立读回两种输出，核查顺序、版本、特殊文本、公式防护、条件及分组。拒绝覆盖后摘要不变，注入 ENOSPC 返回 3 且无残件。仓外 v02/offline.py 对新安装包设 RADAR_OFFLINE=1 并拦截 Python socket 联网，从两份原件导入，security 标签候选 26、补查 65，检索、比较、统计、分组及两份清单的两种格式逐 ID 复核通过。未做系统级断网或电子表格应用实测。

### 20 · PASS（AC-27）

先冻结仓外 v02/study/protocol.md 与 pre.sha256，按 R1–R5 从原始输入先跑免费工具参照，再跑已安装 radar，答案分别归档。v02/study/results.md 有五题、原文、两清单和限制。verify20.py 与 06 预期核对 415 项、全部成员、六份原文、830 个判断以及候选和补查，sheets.py 读回三表。首次工具组记录计时的脚本未序列化 datetime，保留 first，修正记时格式后另建 measured 和 repeat，两次和原始业务输出一致。标称循环与条件文字不一致的反例已单列。未把免费工具复算记作真人工作。

### 21 · 真人对照未验证（AC-28，已解除开发阻塞）

2026-12-20 UTC。仓外 v02/study/decision.md 和 audit21.py 记录原始输出、计时、共同遗漏与决策。免费工具独立复算和 CLI 的 415 个 ID、830 个判断、候选与补查成员相符。来源标称循环与条件文字有矛盾，不能只看循环标记。无同题人工原始答案，人工时间与人工遗漏均为 NOT_MEASURED。单靠代理对照不能确认软件相对人工的增量，建议暂停扩大投入。仓外 study/manual/ 提供不含工具答案的题目和空表。此前因缺对照暂停。

2026-12-20 用户确认，保留真人对照未验证，允许从 22 继续。AC-28 不计入后续软件通过项，也不再阻塞本地候选包。软件采用 MIT，不发布。

### 22 · PASS（软件修复与复测）

2026-12-20 UTC。修复前实测复现循环疑点误判、元数据中的凭据链接漏检，tests.test_review 两例先失败。修复后 unittest discover -v 共 34 项通过。保留原始标记和原文，按[契约补充](contract.md)在查询和导出中提示核实。嵌套事实和文本中的凭据链接整批拒绝。

仓外 v02/acceptance/recheck.py <开发环境 radar> after22 复算预期，重跑 R1–R5。原代码留存于 acceptance/before22 并按 pre.sha256 核对。415 个计划全量查循环，从 87/20/308 变为 86/59/270（匹配/待核/排除）。新增 39 个待核，详见 study/radar/after22/recurrence-changes.json。只提示两类英文表述，可能误报或漏报，未核实现行条款。R2 原始陈述及 R5 两份 CSV 逐字节不变，R4 的 830 项判断和 Q10 的 415 项均一致。依据见 acceptance/tests22.log 和 recheck22.log。AC-28 真人对照未验证，未推断节时。

### 23 · PASS

本地候选 0.1.0rc1（v0.2 为计划版本）。软件及四份合成文件采用 [MIT](../LICENSE)，署名 2026 AffiliateRadar contributors。参考[教程](quickstart.md)及[许可清单](notices.md)。核心无第三方依赖，完整离线包另含官方 PyYAML 6.0.5 cp311 macOS arm64 wheel，已对照 PyPI SHA256。构建命令为 python3.11 scripts/build_candidate.py ../research/v02/wheels ../local-builds。仓外 acceptance/check23.py 校验 14 项文件、两个 wheel、版本、哈希、四份样例和七个命令，第二次独立构建 cmp 一致。无快照、生产库、私有清单或 Pro 内容。

本地 AffiliateRadar-0.1.0rc1-macos-arm64-py311.zip 的 SHA256 为 `094fc36b71d52e399ed506de8e8fbe40dda8a96bb72ca63fedc57f3b50613eb5`。

### 24 · PASS（本地候选包，AC-28 除外）

2026-12-20 00:48:19–00:48:36 UTC。macOS 27.3 arm64、CPython 3.11.13、SQLite 3.54.1。在仓外 research/v02 执行 `/usr/bin/sandbox-exec -p '(version 1)(allow default)(deny network*)' /opt/homebrew/bin/python3.11 -u acceptance/regress24.py`，见 acceptance/offline24.log。父进程与两个新 venv 的回环连接均返回 EPERM。分别从 ZIP 解压、校验并离线安装 core.txt、requirements.txt，pip check、教程两种格式和跨进程研究均成功。确认从 site-packages 加载，测试目录旁无源码。核心版没有 PyYAML，尝试导入历史 YAML 时拒绝且无残库。完整安装 PyYAML 6.0.5 后 34 项通过。

从空库分别复跑 check.py、native.py、q10.py、offline.py 和 acceptance/recheck.py。两条输入路径逐项一致，重放不增，篡改与异常原件无写入，Q10 为 0/413/2。R1–R5、830 个判断、39 个新增疑点均重验。与 22 的五题结果无实质差异。

联网部分另测。00:48:52 UTC 直接调用同一安装包 `radar --db acceptance/live24.sqlite3 fetch klibon --slug fernand`，2 个公开 GET，列表 65 条，仅导入指定 1 条。与 13 的独立库比较，只有采集时刻不同。原始诊断及许可保留在仓外 acceptance/live24.json 与 live24.sqlite3。未对其他操作系统、架构、Python 版本、真实限流或多人并发作运行保证。

### 25 · PASS（本地软件范围）

同一会话用独立黑盒脚本复核，未调用产品内部函数。两个 wheel 的 RECORD、压缩包文件清单、许可、安装代码和运行结果通过。以另一套解析器从原件复核，原生反序导入后标准文件重放全部重复。详见[逐例报告](acceptance-0.1.0rc1.md)。未做第三方评审，AC-28 真人对照未验证。建议保留本地版、暂停扩大投入。未发布。
