# AffiliateRadar 0.2.0rc1 · 本地离线使用

> 本页是 0.2.0rc1 离线候选包的教程（第 34 步记录，针对打包 zip 的 `radar` 命令）。v0.4 源码的首次使用入口与命令请先看[中文 README](../README.zh-CN.md) / [English README](../README.md)；本页的合成示例、预期输出和退出码对源码入口同样适用，只是把 `radar` 换成 `PYTHONPATH=src python3 -B -m affiliate_radar`。

此候选包供 macOS Apple Silicon 和 CPython 3.11 使用。先确认系统已有 python3.11、venv、pip 和 SQLite 支持。解压后在包含 wheels、examples 和 SHA256SUMS 的目录打开终端。请用新的工作目录，避免与已有研究数据混用。

## 1. 校验并安装

以下命令不访问软件源。requirements.txt 固定软件与可选历史 YAML 读取器的版本和 SHA-256。若只使用 CSV、JSON 和 Klibon，可用 core.txt 替换 requirements.txt。

```sh
shasum -a 256 -c SHA256SUMS
python3.11 -m venv .venv
.venv/bin/python -m pip --disable-pip-version-check install --no-index --no-cache-dir --find-links wheels --require-hashes -r requirements.txt
source .venv/bin/activate
export RADAR_OFFLINE=1
radar --help
```

校验不一致时停止安装。帮助命令不创建数据库。关闭终端后，在同一目录重新执行激活及离线环境命令即可继续。软件默认在当前目录创建 radar.sqlite3。切换数据库时把 --db 放在子命令之前。

## 2. 用五条合成记录完成一次研究

```sh
radar import examples/demo.csv
radar import examples/demo.json
radar search --market US --promotion content --cookie-min-days 30
radar search --market US --promotion content --cookie-min-days 30 --status review
radar search --missing cookie_days
radar compare demo:B demo:A
radar stats --by category
radar group --by tag
radar export --market US --promotion content --cookie-min-days 30 --format csv --output candidates.csv
radar export --market US --promotion content --cookie-min-days 30 --status review --format json --output review.json
```

首次导入新增 5 条，再导入同内容 JSON 得到 5 条重复。上述筛选会把 A、B 写入候选，D 因 Cookie 未知进入补查，C、E 明确不符。Cookie 覆盖率为 4/5，E 的零天算有效。标签 backup 组有 A、B、E，storage 组有 A、C。分组成员可跨组，统计分母仍为 5。

compare 保留指定顺序。B 首单固定 15 USD，A 前 12 个月循环 20%，两者不能直接排名。导出按 ID 排序，已存在的文件不会被覆盖。重跑时另选新文件名。查看 CSV 中的 versions 或 JSON 中的同名数组可核查原文、单位、日期与出处。

## 3. 换成自有数据

仅导入有权留存和研究的文件。以 examples/demo.json 为模板，一条记录代表一次完整观察。source、source_id、merchant、source_url 和带时区的 observed_at 必填。命令使用 source:source_id，同一商家不同报价分别编号。CSV 的前述五个字段填原文，其余非空单元格填 JSON 值。另有 examples/contract.json 和 contract.csv 展示证据状态，使用独立库查看。

```sh
radar --db states.sqlite3 import examples/contract.json
radar --db states.sqlite3 search --status all
radar --db states.sqlite3 export --ids demo:F,demo:A --format json --output selected.json
```

默认仅展示 match。review 表示条件不明、不可比或有疑点，exclude 表示至少一个条件明确不符。OBSERVED、UNKNOWN、ESTIMATED 和 NA 分别表示已观察、未知、估计和不适用。检索 --recurring 时，循环标记与英文条件中的 recurring 或 first payment 有矛盾迹象会进入待核，提示见 warnings。这是有限的文本检查，需回读原文。

## 4. 多期观察、变化与信号

examples/period-1.json 到 period-3.json 是同一批虚构项目的三个合成时点，使用独立库 monitor.sqlite3。每个时点仍是一条完整观察，未列出的字段按未知处理。

```sh
radar --db monitor.sqlite3 import examples/period-1.json
radar --db monitor.sqlite3 import examples/period-2.json
radar --db monitor.sqlite3 import examples/period-3.json
radar --db monitor.sqlite3 history --id demo:A
radar --db monitor.sqlite3 events --id demo:A
radar --db monitor.sqlite3 signals --field commission --direction up --minimum 10 --unit percentage_point
radar --db monitor.sqlite3 signals --field commission --direction up --minimum 11 --unit percentage_point
radar --db monitor.sqlite3 browse --by tag --start 2026-01-10T00:00:00Z --end 2026-01-13T00:00:00Z --sort changed_plans
radar --db monitor.sqlite3 browse --by tag --group backup --metric changed_plans
radar --db monitor.sqlite3 export-plans --by tag --group backup --output plans.csv
radar --db monitor.sqlite3 export-signals --field commission --direction up --minimum 10 --unit percentage_point --output signals.csv
radar --db monitor.sqlite3 export --format json --output full.json
```

