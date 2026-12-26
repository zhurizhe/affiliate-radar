# Schema 4 · 采集记录与旧库迁移

2026-12-23 设计，2026-12-26 更新至源码计算规则 5。本文定义 SQLite 存储，用户可见行为见[契约 2](contract-v2.md)，验收见 [AC-42 至 AC-48](test-cases.md)。Schema 4 只改变库内存储版本，软件版本、契约 2 的事件 ID、规则指纹和状态文件格式保持原样。

### 计算规则 5 的兼容行为

- 存储仍为 Schema 4。一个采集批次可以跨多个时点，每份正文可以有多种采集记录。列表和详情都在批次范围内，不能证明每个时点都收到两种记录。仅有一种可行归属的关联可独立恢复。所有候选都证实的同一字段事实与直接证据共同参与冲突判定。
- 老版本已升级到 Schema 4 的库也会复核先前按批次范围强行恢复的跨种类关系及不在候选内的补证。只读查询在内存核对。首次升级、导入或检查先备份，再在事务中更新关系及修订。已有直接采集关系保留。重放只接受原关系或该批次、正文和时点冻结的候选，缺行不作排除证据。
- 在 schema_meta 中记录采集关系、待核项和修订的行数。可重算的有效修订丢失时，先备份并按当前事实追加历史修订，保留原游标顺序。采集关系缺失或历史版本无法还原时拒绝升级与写入，应从匹配的数据库和检查状态备份恢复。行数核对用于发现缺行，无法检测所有等量替换。

## 1. 为什么必须保留提交关系

举例：T1 佣金 20%。T2 有正文 S（金额空）和 R（金额 30%）。先由两个只采分类的批次分别提交 S 列表与 R 详情、R 列表与 S 详情。最后一个批次 X 只在详情采佣金。把 X 提交的列表和详情对调，甲的详情是 R，应为 +10，乙的详情是 S，应为未知。

旧写入器 a8eb017 保存了“X 见过 S 和 R”和“两份正文各有两种扩展”。两库七张表的逻辑行除写入时钟外完全一致，连旧事件日志都不能区分这两次采集。详见[测试输入](../tests/schema4_cases.py)。这样的旧库只能说明归属待核。导入原始记录才有新信息。

## 2. 事实、键和约束

| 结构 | 职责 |
| --- | --- |
| plans、observations | 沿用身份约束和 (id, observed_at, body) 主键。保留原正文的确切字节 |
| observation_evidence | 每份扩展单列，完整行无扩展也显式存规范 `{}`。扩展键与正文键共同标识证据 |
| collection_batches、batch_observations | 前者保留成功批次原始声明，后者保留与正文的关联，供范围统计和旧数据核对。不能由这两表直接推导字段覆盖 |
| observation_occurrences | 唯一供计算使用的已确认采集关系。每行指向一个确定版本，附实际种类、字段快照和依据 |
| attribution_reviews | 复用既有主键 (batch_id,id,observed_at,body)。保存冻结的候选证据、原因。可确定的共同字段事实从候选计算，不造一条已确认关系 |
| signal_revisions、schema_meta | 保留修订日志和元数据。存储版本由 user_version 管理，计算规则使用独立 revision_rule 标记 |

对已有表的增量 DDL 如下。先建立旧表及约束，含 observation_evidence 的四列主键、batch_observations 的四列主键。每条写连接在事务前启用外键。以下 SQL 用于设计验证，不能单独作为升级脚本执行。

```sql
CREATE TABLE observation_occurrences (
    id TEXT NOT NULL,
    observed_at TEXT NOT NULL,
    body TEXT NOT NULL,
    evidence TEXT NOT NULL,
    batch_id TEXT REFERENCES collection_batches(batch_id),
    kind TEXT NOT NULL CHECK (kind IN ('full','list','detail')),
    field_coverage TEXT NOT NULL,
    origin TEXT NOT NULL CHECK (origin IN ('direct','recovered','replayed')),
    CHECK (batch_id IS NOT NULL OR kind = 'full'),
    FOREIGN KEY (id,observed_at,body,evidence)
        REFERENCES observation_evidence(id,observed_at,body,evidence),
    FOREIGN KEY (batch_id,id,observed_at,body)
        REFERENCES batch_observations(batch_id,id,observed_at,body)
);
CREATE UNIQUE INDEX occurrence_with_batch
    ON observation_occurrences(id,observed_at,body,evidence,kind,batch_id)
    WHERE batch_id IS NOT NULL;
CREATE UNIQUE INDEX occurrence_without_batch
    ON observation_occurrences(id,observed_at,body,evidence,kind)
    WHERE batch_id IS NULL;
CREATE INDEX occurrence_by_batch ON observation_occurrences(batch_id,id,observed_at);
```

