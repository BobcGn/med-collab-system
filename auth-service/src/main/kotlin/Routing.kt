package com.example

import com.example.database.repository.HospitalRepository
import com.example.database.repository.DepartmentRepository
import com.example.database.repository.UserRepository
import dto.DepartmentDto
import dto.HospitalDto
import dto.NotificationSocketCommand
import dto.NotificationSocketEnvelope
import dto.SocketUserContext
import dto.SystemNotificationMessage
import com.example.service.UserService
import dto.UserDto
import enums.UserRoles
import exception.AuthException
import io.ktor.http.*
import io.ktor.server.application.*
import io.ktor.server.auth.*
import io.ktor.server.auth.jwt.*
import io.ktor.server.request.*
import io.ktor.server.response.*
import io.ktor.server.routing.*
import io.ktor.server.websocket.*
import io.ktor.websocket.*
import java.time.LocalDateTime
import java.util.UUID
import kotlinx.coroutines.delay
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import kotlinx.serialization.json.Json
import utils.JwtUtil

fun Application.configureRouting() {
    // 创建 JwtUtil 实例
    val jwtUtil = JwtUtil(environment.config)
    val socketJson = Json { ignoreUnknownKeys = true }

    // 创建Repository实例
    val hospitalRepository = HospitalRepository()
    val departmentRepository = DepartmentRepository()
    val userRepository = UserRepository(hospitalRepository, departmentRepository)

    // 创建Service实例
    val userService = com.example.service.UserService(userRepository, jwtUtil)
    val hospitalService = com.example.service.HospitalService(hospitalRepository, departmentRepository, userService)
    
    // 路由配置
    routing {
        // 健康检查
        get("/health") {
            call.respond(HttpStatusCode.OK, mapOf("status" to "ok"))
        }

        webSocket("/ws/notifications") {
            val token = call.extractSocketToken()
            if (token.isNullOrBlank() || !jwtUtil.validateToken(token)) {
                close(CloseReason(CloseReason.Codes.VIOLATED_POLICY, "invalid token"))
                return@webSocket
            }

            val userId = jwtUtil.getUserIdFromToken(token)
            if (userId.isNullOrBlank()) {
                close(CloseReason(CloseReason.Codes.VIOLATED_POLICY, "invalid user"))
                return@webSocket
            }

            val userInfo = runCatching { userService.getUserInfo(userId) }.getOrNull()
            val role = userInfo?.role ?: jwtUtil.getClaimFromToken(token, "role", String::class.java)
            val username = userInfo?.username ?: jwtUtil.getUsernameFromToken(token)
            val socketUser = SocketUserContext(
                userId = userId,
                username = username,
                displayName = userInfo?.fullName ?: username ?: userId,
                role = role,
            )

            val connectionId = SystemNotificationHub.register(this, socketUser)
            SystemNotificationHub.sendSnapshot(this, socketUser)

            // 应用层心跳：传输层之外再由服务端主动发 ping，便于前端/中间设备发现半开连接。
            val heartbeat = launch {
                while (isActive) {
                    delay(30_000)
                    send(
                        Frame.Text(
                            socketJson.encodeToString(
                                NotificationSocketEnvelope(
                                    type = "ping",
                                    message = "ok",
                                )
                            )
                        )
                    )
                }
            }

            try {
                for (frame in incoming) {
                    if (frame !is Frame.Text) {
                        continue
                    }

                    val commandText = frame.readText()
                    val command = try {
                        socketJson.decodeFromString<NotificationSocketCommand>(commandText)
                    } catch (_: Exception) {
                        send(
                            Frame.Text(
                                socketJson.encodeToString(
                                    NotificationSocketEnvelope(
                                        type = "error",
                                        message = "invalid payload",
                                    )
                                )
                            )
                        )
                        continue
                    }

                    when (command.type.lowercase()) {
                        "ping" -> {
                            send(
                                Frame.Text(
                                    socketJson.encodeToString(
                                        NotificationSocketEnvelope(
                                            type = "pong",
                                            message = "ok",
                                        )
                                    )
                                )
                            )
                        }

                        "publish" -> {
                            if (!UserRoles.isAdmin(socketUser.role)) {
                                send(
                                    Frame.Text(
                                        socketJson.encodeToString(
                                            NotificationSocketEnvelope(
                                                type = "error",
                                                message = "only admin can publish notifications",
                                            )
                                        )
                                    )
                                )
                                continue
                            }

                            val title = command.title?.trim().orEmpty()
                            val content = command.content?.trim().orEmpty()
                            if (title.isBlank() || content.isBlank()) {
                                send(
                                    Frame.Text(
                                        socketJson.encodeToString(
                                            NotificationSocketEnvelope(
                                                type = "error",
                                                message = "title and content are required",
                                            )
                                        )
                                    )
                                )
                                continue
                            }

                            val notification = SystemNotificationMessage(
                                id = UUID.randomUUID().toString(),
                                title = title,
                                content = content,
                                priority = command.priority?.trim()?.lowercase().takeUnless { it.isNullOrBlank() } ?: "normal",
                                createdAt = LocalDateTime.now().toString(),
                                senderId = socketUser.userId,
                                senderName = socketUser.displayName ?: socketUser.username ?: socketUser.userId,
                            )
                            SystemNotificationHub.publish(notification)
                        }

                        else -> {
                            send(
                                Frame.Text(
                                    socketJson.encodeToString(
                                        NotificationSocketEnvelope(
                                            type = "error",
                                            message = "unsupported command type",
                                        )
                                    )
                                )
                            )
                        }
                    }
                }
            } finally {
                heartbeat.cancel()
                SystemNotificationHub.unregister(connectionId)
            }
        }
        
        // 公开路由 - 不需要认证（网关已经处理了/api/auth前缀，这里直接使用路径）
        post("/register") {
            val userRegister = call.receive<UserDto.UserRegister>()
            val result = userService.registerUser(userRegister)
            call.respond(HttpStatusCode.Created, result)
        }
        
        post("/login") {
            val userLogin = call.receive<UserDto.UserLogin>()
            val result = userService.loginUser(userLogin)
            call.respond(HttpStatusCode.OK, result)
        }

        // 解析完整用户名 / UUID，供登录页自动填充医院、科室和序列号
        post("/resolve-account") {
            val request = call.receive<UserDto.ResolveAccountRequest>()
            val identifier = request.identifier.trim()
            if (identifier.isEmpty()) {
                return@post call.respond(HttpStatusCode.BadRequest, mapOf("error" to "账号不能为空"))
            }

            val uuidPattern = Regex("^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")
            val user = if (uuidPattern.matches(identifier)) {
                userRepository.findUserById(identifier.lowercase())
            } else {
                userRepository.findUserByUsername(identifier)
            }

            val resolvedUser = user ?: return@post call.respond(
                HttpStatusCode.NotFound,
                mapOf("error" to "账号不存在"),
            )
            val username = resolvedUser.username
            if (username.isNullOrBlank()) {
                return@post call.respond(HttpStatusCode.NotFound, mapOf("error" to "账号不存在"))
            }

            call.respond(
                HttpStatusCode.OK,
                UserDto.ResolvedAccount(
                    username = username,
                    role = resolvedUser.role,
                    hospitalId = resolvedUser.hospitalId,
                    deptCode = resolvedUser.deptCode,
                    userSeq = resolvedUser.userSeq,
                    hospitalName = resolvedUser.hospitalName,
                    deptName = resolvedUser.deptName,
                )
            )
        }
        
        // 刷新token - 公开路由（令牌过期时也能走到这里，由服务端重新签发）
        post("/refresh") {
            val authHeader = call.request.headers["Authorization"]
            val token = authHeader?.removePrefix("Bearer ")?.trim()
            if (token.isNullOrBlank()) {
                return@post call.respond(HttpStatusCode.Unauthorized, mapOf("error" to "缺少token"))
            }

            try {
                val userId = jwtUtil.getUserIdFromToken(token)
                    ?: throw AuthException.TokenInvalidException()
                val newToken = userService.refreshToken(userId)
                call.respond(HttpStatusCode.OK, mapOf("token" to newToken))
            } catch (e: AuthException) {
                call.respond(HttpStatusCode.Unauthorized, mapOf("error" to "刷新token失败: ${e.message}"))
            } catch (e: Exception) {
                call.respond(HttpStatusCode.Unauthorized, mapOf("error" to "刷新token失败: ${e.message}"))
            }
        }

        // ============ 医院和部门相关 API（公开访问） ============
        // 获取所有医院
        get("/hospitals") {
            val includeInactive = call.request.queryParameters["includeInactive"]?.toBoolean() ?: false
            val hospitals = if (includeInactive) {
                hospitalRepository.findAllHospitals()
            } else {
                hospitalRepository.findAllActiveHospitals()
            }
            call.respond(HttpStatusCode.OK, hospitals)
        }

        // 获取指定医院信息
        get("/hospitals/{id}") {
            val id = call.parameters["id"] ?: throw Exception("缺少医院ID")
            val hospital = hospitalRepository.findHospitalById(id)
                ?: return@get call.respond(HttpStatusCode.NotFound, mapOf("error" to "医院不存在"))
            call.respond(HttpStatusCode.OK, hospital)
        }

        // 获取指定医院的所有部门
        get("/hospitals/{hospitalId}/departments") {
            val hospitalId = call.parameters["hospitalId"] ?: throw Exception("缺少医院ID")
            val includeInactive = call.request.queryParameters["includeInactive"]?.toBoolean() ?: false
            if (!includeInactive && !hospitalRepository.existsActiveById(hospitalId)) {
                // 父医院已停用时，不再返回其科室
                return@get call.respond(HttpStatusCode.OK, emptyList<DepartmentDto.DepartmentInfo>())
            }
            val departments = if (includeInactive) {
                departmentRepository.findAllDepartmentsByHospitalId(hospitalId)
            } else {
                departmentRepository.findActiveDepartmentsByHospitalId(hospitalId)
            }
            call.respond(HttpStatusCode.OK, departments)
        }

        // 获取指定部门信息
        get("/departments/{id}") {
            val id = call.parameters["id"] ?: throw Exception("缺少部门ID")
            val department = departmentRepository.findDepartmentById(id)
                ?: return@get call.respond(HttpStatusCode.NotFound, mapOf("error" to "部门不存在"))
            call.respond(HttpStatusCode.OK, department)
        }
        
        // 需要认证的路由
        authenticate("jwt") {
                // 获取当前用户信息
                get("/user") {
                    val principal = call.principal<JWTPrincipal>()
                    val userId = principal?.payload?.subject ?: throw Exception("Token中缺少用户ID")
                    val user = userService.getUserInfo(userId)
                    call.respond(HttpStatusCode.OK, user)
                }
                
                // 获取指定用户信息（非管理员只能读取本院用户）
                get("/users/{id}") {
                    val operator = call.requireOperator(userService)
                    val userId = call.parameters["id"] ?: throw Exception("缺少用户ID")
                    val user = userService.getUserInfo(userId)
                    if (!UserRoles.isAdmin(operator.role) && user.hospitalId != operator.hospitalId) {
                        throw AuthException.PermissionDeniedException()
                    }
                    call.respond(HttpStatusCode.OK, user)
                }

                // 管理员创建用户（可创建任意角色，含 admin）
                post("/users") {
                    val operatorId = call.currentOperatorId()
                    val userRegister = call.receive<UserDto.UserRegister>()
                    val createdUser = userService.createUserByAdmin(operatorId, userRegister)
                    call.respond(HttpStatusCode.Created, createdUser)
                }

                // 批量获取用户信息（非管理员结果收敛到本院）
                post("/users/batch") {
                    val operator = call.requireOperator(userService)
                    val userIds = call.receive<List<String>>()
                    val users = userService.getUserInfos(userIds)
                    val visibleUsers = if (UserRoles.isAdmin(operator.role)) {
                        users
                    } else {
                        users.filter { it.hospitalId == operator.hospitalId }
                    }
                    call.respond(HttpStatusCode.OK, visibleUsers)
                }

                // 获取所有用户（分页；非管理员只能看到本院用户）
                get("/users") {
                    val operator = call.requireOperator(userService)
                    val page = call.request.queryParameters["page"]?.toIntOrNull() ?: 0
                    val size = call.request.queryParameters["size"]?.toIntOrNull() ?: 20
                    val role = call.request.queryParameters["role"]
                    val hospitalId = resolveHospitalScope(
                        operator,
                        call.request.queryParameters["hospitalId"],
                    )
                    val users = userService.getAllUsers(page, size, role, hospitalId)
                    call.respond(HttpStatusCode.OK, users)
                }

                // 搜索用户（非管理员只能搜索本院用户）
                get("/users/search") {
                    val operator = call.requireOperator(userService)
                    val keyword = call.request.queryParameters["keyword"] ?: throw Exception("缺少搜索关键词")
                    val hospitalId = resolveHospitalScope(
                        operator,
                        call.request.queryParameters["hospitalId"],
                    )
                    val users = userService.searchUsers(keyword, hospitalId)
                    call.respond(HttpStatusCode.OK, users)
                }
                
                // 获取科室医生列表（非管理员只能查询本院）
                get("/users/doctors/{hospitalId}/{deptCode}") {
                    val operator = call.requireOperator(userService)
                    val hospitalId = call.parameters["hospitalId"] ?: throw Exception("缺少医院ID")
                    val deptCode = call.parameters["deptCode"] ?: throw Exception("缺少科室代码")
                    resolveHospitalScope(operator, hospitalId)
                    val doctors = userService.getDepartmentDoctors(hospitalId, deptCode)
                    call.respond(HttpStatusCode.OK, doctors)
                }

                // 获取科室护士列表（非管理员只能查询本院）
                get("/users/nurses/{hospitalId}/{deptCode}") {
                    val operator = call.requireOperator(userService)
                    val hospitalId = call.parameters["hospitalId"] ?: throw Exception("缺少医院ID")
                    val deptCode = call.parameters["deptCode"] ?: throw Exception("缺少科室代码")
                    resolveHospitalScope(operator, hospitalId)
                    val nurses = userService.getDepartmentNurses(hospitalId, deptCode)
                    call.respond(HttpStatusCode.OK, nurses)
                }

                // 获取科室前台列表（非管理员只能查询本院）
                get("/users/receptionists/{hospitalId}/{deptCode}") {
                    val operator = call.requireOperator(userService)
                    val hospitalId = call.parameters["hospitalId"] ?: throw Exception("缺少医院ID")
                    val deptCode = call.parameters["deptCode"] ?: throw Exception("缺少科室代码")
                    resolveHospitalScope(operator, hospitalId)
                    val receptionists = userService.getDepartmentReceptionists(hospitalId, deptCode)
                    call.respond(HttpStatusCode.OK, receptionists)
                }

                // 获取医院所有用户（非管理员只能查询本院）
                get("/users/hospital/{hospitalId}") {
                    val operator = call.requireOperator(userService)
                    val hospitalId = call.parameters["hospitalId"] ?: throw Exception("缺少医院ID")
                    resolveHospitalScope(operator, hospitalId)
                    val users = userService.getHospitalUsers(hospitalId)
                    call.respond(HttpStatusCode.OK, users)
                }
                
                // 更新用户信息（仅管理员）
                put("/users/{id}") {
                    val operatorId = call.currentOperatorId()
                    val userId = call.parameters["id"] ?: throw Exception("缺少用户ID")
                    val userUpdate = call.receive<UserDto.UserUpdate>()
                    // 确保用户ID一致
                    val updatedUserUpdate = userUpdate.copy(id = userId)
                    val success = userService.updateUserByAdmin(operatorId, updatedUserUpdate)
                    call.respond(HttpStatusCode.OK, mapOf("success" to success))
                }
                
                // 修改密码
                put("/password") {
                    val principal = call.principal<JWTPrincipal>()
                    val userId = principal?.payload?.subject ?: throw Exception("Token中缺少用户ID")
                    val request = call.receive<Map<String, String>>()
                    val oldPassword = request["oldPassword"] ?: throw Exception("缺少旧密码")
                    val newPassword = request["newPassword"] ?: throw Exception("缺少新密码")
                    val success = userService.changePassword(userId, oldPassword, newPassword)
                    call.respond(HttpStatusCode.OK, mapOf("success" to success))
                }
                
                // 重置密码（仅管理员；本人改密码走 PUT /password 并校验旧密码）
                put("/users/{id}/password") {
                    val operatorId = call.currentOperatorId()
                    val userId = call.parameters["id"] ?: throw Exception("缺少用户ID")
                    val request = call.receive<Map<String, String>>()
                    val newPassword = request["newPassword"] ?: throw Exception("缺少新密码")
                    val success = userService.resetPassword(operatorId, userId, newPassword)
                    call.respond(HttpStatusCode.OK, mapOf("success" to success))
                }
                
                // 修改用户名
                put("/username") {
                    val principal = call.principal<JWTPrincipal>()
                    val userId = principal?.payload?.subject ?: throw Exception("Token中缺少用户ID")
                    val request = call.receive<Map<String, String>>()
                    val newUsername = request["newUsername"] ?: throw Exception("缺少新用户名")
                    val success = userService.changeUsername(userId, newUsername)
                    call.respond(HttpStatusCode.OK, mapOf("success" to success))
                }

                // 更新用户角色
                put("/users/{id}/role") {
                    val principal = call.principal<JWTPrincipal>()
                    val operatorId = principal?.payload?.subject ?: throw Exception("Token中缺少操作者ID")
                    val userId = call.parameters["id"] ?: throw Exception("缺少用户ID")
                    val request = call.receive<Map<String, String>>()
                    val newRole = request["newRole"] ?: throw Exception("缺少新角色")
                    val success = userService.changeRole(userId, newRole, operatorId)
                    call.respond(HttpStatusCode.OK, mapOf("success" to success))
                }

                // 冻结用户
                put("/users/{id}/freeze") {
                    val principal = call.principal<JWTPrincipal>()
                    val operatorId = principal?.payload?.subject ?: throw Exception("Token中缺少操作者ID")
                    val userId = call.parameters["id"] ?: throw Exception("缺少用户ID")
                    val success = userService.freezeUser(userId, operatorId)
                    call.respond(HttpStatusCode.OK, mapOf("success" to success))
                }

                // 解冻用户
                put("/users/{id}/unfreeze") {
                    val principal = call.principal<JWTPrincipal>()
                    val operatorId = principal?.payload?.subject ?: throw Exception("Token中缺少操作者ID")
                    val userId = call.parameters["id"] ?: throw Exception("缺少用户ID")
                    val success = userService.unfreezeUser(userId, operatorId)
                    call.respond(HttpStatusCode.OK, mapOf("success" to success))
                }
                
                // 删除用户（仅管理员，且不能删除自己）
                delete("/users/{id}") {
                    val operatorId = call.currentOperatorId()
                    val userId = call.parameters["id"] ?: throw Exception("缺少用户ID")
                    val success = userService.deleteUser(operatorId, userId)
                    call.respond(HttpStatusCode.OK, mapOf("success" to success))
                }

                // 批量删除用户（仅管理员，自动跳过操作者自身）
                delete("/users/batch") {
                    val operatorId = call.currentOperatorId()
                    val userIds = call.receive<List<String>>()
                    val successCount = userService.batchDeleteUsers(operatorId, userIds)
                    call.respond(HttpStatusCode.OK, mapOf("successCount" to successCount))
                }

                // 更新用户基本信息（本人可改姓名；角色仅管理员可改）
                put("/users/{id}/info") {
                    val operatorId = call.currentOperatorId()
                    val userId = call.parameters["id"] ?: throw Exception("缺少用户ID")
                    val request = call.receive<Map<String, String?>>()
                    val fullName = request["fullName"]
                    val role = request["role"]
                    val success = userService.updateUserInfo(operatorId, userId, fullName, role)
                    call.respond(HttpStatusCode.OK, mapOf("success" to success))
                }

                // 获取用户统计信息（非管理员只能查看本院）
                get("/statistics") {
                    val operator = call.requireOperator(userService)
                    val hospitalId = resolveHospitalScope(
                        operator,
                        call.request.queryParameters["hospitalId"],
                    )
                    val statistics = userService.getUserStatistics(hospitalId)
                    call.respond(HttpStatusCode.OK, statistics)
                }
                
                // 验证Token并获取用户信息
                post("/validate") {
                    val request = call.receive<Map<String, String>>()
                    val token = request["token"] ?: throw Exception("缺少Token")
                    val user = userService.validateTokenAndGetUser(token)
                    call.respond(HttpStatusCode.OK, user)
                }

                // ============ 医院和部门管理 API（需要认证） ============
                // 创建医院（仅管理员）
                post("/hospitals") {
                    val principal = call.principal<JWTPrincipal>()
                    val operatorId = principal?.payload?.subject ?: throw Exception("Token中缺少操作者ID")
                    val hospitalCreate = call.receive<HospitalDto.HospitalCreate>()
                    val hospitalId = hospitalService.createHospital(operatorId, hospitalCreate)
                    call.respond(HttpStatusCode.Created, mapOf("hospitalId" to hospitalId))
                }

                // 更新医院信息（仅管理员）
                put("/hospitals/{id}") {
                    val principal = call.principal<JWTPrincipal>()
                    val operatorId = principal?.payload?.subject ?: throw Exception("Token中缺少操作者ID")
                    val id = call.parameters["id"] ?: throw Exception("缺少医院ID")
                    val hospitalUpdate = call.receive<HospitalDto.HospitalUpdate>()
                    val success = hospitalService.updateHospital(operatorId, id, hospitalUpdate)
                    if (success) {
                        call.respond(HttpStatusCode.OK, mapOf("success" to true))
                    } else {
                        call.respond(HttpStatusCode.NotFound, mapOf("error" to "医院不存在"))
                    }
                }

                // 删除医院（仅管理员，软删除）
                delete("/hospitals/{id}") {
                    val principal = call.principal<JWTPrincipal>()
                    val operatorId = principal?.payload?.subject ?: throw Exception("Token中缺少操作者ID")
                    val id = call.parameters["id"] ?: throw Exception("缺少医院ID")
                    val success = hospitalService.deleteHospital(operatorId, id)
                    if (success) {
                        call.respond(HttpStatusCode.OK, mapOf("success" to true))
                    } else {
                        call.respond(HttpStatusCode.NotFound, mapOf("error" to "医院不存在"))
                    }
                }

                // 创建部门（仅管理员）
                post("/departments") {
                    val principal = call.principal<JWTPrincipal>()
                    val operatorId = principal?.payload?.subject ?: throw Exception("Token中缺少操作者ID")
                    val departmentCreate = call.receive<DepartmentDto.DepartmentCreate>()
                    val departmentId = hospitalService.createDepartment(operatorId, departmentCreate)
                    call.respond(HttpStatusCode.Created, mapOf("departmentId" to departmentId))
                }

                // 更新部门信息（仅管理员）
                put("/departments/{id}") {
                    val principal = call.principal<JWTPrincipal>()
                    val operatorId = principal?.payload?.subject ?: throw Exception("Token中缺少操作者ID")
                    val id = call.parameters["id"] ?: throw Exception("缺少部门ID")
                    val departmentUpdate = call.receive<DepartmentDto.DepartmentUpdate>()
                    val success = hospitalService.updateDepartment(operatorId, id, departmentUpdate)
                    if (success) {
                        call.respond(HttpStatusCode.OK, mapOf("success" to true))
                    } else {
                        call.respond(HttpStatusCode.NotFound, mapOf("error" to "部门不存在"))
                    }
                }

                // 删除部门（仅管理员，软删除）
                delete("/departments/{id}") {
                    val principal = call.principal<JWTPrincipal>()
                    val operatorId = principal?.payload?.subject ?: throw Exception("Token中缺少操作者ID")
                    val id = call.parameters["id"] ?: throw Exception("缺少部门ID")
                    val success = hospitalService.deleteDepartment(operatorId, id)
                    if (success) {
                        call.respond(HttpStatusCode.OK, mapOf("success" to true))
                    } else {
                        call.respond(HttpStatusCode.NotFound, mapOf("error" to "部门不存在"))
                    }
                }

                // ============ 通知推送 API ============
                post("/notifications/send") {
                    val principal = call.principal<JWTPrincipal>()
                    val senderId = principal?.payload?.subject ?: throw Exception("Token中缺少操作者ID")
                    val senderName = principal!!.payload.getClaim("username").asString()

                    val request = call.receive<Map<String, String>>()
                    val targetUserId = request["userId"] ?: throw Exception("缺少目标用户ID")
                    val title = request["title"]?.trim() ?: throw Exception("缺少通知标题")
                    val content = request["content"]?.trim() ?: throw Exception("缺少通知内容")
                    val notificationType = request["type"]?.trim() ?: "system"

                    val notification = SystemNotificationMessage(
                        id = UUID.randomUUID().toString(),
                        title = title,
                        content = content,
                        priority = "normal",
                        createdAt = LocalDateTime.now().toString(),
                        senderId = senderId,
                        senderName = senderName ?: senderId,
                    )

                    val envelope = NotificationSocketEnvelope(
                        type = notificationType,
                        message = content,
                        notification = notification,
                    )

                    SystemNotificationHub.sendToUser(targetUserId, envelope)

                    call.respond(HttpStatusCode.OK, mapOf("success" to true))
                }
            }
    }
}

