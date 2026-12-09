# 人工智能基础大作业：主题补强、证据溯源图谱与最终报告

## 目标

按已确认的课程要求（主题含知识图谱/搜索策略等，且「不能纯机器学习或深度学习算法，必须与其它主题结合」，内容须写清做什么、用什么技术怎么做、测试过程、运行结果与分析，须有封皮与目录，且必须与医疗相关），把现有 UNet/MoE 分割研究扩展为「医疗影像分割 + 证据溯源图谱与检索 + 医疗系统链路」的完整大作业，并产出可直接提交的 DOCX 报告。

图谱锚点按评审意见调整：主干改为平台自己的溯源链（结果→证据工件→模型包→训练 run→数据划分→评测→边界策略），不再编码一遍 `claims.md`/SPEC 的论文式图谱。范围已确认为**仅科研链路**：不建临床分析/报告节点，临床侧只写成报告里的「后续接入」一节。这样模块同时满足：

- 课程要求：知识图谱 + 多跳检索/搜索策略 + 医疗相关 + 与深度学习结合。
- 产品价值：为 `research_results` 提供跨记录审计索引（某结果由哪个 bundle/checkpoint/数据清单产生、某 bundle 变更影响哪些结果与评测、某策略条款约束哪些产物），是真实审计会问的问题，且不新增事实源。

优先级：权重仍未列入 P0。BUSI 权重与评测证据在本地；MoE 的 12 个 checkpoint 与 6.39 GB 逐图 NPZ 已丢失，但汇总、图件与机制表完整。重训只能得到新权重并撞坏已冻结哈希。P0 是主题补强 + 报告交付；P1 是证据备份；P2 才是可选重训。

## 涉及模块与 SPEC

- 新增：`research/evidence-graph`（模块 SPEC：医疗影像证据溯源图谱与检索）。
- 修改：`unet-training`（`segmentation-service/app/training/SPEC.md`，追加证据现状，不改实验结论）。
- 修改：`moe-unet-research`（`research/moe-unet/SPEC.md`、报告 `README.md`/`claims.md`，追加图谱模块与工件现状）。
- 报告：`research/moe-unet/report/course-report-zh.md` 扩展为课程大作业正文。
- 不改动：`segmentation-service`、`metric-service`、`frontend`、共享 DTO、数据库 schema 与任何生产契约。

## 范围外

- 不重训 MoE、不恢复丢失的 checkpoint/NPZ、不改写封存实验数值与哈希。
- 不连接生产 MySQL、不改 Kotlin/React、不新增服务端点、不把图谱接入运行时查询路径（只交付只读索引与 importer 契约）。
- 不做前端联调截图、不做答辩 PPT、不接 LLM/RAG 在线生成。
- 不摄入患者/账号/医院标识，不摄入临床报告正文；`analysis_results`、`reports`、`medical_images` 本轮不建节点（临床侧只写「后续接入」）。
- 不做诊断、风险或良恶性关系。
- 不解决统计学缺口（BUSI 多种子、患者级独立、外部验证）。

## 探索结论

**已验证**

