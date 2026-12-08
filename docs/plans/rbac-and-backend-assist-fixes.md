# 跨服务 RBAC 加固 + 后端配合改进 修复计划

分支策略：**2 个分支**。
- 分支 A `fix/rbac-hardening`：跨服务 RBAC 加固（含 shared 角色常量、医生建档放宽）。
- 分支 B `feat/backend-assist`：5 项后端配合改进，基于 A 之上（分页与名称回填依赖 A 修复的批量接口）。

第 0 步（实现开始时）：将本计划复制到 `docs/plans/rbac-and-backend-assist-fixes.md`，随实现同步勾选进度。

探索已确认的关键事实（修正题目中两处描述）：
- auth-service `WebSockets.kt:8-13` 已有框架级 `pingPeriod=20s`（浏览器自动回 pong），WS 心跳只差应用层兜底（B5，改动很小）。
- shared 已存在未被引用的 `PatientPageResponse`（PatientDto.kt:125-130），其 `patients/total/page/size` 字段与前端 `parseCollectionResponse(result,'patients',…)` 现成兼容（collection.js:12-14 支持 `total`）。
- `patients.department` 存的是**科室名文本**（非科室代码），因此患者名称回填实际只需补 `hospitalName`；`attendingDoctorName` 已有占位（entity 映射处 TODO，PatientEntity.kt:58/105）。
- `AuthClient.getUserInfos` 的 body 形状（`{userIds:[]}`）与 auth-service `POST /users/batch`（期望裸数组，Routing.kt:303）不匹配，当前必然失败且零调用。

---

## 分支 A：跨服务 RBAC 加固

### A0. shared — 统一角色常量（其他步骤的前提）
- 新建 `shared/src/main/kotlin/enums/UserRoles.kt`：`object UserRoles { const val ADMIN/DOCTOR/NURSE/RECEPTIONIST; val VALID_ROLES; fun isAdmin(role) }`。**保持字符串字面量协议不变**（仅引入常量，不改 DTO 序列化）。
- 替换散落字面量（调用点清单）：
  - auth-service：`UserService.kt:24,537`（白名单）、`740-741`（rolePermissions）、`809-830`（canPerformAction）、`Routing.kt:112`；**`UserEntity.kt:30-35` 与 `UserRepository.kt:543-548` 的前缀↔role 双向映射改为同源引用**（最易漂移处）。
  - patient-service：`AuthClient.kt:75,83,126,136,160,165,185,193`。
  - metric-service：`ReferenceReportSettings.kt:6,23`。
- shared 测试：`shared/src/test/` 新增常量/映射一致性测试（前缀映射 roundtrip）。

### A1. auth-service
1. **注册禁止自封 admin**：`UserService.registerUser`（:22-66）——`role=="admin"` 直接拒绝（复用 `AuthException.PermissionDeniedException` 或 RoleInvalid），admin 账号仅可由既有 admin 经 `POST /users` 创建。先写失败测试：公开 `POST /register` 带 `role=admin` → 403。
2. **JWT claims 扩展**：`UserService.kt:192,844` 两处 `generateToken` 增加 `hospitalId`、`deptCode`、`fullName` claims（`JwtUtil.generateToken` 已支持任意 claims，无需改 shared）。供下游服务免查库做院科范围判定。
3. **操作者校验统一模式**：路由层从 `call.principal<JWTPrincipal>()` 取 operatorId（subject）+ role/hospitalId claim，service 方法全部追加 `operatorId/operator` 参数：
   - `PUT /users/{id}/info`（Routing.kt:439-446）：本人可改 `fullName`；`role` 字段仅 admin 可改且走枚举校验（对齐 `changeRole` 的白名单 :537）。
   - `PUT /users/{id}`（:356-363）：**admin-only**；role/isFrozen 变更仍走既有 changeRole/freezeUser 语义（防止绕过）。
   - `DELETE /users/{id}`（:425-429）、`DELETE /users/batch`（:432-436）、`PUT /users/{id}/password`（:377-383）：**admin-only**；批量删除过滤 operator 自身（复用 `CannotDeleteSelfException`:3002）。
   - 管理员判定统一走 `UserService.isAdmin`（:755-760），**补 `isFrozen` 检查**（isDeleted 已因 findUserById 过滤而 false）。
