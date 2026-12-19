# AffiliateRadar

**Find affiliate programs. Compare their terms. Discover business opportunities before building a product.**

AffiliateRadar is an early-stage open-source research project for independent developers, niche-site publishers, creators and affiliate marketers. Its purpose is to turn fragmented affiliate-program information into structured, verifiable research inputs, so users can explore monetization opportunities rather than build a product first and look for revenue later.

## What it aims to do

- Discover programs across supported affiliate networks and merchants' official program pages.
- Normalize and deduplicate program records across sources.
- Filter by category, market, commission model, payout, recurring commission, cookie duration and promotional restrictions, where those fields are available.
- Compare programs and export research results to CSV or JSON.
- Preserve source links, observation dates and missing-field indicators so results can be independently verified.
- Eventually identify program changes and candidate monetizable niches, with evidence and reproducible screening criteria.

A program's existence or high advertised commission does not establish demand, conversion, profitability or approval eligibility. AffiliateRadar is a research tool, not a revenue guarantee.

## Project status

中文规划文档 · [需求规格](docs/requirements.md) · [产品文档](docs/product.md) · [测试计划](docs/test-plan.md) · [测试用例](docs/test-cases.md)

**Pre-development / feasibility research.** No collector, CLI, database, integration or hosted service is currently released. The following roadmap is planned, not implemented.

| Phase | Scope |
| --- | --- |
| 0 — Feasibility | Review alternatives, audit source access and data-use permissions, test real sample records and research usefulness. |
| 1 — Local CLI | Import permitted data, normalize records, search/filter/compare, export and document provenance. Add source adapters only after validation. |
| 2 — Research | Group related programs, support transparent opportunity screening and link to demand and competition evidence. |
| 3 — Monitoring | Track newly observed programs and changes in commission or terms, using permitted data sources. |
| Later | Consider a machine-readable API or MCP interface for local research if justified by real usage. |

Proposed architecture: Python, a lightweight CLI, SQLite for local storage, pluggable source adapters, and deterministic processing. AI-assisted research may be optional; basic data processing should not require an LLM or paid service.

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

The project is intended to be open source. A formal license will be selected and added before the first software release; no license grant is implied by this README.

---

### 中文简介

AffiliateRadar（联盟商机雷达）旨在通过合规的联盟项目数据采集、标准化、筛选及对比，帮助独立开发者和内容创作者反向寻找具有变现可能的细分市场。现阶段先验证数据来源和研究价值，再开发 CLI；不把佣金高低等同于实际盈利能力。开源仓库仅维护通用工具、公开文档和允许分发的示例，不包含私有研究、商业机会清单或生产数据库。
