# 415 条快照的重复筛选试验

[03H 开发决定](03h-decision.md)与[03G 逐题结果](03g-audit.md)说明本次验证的结论与边界。

本目录用于复核阶段 0 的实验。产品 CLI 和数据适配器均未实现。只用来源已经允许的本地文件，输入及逐行结果不随公开仓分发。

- [固定方案](protocol.md)和[十项筛选条件](queries.json)定义数据语义与成本口径。
- [03E 输入](03e-input.md)和[03F 计时](03f-run.md)记录首轮准备、复用条件和实际运行。
- [计时原表](timings.csv)每行对应一次建缓存及十次查询，纳秒计。每个顺序各执行十次。
- [审计记录](checks.csv)区分 PASS 断言和 MEASURED 测量值。回放时比较分类结果，不要求新旧机器计时相同。

## 本地复核

环境为 macOS，系统 Python 3.9.6，PyYAML 6.0.3，SQLite 3.54.0。投影和独立复算需要 PyYAML，计时脚本仅用 Python 标准库。先准备[来源说明](../sources.md)中与 [03A](../03a-overlap.md) 完全相同的 Klibon 列表快照与 OpenAffiliate 指定提交的 programs 目录。动态接口的最新响应有可能不同，不要覆盖历史实验。若只有冻结的 raw.tsv，可以从试筛开始复核运行，但无法独立回查原始文件。

在本目录执行，KLIST 与 OPROGRAMS 分别指向上述本地文件和目录。产物写到新建的临时目录中。无需登录、网络或付费服务。

```sh
work=$(mktemp -d)
shasum -a 256 -c frozen.sha256
python3 -B project.py "$KLIST" "$OPROGRAMS" "$work/raw.tsv"
python3 -B smoke.py "$work/raw.tsv"
python3 -B bench.py "$work/raw.tsv" "$work/trial"
python3 -B audit.py "$KLIST" "$OPROGRAMS" "$work/raw.tsv" "$work/trial" "$work/checks.csv"
```

保持 Python 断言开启。输出文件与目录应是新路径。校验失败先核查输入版本及依赖，不能修改阈值来拟合结果。实验只比较规定的字段和输入，真实运营还需逐条确认当前商家条款。
