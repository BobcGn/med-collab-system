---
id: segmentation-service
type: module-design
status: draft
title: UNet 训练验证与结构化分割服务
parent: med-collab-architecture
references: [hospital-ai-boundary]
tags: [unet, coursework, inference]
---

# UNet 训练验证与结构化分割服务

## 职责与已确认范围

Python 服务拥有影像解码、模型预处理与执行、mask 后处理、质量门禁及分割工件，不拥有业务账号、患者档案、报告定稿或自由问答。跨服务契约归 `med-collab-architecture`，医疗权限边界归 `hospital-ai-boundary`。

用户确认个人课程作业需要独立完成训练、评测、模型导出和平台推理闭环，不依赖研究生的模型交付。现已具备本地数据准备、训练、原尺寸评测、模型包导出与服务消费代码；训练边界归 `unet-training`。已完成本机 MPS 的 BUSI 训练、封存内部评测，以及真实模型经 Python/Kotlin 工具链生成科研 PDF 的验证；实验结果与限制归 `unet-training`，仍无患者独立或临床效度证据。

个人作业与正式 Agent 建设分别在独立分支进行。合并顺序是用户的工作安排，不改变服务契约，也不表示课程模型自动获得医院使用资格。用户已确认使用本机 Apple Silicon M5 / 32 GiB，首个任务为乳腺超声二值区域分割，结合 UNet、BFS 图搜索和视觉区域量化；不做良恶性分类。本次使用用户确认来源的公开 BUSI 镜像，许可声明、原始校验和冲突组清理归 `unet-training`；病例分组、课程完整评分标准与效果阈值仍未确认，不承诺尚未测量的精度或训练速度。

## 现有输入与模型契约

旧单张与顺序批量接口接收JSON；LOCAL_FILE、DATA_URL 和 HTTP(S) OBJECT_STORAGE 最终均由 Pillow 解码为单张栅格图。INLINE_REFERENCE 没有像素，执行时拒绝；尚无原生 DICOM、体数据、HU 窗宽窗位、物理间距/方向读取或多帧处理能力。旧配置的 Python 模态字段只要求非空并转大写；课程模型包则在加载、流水线及执行层严格限制 ULTRASOUND。

训练、评测与服务共享灰度/双线性拉伸、[0,1] 到 [-1,1] 归一化及 float32 概率恢复；mask 采用 nearest。概率不经 8-bit 图像量化，阈值化和四连通 BFS 过滤均在原图尺寸进行。旧配置多通道仍是灰度复制，不是真 RGB；课程包只支持单通道二值输出。

旧 unet2d_v1 包和裸权重路径固定构造仓库内 UNet2D（四级下采样、Conv/BatchNorm/ReLU、转置卷积与 skip 连接）；本地默认输入为 1×256×256、base_channels=32、单输出。裸权重接受原始 state_dict 或 state_dict / model_state_dict 包装，旧包消费其导出的tensor字典，严格匹配键和形状。不支持任意网络权重、TorchScript 或 ONNX 自动适配。新增的显式 MoE profile 仅支持下述被冻结身份，不改变旧路径或原UNet2D实现。

旧配置单输出取 sigmoid，多输出 softmax 后只取一个 lesion 通道，仍不是多类别结构化分割系统；默认允许随机前向和显式 mock 联调。课程包返回 target_region，固定 intended_use=research；weights_loaded 只证明加载，不证明精度。

通过 model.manifest_path / SEGMENTATION_SERVICE_MODEL_MANIFEST_PATH 加载课程包时，先校验 manifest、预处理版本、权重哈希与结构，再派生所有阶段共用的有效设置，强制 Torch、禁用随机权重，拒绝不匹配/缺失/损坏文件。尺寸、通道和概率阈值以包为准，不允许部署环境静默改写训练契约。原始 checkpoint 也使用受限 weights_only 加载。

旧unet2d_v1研究包无显式覆盖时，BFS默认最小区域为16原图像素以匹配评测；旧 Settings/local 为24，test TOML 为8，不是统一服务默认。显式 Settings 参数、自定义 TOML 或环境变量可覆盖。随仓库提供的旧 TOML 中默认 24 不视为课程显式覆盖。研究包总是取消物理间距，不能通过设置全局间距恢复未经标定的毫米。该旧设备路径不可用时仍可能回到CPU，实际设备由描述符记录；不得将此规则套用于下述固定MoE profile。

## 冻结 E3 seed42 MoE profile 与私有RPC

`moe_unet_soft_v1` 是单独、显式选择的研究包，不是可加载任意MoE的注册器。只接受原E3 seed42 best/epoch29，原checkpoint完整SHA为e25d0e0ebd3d255dc4f95b4fc74d15ebfe58332fe833a1654f5727992dc3eecd；同时检查内嵌schema/experiment/seed/epoch/原训练与数据摘要，再显式取model_state_dict。完整参数与BN缓冲区key/shape/dtype/有限性必须匹配，meta构造不消耗CPU RNG，strict assign后冻结参数、eval并保留整数buffer。旧UNet2D不改；服务内MoE复用它的共享模块并保留研究模型state命名/融合运算，不直接import隔离research包。

