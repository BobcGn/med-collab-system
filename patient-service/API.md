# patient-service 当前 API 参考

[模块说明](README.md) · [全局 API 索引](../docs/api-reference.md) · [网关规则](../api-gateway/API.md) · [身份服务 API](../auth-service/API.md)

本文按 `b556ebf` 工作基线的当前源码静态核对，覆盖 19 个 REST 路由。未启动服务或数据库，示例不是实测响应。职责与安全边界见 [SPEC](SPEC.md)、[架构](../architecture.md)和[医院 AI 职责政策](../docs/hospital-ai-boundary-policy.md)；患者服务不执行影像推理或生成正式报告。

## 1. 地址、格式与实际授权

- 默认直连：`http://localhost:8082`；端口可由 `PORT` 覆盖，见[配置](src/main/resources/application.conf)。
- 默认网关：`http://localhost:8088`，保留患者业务路径，例如直连和网关均为 `/patients/{id}`，不要再拼一层 `/patients`。直连 `/health` 是本服务健康检查；网关 `/health` 属于网关本身，没有通用 `/patients/health` 健康映射。
- 除 `GET /health` 外，全部路由要求 `Authorization: Bearer <JWT占位>`；本服务没有 WebSocket 路由。
- JSON body 使用 `Content-Type: application/json`。没有统一 `success/data` 封装：创建/详情/统计返回 DTO，列表返回裸数组，修改/删除多返回 `{success}` 或 `{successCount}`，业务错误为 `{code,message}`。
- [序列化配置](src/main/kotlin/Serialization.kt)：忽略未知字段、宽松解析、`encodeDefaults=true`、`explicitNulls=false`。默认非 null 值会编码，null 字段通常省略；不能要求响应永远包含所有可空键。
- 业务日期/时间 DTO 使用 `String`，不是 epoch；出生日期由 `LocalDate.parse` 解析（如 `2000-01-01`），就诊时间由 `LocalDateTime.parse` 解析（如 `2025-01-01T09:00:00`）。无统一时区约定，不要默认接受带 `Z`/偏移的时间。修改未主动维护 `updatedAt`。

### JWT 不等于医院授权

[Security](src/main/kotlin/Security.kt)验证 HMAC256 签名、issuer、audience、有效期，不逐请求确认账号实时状态或医院范围。[PatientService](src/main/kotlin/service/PatientService.kt)和[AuthClient](src/main/kotlin/service/AuthClient.kt)的**实际检查**如下，不能按注释中的“主治医生”推断权限：

| 操作 | 路由 / service 实际检查 |
| --- | --- |
| 创建患者 | 路由要求 JWT role 为 `admin/receptionist/doctor`；service 再向 auth 读取操作者（拒绝冻结/删除），要求数据库角色为 `admin/receptionist/doctor`；非管理员操作者医院必须等于请求 hospitalId；doctor 只能将 `attendingDoctorId` 设为本人；目标医生须为未删除/未冻结 doctor 且与患者同院 |
| 通用更新患者 | 路由要求 JWT role 为 `admin/receptionist/doctor`；service 的 `canModifyPatient` 再向 auth 校验：admin/receptionist 可改，doctor 仅当本人是主治医生；若换医生，验证该医生有效 |
| 状态更新、转移、visit、vitals、medical | 路由要求 JWT role 为 `admin/receptionist/doctor`；service 用 `canModifyPatient` 做主治医生/角色校验；visit 换医生验证有效性；转移额外校验新医生有效且与患者同院 |
| 详情、医院/病历号详情 | 仅 JWT；service 用 `canAccessPatientData` 校验：管理员任意，其他角色仅本院患者 |
| 列表、搜索、最近就诊、统计、科室/医生列表 | 仅 JWT；非管理员强制以 token 医院收敛查询范围，跨院 hospitalId 返回 403 |
| 删除、批量删除 | 路由 + service 双重要求 JWT role 为 `admin` |

非管理员写操作会核对操作者医院；读取操作者时拒绝冻结/删除账号。创建/转移验证新医生与患者同院，但不验证 department 与医生科室匹配。`canModifyPatient` 已使用原主治医生 ID 判断医生本人权限；`canAccessPatientData` 已用于详情读取。注意：JWT 中若没有 `hospitalId` claim，服务会回退向 auth 查询当前医院。