- 课程要求只给主题范围与内容要求，无评分表、字数、页数、答辩要求（用户提供截图；仓库内无课程要求文档）。
- 现有报告 `research/moe-unet/report/course-report-zh.md`（522 行）为纯分割研究，无封皮、目录、系统实现与测试过程章节；`report/build/build-report-zh.docx` 已生成但同样缺封皮目录。
- 研究侧自述缺口：`.data/moe-unet/.../evaluation-raw-bfs-v1/report/analysis-zh.md:117` 与 `training-summary.md:52` 记录「知识图谱/检索模块与最终课程演示尚未实现」；`research/moe-unet/experiment-protocol.md:86` 把知识图谱定为隔离课程模块。
- 平台已有结构化溯源字段：`ResearchResult.model` 含 `architectureId`、`experiment`、`seed`、`checkpointEpoch`、`checkpointSha256`、`trainingSourceSha256`、`trainingManifestSha256`、`bundleManifestSha256`、`device`、`dtype`、`minRegionPixels`；`ResearchArtifact` 含 `sha256`/`bytes`/`rasterSha256`；`ResearchResults.payload` 为 LONGTEXT JSON，同表另有 `ownerId`/`hospitalId`（属身份信息，图谱不得摄入）；`ResearchAssociationEvents` 记录患者绑定变更（本轮不摄入）。
- BUSI 权重完整（`var/coursework/{plain,augmented}/best_model/`，manifest + 30 MB 权重）；`read_bundle_manifest` 只要求 `training` 字典非空，不要求其 `manifest_path` 存在，权重可加载。
- MoE checkpoint 全仓库不存在；`.data/moe-unet` 仅 14 MB 汇总，报告引用的 3444 NPZ、`post-evaluation-audit/` 与 E3 bundle manifest 均已丢失。
- BUS-BRA 原始数据完整：`BUSBRA/` 1875 图 + 1875 mask + `bus_data.csv`（Case/Pathology/BIRADS/Device/Side/BBOX）与官方 5/10-fold CSV；`.data/moe-unet/prepared-busbra/preparation-summary.json` 记录 1307/281/287 划分与清单 SHA。
- 冻结证据可用：`summary.json`、`summary.csv`、`training-validation-summary.json`、`suite.json`、机制干预 tables、`report/figures/*`、`claims.md` C1–C22、BUSI `validation-selection.json`/`curation.json`/`results/summary.json`、`docs/hospital-ai-boundary-policy.md`。
- 工具链仅 pandoc（无 LaTeX/weasyprint/soffice），只能出 DOCX/HTML，目录需脚本生成。
- 本地无 `research_results` 导出，也无运行中的 MySQL；运行时节点只能用契约 + 夹具验证。

**未验证假设**

- 老师接受「深度学习 + 溯源知识图谱 + 医疗系统链路」作为结合方式（按主题清单推断成立）。
- 课程不要求页码/指定模板；当前只能保证 DOCX + 标题级目录。
- BUSI 权重在训练清单路径失效后仍可通过服务端完整加载与推理（需冒烟验证，见步骤 12）。

**已排除方向**

- 以训练汇总/claims/文献为中心的论文式图谱：与文档重复、无产品消费者，评审已否决。
- 加入临床报告/分析节点：涉及患者姓名与报告正文，收益低于 PII 风险，评审已排除。
- 重训 MoE 补权重：无法恢复原 NPZ 与冻结哈希，报告需改写，收益低。
- 纯搜索算法（A*/超参搜索）作第二主题：与分割后处理重合，弱化「知识图谱」主题项。
- 在线 LLM/RAG 生成：需 API key，且与「LLM 不得替代或补造分析」硬边界冲突。
- 前端/整栈演示：用户已选择只交报告；默认开关关闭且浏览器验收未完成。

## 方案设计

### 1. 新增隔离模块 `research/evidence-graph`（P0）

定位：只读、可再生、带来源锚点的证据溯源索引。纯标准库实现（json/csv/sqlite3 无需外部依赖），不 import 生产代码，不连数据库。

```
research/evidence-graph/
├── README.md                 # 运行方式、产品用途（审计查询）、能力边界
├── SPEC.md                   # schema、PII 与医疗禁用关系、importer 契约
├── pyproject.toml            # 仅 pytest/ruff 配置，无运行依赖
├── evidence_graph/
│   ├── schema.py             # NodeType/RelationType 枚举 + 属性白名单 + 禁用关系校验
│   ├── provenance.py         # SourceRef(file, anchor, sha256) 与锚点校验
│   ├── graph.py              # 节点/边、确定性序列化、索引
│   ├── build.py              # 编排 importer，输出快照与统计
│   ├── search.py             # find/filter/neighbors/path/trace/impact/policy-coverage
│   ├── eval.py               # 金标审计问答评测
│   ├── cli.py                # build|stats|find|filter|neighbors|path|trace|impact|export
│   └── importers/
│       ├── research_results.py   # ResearchResult DTO 导出 → 运行时节点（身份字段拒收）
│       ├── model_bundles.py      # BUSI manifest → ModelBundle 与 TrainingRun 链接
│       ├── moe_evidence.py       # summary/training/mechanism → Run/Evaluation + 证据状态
│       ├── busi_evidence.py      # curation/validation-selection/results summary
│       ├── claims.py             # claims.md → Claim 注释节点（仅 ID+锚点+短摘要）
│       ├── policy.py             # 边界政策章节 → PolicyRule（仅章节 ID+标题+约束条目）
│       └── references.py         # 报告参考文献 → Paper（题名/DOI/年份）
├── eval/questions.json       # 20 条金标问题（审计类 12 + 指标/证据类 8）
├── eval/results.md           # 实测输出（命令 + 数值）
├── snapshot/graph-public.json
├── snapshot/source-digests.json
└── tests/{fixtures,test_schema.py,test_build.py,test_search.py,test_provenance.py,test_eval.py}
```

