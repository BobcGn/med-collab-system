---
id: metric-service
type: module-design
status: draft
title: 影像业务与结果登记
parent: med-collab-architecture
references: [hospital-ai-boundary]
---

# 影像业务与结果登记

## 职责

拥有影像、分析结果和报告的业务记录与查询/下载入口，以及 HTTP / WebSocket AI 请求和文件式会话历史。分析与 PDF 工具的受控执行边界归 `metric-agent-harness`；医疗职责归 `hospital-ai-boundary`。

## 边界

不在 JVM 内训练或加载 Python UNet，不将 LLM 文本作为分析事实，不自行把前端身份字段视为授权。工具 payload 与数据库 DTO 是不同层次：前者可含区域、图例和解释性字段，后者是持久化契约；二者不能靠自由文本相互替代。

生成、确认与登记的实际关系由 `med-collab-architecture` 记录。受控流水线在报告校验通过后，以**单个数据库事务**同时 upsert `analysis_results` 与 `reports`，并写入版本化参考报告草稿（canonical payload + SHA-256 + schema_version）；登记失败会删除本次生成的 PDF 并返回失败。独立的 analyses / reports 写入接口仍存在，按同 ID upsert；参考报告只读接口按医院范围。图节点仍不由路由执行；没有 requestId 级幂等、取消/恢复或进程崩溃后的可靠恢复，不能把重试称为恢复原运行。参考报告支持单级审批（实时身份/医院校验、角色 allowlist、append-only 事件、版本哈希绑定）；`METRIC_REPORT_APPROVAL_REQUIRED` 默认关闭，开启后旧正式报告登记被拒，唯一入口是审批晋升。不含法定电子签名、执业证书编号、多级审批或撤回/重开。

## 独立科研资源边界

`METRIC_RESEARCH_SEGMENTATION_ENABLED`缺省关闭的新科研路径与旧Agent/分析/报告表分离。JWT后每次再向auth验证当前账号未冻结/删除、subject一致及所属医院有效，不信请求owner/hospital或JWT内自报医院。专用SQL按owner AND hospital限定列表、详情、工件、关联和删除，工件join成功后才查私有UUID文件。目录/文件权限、SHA/长度及NOFOLLOW校验是完整性约束，不把不透明ID当访问能力。

仅上传原始受限PNG/JPEG，先推理再可选关联。有效上传的质量失败/服务失败也保留专用私有历史，未关联不清理、无TTL；服务端允许列表限定明确批准的既有虚构测试UUID/医院，再向patient核对，不能凭名字推断虚构身份。绑定/解绑/改绑仅更新关联和审计，不推理、不改源/模型/栅格或授予他人读取。列表为空不妨碍未关联使用。

私有RPC响应须满足固定模型身份、无路径/临床量、原尺寸PNG/canonical hash和像素测量，公开DTO单独显式序列化null。前景概率均值与confidence=null是不同字段；新失败不以旧结果、mock或LLM顶替。旧本地分析/PDF影像读取拒绝私有科研目录及其符号链接别名，避免以旧文件路径绕过新owner授权。

删除与完成共享同一owned-row锁；删除在锁内读取最新工件集合并清理，完成输给删除时清理新副本。初始入库失败补偿刚写原图，部分写失败清理新文件。但SQL与文件系统仍非原子事务，进程崩溃/磁盘错误可留下pending或完整性异常，需人工恢复；不自动重跑或伪造完成。真实MySQL、既有医院测试账号/允许列表与浏览器验收尚未完成。

## 已知限制（旧业务路径）

请求标准化未将医院与患者绑定到已验证的操作者范围，并会补 unknown 标识；会话历史按医院/会话名存文件不等于医院授权。普通 CRUD、会话和报告下载直连未包路由认证，AI HTTP/WS 只手工验 JWT；安装插件和网关验签不构成这些路径的资源授权。报告下载只做词法目录范围检查，不是符号链接/真实路径或医院授权验证。

受控流水线与独立登记接口都只写入 shared analysis/report DTO，缺少完整用途、模型、区域和工件审计字段，不能将入库成功当作完整受控证据保存。部分影像写入和响应编码有已知缺口；[API 参考](API.md)明确源码声明、真实类型和未运行验收项，不以路由存在证明业务正确。

用户确认登记和安全需补强；当前规格不承诺任意业务 CRUD 或会话读写已满足医院生产隔离。检验受控链路时，必须同时覆盖成功、结构化分析失败和跨服务字段不一致，而不能只看 PDF 是否存在。

## 2026-12 路由授权修订（draft → 已实现）

- `/images`、`/analyses`、`/reports`、`/conversations` 统一纳入 `authenticate("jwt")`。
- 写操作（上传影像、删除影像、创建分析、创建报表、保存/删除会话）要求 `doctor/admin`；读取允许任意已认证角色。
- `POST /ai/analyze-and-report` 与 `WS /ws/ai-agent` 要求 `doctor/admin`。
- 科研端点要求 `doctor/admin`，nurse/receptionist 返回 403 `RESEARCH_ROLE_NOT_PERMITTED`。
- 会话医院归属取自 JWT `hospitalId` claim，不再信任客户端传参。
- 报告审批角色检查已存在（默认 `doctor,admin`）；`METRIC_REPORT_APPROVAL_REQUIRED` 默认关闭属于运营配置，生产部署应按机构要求开启。

## 2026-12 表结构与兼容修订

- `MedicalImages.status`、`AnalysisResults.status`、`Reports.status` 由 `text + default` 改为 `varchar(20) + default`，满足 MySQL 8 严格模式；既有部署在启动执行 `createMissingTablesAndColumns` 时会做列类型变更。
- `MetricService.createMedicalImage` 返回生成的影像 ID（不再返回 `InsertStatement`），修复 POST /images 响应序列化失败；创建时写入 `patient_name`。
