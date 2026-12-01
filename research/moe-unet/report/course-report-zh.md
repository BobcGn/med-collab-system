# 多感受野专家与软路由在乳腺超声分割中的受控研究

**基于 BUS-BRA 内部 Case 分组评测与冻结机制干预**

> **非诊断科研声明。** 本文只报告固定模型、固定数据划分与封存测试下的分割指标与机制观察，不提供良恶性判断、临床风险、治疗建议或患者级结论。文中“best”“显著”“收益”等词仅在明确限定的描述性意义上使用；未做显著性检验，未做外部验证，也未证明临床有效性。

- 代码基线：`b9bc973`（GitHub `master`，PR #2 合并提交）
- 证据目录：`.data/moe-unet/runs/busbra-controlled-v1/`（Git 忽略，不随仓库分发）
- 报告日期：2026-12-01

---

## 摘要

本研究在 BUS-BRA 乳腺超声数据上，以 12 次受控训练（4 种结构 × 3 个训练种子）比较单路径 U-Net（E0）、参数匹配容量对照（E1）、三专家固定平均（E2）与三专家软路由（E3）。全部模型共享固定的 seed42 Case 分组划分（1307/281/287 图）与同一封存测试规则；阈值、权重与后处理均在测试前冻结。

封存测试（287 图）上，E3 的 raw macro Dice 为 0.8757 ± 0.0069，E2 为 0.8700 ± 0.0090。但 E3−E2 的配对差在三个种子上为 **一胜两负**（+0.0237 / −0.0001 / −0.0064，均值 +0.0058 ± 0.0159），不足以支持“动态路由稳定优于固定平均”。E3 相对 E0 的配对差三个种子均为正（均值 +0.0160 ± 0.0049），但其中包含结构与优化差异，不能单独归因于路由。E3 的路由在全部种子、全部测试图上都由第三专家取得 argmax；三个专家经共享 decoder 独立解码的 Dice 差异明显，但该结果只能作为诊断性消融，不能解释为医学语义分工。

几何分层显示，E3 相对 E0 的描述性收益更多出现在 large 与 complex 层；small 层仅 +0.0020 且存在反向种子。BFS 后处理仅带来 +0.0083 个百分点的 Dice 变化，并增加空预测失败。冻结机制干预表明：动态权重相对一个预先固定的静态向量有小幅平均收益（Case Dice +0.0080，95% Case 区间 [0.0019, 0.0155]）；而把路由替换为均权造成的大幅损失（−0.1959）不能全部归因于失去动态选择。

以上均为非诊断科研结论：n=3 训练种子、单一内部 Case 划分、无患者身份审计、无外部验证，不构成临床准确率或泛化能力证明。

**关键词：** 乳腺超声分割；U-Net；多专家结构；软路由；封存评测；非诊断科研

## Abstract

This is a non-diagnostic research study on the BUS-BRA breast ultrasound dataset. We compare a single-path U-Net (E0), a parameter-matched capacity control (E1), a three-expert fixed-average model (E2), and a three-expert soft-routing model (E3) across 12 controlled training runs (4 architectures × 3 seeds). All runs share a fixed seed-42, Case-grouped split (1307/281/287 images) and a sealed test protocol; thresholds, weights and post-processing were frozen before test inference.

On the 287-image sealed test set, E3 reaches a raw macro Dice of 0.8757 ± 0.0069 and E2 0.8700 ± 0.0090. However, paired E3−E2 differences are +0.0237 / −0.0001 / −0.0064 across seeds (mean +0.0058 ± 0.0159), i.e. one win and two losses; this does not support a stable advantage of learned routing over fixed averaging. E3−E0 is positive for all three seeds (mean +0.0160 ± 0.0049), but this contrast confounds architecture and optimisation and cannot be attributed to routing alone. Routing argmax selects the third expert on every seed and test image. Independent decoding of the three experts through the shared decoder shows large differences, but this is a diagnostic ablation, not evidence of medical specialisation.

Geometry-stratified results show larger descriptive gains for E3 on the large and complex strata; the small stratum gains only +0.0020 with one reversed seed. BFS post-processing changes Dice by +0.0083 percentage points and increases empty-prediction failures. Frozen mechanism interventions show a small average gain of dynamic weights over one pre-specified static vector (Case Dice +0.0080, 95% Case interval [0.0019, 0.0155]); the large loss from replacing routing with equal weights (−0.1959) cannot be attributed solely to the loss of dynamic selection.

All findings are non-diagnostic: three training seeds, one internal Case-grouped split, no patient-identity audit and no external validation. They do not establish clinical accuracy or generalisation.

**Keywords:** breast ultrasound segmentation; U-Net; mixture of experts; soft routing; sealed evaluation; non-diagnostic research

---

## 1 引言

### 1.1 问题与假设

U-Net 及其变体是医学影像分割的常用基线。一个自然的工程问题是：把单一编码器替换为多个具有不同感受野的并行“专家”，再由一个轻量路由器按图像分配权重，是否能在相同参数预算下带来稳定收益？在乳腺超声这类目标尺度、形态与边界复杂度差异较大的数据上，答案未必是简单的“是”。

本研究把问题拆成三个可证伪假设：