图谱 schema（仅科研链路）：

- 主干节点：`ResearchResult`、`ResearchArtifact`、`ModelBundle`、`TrainingRun`、`DatasetSplit`、`Evaluation`、`PolicyRule`、`ServiceEndpoint`。
- 注释节点：`Claim`（`claim_id` + 一句机器摘要 ≤120 字 + 原文锚点）、`Paper`（题名/DOI/年）。
- 边：`PRODUCED_BY`、`HAS_ARTIFACT`、`DERIVED_FROM`、`BUILT_FROM`、`TRAINED_ON`、`EVALUATED_ON`、`HAS_EVALUATION`、`CONSTRAINS`、`SUPPORTED_BY`、`CITES`、`EXPOSED_BY`。
- 属性白名单：每个节点类型允许的字段写进 `schema.py`，白名单外字段直接构建失败。`ResearchResult` 只允许 `result_id`、`created_at`、`quality_status`、`image_width/height`、`source_image_sha256`；**禁止** `ownerId`、`hospitalId`、`patientId`、患者姓名、上传者信息。
- 禁用关系硬编码并被测试断言：`DIAGNOSIS`、`RISK`、`MALIGNANCY`、`TREATMENT`、`PATIENT_HAS`；病理/BIRADS 只作为 `DatasetSplit` 的聚合计数存在，不挂到 `Model` 或 `ResearchResult`。
- 不建 `analysis_results`/`reports`/`medical_images` 节点；报告第 6 章写明临床侧接入需要先解决授权与 PII 映射，本轮不做。
- 每个节点/边必须有 `SourceRef`：仓库相对路径 + 锚点（`line:N`/`row:N`/JSON pointer）+ 文件 SHA256；缺失即构建失败。图谱是派生索引，正文事实仍归 `claims.md`/SPEC/API 文档。
- 逐 Case 节点不入库；如需本地核对，导出到 `.data/evidence-graph/`（Git 忽略）并标注为临时产物。

检索（同时满足课程「搜索策略实践」）：

- `trace <result-id|claim-id>`：沿主干走溯源链，输出每一跳的文件与哈希。
- `impact --bundle <sha>` / `--run E3-seed42` / `--manifest <sha>`：反向多跳，列出受影响的 results、evaluations、claims。
- `policy-coverage --rule <id>`：策略条款约束到的 bundle/endpoint/节点。
- `find`（关键词/别名倒排）、`filter`（类型+属性）、`neighbors --depth n --edges ...`（受限 BFS）、`path`（边白名单最短路径）、`export --format json|mermaid`。
- 排序参数、BFS 深度与边白名单显式化并被测试固定；无结果或无路径时返回非零退出码并说明原因。

运行时 importer 契约（产品价值落点）：

- 输入为 `ResearchResult` JSON 数组（与 `metric-service/src/main/kotlin/research/ResearchResultDto.kt` 字段一致），默认路径 `.data/evidence-graph/research-results.json`；缺失时构建成功但 `stats` 明示 `runtime_records=0`。
- 测试用夹具逐字段对照 DTO；契约漂移时测试失败，提醒同步。
- README 说明未来接入方式（DB 只读导出→JSON→重建索引），本轮不改服务代码。

评测（`eval/results.md`）：

- 20 条金标问题，答案以节点 ID + 证据锚点表示；指标固定：答案命中率 top-k、引用有效率（文件/锚点存在且 SHA 匹配）、关键词/1-hop/2-hop 三策略命中率与中位耗时。
- 另加两项硬校验：PII 扫描（快照中不得出现 owner/hospital/patient 字段值）、禁用关系扫描。

测试与门禁：