AuthClient 默认直接访问 `http://localhost:8081`，路由传入原 Bearer token。用户请求失败/解析失败会转为 null：权限判断可能因此失败，医生姓名查询则回退为医生 ID；不是所有 auth 故障都会对外报 502，也不保证附加姓名成功。批量用户接口已按 auth 的裸数组契约发送，列表姓名补充改为一次批量查询，不再逐条请求。

## 2. 请求 DTO 与字段

来源：[PatientDto](../shared/src/main/kotlin/dto/PatientDto.kt)、[枚举](../shared/src/main/kotlin/enums/PatientEnums.kt)、[Routing 内附属 DTO](src/main/kotlin/Routing.kt)。`?` 表示可为 null；除明确必填字段外，默认 null 的字段可省略。

### 2.1 枚举与 ID

| 类型 | 对外 JSON 值（大小写敏感） |
| --- | --- |
| `Gender` | `"M"`、`"F"` |
| `BloodType` | `"A"`、`"B"`、`"O"`、`"AB"`、`"Unknown"` |
| `Status` | `"Active"`、`"Discharged"`、`"Deceased"` |

路径 `{id}` 是患者记录 UUID；`{patientId}` / body.patientId 是医院病历号，二者不可混用。状态在数据库中以小写保存，对外 DTO 则转换为上述枚举名；统计 `byStatus` 键沿用数据库值，通常是小写。

### 2.2 创建 `CreatePatient`

| 字段 | 类型 | 必填 / 默认与行为 |
| --- | --- | --- |
| `hospitalId` | String | 必填；须等于目标医生医院 |
| `patientId` | String | 必填，医院病历号；重复检查包含已软删除记录 |
| `name` | String | 必填 |
| `gender` | Gender | 必填 |
| `birthDate` | String? | 默认 null，日期 |
| `phone`、`idCard` | String? | 默认 null |
| `department` | String | 必填，不会自动从医生科室推导 |
| `attendingDoctorId` | String | 必填，验证未删除/未冻结 doctor |
| `allergies`、`medicalHistory`、`familyHistory`、`chiefComplaint` | String? | 默认 null |
| `heightCm` | Int? | 默认 null |
| `weightKg` | Float? | 默认 null |
| `bloodType` | BloodType | 默认 `Unknown` |
| `status` | Status | 默认 `Active` |
| `firstVisitDate` | String? | 默认 null；创建时同时用它设置 firstVisitDate 和 lastVisitDate，缺省则均为 null，不自动设为当前时间 |

请求形状示例（虚构占位，未运行）：

```json
{
  "hospitalId": "医院ID占位",
  "patientId": "病历号占位",
  "name": "患者姓名占位",
  "gender": "F",
  "department": "科室占位",
  "attendingDoctorId": "医生UUID占位",
  "bloodType": "Unknown",
  "status": "Active"
}
```

### 2.3 通用更新 `UpdatePatient`

**body.id 仍为必填 String**，即使路径已有 ID，反序列化仍先要求该字段。service 随后用路径 ID 覆盖它；省略 body.id 不能被视为合法请求。

| 字段 | 类型 / 默认 |
| --- | --- |
| `id` | String，必填，随后被路径 ID 覆盖 |
| `name`、`phone`、`idCard`、`department`、`attendingDoctorId` | String? = null |
| `allergies`、`medicalHistory`、`familyHistory`、`chiefComplaint` | String? = null |
| `heightCm` | Int? = null |
| `weightKg` | Float? = null |
| `bloodType` | BloodType? = null |
| `status` | Status? = null |
| `lastVisitDate` | String? = null，按 LocalDateTime 解析 |

没有 hospitalId、patientId、gender、birthDate、firstVisitDate 更新字段。所有修改只写非 null 值，null/省略都表示保留，不能用 null 清空。空字符串不等于 null，未建立通用非空或医学范围验证。

```json
{
  "id": "患者UUID占位",
  "phone": "电话占位",
  "status": "Active"
}
```

### 2.4 附属修改与批量请求

| 路由使用的类型 | 全部字段 |
| --- | --- |
| 状态 Map | `status: String` 必填，调用 `Status.valueOf`；必须精确使用上述枚举名 |
| `PatientVisitUpdate` | `chiefComplaint/department/attendingDoctorId: String? = null`；无 id 字段 |
| `PatientVitalsUpdate` | `heightCm: Int? = null`、`weightKg: Float? = null`、`bloodType: BloodType? = null` |
| `PatientMedicalUpdate` | `allergies/medicalHistory/familyHistory: String? = null` |
| `PatientTransferRequest` | `newDepartment: String`、`newAttendingDoctorId: String`，均必填 |
| 批量删除 | 裸 `String[]`，例如 `["患者UUID占位"]`，不是包在对象内 |