- **H1（表示差异）：** 不同膨胀率的并行专家会学习到不同的特征表示。
- **H2（路由收益）：** 可学习的软路由会优于固定平均。
- **H3（几何依赖）：** 收益会随目标尺度、形态与边界复杂度变化。

这些是结构假设，不是医学假设。即使 H1 成立，也不意味着专家具有病灶类型或器官语义。

### 1.2 贡献与边界

本研究的贡献在于**受控比较与证据分级**，而不是提出一个更强的分割网络：

1. 固定数据清单与 Case 分组划分，训练/验证/测试不交叉，测试在冻结选择后才执行。
2. E1 作为参数匹配的普通卷积容量对照，使 E2/E3 的多分支收益不是单纯“参数更多”。
3. 三种子训练、逐图与分层指标、失败计数全部保留，不做最佳种子挑选。
4. 在验证集上实施冻结的推理期机制干预（I0–I4、I3-RMS），区分“权重变异”与“正确图像—权重配对”的部分影响。

边界同样明确：单一数据集、单次内部划分、三种子、无外部验证、无患者身份审计；不据此给出临床结论。

## 2 相关工作

**U-Net 与医学分割。** U-Net 通过编码器—解码器与跳跃连接融合多尺度特征，是医学影像分割的经典结构（Ronneberger 等，2015）。Dice 目标及其 soft 形式常用于类别不平衡的医学分割（Milletari 等，2016）。

**多专家与路由。** 混合专家（MoE）最早以“局部专家 + 门控”的形式提出（Jacobs 等，1991）；稀疏门控 MoE 在大规模模型中重新流行（Shazeer 等，2017）。本研究的 E3 是**稠密、每图一个 softmax 权重**的三专家结构，不是 Top-k 稀疏 MoE；路由器只输出三个权重，不改变专家数量。

**BUS-BRA。** BUS-BRA 提供 1875 张匿名乳腺超声图与人工病灶轮廓，含 1064 个公开 Case、5 折/10 折划分与 CSV 元数据（Gómez-Flores 等，2024；Zenodo 8231412，版本 1.0，CC BY 4.0）。本研究使用其图像与掩码，但重新按 Case 分组划分，原因见 3.2。BUSI 仅作为历史背景引用（Al-Dhabyani 等，2020），不参与本研究的训练或测试。

## 3 数据与实验协议

### 3.1 数据来源与许可

数据为 BUS-BRA v1.0：1875 对 PNG 图像/掩码，1064 个公开 Case，图像与掩码实际尺寸匹配，**无空 GT**。原始归档 3754 个文件逐一哈希校验；4 条 CSV 的高度字段与真实 PNG 不符（`bus_0856-l`、`bus_0857-r`、`bus_0912-l`、`bus_0990-l`），派生清单保留 CSV 原值并记录实际尺寸，不修改原件。

许可与引用：数据记录为 CC BY 4.0，需引用原作者论文（DOI 10.1002/mp.16812）与 Zenodo 记录（8231412）。本研究不重新标记数据许可，也不把作者代码的 GPL 许可当作数据许可。

### 3.2 划分与防泄漏

- 以 **Case** 为分组单位，来源 Pathology 分层，固定 seed42，按约 70/15/15 划分。
- 实际规模：train 1307 图/746 Case；val 281 图/159 Case；test 287 图/159 Case。
- 同一原图的多个视图不跨集合；精确灰度重复若跨集合则准备失败，不通过调整测试集“修复”。
- 官方 `valid_*` 内部存在 Case 交叉，本研究**不复用**官方内层划分。
- 原研究中已使用的 BUSI 及其 116 张封存测试图不参与本轮选择、阈值或后处理搜索。

**限制：** Case 分组一致性不等于患者身份审计；公开 Case 编号不能证明患者独立。BUS-BRA 用于训练后，其内部测试也不再是外部验证队列。

### 3.3 封存测试规则

- 全部模型选择、BFS 阈值选择、代码与协议哈希在测试前冻结；冻结选择 SHA256 为 `2143e427…4374`。
- 测试前写入 suite 级排他标记；已有输出或标记时拒绝自动重复。
- test（287 图）只执行一次评测，不用于重新选择种子、阈值、BFS 或模型。
- 所有失败、空预测、零交集与 HD95 未定义样本保留在逐图 CSV/NPZ 中，不以删除失败图提高均值。

### 3.4 预处理

- 输入转为 float32 灰度，双线性拉伸到 256×256，归一化到 [−1, 1]。
- 掩码使用最近邻；验证/测试概率先恢复到原图尺寸（float32），再以 ≥0.5 二值化。
- 训练仅使用确定性的成对翻转（由 seed/epoch/ID 决定）；验证与测试不增强。

## 4 方法

### 4.1 四种结构

| 结构 | 说明 | 参数量 |
| --- | --- | ---: |
| E0 | 既有 UNet2D 结构的独立复现，不加载历史权重 | 7,762,465 |
| E1 | 参数匹配的普通卷积串联瓶颈对照 | 8,073,505 |
| E2 | 三个不同膨胀率（1/2/3）的并行轻量残差专家，固定平均 | 8,073,505 |
| E3 | 与 E2 相同的专家，加每图 softmax 路由 | 8,090,020 |

E3 比 E2 多 16,515 个路由参数（约 0.205%）。这不是完全等参数，也不是稀疏 Top-k 模型；E3 的额外参数与计算量在资源表中如实报告。

