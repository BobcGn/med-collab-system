# 证据图谱审计检索评测

由 `python -m evidence_graph.cli eval --write eval/results.md` 生成。
策略与指标定义固定于 `evidence_graph/eval.py`，不按结果回调。

- 金标问题：20 条；top-k：5
- 引用有效率：18/18

| 策略 | 问题数 | 命中率 | 中位耗时 (ms) | 未命中 |
| --- | --- | --- | --- | --- |
| keyword | 20 | 0.450 | 0.147 | Q2、Q3、Q4、Q5、Q6、Q10、Q12、Q13、Q17、Q19、Q20 |
| hop1 | 20 | 0.950 | 0.003 | Q3 |
| hop2 | 20 | 1.000 | 0.005 | — |

## 图规模

| 节点类型 | 数量 |
| --- | --- |
| Claim | 33 |
| DatasetSplit | 8 |
| Evaluation | 29 |
| EvidenceFile | 26 |
| ModelBundle | 2 |
| Paper | 7 |
| PolicyRule | 20 |
| ServiceEndpoint | 8 |
| TrainingRun | 14 |

| 关系 | 数量 |
| --- | --- |
| BUILT_FROM | 2 |
| CONSTRAINS | 6 |
| EVALUATED_ON | 12 |
| HAS_EVALUATION | 29 |
| SUPPORTED_BY | 104 |
| TRAINED_ON | 6 |
