# 离线候选包 · 许可与来源

> 本页与[中文 README](../README.zh-CN.md) / [English README](../README.md) 配套；v0.4 源码同样适用，包版本仍为 0.2.0rc1。

## 软件与合成示例

AffiliateRadar 0.2.0rc1 的程序、`examples/` 中的 `demo.csv`、`demo.json`、`contract.csv`、`contract.json`、`period-1.json`、`period-2.json`、`period-3.json`、`watch.json`、`check-cron.sh`、`sync-daily.sh`、`affiliate-radar-sync.cron`、`com.affiliateradar.daily-sync.plist`，以及 `README.md`、`README.zh-CN.md`，为本项目软件、合成示例、本地调用示例脚本与文档，采用 MIT，版权署名为 2026 AffiliateRadar contributors。示例只使用虚构项目和 example.org。根目录 LICENSE 与软件 wheel 内均保留声明。许可文本可与 [OSI 的 MIT 文本](https://opensource.org/license/mit)核对。未打包研究数据库、真实条款样本、私有评分、用户清单、用户保存的规则文件或 Pro 仓内容。新增的三个定时示例只在用户自行配置的定时器里调用本程序，不联网、不安装任务、不发送消息。

## 依赖

- 运行环境需自行提供 CPython 3.11+、标准库 SQLite；打包安装另需 venv 与 pip。核心功能没有第三方运行时依赖，多期查询、信号、检查、同步与导出同样只用标准库。构建使用 setuptools 及 wheel，安装预构建包无需编译。
- 仅 OpenAffiliate 历史读取使用 [PyYAML 6.0.5](https://pypi.org/project/PyYAML/6.0.5/)。附 macOS arm64 CPython 3.11 官方 wheel，保留内附 MIT 声明，另附 LibYAML 声明。锁定摘要见 requirements.txt。只解析通过指定目录树核验的数据。v0.4 源码同步路径不加载 PyYAML。

## 使用外部数据时

以下资料没有打进安装包。软件 MIT 许可不替代这些来源的许可。保留导出中的许可和署名、原始版本链接及修改说明，另行标注后续修改。来源未为本工具和筛选结论背书。

- [Klibon 开放目录](https://klibon.com/programs)按 [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) 使用。保留 Klibon、目录或计划链接、许可和修改说明。程序转换金额单位、提取条款并标记证据状态。仅显式 fetch、collect、`sync` 或 `check --online` 访问[公开 GET API](https://klibon.com/docs/open-data)，每地址每分钟上限 120 次，遵守 Retry-After；同源请求开始间隔至少 0.51 秒。多进程共用同一地址时请串行请求。离线回放只接受 SHA-256 为 `1d90379b5ad315f26940c5d14a658f1ae9c89b08846bf32eed3b19346775efdb` 的列表，冻结时间 2026-12-19T09:46:47Z。`sync` 每日默认只发起 1 次目录 GET（当前目录单页），不含逐项详情。
- [OpenAffiliate 固定提交](https://github.com/Affitor/open-affiliate/tree/6401a95b53aca875c1090d530bff574ecf5557f4/programs)只用历史 `programs/` 数据，Git 树 `1ecddfcd325d3a321bf0614a300778c5386702b7`。按[该版本许可](https://github.com/Affitor/open-affiliate/blob/6401a95b53aca875c1090d530bff574ecf5557f4/LICENSE)署名 OpenAffiliate 并保留 [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/)。程序提取原字段、标准化单位、标明出处。分发改编数据时沿用同一许可。采集时刻以归档落盘时间 2026-12-19T10:58:23Z 代理，不代表条款核验日期。当前分支不支持导入。
- OpenAffiliate 当前公开 REST API v1 的实时同步**默认启用**（2026-12-28 起）：依据官网 About「数据可用于自有产品，署名受欢迎但非必需」与 README 的 MIT 声明，仅授予读取、本地留存与本机研究，不含再分发。本仓只含代码与合成示例，不打包任何真实目录数据；每个使用者在自己本机抓取并保存，导出保留许可名 `MIT`、署名 OpenAffiliate 与来源链接。仓库主分支根目录没有 LICENSE 文件、issue #74 仍未回复，若维护者后续澄清条款，以澄清为准重新评估。见[权限台账](phase-0/sources.md)。
- 以上许可不覆盖第三方页面、商标或营销素材。无授权来源不启用。自有文件的许可、留存期限和分享范围由数据持有人核实。