### 4.2 共享初始化与参数匹配

四个结构先构造共享模块，再构造各自额外模块，使相同 seed 下共享层初始化一致。E1 与 E2 的参数量相同，用于区分“多分支结构”与“单纯容量增加”。E0 用于提供传统单路径参照。

### 4.3 路由

E3 的路由器从共享瓶颈特征做全局平均池化，经 512→32→3 的 MLP 与 softmax 产生每图三个权重；三个专家的 post-residual 特征按权重加权求和后进入同一共享 decoder。路由器末层零初始化，使训练起点接近均权；训练后是否保持均衡由数据决定，不由结构保证。

### 4.4 后处理

BFS 为原图分辨率的四连通连通域过滤：删除小于阈值的连通域，阈值以原图像素计。BFS 阈值只在新验证集上选择，候选为 `[1, 16, 64, 256]` 原图像素，按 macro Dice 严格改善选择，同分偏向较小阈值。`1` 表示不删除任何非空连通域。旧 BUSI 的 1024 像素阈值不迁移为本研究默认值。

### 4.5 指标与几何分层

- 逐图计算 Dice、IoU、Precision、Recall，再按图做 macro 汇总。
- 双空 Dice/IoU 记为 1，单空记为 0；precision/recall 仅在双空时记为 1。
- HD95 使用四连通前景表面与对称合并表面距离的 95 百分位，单位为原图像素；双空记 0，单空记 null 并单独计数。
- 面积比例与紧致度分层阈值**仅由 train GT** 确定：面积占比的 25/75 分位，紧致度 `p²/(4πA)` 的 75 分位。它们是几何代理，不是临床复杂度标签。
- BUS-BRA 无空 GT，因此空标注误检率记为 N/A，而不是 0%。

### 4.6 机制干预

在固定 E2/E3 的六个历史 best 上，于验证集实施推理期干预：

- **I0：** 原路由/原权重。
- **I1：** 三专家均权。
- **I2-A/B/C：** 各专家 one-hot。
- **I3-A/B/C：** 移除一支并将剩余原权重归一。
- **I4：** 取同一 best 在历史验证图上的等权平均权重（测试前冻结）。
- **I3-RMS：** 只匹配残差总和的 RMS，保持共享 `x`，不缩放整个融合特征。

主端点为 Case 等权 raw Dice（同一 Case 的多视图先平均）。区间为 10,000 次整 Case 配对 percentile Bootstrap，固定全部已训练模型，不重采样训练种子；区间是事后探索性的，不构成确认性显著性。

## 5 实验设置

### 5.1 硬件与超参数

- 设备：Apple M5 / 32 GiB，MPS，FP32。
- 输入 256×256，batch 2；Adam，学习率 0.001。
- 损失：逐图 BCEWithLogitsLoss + soft Dice（smooth=1），包含空标注样本。
- 最大 30 epoch，patience 8；按原图尺寸验证集 raw macro Dice 严格改善选择 best，同分保留较早 epoch。
- 训练种子 42/43/44，固定数据清单。

### 5.2 训练与试跑

先运行四组小样本试跑（每类最前 4 个 train Case、每类最前 2 个 val Case，各 1 epoch），确认反向传播、有限 loss/梯度与原尺寸验证指标后，再串行执行 3 seed × 4 组共 12 次正式训练。试跑分数只用于检查通路，不用于估计收益。

### 5.3 资源与计算量口径

正式训练总计 356 个 epoch；队列 wall time 约 6 小时 05 分。E1/seed42 与 E2/seed42 实际提前停止于 28 轮，其余为 30 轮；最大预算相同，但实际轮数不完全相等。

| 模型 | 参数 | 名义 MACs/图 | batch1 推理 ms | 训练 wall s（均值） |
| --- | --- | --- | --- | --- |
| E0 | 7,762,465 | 12,033,458,176 | 11.39 | 1807.40 |
| E1 | 8,073,505 | 12,112,101,376 | 12.92 | 1793.25 |
| E2 | 8,073,505 | 12,112,101,376 | 11.93 | 1810.52 |
| E3 | 8,090,020 | 12,112,117,856 | 11.96 | 1858.05 |

名义 MACs 只统计 Conv2d、ConvTranspose2d 与 Linear，不含 BN、激活、池化、插值与 softmax；FLOPs 按 2×MACs 报告。batch1 推理时延为 3 次 warmup + 10 次显式同步前向，不含 IO/预处理。MPS 内存是批末快照最大值，不是精确分配器峰值；macOS RSS 是进程生涯峰值。

## 6 结果

> 所有区间与“±”均为 3 个训练种子的均值与**样本标准差（ddof=1）**，不是病例区间，也不是显著性检验。Test 为 287 图 × 3 seed；跨 seed 计数是同一批图的重复评测，不是独立患者。

### 6.1 验证集（281 图）

| 模型 | Dice | IoU |
| --- | --- | --- |
| E0 | 0.850863 ± 0.004779 | 0.765626 ± 0.006995 |
| E1 | 0.854613 ± 0.007410 | 0.768547 ± 0.009756 |
| E2 | 0.861285 ± 0.004108 | 0.775123 ± 0.007807 |
| E3 | 0.871689 ± 0.004337 | 0.787844 ± 0.005256 |

