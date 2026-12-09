# evidence-graph：医疗影像研究证据溯源图谱

只读、可再生、带来源锚点的证据索引。把平台里已经存在的科研溯源记录连成图，回答审计问题：

- 某条科研结果由哪个模型包 / checkpoint / 数据清单产生？
- 某个模型包或训练 run 变更后，哪些评测与结论受影响？
- 某条边界策略条款约束了哪些服务端点？
- 某条结论（claim）引用了哪些证据文件，文件是否仍在？

**这不是医学知识图谱，也不产生任何诊断、风险、良恶性或患者关系。** 图谱不摄入患者、账号、医院标识，也不建临床分析/报告节点；临床侧接入需要先解决授权与 PII 映射，本轮不做。

## 数据来源

全部来自仓库中已有的文件，不下载、不访问网络、不连接数据库：

| 来源 | 产生的节点 |
| --- | --- |
| `.data/evidence-graph/research-results.json`（`ResearchResult` DTO 导出，可选） | `ResearchResult`、`ResearchArtifact`、被引用的 `ModelBundle` |
| `segmentation-service/var/coursework/*/best_model/manifest.json` | `ModelBundle`、`TrainingRun`、`DatasetSplit` |
| `.data/moe-unet/runs/busbra-controlled-v1/**` 冻结汇总 | `TrainingRun`、`Evaluation`、`DatasetSplit` |
| `segmentation-service/var/coursework/{curation,validation-selection,results}` | `DatasetSplit`、`Evaluation` |
| `BUSBRA/bus_data.csv` | 聚合 `DatasetSplit`（只计总数，不建逐 Case 节点） |
| `research/moe-unet/report/claims.md` | `Claim`、`EvidenceFile` |
| `research/moe-unet/report/course-report-zh.md` | `Paper` |
| `docs/hospital-ai-boundary-policy.md`、`segmentation-service/API.md` | `PolicyRule`、`ServiceEndpoint` |

## 安装与运行

模块只用标准库，无运行时依赖；测试用仓库已有的 `segmentation-service/.venv`：

```bash
cd research/evidence-graph
P=../../segmentation-service/.venv/bin/python

$P -m pytest tests -q                                  # 单元测试
$P -m ruff check --config pyproject.toml .             # 静态检查
$P -m evidence_graph.cli build                         # 重建 snapshot/
$P -m evidence_graph.cli stats
$P -m evidence_graph.cli trace claim:C6
$P -m evidence_graph.cli impact --run E3-seed42
$P -m evidence_graph.cli policy-coverage 2.4
$P -m evidence_graph.cli eval --write eval/results.md   # 金标评测
```

`build` 会校验每个节点/边的来源：文件必须存在、SHA-256 必须匹配、`line:`/`row:`/`pointer:` 锚点必须落在文件内。任何一条不满足就构建失败，不会静默产出无出处的图谱。

## 查询语义

| 命令 | 语义 |
| --- | --- |
| `find <关键词>` | 倒排关键词检索，按节点类型权重与命中数排序 |
| `filter --type T --attr k=v` | 类型 + 属性合取过滤 |
| `neighbors <id> --depth n --edges A,B` | 受限 BFS，边白名单与深度显式 |
| `path <a> <b> --edges A,B` | 边白名单最短路径；不可达时报错 |
| `trace <result|claim>` | 沿 `SUPPORTED_BY` 等溯源边向前展开 |
| `impact --bundle/--run/--manifest` | 双向可达性，`incoming` 表示“依赖该节点”，`outgoing` 表示“该节点依赖” |
| `policy-coverage <section>` | 某策略条款直接约束的节点 |

`impact` 不会穿过共享的数据划分，因此不会把同一测试集上的不同 run 误判为互相影响。

## 运行时接入（未实现）

真实运行数据尚未接入：本地没有 `research_results` 导出，也没有可查的 MySQL。`evidence_graph/importers/research_results.py` 定义了与 `metric-service/src/main/kotlin/research/ResearchResultDto.kt` 对齐的 JSON 输入契约，测试夹具逐字段覆盖；导出文件缺失时构建仍成功，`stats` 显示 `runtime_records=0`。

未来接入方式是从数据库做只读导出（脱去 `ownerId`/`hospitalId`/`patientId`）→ 写入 `.data/evidence-graph/research-results.json` → 重建索引。本轮不改服务代码。

## 证据现状

- BUSI 模型包与评测证据在本地，可完整建图。
- MoE 的 12 个 checkpoint、3444 份逐图 NPZ 与 E3 bundle manifest 已随删除的工作树丢失；图谱只索引仍然存在的汇总、图件与机制表，`stats` 的 `moe_evidence_status` 会如实标注哪些产物缺失。

## 边界

- 图谱是派生索引，不是事实源：结论以 `claims.md` 为准，接口以 `API.md` 为准，边界以 `docs/hospital-ai-boundary-policy.md` 为准。
- 不摄入身份字段；`ResearchResult` 中的 `ownerId`/`hospitalId`/`patientId` 出现即构建失败。
- 禁止诊断、风险、良恶性、治疗与患者关系，枚举层面不可表达。
- 不用于临床决策，不构成有效性或合规证明。
