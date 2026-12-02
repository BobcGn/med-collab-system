---
id: med-collab-architecture
type: architecture-design
status: draft
title: 医工创新平台架构与模块边界
parent: med-collab-goals
references: [hospital-ai-boundary]
tags: [architecture, contracts]
---

# 医工创新平台架构与模块边界

## 运行拓扑与真实依赖

Kotlin 2.2.21 / Ktor 3.3.2 服务使用 Java 21、Gradle、Exposed 与 MySQL 协议数据库；React 19 / Vite 8 和 Python 3.11+ / FastAPI / PyTorch 各自独立构建。Koog 当前依赖为 0.5.1。

- 浏览器 REST 通常经 `api-gateway` 转发至认证、患者或影像服务；客户端存在 metric 直连回退。通知与 AI WebSocket 直连 auth / metric，网关当前没有 WebSocket 代理，不能宣称所有访问都经过网关。
- `auth-service` 拥有身份、组织及通知；`patient-service` 拥有患者业务，通过 HTTP 向 auth 获取用户信息。
- `metric-service` 拥有影像业务、分析/报告记录与会话历史；通过 HTTP 调用 `segmentation-service`，其内部 Agent 边界由 `metric-agent-harness` 定义。
- 四个 Kotlin 服务编译依赖 `shared`。Python 不依赖 Kotlin 运行时；跨语言接口由两侧契约镜像表达，而不是直接共享 Kotlin DTO。
- Python 负责预处理、模型运行、后处理、质量门禁与分割工件；metric 负责业务接入、跨服务校验及 PDF 消费。独立 Python 推理边界符合训练生态与运行依赖隔离；业务 JVM 不承载训练依赖。

这是实际调用方向，不表示每个依赖都经过完整安全验证。

## 跨服务契约

`POST /api/v1/segment` 使用 snake_case JSON，传递请求 ID、医院/患者身份、模态、影像引用与输出选项；返回身份、模型描述、耗时、质量门禁、区域和工件位置。Kotlin 由 SegmentationServiceClient 镜像该契约。

该客户端显式采用 HTTP/1.1 访问 FastAPI/Uvicorn。JDK 默认的明文 h2c 升级曾在真实 Uvicorn 联调中导致空 body / HTTP 422，而原 JDK 模拟服务器未暴露此行为；因此禁用该升级，并保留请求头回归与真实服务集成验证。这不改变 JSON 契约或其他服务的传输策略。

调用方当前要求身份/模态匹配、completed + PASS、weights_loaded、非 mock 且区域非空；这只是运行接收条件，不是模型准确率或临床适用性证明。更严格的模型与测量语义见 `segmentation-service`。课程模型的 research 用途须贯穿 Python、Kotlin payload 和报告，不得因丢失标记而进入旧临床指标映射；其职责边界归 `hospital-ai-boundary`。

独立科研路径不复用上述受控报告接收分支：浏览器登录后访问网关`/metric/research`（显式直连配置用metric `/research`，服务保留`/metric/research`别名）；metric通过HTTP/1.1调用Python私有`/api/v1/research/segment`。两端独立缺省关闭，内部服务token与用户JWT分离。Python返回无文件路径的内存PNG、原尺寸像素与来源；metric验证契约/栅格后以专用记录和私有blob保存，React消费camelCase且保留null。新路径不调用Koog/LLM、旧分析登记或PDF。用途与医疗边界仍归`hospital-ai-boundary`，具体模型/像素归`segmentation-service`，资源权属归`metric-service`，客户端校验归`research-segmentation-client`。

修改接口时必须一起检查 Python schema、Kotlin 客户端、工具 payload、相关 shared DTO 和前端消费者；边界原则以 `hospital-ai-boundary` 为准。当前工具/写入和普通 GET 的多态序列化并不统一，不能假设 DTO 名称相同就能跨边界原样回传，具体约定归 `shared`。不要让前端重新拼造模型结论，也不要把 GPU/Python 依赖直接塞入业务 JVM。

## 工件与登记不是同一事务

旧分割路径将mask、overlay和结果快照写入Python目录；metric的报告工具先生成PDF。受控流水线随后在**单个数据库事务**内登记分析与报告、写入版本化参考报告草稿（canonical payload + SHA-256）并返回payload。独立科研RPC仅在内存编码，实际新副本由metric私有存储持有，不能套用旧路径/登记说明。浏览器仍可通过确认分析和登记报告调用持久化 API，但同 ID 为 upsert。Koog 图仍不由路由执行；其“登记”节点现在调用与执行路径相同的真实登记函数。登记失败会删除本次生成的PDF。