- schema 白名单与禁用关系、provenance 缺失失败、确定性构建（两次构建字节一致）、检索排序/深度/边白名单/无解、impact 反向遍历、importer 契约、评测夹具。
- `ruff check research/evidence-graph` 通过；不进入 `.github/scripts/check_python_training_tests.py` 的训练门禁。

### 2. 报告改造：封皮 + 目录 + 结构重组（P0）

正文仍只保留 `course-report-zh.md` 一份，按课程要求重排：

1. 选题与目标（做什么、与医疗的关系、课程主题对应表：CV/DL + 知识图谱 + 搜索策略 + 医疗信息系统）
2. 相关工作
3. 数据与实验协议（BUS-BRA、BUSI、许可与划分）
4. 方法（U-Net/MoE、BFS 后处理、溯源图谱 schema 与检索）
5. 系统实现（FastAPI 分割服务、模型包契约、Kotlin 科研结果记录、React 科研页、图谱 CLI；细节指向 `docs/` 与 `API.md`）
6. 证据溯源图谱与检索（新：主干 schema、审计查询示例、评测结果、importer 契约、临床侧未接入的原因与前置条件）
7. 测试过程（pytest 套件与门禁、封存评测协议、图谱评测流程、实际命令与结果）
8. 运行结果与分析（BUSI、BUS-BRA、图谱三部分；现有数值不变）
9. 局限与医疗边界
10. 复现与证据索引
附录 A claim–evidence 矩阵；B 图件来源；C E2 机制干预完整表；D 图谱 schema 与示例查询

配套：

- 新增 `report/cover-zh.md`（课程名、题目、姓名、学号、专业、指导教师、日期；`<<...>>` 占位）。
- 新增 `report/build_docx.py`（标准库）：拼接封皮 + 目录 + 正文，目录由标题生成、无页码，插入分页，调用 pandoc 出 DOCX；`--check` 校验占位符、图片路径与产物。
- 更新 `report/README.md`（构建命令、DOCX 不入 Git）、`report/claims.md`（新增 C23–C30，必须带证据与限制）。
- 更新 `research/moe-unet/SPEC.md` 与 `training-summary.md` 的「尚未完成」表述，指向新模块。

### 3. 证据备份与工件现状（P1）

- 新增 `scripts/backup-coursework-artifacts.sh`：接收目标目录参数，复制 `segmentation-service/var/coursework`、`.data/moe-unet`、可选 `--with-busbra`，生成 `SHA256SUMS` 与文件计数清单；目标已存在则拒绝覆盖。
- 新增 `research/moe-unet/report/artifact-status.md`：现存证据、已丢失证据（12 checkpoint、3444 NPZ、post-evaluation-audit、E3 bundle manifest）及其对复现的影响；不写个人绝对路径。
- 实施时执行一次备份到仓库外目录（目标路径需确认）。

### 4. 可选增强（P2，默认不做）

- BUSI 模型包冒烟：`load_bundle` + 单图推理，确认权重可用。
- 若需现场演示 MoE：重训 E3 seed42 并标注为「复现 run」，不改冻结数值。

## 步骤

