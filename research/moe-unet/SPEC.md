---
id: moe-unet-research
type: module-design
status: draft
title: 隔离的 BUS-BRA MoE-U-Net 受控研究
parent: med-collab-architecture
references: [hospital-ai-boundary, unet-training, segmentation-service]
tags: [research, moe, non-diagnostic]
---

## 职责与边界

本模块只拥有非诊断科研的独立数据派生、E0–E3模型、训练/验证记录和离线指标，不拥有生产推理、患者业务或临床报告权限。医疗用途约束归 hospital-ai-boundary；历史UNet训练与封存事实归 unet-training，不能被新研究覆盖或重新调参。研究模型不冒充既有unet2d_v1包，也不修改服务API、DTO和加载器。

## 实验可比性

E0独立复现UNet2D；E1串联普通瓶颈残差块匹配E2参数预算；E2使用三个dilation=1/2/3的并行轻量残差专家并平均；E3相同专家加每图softmax路由。共享模块构造顺序相同，使相同seed下的共享参数初值一致。不同感受野只是结构假设，不是已证实的病灶语义分工。E3多出的路由参数和MACs据实报告，不能宣称完全相等。

用户确认BUS-BRA作为主实验队列，公开Case分组、来源Pathology分层、split seed42固定70/15/15。三个训练种子42/43/44共享同一划分。官方内部valid_*有Case泄漏，故不复用；不依赖任何测试表现重建划分。已知4条CSV高度错误保留样本，派生清单记录原值和实际解码尺寸，原文件不改。

全部组使用256平方、base32、batch2、FP32、Adam lr0.001、逐图BCE+SoftDice及确定性成对翻转；以原尺寸val raw macro Dice严格改善选best，同分保留较早epoch。30epoch/patience8是相同最大预算，不代表实际训练轮数相等。先四组小数据各1轮，再串行12个正式run，异常则停止，不隐藏失败。

## 证据与工件

清单、数据副本、配置/源码/依赖哈希、逐轮和逐图记录、best/last checkpoint及失败信息彼此可追溯。输出必须新目录；拒绝覆盖已有run；队列检查源代码/配置/清单冻结摘要，避免混合协议。数据与实验工件在忽略目录，原件只读；代码配置和协议可版本化，但未经授权不提交。

概率恢复和指标使用原图尺寸。用户确认raw与BFS分开，BFS只在新val的[1,16,64,256]候选中选择，严格最大macro Dice、同分偏小；旧BUSI的1024阈值不迁移为新默认。全部12个best权重与选择记录冻结前不能执行test；suite级排他开始标记阻止自动重复。训练源码逐文件快照与新增评测代码分别认证，不能因新增模块篡改训练来源；清单、权重、代码/协议变动即停止。

HD95以像素为单位，单空失败显式保留，不通过丢弃失败伪造均值。BUS-BRA无空GT，该队列的空标注误检率必须为null/N/A。面积比例25/75分位与紧致度75分位仅由train预定义几何分层，不以test结果改口径。每个test图保留raw/BFS预测和GT；专家完整瓶颈特征及共享decoder独立解码作为诊断性消融保存，不声称专家是独立训练或具医学语义的模型。

计算量明确为Conv/ConvTranspose/Linear名义MACs及2FLOPs/MAC，不包含全部算子；时延明确warmup、同步、batch与是否含IO。MPS批末内存快照最大值不冒充全机或精确分配器峰值。Case分组一致性不等于临床患者身份审计；本数据用于训练后也不再是独立外部验证队列。

## 证据现状与隔离课程模块

本模块的训练源码、配置与协议可版本化；数据副本、checkpoint、逐图NPZ与生成图件位于Git忽略目录，不随仓库分发。12个best checkpoint、3444份逐图test NPZ、post-evaluation-audit与E3模型包manifest已因工作树删除而丢失；留存的是冻结汇总、机制干预表与图件，报告数值据此写成，逐图结果不再可复算。现状与影响归 `research/moe-unet/report/artifact-status.md`，本目录不复制第二份清单。

课程知识图谱/检索不进入训练输入、不产生诊断或风险关系，由独立只读模块 `research/evidence-graph` 实现：它索引本模块与其他模块的溯源记录，可从结论追到证据文件、从训练run追到评测与数据划分。