验证集用于选择 best，因此这些数值不是独立测试结果。四种结构的相对顺序与测试集一致，但幅度不同。

### 6.2 封存测试（287 图）

| 模型 | 变体 | Dice | IoU | Precision | Recall | HD95 (px, finite-only) |
| --- | --- | --- | --- | --- | --- | --- |
| E0 | raw | 0.859748 ± 0.009596 | 0.781417 ± 0.010388 | 0.884005 ± 0.011660 | 0.862984 ± 0.017525 | 20.117264 ± 0.711508 |
| E0 | bfs | 0.860020 ± 0.009717 | 0.781948 ± 0.010511 | 0.883066 ± 0.012633 | 0.862760 ± 0.017474 | 19.102190 ± 0.384895 |
| E1 | raw | 0.862748 ± 0.007253 | 0.783902 ± 0.008398 | 0.860815 ± 0.011698 | 0.891628 ± 0.019032 | 21.362100 ± 2.927339 |
| E1 | bfs | 0.863152 ± 0.007316 | 0.784652 ± 0.008248 | 0.859934 ± 0.011135 | 0.891208 ± 0.019038 | 20.903759 ± 2.550400 |
| E2 | raw | 0.869959 ± 0.008970 | 0.790587 ± 0.013215 | 0.860867 ± 0.022029 | 0.908601 ± 0.020653 | 24.601277 ± 4.392679 |
| E2 | bfs | 0.870600 ± 0.008750 | 0.791643 ± 0.012849 | 0.862199 ± 0.021988 | 0.908345 ± 0.020761 | 22.583206 ± 4.643230 |
| E3 | raw | 0.875729 ± 0.006893 | 0.797550 ± 0.006956 | 0.873744 ± 0.008503 | 0.901825 ± 0.006679 | 19.034338 ± 1.255566 |
| E3 | bfs | 0.875812 ± 0.006878 | 0.797811 ± 0.006828 | 0.871914 ± 0.010349 | 0.901591 ± 0.006797 | 18.247495 ± 0.824218 |

![图 1 三种子测试 raw Dice](figures/01-raw-dice-all-seeds.png)

E3 的 raw Dice 均值最高，但三种子之间存在可见波动；E2 的 HD95 反而差于 E1/E0。Dice 与 HD95 不是同向指标，不能只报告 Dice。

### 6.3 配对差

| 对比 | seed 42 | seed 43 | seed 44 | 均值 ± 样本 SD |
| --- | --- | --- | --- | --- |
| E1−E0 | −0.009973 | 0.008996 | 0.009978 | 0.003000 ± 0.011246 |
| E2−E1 | 0.001793 | 0.002353 | 0.017490 | 0.007212 ± 0.008905 |
| E3−E2 | 0.023718 | −0.000057 | −0.006353 | 0.005770 ± 0.015859 |
| E3−E0 | 0.015538 | 0.011292 | 0.021115 | 0.015981 ± 0.004926 |

![图 2 配对种子轨迹](figures/02-paired-seed-trajectories.png)

关键读法：

- **E3−E2 是一胜两负**。均值 +0.0058 由 seed42 的大幅正向差拉动，不能写成“动态路由稳定优于固定平均”。
- **E2−E1 三种子均为正**（均值 +0.0072），支持多分支结构相对容量对照的描述性收益，但仍不是医学语义证据。
- **E1−E0 符号不一致**（一个负、两个正），说明“更多参数”本身不保证收益。
- **E3−E0 三种子均为正**（均值 +0.0160），但该对比同时改变结构、参数与优化轨迹，不能把差异归因于路由。

### 6.4 路由行为

| seed | 平均权重 g1/g2/g3 | 平均熵 | 归一化熵 | argmax 使用率 g1/g2/g3 | collapse_warning |
| --- | --- | --- | --- | --- | --- |
| 42 | 0.2194 / 0.2436 / 0.5370 | 0.9979 | 0.9083 | 0.0000 / 0.0000 / 1.0000 | False |
| 43 | 0.1808 / 0.0933 / 0.7258 | 0.7436 | 0.6768 | 0.0000 / 0.0000 / 1.0000 | False |
| 44 | 0.1791 / 0.1924 / 0.6285 | 0.9082 | 0.8267 | 0.0000 / 0.0000 / 1.0000 | False |

![图 3 路由主导性](figures/03-routing-dominance.png)

三种子、全部 287 张测试图的 argmax 都是第三专家；其余专家仍保留非零 soft 权重，且权重随图像变化，因此不能称为硬 one-hot 塌缩。但也不能因为 `collapse_warning=false`（阈值 max 平均权重 > 0.9）就声称没有专家主导。路由的 soft 权重集中与专家 3 的持续主导是本研究必须披露的限制。

历史验证集上，seed43 的 30 个 epoch 中有 9 个出现第三专家平均权重 > 0.9（最高 0.9964），seed42/44 没有；best 警示为 false 不等于训练全程无阶段性集中。

### 6.5 专家独立解码（诊断性消融）

把 E3 的三个专家瓶颈特征分别送入同一个冻结共享 decoder，得到三份原尺寸概率。该操作改变了 decoder 的输入分布，因此只能作为诊断性消融：