存储限制见[Patients 表](src/main/kotlin/database/table/Patients.kt)：hospitalId/patientId/department 为 50 字符，name 为 100，phone 为 20，idCard 为 30，医生 ID 为 36；heightCm 会转换成 Short，weightKg 写 decimal(5,2)。这些不是已实现的请求校验或安全医学取值范围；越界、日期错误等可能在仓储阶段转为业务失败。

## 3. 响应 DTO

来源：[PatientDto](../shared/src/main/kotlin/dto/PatientDto.kt)、[PatientEntity](src/main/kotlin/database/entity/PatientEntity.kt)。以下为完整声明，不是响应采样；null 字段可被序列化省略。

### `PatientInfo`（创建及详情）

| 字段 | 类型 / 默认 |
| --- | --- |
| `id`、`hospitalId`、`patientId`、`name` | String |
| `gender` | Gender |
| `birthDate`、`phone`、`idCard` | String? = null |
| `department`、`attendingDoctorId` | String |
| `attendingDoctorName` | String? = null |
| `hospitalName` | String? = null，服务端从 auth 回填，失败回退医院 ID |
| `allergies`、`medicalHistory`、`familyHistory`、`chiefComplaint` | String? = null |
| `heightCm` | Int? = null |
| `weightKg` | Float? = null |
| `bloodType` | BloodType = Unknown |
| `status` | Status = Active |
| `firstVisitDate`、`lastVisitDate` | String? = null |
| `createdAt` | String |
| `updatedAt` | String? = null |
| `isDeleted` | Boolean = false |

创建与详情读取都会从 auth 回填 `hospitalName / attendingDoctorName`，失败时回退为医院 ID / 医生 ID。

### `PatientListItem`（所有患者列表）

| 字段 | 类型 / 默认 |
| --- | --- |
| `id`、`hospitalId`、`patientId`、`name` | String |
| `hospitalName` | String? = null，批量回填，失败回退医院 ID |
| `gender` | Gender |
| `age` | Int? = null，由出生日期和服务器当前日期计算 |
| `department`、`attendingDoctorId` | String |
| `attendingDoctorName` | String? = null，批量回填，失败回退医生 ID |
| `bloodType` | BloodType |
| `status` | Status |
| `lastVisitDate` | String? = null |
| `createdAt` | String |

列表不含完整出生日期、电话、身份证或病史。`GET /patients` 使用 `PatientPageResponse { patients, total, page, size }`；其他列表端点仍返回裸 `PatientListItem[]`。`PatientSearchParams` 仍未接入路由。

### `PatientStatistics`

- `total: Int`：所选范围的未删除患者数。
- `byStatus/byDepartment/byBloodType: Map<String,Int>`：按数据库状态、科室、血型分组，仅包含出现的键；血型 null 分组为 `Unknown`，状态键通常为 `active/discharged/deceased`。
- `recentPatients: PatientListItem[]`：同一范围内按 lastVisitDate 降序最多 10 条，**没有最近 7 天的时间过滤**；医生名同样尝试补充。null 日期的排序由数据库决定，不保证相同日期记录的次序。

其他写响应为同类型值 Map：`{success: Boolean}` 或 `{successCount: Int}`，不是新患者 DTO。

## 4. 全部路由、查询与检查

来源：[Routing](src/main/kotlin/Routing.kt)、[PatientService](src/main/kotlin/service/PatientService.kt)、[PatientRepository](src/main/kotlin/database/repository/PatientRepository.kt)、[AuthClient](src/main/kotlin/service/AuthClient.kt)。本节的成功状态码是源码分支，不代表运行验收。除健康外，均另有 JWT 401 和第 5 节通用错误的可能。

### 4.1 健康检查（公开）

`GET /health` 无 body/查询参数。执行数据库事务，统计全部患者实体（包括软删除）：

| 分支 | HTTP | `PatientHealthResponse` 字段 |
| --- | --- | --- |
| 数据库读取成功 | 200 | `status="ok"`、`service="patient-service"`、`database="connected"`、`patientCount: Long` |
| 数据库异常 | 500 | `status="error"`、`service="patient-service"`、`database="disconnected"`、`error: String?`（异常消息） |