第一批 4 条为 A、B、D、E 的本地首次观察。第二批 A 的佣金从 20% 到 30%，C 首次出现，E 带原文和出处标记为 CLOSED，B 缺席；第三批 A 从 30% 到 25%，E 的重复 CLOSED 不重复生成关闭事件。A 的历史有 3 个时点，事件为首次观察、+10 个百分点和 −5 个百分点。上升阈值 10 命中 1 条，阈值 11 零命中，且零命中与不可比、空窗分别显示。

浏览以标签分组：backup 为 A、B、E，storage 为 A、C，D 缺标签单列。backup 组有 1 个变更计划、2 条变更事件、1 个明确关闭计划；下钻返回 A 及两条事件。plans.csv 为 backup 组 3 行（一计划一行），signals.csv 只有 A 提高 10 个百分点这一行（一事件一行）。full.json 仍为旧版完整嵌套格式。重复运行导出请换新文件名。

## 5. 保存规则与单次检查

examples/watch.json 是合成规则输入：筛选佣金上升至少 10 个百分点，采集集合为声明完整的本地文件。规则保存后不可修改，换阈值须另存修订号；检查逐轮把报告写入新文件，状态保存在 watch-state.json。默认只读本地文件，不驻留、不联网、不外发。

```sh
radar --db watch.sqlite3 rule-save --name watch --revision 1 --input examples/watch.json --output rule-watch-1.json
radar --db watch.sqlite3 check --rule rule-watch-1.json --state watch-state.json --output check-1.json --input examples/period-1.json
radar --db watch.sqlite3 check --rule rule-watch-1.json --state watch-state.json --output check-2.json --input examples/period-2.json
radar --db watch.sqlite3 check --rule rule-watch-1.json --state watch-state.json --output check-3.json --input examples/period-3.json
radar --db watch.sqlite3 check --rule rule-watch-1.json --state watch-state.json --output check-4.json --input examples/period-3.json
radar --db watch.sqlite3 export-signals --rule rule-watch-1.json --status all --output rule-signals.csv
```

首轮为 BASELINE，4 条首次观察只进入 baseline，new_events 为空。第二轮为 MATCH：new_events 共 3 条，其中 A 的 +10 命中，C 的首次观察和 E 的关闭不满足数值规则，缺席单列 demo:B。第三轮为 NO_MATCH：新增 1 条 A 下降 5 个百分点，命中 0。第四轮重放同一输入为 EMPTY_WINDOW，零新增。每轮的报告和状态分开保存；失败时退出 3 且不推进成功位置。若报告写入失败留下待发布文件，下次重试须使用原输出路径（或由 examples/check-cron.sh 自动沿用 pending 中记录的原路径恢复）。examples/check-cron.sh 是供本机定时器调用的单次前台脚本，默认离线，脚本注释给出 crontab 示例；程序不会自行安装定时任务。

**如何对账。** `check-2.json` 保留第二轮当时的报告。`export-signals --rule` 用保存的条件重新查询本地有效历史，不读取 `watch-state.json`。即使第四轮零新增，CSV 仍可包含第二轮的命中。`--status all` 还会列出评估过的未命中项。若要限定具体项目，在规则的 `rules.ids` 中列出完整 ID，并核对采集范围是否包含这些项目。

## 6. 可选来源

原始数据未随包提供。仅在拥有[许可说明](notices.md)指定的完整历史输入时，才执行以下命令。将两个路径替换为自己的文件和目录。程序校验冻结列表摘要及历史目录树，拒绝其他提交或被修改的文件。

```sh
radar --db historical.sqlite3 import /path/to/list.json --source klibon
radar --db historical.sqlite3 import /path/to/programs --source openaffiliate --version 6401a95b53aca875c1090d530bff574ecf5557f4
radar --db historical.sqlite3 search --tag ai-writing
```

以下是单独的**联网**示例，只有确认仍获准访问时才运行。它们临时为这一条命令允许联网，用独立库保存结果。请求会读取公开目录、列表和指定详情。实时计划可能变化或已下架。切勿将目录信息当作当前申请资格或收入保证。

```sh
RADAR_OFFLINE=0 radar --db online.sqlite3 fetch klibon --slug fernand
RADAR_OFFLINE=0 radar --db online.sqlite3 collect klibon --directory --slug fernand
```

## 7. 退出码与边界

成功或零命中返回 0，参数、文件内容、规则或路径冲突返回 2，存储、写入、采集或检查失败返回 3。正常结果是 stdout 上的 JSON，诊断在 stderr。没有数据库时只读查询返回空集且不建库，核对工作目录和 --db 路径。除显式设置 RADAR_OFFLINE=0 的 fetch、collect 或已保存 Klibon 规则的 check --online 外，命令不访问网络。旧库可用 upgrade 在副本或带备份的前提下升级，历史与只读查询不会自动升级旧库。

结束后执行 deactivate。保留自己的数据库及导出文件，注意来源署名、分享限制和备份。