| seed | 专家 1 | 专家 2 | 专家 3 |
| --- | ---: | ---: | ---: |
| 42 | 0.02846 | 0.38396 | 0.72222 |
| 43 | 0.00155 | 0.40834 | 0.84590 |
| 44 | 0.00852 | 0.59262 | 0.80747 |

![图 4 专家特征相似度](figures/expert-feature-similarity.png)

逐图平均 post-residual 余弦约 0.134–0.347（层间/模型间不同）。这些数值说明专家特征确实不同，但不证明专家 1 “没有学习”、专家 2/3 负责某种病灶，或三者构成独立校准模型。单支分数低也不等于“死专家”：decoder 是针对混合特征联合训练的。

### 6.6 几何分层

| 几何层 | 组 | E0 | E1 | E2 | E3 |
| --- | --- | --- | --- | --- | --- |
| size | large | 0.871877 ± 0.005111 | 0.889232 ± 0.016099 | 0.896840 ± 0.012760 | 0.898699 ± 0.002881 |
| size | middle | 0.855901 ± 0.014040 | 0.867528 ± 0.004142 | 0.865460 ± 0.005289 | 0.870988 ± 0.012171 |
| size | small | 0.849935 ± 0.015615 | 0.814553 ± 0.030941 | 0.840038 ± 0.025009 | 0.851981 ± 0.011135 |
| boundary | complex | 0.785246 ± 0.013905 | 0.800190 ± 0.011157 | 0.807274 ± 0.005793 | 0.812771 ± 0.013161 |
| boundary | ordinary | 0.885162 ± 0.008493 | 0.884088 ± 0.008768 | 0.891343 ± 0.010823 | 0.897206 ± 0.004855 |

![图 5 几何分层](figures/05-morphology-strata.png)

- E3 相对 E0 的描述性差值：large +0.0268、middle +0.0151、small +0.0020、complex +0.0275、ordinary +0.0120。
- small 层只有 +0.0020，且存在反向 seed；E2 的 small 均值甚至低于 E0。不能声称专家结构稳定改善小目标。
- Dice 改善不等于边界距离改善：complex 的 E3/E0 finite-only HD95 为 28.3724/25.8726 px，small 为 15.4410/13.9829 px，E3 均未优于 E0；ordinary 层 E3 更好（15.8634/18.2042 px）。
- 分层阈值仅由 train 确定，测试前冻结；样本量有限，多个比较未做显著性认证，不外推到临床人群。

### 6.7 失败与 HD95 分母

| 模型 | 变体 | HD95 有限图 (42/43/44) | 单空失败 (42/43/44) | 空预测失败 (42/43/44) | 零交集 (42/43/44) |
| --- | --- | --- | --- | --- | --- |
| E0 | raw | 285/283/282 | 2/4/5 | 2/4/5 | 2/6/7 |
| E0 | bfs | 284/283/280 | 3/4/7 | 3/4/7 | 3/6/8 |
| E1 | raw | 285/285/283 | 2/2/4 | 2/2/4 | 3/2/4 |
| E1 | bfs | 283/285/282 | 4/2/5 | 4/2/5 | 7/2/6 |
| E2 | raw | 287/285/287 | 0/2/0 | 0/2/0 | 0/3/0 |
| E2 | bfs | 287/284/286 | 0/3/1 | 0/3/1 | 1/3/1 |
| E3 | raw | 287/287/286 | 0/0/1 | 0/0/1 | 0/1/3 |
| E3 | bfs | 287/286/284 | 0/1/3 | 0/1/3 | 0/2/5 |

HD95 的“有限图”数是该 seed 中有定义距离的图数；单空失败记 null，并在表中单列。零交集包含空预测，不能把两个计数相加当作失败总数。所有失败保留在逐图 CSV/NPZ 中，没有通过省略失败图提高 macro 值。

### 6.8 BFS 后处理

- E3 的 Dice 仅从 0.875729 变为 0.875812（约 +0.0083 个百分点）。
- E3 的空预测失败按 seed 从 `[0, 0, 1]` 变为 `[0, 1, 3]`；HD95 有限样本数相应减少。
- E3 的 large HD95 从 23.8120 变为 23.9053 px，large/middle Dice 略降；E0/seed43 的整体 Dice 也下降。
- 逐图缓存审计中，E3 的改善/下降/不变图像数分别为 seed42 的 19/13/255、seed43 的 21/11/255、seed44 的 28/18/241。
- E3 共 3 条“BFS 清空原非空预测”运行记录，其中 2 条原预测含真实阳性像素；这是重复模型运行记录，不是 3 个独立患者。

BFS 不能修正模型定位错误，也可能删除真实小目标。收益与失败必须同时报告。

## 7 机制干预

### 7.1 E3：动态权重与静态替代

