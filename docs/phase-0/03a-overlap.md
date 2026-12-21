# 03A · 两份目录的身份交集

2026-12-19 UTC 对两份固定输入的 22,750 种配对逐一比较，未发现可确认的同一商家身份。精确匹配为零，三个名称相似候选经对照域名和名称后均未合并。此结论只适用于这两份输入，不能说明市场上不存在交集，也不能证明同一商家的不同计划渠道相同。

## 输入与检查

- S01 为 [Klibon 开放目录 JSON](https://klibon.com/api/v1/open/programs?limit=100) 的 2026-12-19T09:46:47Z [冻结响应](comparison-results.md)，声明总数和实收均为 65。全部 JSON 记录可解析，名称、slug、来源 URL 均非空且各自无重复。65 条均有更新时间，范围为 2026-10-02 至 2026-12-17 UTC。该响应未提供统一的计划类型字段，不能据此逐条确认类型。
- S02 为 [OpenAffiliate 固定提交](https://github.com/Affitor/open-affiliate/tree/6401a95b53aca875c1090d530bff574ecf5557f4/programs) 的 350 个 YAML。全部可解析，名称、slug、URL 均非空且各自无重复。349 条 `kind=affiliate`，Raycast 一条缺少 kind，类型保留未知。314 条有更新时间，范围为 2026-04-17 至 2026-04-18，36 条缺失。349 条有创建和最后核验日期，最后核验日期为 2026-04-17 至 2026-04-18。这些日期是来源记录字段，并非本次独立核验日期。历史归档 SHA256 为 `49546f38e97a3fcaef8e73a9b6d42b990e45e43c51df8c34a703f7301c2eb0a3`，已从归档重新计算 350 项的 Git 目录树标识 `1ecddfcd325d3a321bf0614a300778c5386702b7`，与指定提交一致，LICENSE 文件也与已核实版本一致。
- 以 S01 的网站域名和 S02 的产品 URL 主机名比较，去除 `www.`。两侧各自无重复域名。名称和 slug 转小写并去掉非字母数字后分别精确比较，均无命中。再按 Klibon 在前、OpenAffiliate 在后的顺序，用 Python `difflib.SequenceMatcher(None, a, b).ratio()` 检查规范名称相似度至少 0.75 或双方均至少五字符且一个名称包含另一个的情形，作为别名线索，不自动合并。不同域名的品牌别名仍可能漏检。域名与名称仅支持身份候选，不证明计划渠道一致。

## 相似候选

| S01 | S02 | 判断 |
| --- | --- | --- |
| [Smart Website](https://klibon.com/programs/website) · sebwebsolutions.com | [SmartSuite](https://github.com/Affitor/open-affiliate/blob/6401a95b53aca875c1090d530bff574ecf5557f4/programs/smartsuite.yaml) · smartsuite.com | 0.818，名称局部相似，域名和完整名称不同，排除自动合并。 |
| [Rupamotion](https://klibon.com/programs/rupamotion) · rupamotion.com | [Motion](https://github.com/Affitor/open-affiliate/blob/6401a95b53aca875c1090d530bff574ecf5557f4/programs/motion.yaml) · usemotion.com | 0.750，包含共同词，域名和完整名称不同，排除自动合并。 |
| [PocketUI](https://klibon.com/programs/pocketui) · pocketui.app | [Spocket](https://github.com/Affitor/open-affiliate/blob/6401a95b53aca875c1090d530bff574ecf5557f4/programs/spocket.yaml) · spocket.co | 0.800，字符相似，域名和完整名称不同，排除自动合并。 |

另交叉匹配规范化名称、slug 与网站主机首段，均无命中。身份比对在本地完成，以上三组候选留到 03B 核对官网。无精确命中不等于穷尽所有可能别名。

## 署名与改编

S01 数据来自 [Klibon](https://klibon.com/programs)，按 [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) 署名。S02 数据来自 [OpenAffiliate 固定版本](https://github.com/Affitor/open-affiliate/tree/6401a95b53aca875c1090d530bff574ecf5557f4)，按 [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/) 署名。此报告对两份数据做了身份字段提取、规范化、比较和汇总，数据改编部分沿用 [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/)，未使用来源的 logo，不暗示来源背书。许可及其边界见[来源台账](sources.md)。