- SQLite 的 NULL 不能靠普通复合 UNIQUE 去重，分开约束有批次和无批次关系。禁止用虚构批次占位。逻辑键不含 origin、字段清单或插入顺序。一个批次可包含同计划同刻的多条证据，不假设每种类最多一条。
- `field_coverage` 为规范 JSON 字符串数组。写入时从该批次和该种类的声明提取，排序去重。字段名必须属于现有白名单。full 取契约 1 的 FIELDS 和显式声明的 program_status，商家身份始终可读。声明中的 merchant 可保留，但不得送进状态盒比较。列表或详情即使字段数组为空仍保留原种类。校验种类与扩展一致、来源与实际 ID 相符，禁止按金额是否为空反推覆盖。
- direct 表示本版直接收到的关系，recovered 表示旧库能够证明的关系，replayed 表示从重交原始记录补回的关系。反复提交已确认关系保留原 origin。相同批次 ID 的元数据必须规范等价，同一键不同覆盖拒绝整批，不能用忽略约束错误来实现去重。
- 完整行、状态扩展和列表共享正文时，各自挂自己的批次。无批次的完整行和有批次的完整行可共用证据并分别列出关系。无批次写入不产生批次统计。提交顺序不能改变最终事实。
- `attribution_reviews.candidates` 沿用规范 JSON 数组，元素为该正文的规范证据字符串，允许空数组并注明 no_matching_evidence。多份正文参与的同一疑点按批次、计划和时点共同求解。歧义沿用 ambiguous_legacy_attribution。保留已冻结的候选上界，不将新增批次或新版本加入旧集合。已确认与未决关系可以在同一批次共存。

## 3. 写入、判定与补证

1. 全批验证后，在同一写事务内依次写批次、正文、扩展、批次与正文关联、采集关系。空目录成功时保留批次和范围，关系为零。普通 import 仍拒绝空数组。inserted 和 duplicates 继续只统计正文。
2. 以 (计划, UTC 时点) 读取全部正文。按关系和字段筛选证据，先合成同刻状态和值，再依次比较相邻可用时点。证据出处按稳定键去重。没有证明的关系不能进入版本的 batches。只读旧库通过同一解析器生成内存关系和待核项。history、events、signals、check 与 export-signals 共享这套判定。旧 search 的整行快照不变。
3. 关联无法确定时，只有所有可行候选都支持同一覆盖、状态和值，才采信共同事实。若有独立的确定值，仅可能属于另一版本的候选不得改变它。没有确定事实且字段有待核可能，按[契约 2](contract-v2.md)标记、断开比较，不能利用未知时期前后的差额生成事件。未覆盖时才允许直连。未决字段和真实字段冲突分开。
4. 使用已有 `import FILE --batch META` 重放。批次 ID、元数据、正文、扩展和种类须与冻结的候选匹配，才可证明对应旧关系。只补本次实际提交的正向证据，不从缺行推断其他关系不存在。不同批次保留为新事实，同批元数据冲突整批失败。补证可确定的字段退出待核，仍有其他疑点的关系继续保留。重放完整 X 后，两组旧库分别恢复自己的结果。
5. 只追加有效内容变化引起的修订或撤回。保持旧 event_id、seq、revision 和 recorded_at。仅增加内部关系或改变 origin 不重编号。撤回保留改变结论的观察引用。补回旧时点沿用历史修订分类。只读派生行不得复用不相符的持久序号。重放后已确认的关系、修订号、待核项和日志稳定。

## 4. 旧库判定

