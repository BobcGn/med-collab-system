---
id: evidence-graph
type: module-design
status: draft
title: 医疗影像研究证据溯源图谱与检索
parent: med-collab-architecture
references: [hospital-ai-boundary, unet-training, moe-unet-research]
tags: [knowledge-graph, provenance, audit, coursework]
---

# 医疗影像研究证据溯源图谱与检索

## 职责与边界

本模块只拥有科研链路的只读证据索引、审计查询与检索评测。它不拥有临床分析、报告、患者业务或模型推理能力，也不改变任何生产契约。

- 事实归属不变：结论归 `claims.md`，接口归 `API.md`，医疗边界归 `hospital-ai-boundary`，训练事实归 `unet-training` 与 `moe-unet-research`。图谱是派生索引，可随时重建，不成为第二事实源。
- 不连生产数据库，不 import 生产代码，不新增服务端点。
- 不摄入身份字段（`ownerId`、`hospitalId`、`patientId`、患者姓名、上传者）；不建 `analysis_results`、`reports`、`medical_images` 节点。临床侧接入需要先解决授权与 PII 映射，本轮明确范围外。
- 医疗禁用关系在枚举层面不可表达：诊断、风险、良恶性、治疗、患者关系直接拒绝构建；病理/BIRADS 只作为数据集中文统计的聚合计数，不挂到模型或结果节点。

## 图模型

主干（每跳都有来源锚点）：

```
ResearchResult --PRODUCED_BY--> ModelBundle --BUILT_FROM--> TrainingRun
ResearchResult --HAS_ARTIFACT--> ResearchArtifact
TrainingRun --TRAINED_ON--> DatasetSplit
TrainingRun --HAS_EVALUATION--> Evaluation
TrainingRun --EVALUATED_ON--> DatasetSplit
PolicyRule --CONSTRAINS--> ServiceEndpoint
Claim --SUPPORTED_BY--> EvidenceFile
```

`Claim` 只保存 `claim_id`、≤120 字的单句摘要与 `claims.md` 行锚点；`Paper` 只保存题名/DOI/年份。长文论述不复制进图谱。

节点属性按类型白名单校验，白名单外字段直接失败；`line:`/`row:`/`pointer:` 锚点必须落在文件内且 SHA-256 匹配。因此每条事实都能被独立复核。

## 运行时 importer 契约

输入为 `ResearchResult` JSON 数组，字段与 `metric-service/src/main/kotlin/research/ResearchResultDto.kt` 一致，默认路径 `.data/evidence-graph/research-results.json`。

- 缺失时构建成功，`stats.runtime_records = 0`，不伪称已接入运行数据。
- 出现身份字段即构建失败，要求先脱敏导出。
- 测试夹具逐字段覆盖该契约；DTO 漂移会先让契约测试失败。
- 结果引用的 `bundleManifestSha256` 若在本地没有对应 manifest，会被建成 `referenced_only=true` 的 `ModelBundle` 占位节点，明确区分“存在”与“被引用但缺失”。

## 检索与检索评测

检索策略固定为六种显式语义：关键词倒排、类型+属性过滤、受限 BFS、边白名单最短路径、溯源链、双向影响面，另有策略条款覆盖查询。参数（深度、边白名单、排序权重）显式化并被测试固定。

评测使用 `eval/questions.json` 的 20 条审计问题，三种策略（关键词、1-hop、2-hop）在 `evidence_graph/eval.py` 中固定，不按结果调整。报告指标为命中率、引用有效率与中位耗时；`eval/results.md` 记录实测值。

已知局限：金标问题为中文，节点标签多为英文标识，关键词策略的中文匹配率天然偏低；图谱结构策略（1-hop/2-hop）不受该影响。该差异如实记录，不作为调参依据。

## 验证

- `pytest`：schema 红线、来源缺失即失败、构建确定性、检索排序/深度/白名单/无解、影响面不穿透共享划分、策略覆盖显式映射、评测脚本。
- `ruff check`：通过。
- 构建快照并校验 SHA-256 与锚点；`stats` 与已知事实对齐（1875 图、1064 Case、287 test 图、C1–C22、BUSI bundle 两份）。

## 已知限制

- 运行数据未接入，运行侧节点只能由契约夹具与导出文件验证。
- MoE 的 checkpoint/NPZ 已丢失，图谱只索引留存汇总；`stats.moe_evidence_status` 如实标注。
- 图谱不保存逐 Case 标签与逐图预测，审计问题到文件级为止。
- 不构成临床有效性、医院授权或合规证明。