| 条件 | Case Dice 均值 ± seed SD | 相对 I0 | 95% Case 区间 |
| --- | --- | --- | --- |
| I0 | 0.873691 ± 0.003169 | 0.000000 | [0.000000, 0.000000] |
| I1 | 0.677751 ± 0.058438 | −0.195939 | [−0.232389, −0.161250] |
| I4 | 0.865665 ± 0.003999 | −0.008025 | [−0.015457, −0.001857] |
| I2-A | 0.009975 ± 0.012842 | −0.863716 | [−0.878621, −0.847954] |
| I2-B | 0.460054 ± 0.133024 | −0.413637 | [−0.445571, −0.381974] |
| I2-C | 0.776624 ± 0.075966 | −0.097067 | [−0.112930, −0.081038] |
| I3-A | 0.855201 ± 0.000842 | −0.018490 | [−0.025552, −0.011402] |
| I3-B | 0.860741 ± 0.010603 | −0.012950 | [−0.018642, −0.007241] |
| I3-C | 0.067948 ± 0.056122 | −0.805742 | [−0.825149, −0.785674] |
| I3-RMS-A | 0.871429 ± 0.002036 | −0.002262 | [−0.004356, −0.000113] |
| I3-RMS-B | 0.871072 ± 0.002123 | −0.002618 | [−0.004025, −0.001285] |
| I3-RMS-C | 0.060452 ± 0.038732 | −0.813238 | [−0.832435, −0.793332] |

![图 6 干预差值](figures/all-intervention-deltas.png)

**可支持的结论：**

- I0 相对**一个**预定历史静态 I4 有小幅平均收益：Case Dice +0.008025，反向区间 [0.001857, 0.015457]；三个 seed 的 I4−I0 均为负（−0.011151 / −0.009007 / −0.003918）。
- I4 只代表一个预定向量，不是“最佳静态融合”；它也消除了权重变异，因此尚未隔离“正确图像—权重配对”是否必要。
- I1（均权）降至 0.677751，而 I4 保留 0.865665。I1−I0 的 −0.195939 不能全部归因于失去动态选择；I1 也位于 E3 的联合训练分布之外。

**不能支持的结论：** 动态路由对所有病例都更好、路由贡献可换算为百分比、I4 是静态方案的下界。

I4−I0 的 159 个 Case 中，69 个改善、90 个恶化，差值中位数 −0.001211；均值收益有尾部病例影响，不是每例普遍受益。面积层 small/middle/large/mixed 的 I4 差值均值约为 −0.000590 / +0.000909 / −0.030937 / −0.008989；边界 ordinary/complex/mixed 约为 +0.000403 / −0.041455 / −0.009481。这些只是描述，没有分层确认性区间，且存在几何混杂。

### 7.2 专家 3 路径依赖

- E3 移除 C 的 I3-C 为 −0.805742；残差 RMS 匹配后的 I3-RMS-C 仍为 −0.813238。
- E2 没有高 g3，却同样依赖 C：I3-C −0.669601，I3-RMS-C −0.655099。
- 这说明当前网络对第三专家对应的残差路径有强功能依赖；不能证明它承载独有医学知识，也不能仅归因于 Router 数值集中。

### 7.3 A/B 与残差幅值

常规移除 A/B 会重归一并改变残差幅值。匹配 RMS 后：

| 条件 | E3 | E2 |
| --- | ---: | ---: |
| I3-RMS-A | −0.002262 | −0.017472 |
| I3-RMS-B | −0.002618 | +0.002074 |
| I3-RMS-C | −0.813238 | −0.655099 |

E3 的 A/B 平均差缩小到约 −0.002，说明大部分常规移除损失可由幅值变化解释；但三个 seed 的点差仍为负，且不做多重比较后的确认性结论。E2 的 B 区间跨 0。RMS 只控制一个范数，不恢复完整特征分布。

### 7.4 路由权重与几何的关联

在同一验证集（159 Case）上，固定三种子平均的第三专家权重与原 g3 与面积占比的 Spearman ρ=0.225，95% 边际区间 [0.074, 0.367]；与周长 ρ=0.214 [0.063, 0.355]，紧致度 ρ=0.192 [0.032, 0.342]，长宽比 ρ=−0.116 [−0.271, 0.047]。

![图 7 第三专家权重与面积](figures/third-weight-and-area.png)

面积与周长本身 ρ=0.922，且紧致度、设备、视野与视图可能混杂；权重和为 1 还有组成依赖。没有病灶实例 ID，不把连通分量数当作真实病灶数。验证集已参与选择，因此这不是独立的医学分工验证。

## 8 讨论

### 8.1 H1：表示差异可观测，语义分工未证实

E1 与 E2 参数相同，E2−E1 的配对差三种子均为正（均值 +0.0072），支持“多分支结构相对单路径容量对照有描述性收益”。专家特征的逐图余弦差异也说明分支确实学到了不同表示。但：

- E2 的 HD95 反而差于 E1（24.60 vs 21.36 px），并非所有指标同时改善。
- 独立解码的巨大差异主要来自共享 decoder 的分布偏移，不能解释为专家“各自负责某类病灶”。
- 没有因果消融证明专家之间存在互补的非加性协同。

因此 H1 只能得到**部分支持**：差异可观测，医学语义分工未证实。

### 8.2 H2：动态路由收益不稳定

E3 的平均 Dice 最高，但 E3−E2 一胜两负；且 E3 比 E2 多 16,515 参数、实际训练轮数部分不同，没有“可学习但不随图变化的全局权重”对照。因此当前证据不能区分：

- 动态输入依赖带来的收益；
- 非均匀融合/优化差异；
- 额外路由参数与训练预算差异。

H2 只能得到**有限、描述性支持**：在这个固定模型与数据上，动态路由的平均值略高，但不稳定，不能称为显著或普遍更优。