- [ ] 0. 按仓库文档协议镜像本计划到 `docs/plans/2026-12-08-coursework-completion.md`，实施时同步勾选。
- [ ] 1. 创建 `research/evidence-graph` 骨架（README/SPEC/pyproject/包与测试空壳；验收：pytest 可收集）。
- [ ] 2. 实现 `schema.py`/`provenance.py`/`graph.py`：枚举、属性白名单、PII 与禁用关系断言、确定性序列化（验收：test_schema、test_provenance 通过）。
- [ ] 3. 实现 `research_results.py` importer 与 DTO 夹具：逐字段对照 `ResearchResultDto.kt`，身份字段拒收；缺文件时 `runtime_records=0`（验收：契约测试通过）。
- [ ] 4. 实现其余 6 个 importer 与 `build.py`，生成 `graph-public.json` + `source-digests.json`（验收：stats 与已知事实一致——1875 图、1064 Case、287 test 图、C1–C22 入图、BUSI bundle 可解析）。
- [ ] 5. 实现 `search.py` 与 CLI：trace/impact/policy-coverage/find/filter/neighbors/path/stats/export（验收：test_search 覆盖排序、深度、白名单、无解、反向遍历）。
- [ ] 6. 编写 20 条金标问题与 `eval.py`，生成 `eval/results.md`（验收：引用有效性与 PII/禁用关系扫描全部通过）。
- [ ] 7. 运行 `ruff check research/evidence-graph` 与完整 pytest，记录命令与结果（验收：全绿、无跳过）。
- [ ] 8. 重组报告为 10 章 + 4 附录，补齐系统实现、图谱、测试过程三章；数值与 `claims.md` 一致（验收：`make_tables.py --check` 通过，章节/图号/交叉引用连续）。
- [ ] 9. 新增 `cover-zh.md` 与 `build_docx.py`，生成含封皮目录的 DOCX（验收：DOCX 可打开、目录齐全、无残留占位符）。
- [ ] 10. 追加 `claims.md` C23–C30 与 `artifact-status.md`，更新 `report/README.md`、`research/moe-unet/SPEC.md`、`training-summary.md`（验收：报告不再声称知识图谱未实现；证据现状与实测一致）。
- [ ] 11. 新增并运行备份脚本（目标目录经确认），抽查 3 个文件校验（验收：清单可校验、计数一致）。
- [ ] 12. （P2，可选）BUSI 模型包冒烟加载 + 单图推理，记录设备与输出摘要。
- [ ] 13. 最终核对：`git status` 仅含预期文件；未提交数据/权重/生成物；报告无表外结论。

## 验证

```bash
# 图谱模块
cd research/evidence-graph
../../segmentation-service/.venv/bin/python -m pytest tests -q
../../segmentation-service/.venv/bin/python -m ruff check --config pyproject.toml .
../../segmentation-service/.venv/bin/python -m evidence_graph.cli build --repo-root ../..
../../segmentation-service/.venv/bin/python -m evidence_graph.cli stats
../../segmentation-service/.venv/bin/python -m evidence_graph.cli trace C6
../../segmentation-service/.venv/bin/python -m evidence_graph.cli impact --bundle 797e2c26120063d9e5549b66def7bd139c6f14f9e38739e1df88928c337de75c
../../segmentation-service/.venv/bin/python -m evidence_graph.cli eval --questions eval/questions.json

# 报告
python research/moe-unet/report/make_tables.py --check
python research/moe-unet/report/build_docx.py --check
pandoc research/moe-unet/report/build/course-report-zh.docx -t plain | head -40

# 证据备份
scripts/backup-coursework-artifacts.sh ~/Backups/med-collab-coursework-2026-12-08
shasum -a 256 -c ~/Backups/med-collab-coursework-2026-12-08/SHA256SUMS | tail -5
```

验收标准：

- 报告能回答「做什么、用什么技术怎么做、测试过程、运行结果与分析」，非深度学习部分独立成章并有实测结果。
- 图谱每条事实可追溯到文件 + 锚点 + SHA；快照无身份字段；无诊断/风险关系；逐 Case 标签与临床记录均不入库。
- `trace`/`impact`/`policy-coverage` 能给出可核对的审计答案；importer 契约与 `ResearchResultDto` 一致。
- DOCX 含封皮与目录、图片齐全、无占位符；备份清单可校验，丢失证据如实记录。

## SPEC 变更提议

- 新建 `evidence-graph` SPEC：主干 schema、属性白名单与 PII 禁用字段、医疗禁用关系、importer 契约、检索与评测口径、临床侧范围外声明；状态 draft。
- `unet-training` SPEC：追加「证据现状」小节（BUSI 权重存续；MoE checkpoint/NPZ/bundle manifest 丢失；报告数值来自冻结汇总）。
- `moe-unet-research` SPEC：把「知识图谱为隔离模块」改为指向 `research/evidence-graph`，并声明不进入训练输入、不产生诊断关系。

## 待合入 SPEC

- 图谱主干节点/边与属性白名单、PII 字段拒绝清单。
- `ResearchResult` 导出 → 图谱 importer 的字段映射与契约测试方式。
- 审计查询语义（trace/impact/policy-coverage）与评测口径。
- 报告构建、封皮/目录生成与 DOCX 不入 Git 约定。
- 课程交付边界：本轮不含 PPT、前端演示、在线 LLM、临床侧节点与运行时接入。