patientCount/error 的 DTO 默认均为 null，空值可能省略。此路由不验证 auth 可用性或跨院权限。

### 4.2 基本记录写操作

| 方法与路径 | body | 源码正常响应 / 实际检查 |
| --- | --- | --- |
| `POST /patients` | `CreatePatient` | 201 `PatientInfo`；JWT role + auth 操作者角色均须 admin/receptionist/doctor；doctor 的 `attendingDoctorId` 必须为本人才可通过；医院+病历号已存在 409；医生无效 400/1202，医生医院不符 400/1201，无权限 403/1301 |
| `PUT /patients/{id}` | `UpdatePatient`，body.id 必填 | 200 `{success: Boolean}`；JWT role + auth 操作者角色均须 admin/receptionist/doctor；doctor 仅能改自己主治的患者；患者不存在 404；新医生无效 400/1202 |
| `DELETE /patients/{id}` | 无 | 200 `{success: Boolean}`，软删除；JWT role + service 均要求 admin；非管理员 403；记录不存在 404 |
| `DELETE /patients/batch` | 裸 `String[]` | 200 `{successCount: Int}`；JWT role + service 均要求 admin；逐项软删除，吞掉单项异常，不返回失败列表；无事务级全成全败保证 |

软删除行为并不一致：医院+病历号详情、列表、搜索、统计排除已删除记录，但按 UUID 的 `findPatientById` **不排除已删除记录**，所以详情仍可返回 `isDeleted=true`，后续修改或重复删除仍可能执行；创建的重复检查也包含软删除记录。没有对外恢复接口。

批量 DELETE 依赖 body；网关现已转发 DELETE body，经 `/patients/batch` 的裸 ID 数组可以到达本服务。

### 4.3 详情与列表（仅 JWT；非管理员收敛到本院）

分页参数统一按 `toIntOrNull()` 读取：缺省或不可解析时 `page=0`、`size=20`，从第 0 页开始。没有统一页大小上限、非负校验或稳定排序；负值等可能触发仓储错误，而不是约定返回空页。除明确说明的 recent/统计排序外，不能依赖返回顺序。除 `GET /patients` 返回分页对象外，其余列表都是裸 `PatientListItem[]`。

| 方法与路径 | 查询参数 | 源码响应 / 真实查询行为 |
| --- | --- | --- |
| `GET /patients/{id}` | 无 | 200 `PatientInfo`，按记录 UUID；不存在 404；非管理员读取外院患者 403；可能读到软删除记录 |
| `GET /patients/hospital/{hospitalId}/{patientId}` | 无 | 200 `PatientInfo`，医院+病历号精确匹配且未删除；不存在 404；非管理员访问外院 hospitalId 403 |
| `GET /patients` | `hospitalId/department/attendingDoctorId: String?`；`status: String?`；page/size | 200 `PatientPageResponse {patients,total,page,size}`；非管理员强制本院（跨院 hospitalId 403）；实际过滤优先级见下文，不是多条件 AND |
| `GET /patients/hospital/{hospitalId}` | page/size | 200 `PatientListItem[]`；非管理员仅能查询本院，跨院 403 |
| `GET /patients/department/{department}` | page/size | 200 `PatientListItem[]`；精确科室字符串；非管理员附加本院筛选 |
| `GET /patients/doctor/{doctorId}` | page/size | 200 `PatientListItem[]`；精确主治医生 ID；非管理员附加本院筛选 |
| `GET /patients/search` | `keyword: String` 必须出现；page/size | 200 `PatientListItem[]`；对 name/patientId/hospitalId 做包含式 SQL LIKE；非管理员附加本院筛选；缺关键词 400/1204，空字符串未拒绝 |
| `GET /patients/recent` | `days: Int = 7`、`limit: Int = 20`，不可解析回退默认 | 200 `PatientListItem[]`；lastVisitDate≥服务器 now−days，未删除，按 lastVisitDate 降序，limit 条；非管理员附加本院筛选 |
| `GET /patients/statistics` | `hospitalId: String?`（仅管理员），省略为全局 | 200 `PatientStatistics`；非管理员强制本院；统计定义见第 3 节 |

`GET /patients` 实现只选择一个分支：

1. 提供 `attendingDoctorId` → 仅按医生筛选；忽略 department/hospitalId。
2. 否则提供 `department` → 仅按科室筛选；忽略 hospitalId。
3. 否则提供 `hospitalId` → 仅按医院筛选。
4. 均未提供 → 所有未删除患者。