| 来源 | 处理 |
| --- | --- |
| 0 | 先按原规范验证 plans、observations。无批次按完整行恢复，扩展缺省为空。为所有有观察的计划生成历史修订 |
| 2 | 核对证据、批次和正文关联，补修订表。首次迁移即持久化可确定关系 |
| 3，无归属表 | 对迁移前的所有关联共同求解。每一批次与正文的关系只证明至少一次提交。保留所有不能证明的候选 |
| 3，单归属或多归属 | 核对主键布局、已存证据、批次、来源、种类、ID 和旧 reviews。保留可信的已知关系。旧算法可能把同一批次的多个种类推给同一共享正文。若与可行候选无法区分且无独立提交依据，保留旧记录供审计，将可疑关系退回待核，不把旧推测视作直接证据 |
| 4 | 检查表、索引、关系和计算版本。已完整时直接返回 upgraded=false，不建备份。不兼容或损坏的结构安全拒绝，不用旧表重猜。可修复的缺失修订须先备份再补齐 |
| 其他版本或非本项目库 | 拒绝迁移，不修改，不覆盖已有备份 |

**恢复的依据。** 先冻结所有旧正文、扩展、已知归属及批次范围，再接纳本次输入。按批次、计划、时点列出每条旧正文关联可能对应的种类和版本，排除种类和实际 ID 不符者。若某关联只有一个可行版本，恢复该关系。若同一正文可对应 list 和 detail，不能因为每种恰好一版就自动确认两条。某批次覆盖清单中的 ID 仅证明请求或覆盖范围，不证明在每份正文上都提交了相应种类。不要用观察先后、旧修订结论、数值是否好看来决定归属。

- 完整行无分种类覆盖时，用旧批次与正文的直接关联恢复完整覆盖。只有列表扩展则补空扩展。若另有多个完整行状态版本，不能把批次分配到每个版本。旧批次能唯一支持的版本须在追加新版本之前绑定。无批次旧标准行保留完整语义。只有列表或详情关联时不凭空补一条完整行。
- 旧表若已经把可能的归属持久化，先保留原备份。若同一批次在多份正文存在同种类候选，并且一份已单独证明该种类，另一份在旧多归属表同时绑定了列表和详情且缺乏独立来源，后一份的跨种类关联须重审。不能仅凭旧 revision_rule 标识判定可信。原件可补证，缺失原件时必须允许“不确定”。
- 例 X 的空正文同时有 list 和 detail，另有一份只有 detail 的 30% 正文直接关联 X。Y 只对空正文的 detail 采分类。后者不能借用 X 的覆盖。30% 有独立证据，空正文的额外详情归属无法证明，不产生冲突。与第 1 节两种正文均有两种候选的情形分开验收。

## 5. 事务、恢复与查询快照

1. 只读命令不改文件。显式 upgrade 与首次写入共用迁移路径。新库先在临时文件创建后发布。旧库先取得写锁，校验结构和备份路径，以 SQLite 备份接口保存同一已提交版本。沿用显式路径、自动 `.vN.backup` 和 check 的备份命名，禁止覆盖。备份失败不得写库。
2. 在同一个 BEGIN IMMEDIATE 事务内建立结构、冻结并解析旧关联、持久化关系和疑点，再接纳本次导入。重算所有受影响计划及缺失修订，保留旧日志。旧 evidence_batches 仅作迁移输入，切换后不再用于计算。验证外键、旧正文、已解析关系和待核项均有出处，最后写计算标记及 `PRAGMA user_version=4` 并提交。不能用会隐式提交前序事务的脚本接口拆开迁移。
3. 任一环节失败回滚，原库保持原版本，已完成的备份可独立读取。恢复演练仅在临时副本进行，核对结构、正文、历史和重放。原库与匹配的检查状态成套保留。不可用已推进的状态驱动更早的备份，不自动重置游标或绕过库身份检查。
4. history、events、signals、export-signals 单次调用共用读事务。check 的 database 模式在同一读事务捕获成员、修订高水位、日志、覆盖和待核项。file 和 Klibon 模式在导入事务内捕获相同数据。后续规则评估和写报告只用已捕获值。报告落盘后才推进状态，pending 恢复不重新查询。

原已暂缓的旧状态升级后历史命中策略，以及失败检查与升级的先后顺序不在本次重构范围。该限制不豁免单个写事务的原子性。
