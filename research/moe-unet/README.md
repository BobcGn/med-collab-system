# MoE-U-Net：隔离医学影像分割实验

仅非诊断科研，不生成良恶性判断、临床风险或治疗建议。研究约束见 [SPEC.md](SPEC.md)；实验结果必须以实际运行记录为准。

## 当前范围

- E0：既有UNet2D结构的独立实现，不加载历史权重。
- E1：参数匹配的普通卷积串联瓶颈对照。
- E2：三个不同感受野的并行专家，固定平均。
- E3：相同专家，可学习每图soft routing。

默认参数：E0 7,762,465；E1/E2 8,073,505；E3 8,090,020。E3路由额外16,515参数（相对E2约0.205%）。不是完全等参数，也不是稀疏Top-k模型。

## 安装与合成测试

Python3.11+，macOS Apple Silicon的正式配置要求MPS，无CPU静默回退。

```sh
cd research/moe-unet
python3 -m venv .venv
# 使用pip或uv向该独立环境安装requirements.txt
uv pip install --python .venv/bin/python -r requirements.txt
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=. .venv/bin/python -m pytest tests -q
```

本机首次环境由历史可用环境做APFS独立写时复制，移除克隆的生产服务editable链接，再单独安装SciPy；未修改原环境。始终使用`.venv/bin/python -m ...`，不使用可能含旧shebang的复制脚本。实际依赖版本另随run记录。

## 数据与启动

完整官方来源、数据质量与衍生清单规则见 [dataset-protocol.md](dataset-protocol.md)。先准备到研究工作区的`.data/moe-unet/`，不能把主工作区原始数据移动或覆盖。准备函数拒绝已存在目标，不下载数据。数据摘要必须与本地审计清单相符。

从仓库根目录运行，实际清单/输出路径以当次准备结果为准：

```sh
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=research/moe-unet \
 research/moe-unet/.venv/bin/python -m moe_unet_research.run_suite \
 --manifest .data/moe-unet/prepared-busbra/manifest.json \
 --output .data/moe-unet/runs/busbra-controlled-v1
```

队列先完成四组试跑，成功后才串行执行3种子×4组；训练CLI无test参数。输出目录必须不存在；失败后保留现场，不使用同一目录重跑或自动调参。`--pilot-only`只运行试跑。

## 产物

每个run保存配置/源码和清单摘要、依赖、参数/计算量/时延、每轮loss和验证指标、最佳与最后checkpoint、最佳逐图验证记录、路由权重/熵及专家特征差异、结果或失败信息。`suite.json`记录队列状态。权重是独立科研checkpoint，不是生产模型包。

训练入口只执行train/val，不能把试跑或验证分数当测试结果。独立评测入口先完成全部12份val BFS选择、校验保存的raw验证分数，再封存后执行test：

```sh
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=research/moe-unet \
 research/moe-unet/.venv/bin/python -m moe_unet_research.evaluate_suite \
 --suite .data/moe-unet/runs/busbra-controlled-v1 \
 --manifest .data/moe-unet/prepared-busbra/manifest.json \
 --output .data/moe-unet/runs/busbra-controlled-v1/evaluation-raw-bfs-v1
```

已有输出或suite级test开始标记时拒绝自动重复。test开始前的选择、权重、数据、源码和协议哈希全部写入冻结记录。每个test图的Raw/BFS结果与E2/E3完整专家特征/共享decoder概率保存为本地NPZ，三种子汇总保留缺失值与全部失败。尚未实际运行的评测和外部验证均不虚报完成。课程知识图谱/检索已作为独立只读模块 `research/evidence-graph` 落地（不进入训练输入、不产生诊断关系）；其运行数据接入仍未完成，见该模块 README。

## 引用

BUS-BRA: Gómez-Flores, Gregorio-Calas, Pereira. Medical Physics 51, 3110–3123 (2024), DOI [10.1002/mp.16812](https://doi.org/10.1002/mp.16812)。数据版本：Zenodo [8231412](https://zenodo.org/records/8231412)。保留随包LICENSE及Zenodo CC BY4.0记录；不把作者代码GPL许可当数据许可。