### 8.3 H3：收益依赖几何层

E3 对 large/complex 的描述性收益更大，small 仅 +0.0020 且有反向 seed；HD95 在 complex/small 未优于 E0。BFS 只带来极小的 Dice 变化并增加失败。H3 得到**部分支持**：收益随几何层变化，但当前结构没有稳定解决小目标或边界距离问题。

### 8.4 工程含义

- 多专家结构不是“免费提升”；参数匹配、路由主导与几何分层都必须报告。
- 软路由更容易在训练中偏向某一专家；仅凭 `collapse_warning=false` 不足以证明负载均衡。
- 后处理（BFS）必须与 raw 分开报告；小幅 Dice 收益可能以失败增加为代价。
- 若未来用于真实业务，必须保持默认关闭、独立模型契约、质量门禁与非诊断用途；本次结果不构成上线依据。

## 9 局限与边界

### 9.1 统计

- 仅 3 个训练种子；均值与样本 SD 是描述性的，不做显著性检验。
- 跨 seed 的测试计数是同一批 287 张图的重复评测，不是 861 个独立病例。
- 机制干预的 Case 区间不覆盖重新训练种子的不确定性。

### 9.2 数据

- 单一数据集、单一 seed42 内部 Case 划分；Case 分组不等于患者身份审计。
- 无空 GT，空标注误检率为 N/A，不是 0%。
- BUS-BRA 用于训练后，其内部测试不再是外部验证；本研究没有外部队列。
- 官方内部 `valid_*` 存在 Case 交叉，本研究未复用，但这不证明本划分在患者层面完全独立。

### 9.3 指标

- HD95 以原图像素计，单空记 null 并单列；有限子集均值不能代表全队列。
- BFS 阈值只在验证集选择；测试前冻结，但测试结果不能反过来证明该阈值最优。
- 名义 MACs 不包含 BN、激活、池化、插值、softmax 与融合；时延不含 IO。
- 内存为采样快照，不是精确峰值。

### 9.4 医疗边界

- 本文所有结果均为非诊断科研；不提供良恶性、临床风险、治疗建议。
- 分割 Dice、权重加载成功、质量门禁 PASS 都不构成临床有效性或医院上线条件。
- 研究报告不进入临床分析/报告登记，不生成正式 PDF，不被 LLM 结论替代。

## 10 复现

### 10.1 代码与冻结哈希

| 项目 | 值 |
| --- | --- |
| 代码基线 | `b9bc973` |
| 训练源码复合 SHA256 | `9ab10530d4816d26f25ec3540bd8ae54969163750fc3ae02551cbb78de5482c7` |
| 数据清单 SHA256 | `358a8a8bd19404fa1f4aca24fa9b2e95394a83e5d1cbc3e9306fa8ed503177b0` |
| E3 checkpoint SHA256 | `e25d0e0ebd3d255dc4f95b4fc74d15ebfe58332fe833a1654f5727992dc3eecd` |
| 测试前选择 SHA256 | `2143e4278b5d8d0dea4e7cd10106ef1380e91e49d2cb184b6ba469e68e9e4374` |

哈希用于完整性追踪，不是数字签名、许可认证或临床批准。

### 10.2 命令

```sh
cd research/moe-unet
python3 -m venv .venv
uv pip install --python .venv/bin/python -r requirements.txt
PYTHONPATH=. .venv/bin/python -m pytest tests -q
```

训练（需要本地准备的数据与权重，未随仓库分发）：

```sh
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=research/moe-unet \
  research/moe-unet/.venv/bin/python -m moe_unet_research.run_suite \
  --manifest .data/moe-unet/prepared-busbra/manifest.json \
  --output .data/moe-unet/runs/busbra-controlled-v1
```

封存评测（已有输出或 suite 级 test 标记时拒绝重复）：

```sh
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=research/moe-unet \
  research/moe-unet/.venv/bin/python -m moe_unet_research.evaluate_suite \
  --suite .data/moe-unet/runs/busbra-controlled-v1 \
  --manifest .data/moe-unet/prepared-busbra/manifest.json \
  --output .data/moe-unet/runs/busbra-controlled-v1/evaluation-raw-bfs-v1
```

### 10.3 证据索引

| 内容 | 路径 |
| --- | --- |
| 冻结训练记录 | `.data/moe-unet/runs/busbra-controlled-v1/suite.json`、`training-*` |
| 封存评测报告 | `.data/moe-unet/runs/busbra-controlled-v1/evaluation-raw-bfs-v1/report/` |
| 逐图 test 结果 | `.data/moe-unet/runs/busbra-controlled-v1/evaluation-raw-bfs-v1/test/` |
| 机制干预 | `.data/moe-unet/runs/busbra-controlled-v1/mechanism-intervention-v1/` |
| 数据准备与审计 | `.data/moe-unet/prepared-busbra/`、`busbra-local-audit/` |
| 来源与许可快照 | `.data/moe-unet/source-audit/` |

## 11 结论