该profile固定1×256²、base32/expert64/router32、三种dilation残差专家与共享瓶颈GAP soft路由，融合post-residual后送共享decoder。必须实际MPS/FP32、原图float32恢复、>=0.5与四连通BFS64；冲突设置、设备不可用或允许MPS CPU fallback均拒绝，不随机补层/改strictness。通用export_bundle仅接受精确UNet2D，MoE准备工具只原字节复制指定PT并生成有独立架构身份的新manifest，不反序列化/重存权重。模型描述增加可空架构/路由/experiment/seed/epoch/权重与来源摘要/dtype/实际BFS，旧消费者字段保留。

单图策略经用户明确新增批准为`duplicate_single_return_first`：在RAM复制同一输入组成固定batch2，网络仅运行一次，只返回第一份；不混合用户、不产生第二条结果/观察。MPS的不同batch形状可造成浮点差异，因此batch是部署契约的一部分，而不是静默优化；manifest和响应描述实际inference_batch_size=2与策略，不为任何Case设特例、不改原阈值/BFS/容差。原batch1失败证据保留，新的完整原Val逐像素概率/门控及Raw/BFS门禁与实际HTTP门禁另存独立证据，不重写原研究缓存或将软件重复验证当新研究。

私有`/api/v1/research/segment`独立缺省关闭，以内部service token在JSON解析/模型获取之前鉴权；token不发送到浏览器。只接收受限的单帧、8-bit、不透明PNG/JPEG DATA_URL，拒绝旋转EXIF、超限或不支持模式；原始上传SHA、原W/H、实际模型来源、像素量和显式未校准null贯穿响应。mask/overlay只在内存编码，canonical mask hash定义为ASCII `mask-u8-v1:{H}:{W}:`加C-order uint8 0/1字节；空mask仍编码全0 PNG并返回质量FAIL，不能补形状或推断正常。

MoE profile拒绝旧`/segment`、`/segment/batch`和`/models/current`入口，避免匿名/旧患者路径绕过新科研边界；旧UNet行为保留。Python不拥有上传者身份或历史；JVM的资源级所有权、私有保存和临床隔离归`metric-service`。原研究源码、PT、数据/I0与旧UNet不变，服务实现与部署元数据不回写原训练来源。包加载、原Val数值门禁、合成权限测试均不赋予临床资格；真实医院账号/MySQL及浏览器验收仍独立，不能以软件测试替代。

## 输出的真实含义

区域返回 pixel_count、width_px、height_px、覆盖率、百分比边界框、采样轮廓和平均前景概率。课程包的 estimated_size_mm 为 null、severity 为 not_assessed，位置明确为图像象限；均不代表解剖定位或临床风险，前景概率未经临床校准。旧模式仍使用全局间距和规则派生值，不能视为患者特异标定。轮廓采样尚未证明保留完整拓扑。

/segment、/models/current 及工件 metadata 保留模型研究用途、支持模态与 bundle_manifest_sha256。消费方必须保留用途与单位，具体校验和报告映射由 `metric-agent-harness` 定义。

质量门禁对空 mask / 无区域返回 FAIL，低置信度或单区域覆盖过大返回 LIMITED，其余 PASS；PASS 不检查真实训练来源，随机/mock 输出也可能通过。结果状态与 HTTP 状态不同：质量失败仍可通过 HTTP 200 返回 failed payload。

默认保存 mask、overlay、result.json，即使门禁失败也可能产生工件。输出 mask 使用与区域一致的 BFS 清理结果；return_contour 和 return_mask 生效，return_metrics 仍保留旧行为。请求 ID 必须是安全单目录组件，工件目录原子预留且不可覆盖；重复 ID 在写入阶段返回存储500，不是幂等命中，失败可能留下部分目录，批量先前工件也不回滚。包内可追溯预处理/训练配置和权重哈希；元数据记录模型包哈希，但这不是对来源许可或效度的独立认证。/health 仅表示原始设置下的服务存活，模型通常仍在依赖首次解析时初始化，不是 readiness；工件路径不是 URL，当前无下载端点。

[API 参考](API.md)维护实际字段/错误和输出选项；配置与设备的操作差异见[手册](../docs/segmentation-service-operation-manual.md)。配置只选一个 TOML，未知环境回 local，环境覆盖后再派生包约束，无 dotenv 或热更新；不能把操作示例当作新的后端能力。

## 训练与服务边界

`unet-training` 拥有数据清单、训练选择、评测和模型导出；它复用本模块的模型、变换、BFS 与模型包契约，而不是另写推理前处理。评测通过不改变 `hospital-ai-boundary` 的权限范围。离线空标注可正常评分，在线空预测仍失败/复核，不推断患者正常。

## 已知安全与运行限制

旧原始输入仍缺少统一字节/像素/批量限制、本地目录与远程 URL 白名单及服务鉴权。配置的推理超时尚未落实到执行取消，批量异常可中止整批；工件可能含患者身份信息，不能公开暴露路径或把真实患者资料直接用于课程实验。

现有回归覆盖合成训练/导出、受限权重加载、部署配置、原尺寸离线/API 一致、BFS、工件安全及用途/模态失败边界。本机 MPS 已通过合成与真实模型的离线/API 概率一致性验证；真实受控链路验证生成了明确非诊断的科研 PDF，但未验证数据库登记及完整前端/鉴权流程。BUSI 已完成封存内部评测，结果仍受数据划分、单种子和误检限制；质量门禁 PASS 不是临床效度证明。
