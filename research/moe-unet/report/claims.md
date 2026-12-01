# 结论—证据—限制矩阵

仅非诊断科研。写作时每条结论必须能在下表找到 ID；正文出现表外结论即视为过度声明。

证据根目录：`.data/moe-unet/runs/busbra-controlled-v1/`（Git 忽略）。
表格数值由 `make_tables.py` 从 `evaluation-raw-bfs-v1/report/summary.json` 与
`mechanism-intervention-v1/report/tables/*.csv` 生成。

| ID | 结论（只写证据支持的程度） | 证据文件 | 精确值/位置 | 限制与禁止表述 |
| --- | --- | --- | --- | --- |
| C1 | BUS-BRA v1.0 含 1875 对图/掩码、1064 个公开 Case，无空 GT | `dataset-protocol.md`；`busbra-local-audit/README.md` | 1875 对；1064 Case；无空 GT | 公开 Case ≠ 患者身份审计；无空 GT ⇒ 空标注误检率 N/A |
| C2 | 固定 seed42、按 Case 分组划分 70/15/15 | `prepared-busbra/preparation-summary.json` | train 1307 图/746 Case；val 281/159；test 287/159 | 内部 Case 划分，不是外部队列；Case 分组不验证临床身份 |
| C3 | 官方 `valid_*` 存在 Case 交叉，本研究不复用 | `preflight-report.md`；`dataset-protocol.md` | 5 折/10 折交叉计数见 preflight | 不得声称官方划分无泄漏或已修复 |
| C4 | 四组参数量：E0 7,762,465；E1/E2 8,073,505；E3 8,090,020 | `summary.json` `experiments.*.resources.parameters` | 见资源表 | E3 多 16,515（约 0.205%）；不是完全等参数 |
| C5 | 验证集（281 图）raw macro Dice：E0 .850863；E1 .854613；E2 .861285；E3 .871689 | `training-summary.md`；`summary.json` 逐 seed | 均值，3 seed | 验证集参与选择，不是独立测试 |
| C6 | 封存 test（287 图）raw macro Dice：E0 .859748±.009596；E1 .862748±.007253；E2 .869959±.008970；E3 .875729±.006893 | `evaluation-raw-bfs-v1/report/report.md`；`summary.json` | 3 seed 均值±样本 SD | n=3；不是 861 个独立病例；无显著性检验 |
| C7 | E3−E2 配对 raw Dice：+.023718 / −.000057 / −.006353；均值 +.005770±.015859 | `summary.json` `paired_raw_dice_differences.E3-E2` | 逐 seed 与均值 | **一胜两负**；禁止写“稳定优于固定平均”或“显著提升” |
| C8 | E3−E0 配对 raw Dice 三种子均为正，均值 +.015981±.004926 | 同上 `E3-E0` | 逐 seed | 不能把相对 E0 的全部收益归因于路由 |
| C9 | E1−E0 +.003000±.011246；E2−E1 +.007212±.008905 | 同上 `E1-E0`、`E2-E1` | 均值±样本 SD | E2−E1 支持多分支相对容量对照的描述性收益，非医学语义 |
| C10 | E3 三种子 test argmax 全部为专家 3；平均权重 seed42 [.219,.244,.537]、43 [.181,.093,.726]、44 [.179,.192,.629] | `summary.json` `routing.per_seed` | 见路由表 | 不称硬 one-hot 塌缩；也不因 collapse_warning=false 称无主导 |
| C11 | E3 三专家经共享 decoder 独立解码的 test Dice：专家1 .0015–.0285；专家2 .384–.593；专家3 .722–.846 | `evaluation-raw-bfs-v1/report/analysis-zh.md` 第 3 节 | 逐 seed 表 | 共享 decoder 的诊断性消融，不是独立训练/校准模型；不赋医学职责 |
| C12 | 几何分层：E3 对 large/complex 的描述性收益大于 small；small 仅 +.002046 且有反向 seed | 分层表；`analysis-zh.md` 第 5 节 | E3−E0：large +.026822、middle +.015087、small +.002046、complex +.027525、ordinary +.012044 | 几何代理不是临床复杂度；样本量有限；无分层显著性 |
| C13 | HD95 并非全面改善：complex 的 E3/E0 finite-only 为 28.3724/25.8726 px；small 为 15.4410/13.9829 px | `analysis-zh.md` 第 5 节；`report.md` 分层表 | 见分层层 | 有限分母；单空失败以 null 计并单列；不能把有限均值当全队列 |
| C14 | BFS 收益很小且引入失败：E3 Dice .875729→.875812；空预测失败 [0,0,1]→[0,1,3] | `report.md` test 表；`analysis-zh.md` 第 6 节 | +0.0083 个百分点；逐 seed 失败 | 阈值仅由 val 选择；不是沿用旧 1024；不掩盖失败 |
| C15 | 机制干预：I0 .873691；I1 .677751（−.195939）；I4 .865665（−.008025，95% Case 区间 [−.015457,−.001857]） | `mechanism-analysis-zh.md`；`tables/segmentation-fixed-three-seed.csv` | Case 等权 raw Dice | 事后探索；区间为 Case Bootstrap，不覆盖训练 seed；I4 只是一个预定静态向量 |
| C16 | E3 对专家 3（C）路径依赖强，残差 RMS 匹配不能挽救移除损失 | 机制表：I3-C −.805742；I3-RMS-C −.813238；E2 I3-C −.669601、I3-RMS-C −.655099 | 三 run 平均 | C 依赖不等于医学知识；E2 也依赖 C，说明不能只归因 Router |
| C17 | A/B 的常规移除损失多被残差幅值控制衰减：E3 I3-RMS-A/B 为 −.002262/−.002618；E2 为 −.017472/+.002074 | 机制表 | 三 run 平均 | 点差仍负但不当成确认性发现；B 区间跨 0 |
| C18 | 路由权重与面积的统计关联 ρ=0.225，95% 边际区间 [0.074,0.367] | `mechanism-analysis-zh.md` 第 E 节；`router-analysis/` | 159 Case，固定三 seed 平均 | 仅统计关联；面积/周长 ρ=0.922，存在混杂；不写因果或医学分工 |
| C19 | 无外部验证、无患者身份审计、无临床有效性；Test 已封存且未用于调参 | `research/moe-unet/SPEC.md`；`experiment-protocol.md`；`frozen-validation-selection.json` | 封存选择 SHA `2143e427…4374` | 禁止写“外部验证”“临床准确率”“可直接部署” |
| C20 | 训练资源：12 次正式 run、356 epoch、约 6h5m；M5/32GiB/MPS/FP32 | `training-summary.md`；`suite.json` | 见资源表 | 最大预算相同但实际轮数不同（E1/E2 seed42 为 28 轮） |
| C21 | 冻结来源：训练源码 `9ab10530…82c7`；数据清单 `358a8a8b…77b0`；E3 checkpoint `e25d0e0e…eecd` | `frozen-protocol.json`；`training-source-snapshot.json`；`moe_bundle.py` | 完整哈希见复现节 | 哈希是完整性追踪，不是签名或临床认证 |
| C22 | BFS 失败代价：E3 BFS 有 3 条“清空原非空预测”记录，其中 2 条原预测含真实阳性像素 | `analysis-zh.md` 第 6 节 | 重复模型运行记录，不是 3 个独立患者 | 不挑成功图；逐图 CSV/NPZ 保留 |

## 禁止表述清单

- “MoE 显著优于 U-Net”：E3−E2 一胜两负，未做显著性检验。
- “动态路由贡献 X%”：I1−I0 的损失不能换算为可加因果份额。
- “专家 1/2 负责某种病灶”：独立解码差异不是医学语义。
- “BFS 提升边界精度”：HD95 在 complex/small 未优于 E0，且失败增加。
- “外部验证/临床可用/可直接部署”：本队列训练后不再是外部数据。
- “test 结果用于选择”：所有选择在 test 前冻结。