上述“提供”是非 null，不是非空。`status` 在路由被 `Status.valueOf` 解析，却在 service 中**未使用**：合法值不产生过滤效果，非法值仍会触发 400/code=400。通用列表没有读取 keyword/bloodType 参数；不能由 shared 搜索 DTO 推断支持它们。

### 4.4 状态、就诊、体征、医疗信息及转移

| 方法与路径 | body | 实际授权与行为 | 源码正常响应 |
| --- | --- | --- | --- |
| `PUT /patients/{id}/status` | 状态 Map | JWT 角色 + auth 数据库角色 admin/receptionist/doctor；doctor 仅限本人主治；患者不存在 404，缺 status 400/1204，非法枚举 400/code=400 | 200 `{success: Boolean}` |
| `PUT /patients/{id}/visit` | `PatientVisitUpdate` | JWT 角色 + `canModifyPatient`；换医生时验证目标医生有效；即使 body 为 `{}` 也更新 lastVisitDate 为本机当前时间 | 200 `{success: Boolean}` |
| `PUT /patients/{id}/vitals` | `PatientVitalsUpdate` | JWT 角色 + `canModifyPatient`；非 null 字段更新 | 200 `{success: Boolean}` |
| `PUT /patients/{id}/medical` | `PatientMedicalUpdate` | JWT 角色 + `canModifyPatient`；非 null 字段更新 | 200 `{success: Boolean}` |
| `PUT /patients/{id}/transfer` | `PatientTransferRequest` | JWT 角色 + `canModifyPatient`；新医生须有效且与患者同院，否则 400/1202 或 400/1201；患者不存在 404 | 200 `{success: Boolean}` |

`status`/`transfer`/`visit`/`vitals`/`medical` 的统一规则：admin/receptionist 可操作；doctor 仅当本人是患者主治医生。

当前[服务端 Routing](src/main/kotlin/Routing.kt)没有客户端可能声明的以下独立接口：`DELETE /patients/{id}/soft`、`PUT /patients/{id}/restore`、`PUT /patients/batch/status`、`PUT /patients/{id}/doctor`。不要把前端声明、shared DTO 或仓储函数视为已注册 HTTP API；实际删除、状态、医生变更分别以本节列出的路径为准。

## 5. 错误与状态码

来源：[PatientException](../shared/src/main/kotlin/exception/PatientException.kt)、[ExceptionHandling](src/main/kotlin/ExceptionHandling.kt)。业务错误字段为 `code: Int` 和 `message: String`；例如以下仅为形状示例：

```json
{
  "code": 1101,
  "message": "患者不存在"
}
```

| HTTP | code | 默认含义 / 注意 |
| --- | --- | --- |
| 404 | 1101 | 患者不存在；部分仓储查询异常也被统一转换为此异常，不一定真是记录不存在 |
| 409 | 1102 | 患者已存在 |
| 500 | 1103 | 创建患者失败，仓储可能附加具体原因（如日期/存储失败） |
| 500 | 1104 / 1105 | 更新 / 删除患者失败 |
| 400 | 1201 / 1202 / 1203 / 1204 | 医院 ID / 医生 ID / 科室 / 患者数据无效 |
| 403 | 1301 | 无权限访问患者数据 |
| 500 | 1500 | 未单独匹配的 PatientException；声明了 1302“不能修改他人负责的患者”，但当前流程未使用，若抛出也会进入这个兜底，并非已有 403/1302 契约 |
| 400 | 400 | `IllegalArgumentException`，如查询或状态 Map 的 `Status.valueOf` 失败 |
| 500 | 500 | `IllegalStateException`、普通 Exception 或其他 Throwable；message 可能含底层异常信息 |

JWT 拒绝通常是中间件 401，本模块未定义统一 JSON challenge。缺字段、类型错误、无效枚举等反序列化失败没有独立的完整错误规范，不能一律宣称为 400；未命中特定处理时可能进入通用 500。经网关还可能收到其 404/502，自有字段见[网关 API](../api-gateway/API.md)。

本页不包含已验收的异构 Map 响应；统计为可序列化 DTO，内部各分组为同类型 Map。包括这些 DTO 在内，所有运行行为均只作源码描述，不代表本轮完成服务、数据库、跨院隔离或网关端到端验收。