因此“生成成功”“用户已确认”“数据库已登记”仍是不同事实：分析与报告行同事务写入，但PDF写入与数据库事务不是一个原子操作，进程崩溃等非异常中断仍可能留下孤立文件；没有requestId级幂等或跨步骤恢复，重试会产生新的分析/报告 ID 和 PDF。工具 payload、shared 持久化 DTO 和前端转换保留的信息不同，不构成完整科研审计链；具体缺口由对应模块说明。现有会话 JSON 也不是 Agent checkpoint。共享路径只在显式挂载/同机约定下可跨服务使用，工件路径不等于可公开下载的 URL。

## 参考报告与审批责任链

受控流水线在登记事务内写入版本化参考报告草稿（canonical payload + SHA-256 + schema_version）。审批接口实时校验账号/医院与角色 allowlist，append-only 记录审批人、角色、决定与内容哈希；晋升接口只在 `approved` 且重算哈希与审批事件一致时，用已批准 payload 重新渲染正式 PDF，并写入 `reports` 与 `formal_report_links`（1:1）。`METRIC_REPORT_APPROVAL_REQUIRED` 默认关闭；开启后旧 `POST /reports` 正式类型被拒，流水线不写报告行，正式报告唯一入口是晋升接口。科研 `_RESEARCH_REPORT` 不受影响。该机制是账号级单级审批，不构成法定电子签名、执业资质认证或多级审批，也不补全旧业务路径的医院隔离。

## 安全与验证边界

代码包含 JWT、部分角色检查、路径检查和质量门禁，但不能声称已实现完整医院隔离。用户已确认身份范围校验、审计与登记可靠性需补强；旧metric请求仍接受客户端身份并填充unknown默认值，旧Python原始影像路径、远程URL和访问身份仍缺少完整受控范围约束；工件命名与覆盖约束已由分割模块收紧，但不构成服务鉴权。

新科研资源另有JWT、实时auth账号/医院校验和owner AND hospital资源谓词，不能据此声称旧CRUD或全医院隔离已完成。持久化仍跨SQL与文件系统，不承诺全局原子事务或可靠恢复；缺省关闭、合成/H2验证及公开Validation像素门禁也不是实际医院账号、MySQL、浏览器和部署验收。

现有启发式指标与真实训练模型必须可区分；“确定性”只说明执行方式，不自动证明医学含义。当前源码中的默认本地启发式结果仍可生成标为正式的 PDF，这一事实不构成对其临床使用的认可。

默认端口及启动操作以 README 和 scripts/quick-start.sh 为入口；启动脚本构建时跳过测试，不能用启动成功替代验证。Docker/跨容器路径、医院部署与真实数据授权尚未验收。现有 Dockerfile 构建输入缺失、非 root/健康检查未显式配置，Compose 仍含明文口令；名为 Docker Build 的 CI job 仅文本检查且漏匹配 Dockerfile.*，不构成镜像构建/运行证据。

## 交付门禁

PR 流水线将 shared 与四个 Kotlin 服务的测试失败作为阻塞，而不是允许失败后继续报绿；共享 DTO 变化同时触发前端构建，门禁配置自身变化也触发相关检查。

自动 PR 评论任务在各自 job 申请 `pull-requests: write`；需要检出代码的任务另申请 `contents: read`。权限不提升到全流水线，保留 `pull_request` 事件，不使用 PAT 或 `pull_request_target`，避免修复评论 403 时扩大其他作业的写权限；fork PR 仍受 GitHub 令牌策略限制。

Python 门禁使用 CPU PyTorch 和训练依赖运行合成测试，并检查 JUnit 中核心训练、指标与模型包测试确实执行且没有跳过或失败，避免可选依赖缺失产生假绿。公共 CI 不需要原始数据、研究权重或医院数据库；真实 MPS/模型联调属于单独的显式验收证据，不能由构建成功替代。

## 文档权威关系

`hospital-ai-boundary` 是从现有政策原地采纳的节点。规格承载边界和设计理由；[文档索引](docs/README.md)、[API 索引](docs/api-reference.md)、模块 README 与[操作手册](docs/segmentation-service-operation-manual.md)按路由、schema、构建清单和脚本维护操作事实，不建立第二套医疗规则。[集成计划](docs/unet-ai-chain-integration-plan.md)是历史方案与实现对照，不是运行契约；已否决的 LLM/mock 失败替代、旧协议及尚未实现能力不得重新作为现状。发生冲突时显式核对源码与所属规格，不以模板功能表或前端 helper 推定端点存在；文档同步不自动激活 draft。