private fun ApplicationCall.currentOperatorId(): String =
    principal<JWTPrincipal>()?.payload?.subject?.takeIf { it.isNotBlank() }
        ?: throw AuthException.TokenInvalidException()

private suspend fun ApplicationCall.requireOperator(userService: UserService): UserDto.UserInfo =
    userService.getActiveUser(currentOperatorId())

/**
 * 计算医院范围：管理员保留请求值，其他角色只能访问本院。
 * 返回 null 表示不限范围（仅管理员可能）。
 */
private fun resolveHospitalScope(operator: UserDto.UserInfo, requestedHospitalId: String?): String? {
    if (UserRoles.isAdmin(operator.role)) {
        return requestedHospitalId
    }
    val ownHospitalId = operator.hospitalId ?: throw AuthException.PermissionDeniedException()
    if (requestedHospitalId != null && requestedHospitalId != ownHospitalId) {
        throw AuthException.PermissionDeniedException(message = "不能访问其他医院的数据")
    }
    return ownHospitalId
}

private fun ApplicationCall.extractSocketToken(): String? {
    val bearerToken = request.headers[HttpHeaders.Authorization]
        ?.removePrefix("Bearer ")
        ?.trim()
    return request.queryParameters["token"]?.trim().takeUnless { it.isNullOrBlank() } ?: bearerToken
}