4. **读接口院科范围**：`GET /users`、`/users/search`、`/users/{id}`、`POST /users/batch`、`GET /users/hospital/{hospitalId}`、`GET /statistics`（Routing.kt:295-353,449-453）——非 admin 一律以 token 用户 hospitalId 覆盖请求参数（跨院查询 403 或强制收敛到本院）；admin 不限。`GET /statistics` 的 hospitalId 改从 token 取（query 参数仅 admin 可用）。
5. **refresh 修复**（Routing.kt:225-238 + UserService.refreshToken:840-845）：拒绝 `isFrozen` 用户（deleted 已被 findUserById 过滤）；缺 Authorization 头时返回 401 而非 500。
6. **`/resolve-account`（:187-222）**：登录流程依赖，保持公开，但响应裁剪到最小字段（username/role/hospitalId/deptCode，去掉 userSeq 等枚举增强信息），并在 auth-service SPEC.md/API.md 记录残留风险与限流 TODO。
7. `hasPermission/canAccessUserData/canPerformAction/validateUserStatus`（:728-879 零调用）：不在本分支强行接线；在 SPEC.md 标注为「已实现未接线」并说明以路由层校验为准，避免半接线造成双重语义。
- 测试：新增 `RoutingAuthTest`（沿用 H2 + testApplication 模式，参照 `AuthUserScopeTest.kt:30-60` 建库方式）：注册 admin 403、非 admin 改他人 role 403、DELETE 非 admin 403、admin 删除自己 400、非 admin 跨院读 users 403、frozen admin 管理操作 403、refresh frozen 403。

