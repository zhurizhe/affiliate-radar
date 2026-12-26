# AffiliateRadar

**Collect and filter affiliate programs. Explore opportunities. Monitor changes in program terms.**

AffiliateRadar is an open-source research tool. You choose which programs to follow, which terms to compare and what changes matter to you.

## Three things you can research

- **Program collection and filtering.** Import authorized files or fetch a specific Klibon program. Filter by terms, market, channel and other available fields. Missing information stays visible.
- **Opportunity discovery.** Browse groups across the full dataset, compare offers and export the evidence behind each result. You decide which opportunities to pursue.
- **Affiliate signal monitoring.** The local candidate stores observations over time, records observed changes and explicit closures with evidence, answers user-defined signal queries and runs repeatable saved-rule checks. Reports show the values, dates and sources behind each change.

## Project status

中文规划文档 v0.3 · [当前开发交接](docs/handoff-schema-4.md) · [开发计划](docs/development-plan.md) · [需求规格](docs/requirements.md) · [产品文档](docs/product.md) · [测试计划](docs/test-plan.md) · [测试用例](docs/test-cases.md)

**Local candidate 0.2.0rc1, unreleased.** See the [offline guide](docs/quickstart.md), [M1 candidate checks](docs/acceptance-0.1.0rc1.md), [M2 acceptance log](docs/progress-v03.md), [M1 acceptance log](docs/progress.md), [contract 1](docs/contract.md) and [contract 2](docs/contract-v2.md). The human comparison in step 21 remains unverified and does not block software acceptance. [Plan v0.2](docs/development-plan-v0.2.md) covers the M1 candidate. The step 35 review in [plan v0.3](docs/development-plan.md) covered the original M2 package. The current source uses [Schema 4](docs/schema-4.md) and revision rule 5. The first write or explicit upgrade backs up older databases before recomputing affected events. Rebuild and verify the package before release.

| Phase | Scope |
| --- | --- |
| 0 · Initial research, complete | Preserve the [original findings](docs/phase-0/progress.md) and [v0.1 decision criteria](docs/development-plan-v0.1.md). |
| 1 · Data foundation, 04–11 | Import local CSV and JSON, keep sources and observations, and handle unknown fields, duplicates and conflicts. |
| 2 · Discovery and comparison, 12–19 | Add an opt-in Klibon connector and a local importer for an approved historical OpenAffiliate snapshot. Search, compare, measure coverage, group and export results. |
| 3 · Evaluation and packaging, 20–25 | Compare five real research tasks with manual work. Test the installable package offline and review permissions before any release decision. |
| 4 · M2 local candidate, 26–35 | Compare observations over time, apply user-defined rules, check batches, explore groups and export evidence. Steps 26–35 are complete, including the step 35 independent review; local delivery stops here. |

The M1 local candidate covers stages 1–3, and the M2 local candidate adds the monitoring workflow. The Python 3.11+ CLI uses SQLite. With local files, users can run `import`, `search`, `compare`, `stats`, `group`, `export`, `history`, `events`, `signals`, `browse`, `export-plans`, `export-signals`, `rule-save`, `check` and `upgrade` offline without an account, LLM or paid service. Only an explicit `fetch`, `collect` or saved Klibon `check --online` request contacts Klibon. Set `RADAR_OFFLINE=1` to disable it.

For a development checkout, install with `python3.11 -m pip install .` in a virtual environment. The pinned historical YAML importer also needs the `openaffiliate` extra. Run `radar import examples/demo.csv` and `radar search --tag backup` in the same directory. The default database is `radar.sqlite3`. Use `radar --db FILE` before the command to select another database. Run the source tests with `PYTHONPATH=src python3.11 -m unittest discover -v`.

## Scope and boundaries

This repository is for reusable, independently useful community software:

- Core CLI, public data schemas, source-adapter interfaces, permitted integrations and import tools.
- Transparent filtering and general-purpose research methods.
- Documentation, tests and small synthetic or redistribution-authorized sample datasets.

It is **not** a shared production affiliate database, paid intelligence feed, collection of proprietary research, or personal business-opportunity portfolio. It does not automatically enroll users in programs, generate sales, post promotional messages, or manage payouts.

The local tool should remain usable without a commercial service. Any separate commercial offerings, private analytics, managed datasets or research reports are maintained outside this repository.

## Responsible data use

Public accessibility is not permission to scrape, store or redistribute data commercially.

- Prefer documented APIs, authorized exports and explicitly permitted public sources.
- Review each source's terms, access rules, rate limits, commercial-use rights and redistribution rights before enabling an adapter; keep the review date.
- Do not bypass login gates, CAPTCHAs, access controls or rate limits.
- Never include credentials, private dashboards, restricted records or production databases in this repository.
- Distinguish verified observations, estimates and unknown values; do not substitute invented EPC, search volume, conversion rates or earnings for missing evidence.
- Users are responsible for checking current merchant eligibility and promotional terms before using affiliate links.

## Contributing

Feedback on source availability, normalization, data quality, relevant use cases and reproducible research is welcome through GitHub Issues. Please do not submit secrets or restricted data in issues, examples or pull requests.

## License

AffiliateRadar software and its synthetic examples use the [MIT License](LICENSE). Third-party data and dependencies retain their own terms. See [source and dependency notices](docs/notices.md).

---

### 中文简介

AffiliateRadar（联盟商机雷达）专注三项能力。

1. **联盟项目采集与筛选**　导入或采集获准数据，按自定义条件筛选与对比。
2. **商业机会发现**　从全库分组、统计和条款证据出发，由用户自行发现和判断机会。
3. **联盟商业信号监测**　保留历次观察，支持按用户设置的规则查询变化、重复检查和追溯证据。信号价值由用户判断。

[本地候选软件 0.2.0rc1](docs/quickstart.md) 采用 MIT 许可，暂未发布。[开发计划 v0.3](docs/development-plan.md) 第 35 步复核针对原候选包。后续源码修复和已知问题见[验收日志](docs/progress-v03.md)，当前源码使用 [Schema 4](docs/schema-4.md) 和修订计算规则 5。首次写入旧库或显式升级会先备份，再重新核对归属及修订。发布前需重建和验证候选包。第 21 步真人对照仍未验证，不阻塞开发。