在 BUS-BRA 的内部 Case 分组评测中，三专家软路由（E3）取得了最高的平均 Dice，但相对固定平均（E2）的配对差在三个种子上为一胜两负，不能支持稳定优势。E3 相对单路径 U-Net（E0）的配对差三种子均为正，但该对比混杂结构、参数与优化，不能单独归因于路由。路由在全部测试图上由第三专家取得 argmax；专家独立解码差异明显，但共享 decoder 使其只能作为诊断性消融。几何分层显示收益更多出现在 large/complex，small 与边界距离问题未被稳定解决；BFS 收益极小且增加失败。冻结机制干预表明动态权重相对一个预定静态向量有小幅平均收益，而均权替代的大幅损失不能全部归因于失去动态选择。

本研究的价值在于受控协议、完整失败记录与证据分级，而不是证明某种结构在临床上更优。后续工作需要独立外部数据、更多训练种子、静态融合与门控置换等针对性对照，以及患者级身份审计；在这些完成之前，不应把本结果表述为外部验证、临床准确率或可部署能力。

---

## 参考文献

1. Ronneberger O, Fischer P, Brox T. U-Net: Convolutional Networks for Biomedical Image Segmentation. *MICCAI*, 2015. arXiv:1505.04597.
2. Gómez-Flores W, Gregorio-Calas MJ, Pereira WCA. BUS-BRA: A breast ultrasound dataset for assessing computer-aided diagnosis systems. *Medical Physics* 51(5):3110–3123, 2024. DOI: 10.1002/mp.16812. 数据：Zenodo 8231412, version 1.0, CC BY 4.0.
3. Al-Dhabyani W, Gomaa M, Khaled H, Fahmy A. Dataset of breast ultrasound images. *Data in Brief* 28:104863, 2020. DOI: 10.1016/j.dib.2019.104863.（仅历史背景，不参与本研究训练/测试。）
4. Jacobs RA, Jordan MI, Nowlan SJ, Hinton GE. Adaptive Mixtures of Local Experts. *Neural Computation* 3(1):79–87, 1991. DOI: 10.1162/neco.1991.3.1.79.
5. Shazeer N, Mirhoseini A, Maziarz K, Davis A, Le Q, Hinton G, Dean J. Outrageously Large Neural Networks: The Sparsely-Gated Mixture-of-Experts Layer. *ICLR*, 2017. arXiv:1701.06538.
6. Milletari F, Navab N, Ahmadi SA. V-Net: Fully Convolutional Neural Networks for Volumetric Medical Image Segmentation. *3DV*, 2016. DOI: 10.1109/3DV.2016.79.
7. Taha AA, Hanbury A. Metrics for evaluating 3D medical image segmentation: analysis, selection, and tool. *BMC Medical Imaging* 15:29, 2015. DOI: 10.1186/s12880-015-0068-x.

---

## 附录 A：claim–evidence 矩阵

完整矩阵见 [`claims.md`](claims.md)。正文中的每条结论都应能在其中找到 ID、证据文件与限制。

## 附录 B：图件来源

| 图 | 来源 |
| --- | --- |
| 图 1 | `evaluation-raw-bfs-v1/report/figures/01-raw-dice-all-seeds.png` |
| 图 2 | `evaluation-raw-bfs-v1/report/figures/02-paired-seed-trajectories.png` |
| 图 3 | `evaluation-raw-bfs-v1/report/figures/03-routing-dominance.png` |
| 图 4 | `mechanism-intervention-v1/figures/expert-feature-similarity.png` |
| 图 5 | `evaluation-raw-bfs-v1/report/figures/05-morphology-strata.png` |
| 图 6 | `mechanism-intervention-v1/figures/all-intervention-deltas.png` |
| 图 7 | `mechanism-intervention-v1/figures/third-weight-and-area.png` |

所有图件均为汇总图，不含 BUS-BRA 原始超声图或逐例预测对照图；它们不随仓库提交。

## 附录 C：E2 机制干预完整表

| 条件 | Case Dice 均值 ± seed SD | 相对 I0 | 95% Case 区间 |
| --- | --- | --- | --- |
| I0 | 0.862440 ± 0.005627 | 0.000000 | [0.000000, 0.000000] |
| I1 | 0.862440 ± 0.005627 | 0.000000 | [0.000000, 0.000000] |
| I4 | 0.862440 ± 0.005627 | 0.000000 | [0.000000, 0.000000] |
| I2-A | 0.126976 ± 0.112064 | −0.735464 | [−0.764338, −0.706118] |
| I2-B | 0.450460 ± 0.329074 | −0.411980 | [−0.430922, −0.393495] |
| I2-C | 0.536957 ± 0.058328 | −0.325483 | [−0.352401, −0.297927] |
| I3-A | 0.786328 ± 0.019610 | −0.076112 | [−0.090574, −0.061856] |
| I3-B | 0.835710 ± 0.020338 | −0.026730 | [−0.034805, −0.018946] |
| I3-C | 0.192839 ± 0.079043 | −0.669601 | [−0.704615, −0.635011] |
| I3-RMS-A | 0.844968 ± 0.009085 | −0.017472 | [−0.024058, −0.011155] |
| I3-RMS-B | 0.864514 ± 0.007131 | +0.002074 | [−0.000846, +0.005184] |
| I3-RMS-C | 0.207341 ± 0.104071 | −0.655099 | [−0.689077, −0.620828] |

E2 的 I1 与 I4 是 I0 的别名，未重复推理；E2 训练所得均权模型本身保持 0.862440，不能用 E3 的 I1 崩降证明均权架构本质不可行。
