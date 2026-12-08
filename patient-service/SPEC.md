---
id: patient-service
type: module-design
status: draft
title: 患者业务与访问边界
parent: med-collab-architecture
---

# 患者业务与访问边界

## 职责

拥有患者档案、查询与统计，以及就诊、转诊、状态、生命体征和医疗信息操作。路由负责接入，PatientService 负责业务判断，repository 负责存储；用户信息补充通过 AuthClient 获取。

## 边界与限制

患者业务不执行影像推理，不生成模型解释或正式 PDF，不直接操作其他服务的数据表。跨模块依赖见 `med-collab-architecture`。

接口已有 JWT 认证和部分角色规则，但不同操作的资源授权不一致；医院/患者 ID 由调用方提供，不能把认证成功等同于允许读取或修改任意医院的患者。AuthClient 中存在访问判断函数，但当前未贯穿所有读写路径。创建、普通更新、状态和转移实际要求 admin/receptionist，并非注释中的主治医生；读取、删除及部分附属修改仍只有 JWT，操作者医院没有完整绑定。

AuthClient 当前固定 localhost:8081，网关地址配置不会改变该依赖。筛选、软删除、批量请求和角色的实际差异见 [API 参考](API.md)，不能将客户端声明或仓储能力当作已注册接口。

用户已确认真实医院场景下的身份范围校验仍需补强。现阶段规格不承诺院际隔离已成立，也不把前端筛选作为授权。删除、批量操作与附属医疗记录修改应和普通患者读写采用同一资源范围原则；具体院方授权矩阵尚未确认。

## 2026-12 授权与建档规则修订（draft → 已实现）

- 建档角色：`admin/receptionist/doctor`。医生只能将 `attendingDoctorId` 设为自己；admin/receptionist 可指定同院任意有效医生。操作者与主治医生均需通过冻结/删除校验。
- 修改规则：`admin/receptionist` 可修改任意患者；`doctor` 仅可修改本人主治的患者。适用路由：`PUT /patients/{id}`、`/status`、`/visit`、`/vitals`、`/medical`、`/transfer`。
- 删除规则：`DELETE /patients/{id}` 与 `/patients/batch` 仅 `admin`。
- 范围规则：非管理员读取详情限本院；列表、搜索、最近就诊、统计强制以 token 医院过滤。
- 转移校验：新主治医生必须有效且与患者同院。
- 列表姓名回填改为一次批量调用 auth `POST /users/batch`，消除逐条 N+1。

## 2026-12 响应增强

- `PatientInfo`/`PatientListItem` 增加 `hospitalName`；服务端批量从 auth 回填医院名与主治医生姓名（医生名一次 `POST /users/batch`，失败回退 ID）。
- `GET /patients` 改为 `PatientPageResponse { patients, total, page, size }`，`total` 由同过滤条件的 count 查询得出；其他列表端点保持裸数组。
