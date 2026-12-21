# 离线候选包 · 许可与来源

## 软件与合成示例

AffiliateRadar 0.2.0rc1 的程序、examples/ 中的 demo.csv、demo.json、contract.csv、contract.json、period-1.json、period-2.json、period-3.json、watch.json 及 check-cron.sh 为本项目软件、合成示例和本地调用示例脚本，采用 MIT，版权署名为 2026 AffiliateRadar contributors。示例只使用虚构项目和 example.org。根目录 LICENSE 与软件 wheel 内均保留声明。许可文本可与 [OSI 的 MIT 文本](https://opensource.org/license/mit)核对。未打包研究数据库、真实条款样本、私有评分、用户清单、用户保存的规则文件或 Pro 仓内容。

## 依赖

- 运行环境需自行提供 CPython 3.11、venv、pip 和标准库 SQLite。核心功能没有第三方运行时依赖，多期查询、信号、检查与导出同样只用标准库。构建使用 setuptools 及 wheel，安装预构建包无需编译。
- 仅 OpenAffiliate 历史读取使用 [PyYAML 6.0.5](https://pypi.org/project/PyYAML/6.0.5/)。附 macOS arm64 CPython 3.11 官方 wheel，保留内附 MIT 声明，另附 LibYAML 声明。锁定摘要见 requirements.txt。只解析通过指定目录树核验的数据。

## 使用外部数据时

以下资料没有打进安装包。软件 MIT 许可不替代这些来源的许可。保留导出中的许可和署名、原始版本链接及修改说明，另行标注后续修改。来源未为本工具和筛选结论背书。

- [Klibon 开放目录](https://klibon.com/programs)按 [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) 使用。保留 Klibon、目录或计划链接、许可和修改说明。程序转换金额单位、提取条款并标记证据状态。仅显式 fetch 访问[公开 GET API](https://klibon.com/docs/open-data)，每地址每分钟上限 120 次，遵守 Retry-After。多进程共用同一地址时请串行请求。离线回放只接受 SHA-256 为 `1d90379b5ad315f26940c5d14a658f1ae9c89b08846bf32eed3b19346775efdb` 的列表，冻结时间 2026-12-19T09:46:47Z。
- [OpenAffiliate 固定提交](https://github.com/Affitor/open-affiliate/tree/6401a95b53aca875c1090d530bff574ecf5557f4/programs)只用历史 programs/ 数据，Git 树 `1ecddfcd325d3a321bf0614a300778c5386702b7`。按[该版本许可](https://github.com/Affitor/open-affiliate/blob/6401a95b53aca875c1090d530bff574ecf5557f4/LICENSE)署名 OpenAffiliate 并保留 [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/)。程序提取原字段、标准化单位、标明出处。分发改编数据时沿用同一许可。采集时刻以归档落盘时间 2026-12-19T10:58:23Z 代理，不代表条款核验日期。当前分支不支持导入。
- 以上许可不覆盖第三方页面、商标或营销素材。无授权来源不启用。自有文件的许可、留存期限和分享范围由数据持有人核实。