### A2. patient-service
1. **operatorId 贯通**：全部写路由从 JWT principal 取 operatorId 与 token 透传。
2. **角色矩阵**（Routing.kt）：
   - `POST /patients`（:71）：admin/receptionist/**doctor**（本次放宽）；doctor 时 `attendingDoctorId` 强制 = operatorId。
   - `PUT /patients/{id}`、`PUT /patients/{id}/status|visit|vitals|medical|transfer`：admin/receptionist/**或主治医生本人**——修复 `canModifyPatient`（AuthClient.kt:152-171）：`patientAttendingDoctorId` 参数真正使用，doctor 仅当 `requesterId == patientAttendingDoctorId`；admin/receptionist 判定补 `isFrozen/isDeleted` 检查。
   - `DELETE /patients/{id}`（:132）、`DELETE /patients/batch`（:296）：**admin-only**（破坏性操作），并接入 operatorId 校验与禁止删除自己创建逻辑（如适用）。
3. **`canCreatePatient` 增强**（AuthClient.kt:180-186）：补 `isFrozen/isDeleted` 检查（对齐同文件 `validateDoctor:193` 的写法）；admin/receptionist 建/改档时医生同院校验沿用 createPatient :40-42。
4. **transfer 补校验**（PatientService.kt:292-320）：`validateDoctor` + 新医生 `getUserHospitalId == patient.hospitalId` 同院。
5. **读接口医院范围**：`GET /patients*` 全组（Routing.kt:139-304）非 admin 以 token hospitalId 覆盖 query/路径参数，杜绝跨院枚举。
6. **AuthClient 批量修复**：`getUserInfos`（:49-61）body 改为裸数组（匹配 auth-service `receive<List<String>>()`）；用它替换 PatientService 7 处逐条 `getDoctorName` 的 N+1（:129-131,140-142,151-153,162-164,173-175,186-188,363-365）——列表先收集全部 attendingDoctorId 去重，一次 batch 取回映射。
   - build.gradle.kts 显式补 `testImplementation(libs.h2)`（当前靠 :shared 传递，属隐患）。
- 测试：扩展 `ApplicationTest.kt`——无角色 DELETE 403、nurse 建档 403、doctor 建档成功且 attendingDoctorId 被强制为本人、doctor 改他人患者 403、医生改自己患者 200、跨院列表收敛。AuthClient 无法 mock（无接口）——测试依赖其失败兜底（返回 null/doctorId 本身）断言 403 路径，正向路径用 repository 直测（参照 auth `AuthUserScopeTest` 的 H2 直连模式）。

### A3. metric-service
1. **`/images`、`/analyses`、`/reports`、`/conversations` 纳入 `authenticate("jwt")`**（Routing.kt:92-304；参照 `ResearchRoutes.kt:64`/`ReferenceReportRoutes.kt:46` 现成模式，Security.kt 已配置 jwt）。
2. **角色矩阵**（读写分离，写=doctor+admin，读=任意已认证）：
   - 写操作：`POST /images`、`DELETE /images/{id}`、`POST /analyses`、`POST /reports`、`PUT/DELETE /conversations`——从 principal 取 role（或 `SocketUserContext` 同款解析），非 doctor/admin → 403。
   - 读操作：`GET /images*`、`GET /analyses*`、`GET /reports*`（含 /file）、`GET /conversations/{id}`。
   - **租户隔离**：conversations 的 hospitalId 改从 JWT claim 取（依赖 A1-2），不再信任客户端 query/body 传参（Routing.kt:259,279）。
3. **`POST /ai/analyze-and-report`（:306-338）与 `WS /ws/ai-agent`（:340-406）**：保留 token 校验，追加角色 doctor+admin（query-token 机制保留给 WS，但日志中注意不打印完整 URL token）。
4. **research 端点补角色门槛**：`ResearchIdentityValidator.kt:74-82` 已解码 role 但丢弃——`ResearchIdentity` 增加 role 字段并校验 ∈ {doctor, admin}，nurse/receptionist 403（在 `ResearchRoutes.kt` 各端点入口统一拒绝）。
5. **报告审批**：`requireApprover` 已实现且正确（ReferenceReportRoutes.kt:125-133）；`METRIC_REPORT_APPROVAL_REQUIRED` 默认 false 属**运营配置而非代码缺陷**——不改默认值，在 metric-service SPEC.md/API.md 明确记录该开关语义与生产建议值。
- 测试：新增 `RoutingAuthTest.kt`，完全沿用 `ReferenceApprovalRoutesTest.kt` 模板（MapApplicationConfig + configureSecurity + auth0 签 token + H2 `Database.connect`）：无 token 401、nurse 上传影像 403、doctor 上传 200、research nurse 403。

### A4. api-gateway
1. **DELETE body 转发**：`GatewayUtil.kt:48` 方法列表加入 `HttpMethod.Delete`。
2. **`/api/auth/**` 精细化公开**（Routing.kt:48-61）：启用 `ServiceConfig.isPublicPath`（:46-52，现为死代码）作为白名单——仅 `/api/auth/login`、`/api/auth/register`、`/api/auth/refresh`、`/api/auth/resolve-account` 公开，其余 auth 转发改挂 `authenticate("jwt")`。
3. **WS 代理**：Routing.kt:125 的 404 兜底之前新增 `/ws/notifications`（→8081）与 `/ws/ai-agent`（→8083）upgrade 转发（ktor-client websockets 代理，透传 `?token=` query）；build.gradle.kts 补 ktor-client-websockets 依赖。
4. **死代码清理**：删除 `GatewayUtil.validateToken/extractToken`（:138-147）、`ServiceConfig.getServiceByPath`（:39-41）、`Routing.kt` 的 `requireAuth` 形参；**移除 `/report/**` 路由规则**（:107-122，目标服务不存在）。
5. **角色判断分工说明**：网关保持「认证级」校验（401），细粒度角色判断由下游服务执行（避免双份规则漂移）——在 api-gateway SPEC.md/API.md 记录该分工决策。
- 测试：`/api/auth/users` 未带 token 401、带 token 透传；DELETE with body 经网关到达下游（用 testApplication + 本地 echo 路由）。

### A5. frontend（与后端规则对齐）
1. **移除网关 403 直连回退**：api.js:538-543 与 :545-559 的两段回退删除（保留 502/503 重试）；直连地址仅在显式配置 `VITE_METRIC_DIRECT_API_URL` 时作为 fallback 提示，不再静默绕过网关。
2. **WS 走网关**：ws.js:16-18 通知 WS 改为网关 origin（`/ws/notifications`，A4-3 已代理）；Metric AI WS 同理。保留 runtimeConfig 可覆盖。
3. **角色门控对齐**：
   - `App.jsx:124-129` `/registration` requiredRole 改为 `['receptionist', 'admin']`（去掉 nurse，与后端一致）；`AppShell.jsx:40-42` 菜单条件同步。
   - Metric 菜单（AppShell.jsx:54-62）、上传影像按钮（MedicalImageChatPage.jsx:1247,1216-1218,1286-1287）、科研页路由/菜单（App.jsx:131-133、AppShell.jsx:25-27）：加 doctor+admin 门控（读页面 nurse/receptionist 只读展示或隐藏入口，遵循后端矩阵）。
4. **角色常量统一**：`lib/constants.js` 扩展 `DOCTOR_ROLE/NURSE_ROLE/RECEPTIONIST_ROLE`，替换 `App.jsx:128`、`AppShell.jsx:40`、`LoginPage.jsx`、`UserManagePage.jsx:269-271,324-326`、`PatientListPage.jsx:16`、`PatientManagePage.jsx:21-22,207` 等硬编码；`lib/auth.js:92-97` 的 ROLES 改为引用 constants。
- 验证：`npm --prefix frontend run build`。

### A6. 文档同步（每模块实现完成后立即改）
- `auth-service/API.md:23-28`、`patient-service/API.md`、`metric-service/API.md`、`api-gateway/API.md:13,105`：缺口描述更新为「已修复」并写明新的角色矩阵；各模块 `SPEC.md`（draft 状态可同步修订）记录：注册角色策略、医生建档决策、网关分工、审批开关语义。
- `docs/hospital-ai-boundary-policy.md`：仅当涉及正式医疗分析入口时补充「/ai/analyze-and-report 与 /ws/ai-agent 限 doctor+admin」一句，不改边界原则本身。

---

## 分支 B：后端配合改进（基于 A 合并后开发）

### B1. 患者响应名称回填（对应问题 1）
- `shared/src/main/kotlin/dto/PatientDto.kt`：`PatientInfo` 与 `PatientListItem` 增加 `hospitalName: String? = null`（department 本身即科室名，无需新字段；attendingDoctorName 字段已存在）。DTO 变更同步校验消费方：auth-service（不消费 PatientDto，仅确认编译）、metric-service、frontend。
- patient-service 新增 `service/NameEnrichment.kt`：给定 entity 列表 → 批量收集 attendingDoctorId 走 `AuthClient.getUserInfos`（A 分支已修复为裸数组），hospitalId 去重后逐个 `GET /hospitals/{id}`（医院数量极小，非 N+1）；组装 nameMap 后 copy 回填，名称缺失回退 ID（对齐 auth `UserRepository.kt:53-68` 语义）。
- 覆盖响应：GET /patients（列表）、GET /patients/{id}、POST/PUT 响应（Routing.kt 各 respond 前）、其余列表接口（hospital/department/doctor/search/recent）。
- 前端：`PatientTable.jsx:67-72` 内联回退改用 `resolveHospitalLabel`（options.js:18-23）——可选小重构，主链路 `hospitalName || hospitalId` 零改动生效。

### B2. 标准分页响应（对应问题 2）
- patient-service：启用现成 `PatientPageResponse`（patients/total/page/size）；`PatientRepository.kt` 各列表方法补 `count()` 查询（同过滤条件）；`PatientService.findPatientsByParams`（:345-367）返回 PageResponse；Routing.kt:164 改 respond PageResponse。**前端 `parseCollectionResponse(result,'patients',…)` 已兼容，零前端改动**。
- auth-service：`shared/dto/UserDto.kt` 新增 `UserPageResponse(users: List<UserInfo>, total: Long, page: Int, size: Int)`；`GET /users`（Routing.kt:309-315）改返回之；`UserRepository.findAllUsers` 补 count；前端 `parseCollectionResponse(result,'users',…)` 已兼容。
- Dashboard 变通统计（DashboardPage.jsx:31-42）：改为调用已存在的 `GET /patients/statistics` 与 auth `GET /statistics`（或直接用新分页 total），删除 size=1000 降级方案与 PR 标注。
- 顺带（可选，低风险）：`PatientService.findPatientsByParams` 修复被忽略的 `status` 参数（:355-359 单选优先级），如做则补测试。

### B3. metric-service MySQL 8 TEXT default 修复（对应问题 3）
- 3 处列定义改 `varchar`：
  - `database/table/MedicalImages.kt:16`：`text("status").default("uploaded")` → `varchar("status", 20).default("uploaded")`
  - `database/table/AnalysisResults.kt:14`：同法，default `"pending"`
  - `database/table/Reports.kt:16`：同法，default `"generating"`
- status 值均为短枚举字符串（与 `ReferenceReports.kt:47 varchar(20)` 先例一致）；对既有 MySQL 部署，`createMissingTablesAndColumns` 启动时会执行 ALTER，无数据迁移脚本需求（在 SPEC 记录一次启动 DDL 变更）。
- 验证：H2 模式 `./gradlew :metric-service:test` 全量；如本地有 MySQL 8，用严格模式起一次确认建表通过（manual check）。

### B4. 建档授权规则决策记录（对应问题 4）
- 代码改动已在 A2（医生可建档、attendingDoctorId 强制本人）完成；本分支仅落文档：`patient-service/SPEC.md` 记录最终矩阵（admin/receptionist 任意同院医生 + doctor 仅本人；canCreatePatient 补冻结/删除/同院），并确认与 `docs/hospital-ai-boundary-policy.md` 无冲突（不涉及 AI 边界）。

### B5. WS 应用层心跳兜底（对应问题 5）
- 现状已确认：`WebSockets.kt:8-13` 框架级 pingPeriod=20s/timeout=20s 已提供传输层心跳（浏览器自动 pong），双端兜底缺的是应用层。
- auth-service `/ws/notifications`（Routing.kt:48-109）：增加服务端每 30s 发送 `"ping"` 文本的协程（复用现有 `"ping"→"pong"` 处理 :97-109，客户端已兼容无需改动）；服务端收到客户端 `"ping"` 继续回 `"pong"`。
- metric-service `/ws/ai-agent`：确认其 WebSockets 安装配置含 pingPeriod（`Application.kt`/WebSockets 配置处），若无则补齐同款框架级配置。
- 验证：手动起栈（quick-start）观察长连接存活；或单测用 withTimeout + incoming 帧断言（视现有一渠道测试基础取舍，最小方案为配置检查 + 手动验证记录）。

---

## 交付与验证顺序
1. 分支 A：A0 → A1/A2/A3 并行推进 → A4 → A5 → A6；每项**先写失败测试再改实现**。
2. 分支 A 验证：`./gradlew test`（全模块）+ `npm --prefix frontend run build`。
3. 分支 B（rebase A）：B1/B2（shared DTO 变更后同步编译 auth/metric/patient + frontend）→ B3 → B4/B5。
4. 分支 B 验证：`./gradlew :shared:test :patient-service:test :metric-service:test :auth-service:test` + frontend build；B3/B5 附手动记录（MySQL 8 建表、长连接心跳）。
5. `scripts/quick-start.sh` 全栈烟囱验证一次（两分支各一次），观察 `.run/logs/`。

## 风险与说明
- 医生建档放宽为**新行为**，需在 patient-service SPEC.md 明确记录（用户已确认）。
- metric 写操作收紧为 doctor+admin 会改变现有调用方行为——前端 A5-3 同步收口，避免前端发出必 403 的请求。
- 网关 `/api/auth` 公开白名单收紧后，前端所有 auth 管理请求必须带 token（前端本就带，风险低）。
- `/resolve-account` 保持公开是有意决策（登录前置依赖），以文档记录代替强行认证。
- 不引入 mockk/kotest；测试沿用 H2 内存库 + kotlin.test/JUnit4 + ktor-server-test-host + lambda 替身模式。
