# 科研工件现状

本页只记录证据是否仍然存在，以及这对报告数值意味着什么。它不是实验结论，也不补充任何新指标。

## 仍然存在

| 工件 | 位置 | 用途 |
| --- | --- | --- |
| BUSI 两个研究包（manifest + 30 MB 权重，各 7 / 5 个历史文件） | `segmentation-service/var/coursework/{augmented,plain}/best_model/` | 服务加载与推理；报告第 5 章 |
| BUSI 冒烟验证 | 本轮实测：`augmented` 包 7,762,465 参数，CPU 前向输出 `(1,1,256,256)` float32 且有限 | 证明权重可加载，不证明精度 |
| BUSI 清理记录 | `segmentation-service/var/coursework/curated-v1/curation.json` | 780 → 778 图与排除理由 |
| BUSI BFS 冻结选择 | `segmentation-service/var/coursework/validation-selection.json` | 阈值 1024 的选择过程 |
| BUSI 封存测试汇总 | `segmentation-service/var/coursework/results/summary.json` | 五种方法对照 |
| BUSI 逐图评测与对照图 | `segmentation-service/var/coursework/{validation,results}` | 逐图 CSV、失败图 |
| 冻结训练汇总 | `.data/moe-unet/runs/busbra-controlled-v1/{suite,training-validation-summary,frozen-protocol}.json` | 12 run 的 val 指标与资源 |
| 封存评测汇总 | `.data/moe-unet/runs/busbra-controlled-v1/evaluation-raw-bfs-v1/report/` | 跨种子 test 指标、配对差、分层、图件 |
| 机制干预 | `.data/moe-unet/runs/busbra-controlled-v1/mechanism-intervention-v1/` | I0–I4 表与图 |
| 训练源码快照 | `.data/moe-unet/runs/busbra-controlled-v1/training-source-snapshot.json` | 复合 SHA 与逐文件摘要 |
| BUS-BRA 原始数据 | `BUSBRA/`（Git 忽略） | 1875 图 + mask + 元数据 |
| 重训 E2 seed42 权重 | `.data/moe-unet/repro-2026-12-09/formal-E2-seed42/best.pt`（32.4 MB，SHA `6ebbab2d…b5cc`） | 现场演示与对照；指标与冻结记录逐位相同 |
| 重训 E3 seed42 权重 | `.data/moe-unet/repro-2026-12-09/formal-E3-seed42/best.pt`（32.4 MB，SHA `f626ae26…506c`） | 现场演示软路由；指标与冻结记录逐位相同 |
| 重训 val 选择与 test 逐图结果 | `.data/moe-unet/repro-2026-12-09/formal-{E2,E3}-seed42/{eval-val-bfs*,eval-test-bfs*}` | 复现证据；报告 8.11 节 |
| 重训数据清单与副本 | `.data/moe-unet/prepared-busbra-2026-12-09/` | 同一划分，清单 SHA 因路径不同而异 |

## 已经丢失

| 工件 | 影响 |
| --- | --- |
| 原 12 个 best checkpoint（E0–E3 × seeds 42/43/44） | 原权重无法直接使用；已重训 E2/E3 的 seed42 作为替代演示权重，指标逐位相同但文件哈希不同 |
| 3444 份逐图 test NPZ（12 × 287） | 无法从缓存复算逐图指标；只能引用仍然存在的汇总 |
| 6888 条逐图 Raw/BFS 指标、1722 份专家特征工件 | 同上 |
| `post-evaluation-audit/` 工件审计（约 6.39 GB） | 无法重新核对逐文件 SHA |
| `frozen-validation-selection.json`（BFS 阈值选择明细） | 只能引用其 SHA `2143e427…4374` |
| E3 模型包 manifest（`moe_unet_soft_v1`） | 科研服务与图谱中的运行时节点无法本地加载 |
| 完整 BUS-BRA 数据清单 `manifest.json` | 只保留 `preparation-summary.json` 的计数与清单 SHA |

丢失原因是研究分支工作树被删除，产物位于 Git 忽略目录，未进入版本库。

## 对报告的影响

- 报告中的全部数值来自**仍然存在**的冻结汇总，未依赖已丢失的 NPZ 重新计算。
- 报告不复述逐图结果，只给汇总与分层，因此结论仍然可核对。
- 报告明确标注不可复算项（第 7.4 节、第 10.4 节、C30），不声称“可完整复现”。
- 若需要现场演示 MoE，必须重训并作为**新的复现 run** 记录，不能覆盖原冻结数值。

## 避免再次丢失

`scripts/backup-coursework-artifacts.sh` 把上述仍存在的目录复制到仓库外并生成 `SHA256SUMS`。目标目录已存在时拒绝覆盖，避免误合并两次备份。

重训产物另存为 `~/Backups/med-collab-coursework-2026-12-09-repro`（4404 文件、2.2 GB，含 `repro-2026-12-09/`、`prepared-busbra-2026-12-09/` 与 `reproduction-2026-12-09.md`，`shasum -a 256 -c SHA256SUMS` 4403/4403 通过）。

已执行（2026-12-09）：`~/Backups/med-collab-coursework-2026-12-09`，含 `segmentation-service/var/coursework`（3234 文件）、`.data/moe-unet`（41 文件）、`BUSBRA`（3755 文件），共 7032 个文件、约 1.2 GB；`shasum -a 256 -c SHA256SUMS` 7030/7030 通过（清单本身不计入）。
