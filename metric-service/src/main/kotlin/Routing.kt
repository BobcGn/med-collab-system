package com.example

import aiagent.registration.DatabaseMetricReportRegistration
import aiagent.strategy.executeControlledMetricReportPipeline
import reference.ReferenceFailure
import reference.ReferenceReportSettings
import reference.enforceReportApproval
import aiagent.tools.GeneratedReportPayload
import aiagent.tools.MedicalImageAnalysisPayload
import aiagent.validation.MetricAiConversationScope
import aiagent.validation.buildUnsupportedMetricAiPrompt
import aiagent.validation.determineMetricAiConversationScope
import com.example.database.repository.AnalysisRepository
import com.example.database.repository.MedicalImageRepository
import com.example.database.repository.ReportRepository
import com.example.service.MetricService
import dto.AnalysisResultDto
import dto.MedicalImageDto
import dto.MetricAiSocketEnvelope
import dto.MetricAiSocketRequest
import dto.ReportDto
import dto.SocketUserContext
import enums.UserRoles
import io.ktor.http.*
import io.ktor.server.application.*
import io.ktor.server.auth.*
import io.ktor.server.auth.jwt.*
import io.ktor.server.http.content.*
import io.ktor.server.request.*
import io.ktor.server.response.*
import io.ktor.server.routing.*
import io.ktor.server.websocket.*
import io.ktor.websocket.*
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.Json
import org.jetbrains.exposed.sql.transactions.transaction
import java.nio.file.Files
import java.nio.file.Path
import java.time.LocalDateTime
import java.util.UUID
import utils.JwtUtil

private val socketJson = Json { ignoreUnknownKeys = true }
private val metricPayloadJson = Json {
    ignoreUnknownKeys = true
    classDiscriminator = "kind"
}

@Serializable
private data class MetricAiHttpResponse(
    val result: String? = null,
    val message: String? = null,
    val confidence: Int? = null,
)

internal fun Application.configureRouting() {
    val analysisRepository = AnalysisRepository()
    val medicalImageRepository = MedicalImageRepository()
    val reportRepository = ReportRepository()
    val metricService = MetricService(analysisRepository, medicalImageRepository, reportRepository)
    val conversationHistoryStore = ConversationHistoryStore()
    val jwtUtil = JwtUtil(environment.config)

    routing {
        get("/health") {
            try {
                transaction {
                    exec("SELECT 1") {
                        it.next()
                        it.getInt(1)
                    }
                }
                call.respond(
                    HttpStatusCode.OK,
                    mapOf(
                        "status" to "ok",
                        "service" to "metric-service",
                        "database" to "connected",
                    )
                )
            } catch (e: Exception) {
                application.log.error("健康检查失败", e)
                call.respond(
                    HttpStatusCode.InternalServerError,
                    mapOf(
                        "status" to "error",
                        "service" to "metric-service",
                        "database" to "disconnected",
                        "error" to e.message,
                    )
                )
            }
        }

        authenticate("jwt") {
        route("/images") {
            get {
                try {
                    val images = metricService.getAllMedicalImages()
                    call.respond(HttpStatusCode.OK, images)
                } catch (e: Exception) {
                    application.log.error("获取医学影像失败", e)
                    call.respond(HttpStatusCode.InternalServerError, mapOf("error" to e.message))
                }
            }

            post {
                if (!call.requireClinicalRole()) return@post
                try {
                    val image = call.receive<MedicalImageDto.MedicalImageCreate>()
                    val result = metricService.createMedicalImage(image)
                    call.respond(HttpStatusCode.Created, mapOf<String, Any>("id" to result))
                } catch (e: Exception) {
                    application.log.error("创建医学影像失败", e)
                    call.respond(HttpStatusCode.InternalServerError, mapOf("error" to e.message))
                }
            }

            get("/patient/{name}") {
                try {
                    val patientName = call.parameters["name"] ?: throw IllegalArgumentException("患者姓名不能为空")
                    val images = metricService.getMedicalImagesByPatientName(patientName)
                    call.respond(HttpStatusCode.OK, images)
                } catch (e: Exception) {
                    application.log.error("查询医学影像失败", e)
                    call.respond(HttpStatusCode.InternalServerError, mapOf("error" to e.message))
                }
            }

            delete("/{id}") {
                if (!call.requireClinicalRole()) return@delete
                try {
                    val id = call.parameters["id"] ?: throw IllegalArgumentException("影像ID不能为空")
                    val result = metricService.deleteMedicalImage(id)
                    call.respond(HttpStatusCode.OK, mapOf("success" to result))
                } catch (e: Exception) {
                    application.log.error("删除医学影像失败", e)
                    call.respond(HttpStatusCode.InternalServerError, mapOf("error" to e.message))
                }
            }
        }

        route("/analyses") {
            get {
                try {
                    val results = metricService.getAllAnalysisResults()
                    call.respond(HttpStatusCode.OK, results)
                } catch (e: Exception) {
                    application.log.error("获取分析结果失败", e)
                    call.respond(HttpStatusCode.InternalServerError, mapOf("error" to e.message))
                }
            }

            post {
                if (!call.requireClinicalRole()) return@post
                try {
                    val result = decodeAnalysisResult(call.receiveText())
                    val createdResult = metricService.createAnalysisResult(result)
                    call.respond(HttpStatusCode.Created, mapOf("id" to createdResult))
                } catch (e: Exception) {
                    application.log.error("创建分析结果失败", e)
                    call.respond(HttpStatusCode.InternalServerError, mapOf("error" to e.message))
                }
            }

            get("/patient/{name}") {
                try {
                    val patientName = call.parameters["name"] ?: throw IllegalArgumentException("患者姓名不能为空")
                    val results = metricService.getAnalysisResultsByPatientName(patientName)
                    call.respond(HttpStatusCode.OK, results)
                } catch (e: Exception) {
                    application.log.error("查询分析结果失败", e)
                    call.respond(HttpStatusCode.InternalServerError, mapOf("error" to e.message))
                }
            }
        }

        route("/reports") {
            get {
                try {
                    val reports = metricService.getAllReports()
                    call.respond(HttpStatusCode.OK, reports)
                } catch (e: Exception) {
                    application.log.error("获取报表失败", e)
                    call.respond(HttpStatusCode.InternalServerError, mapOf("error" to e.message))
                }
            }

            post {
                if (!call.requireClinicalRole()) return@post
                try {
                    val report = decodeReport(call.receiveText())
                    enforceReportApproval(report, ReferenceReportSettings.fromEnvironment())
                    val createdReport = metricService.createReport(report)
                    call.respond(HttpStatusCode.Created, mapOf("id" to createdReport))
                } catch (failure: ReferenceFailure) {
                    call.respond(
                        HttpStatusCode.fromValue(failure.status),
                        mapOf("code" to failure.code, "message" to failure.message),
                    )
                } catch (e: Exception) {
                    application.log.error("创建报表失败", e)
                    call.respond(HttpStatusCode.InternalServerError, mapOf("error" to e.message))
                }
            }

            get("/patient/{name}") {
                try {
                    val patientName = call.parameters["name"] ?: throw IllegalArgumentException("患者姓名不能为空")
                    val reports = metricService.getReportsByPatientName(patientName)
                    call.respond(HttpStatusCode.OK, reports)
                } catch (e: Exception) {
                    application.log.error("查询报表失败", e)
                    call.respond(HttpStatusCode.InternalServerError, mapOf("error" to e.message))
                }
            }

            get("/{id}/file") {
                try {
                    val reportId = call.parameters["id"] ?: throw IllegalArgumentException("报表ID不能为空")
                    val report = metricService.getReportById(reportId)
                        ?: run {
                            call.respond(HttpStatusCode.NotFound, mapOf("error" to "报表不存在"))
                            return@get
                        }
                    val filePath = report.filePath
                        ?.takeIf { it.isNotBlank() }
                        ?.let { Path.of(it).toAbsolutePath().normalize() }
                        ?: run {
                            call.respond(HttpStatusCode.NotFound, mapOf("error" to "报表文件不存在"))
                            return@get
                        }
                    val reportDirectory = resolveProjectSubdirectory("reports")
                    if (!isDescendantPath(filePath, reportDirectory)) {
                        call.respond(HttpStatusCode.Forbidden, mapOf("error" to "无权访问该报表文件"))
                        return@get
                    }
                    if (!Files.exists(filePath)) {
                        call.respond(HttpStatusCode.NotFound, mapOf("error" to "报表文件不存在"))
                        return@get
                    }

                    val disposition = when (call.request.queryParameters["disposition"]?.lowercase()) {
                        "attachment" -> ContentDisposition.Attachment
                        else -> ContentDisposition.Inline
                    }
                    call.response.header(
                        HttpHeaders.ContentDisposition,
                        disposition.withParameter(
                            ContentDisposition.Parameters.FileName,
                            filePath.fileName.toString(),
                        ).toString(),
                    )
                    call.response.header(HttpHeaders.ContentType, ContentType.Application.Pdf.toString())
                    call.respondFile(filePath.toFile())
                } catch (e: Exception) {
                    application.log.error("获取报表文件失败", e)
                    call.respond(HttpStatusCode.InternalServerError, mapOf("error" to e.message))
                }
            }
        }

        route("/conversations") {
            get("/{conversationId}") {
                try {
                    val conversationId = call.parameters["conversationId"] ?: throw IllegalArgumentException("会话ID不能为空")
                    val hospitalId = call.hospitalScopeOrUnknown()
                    val patientName = call.request.queryParameters["patientName"].orEmpty()
                    val history = conversationHistoryStore.loadConversation(conversationId, hospitalId)
                        ?: ConversationHistoryDocument(
                            conversationId = conversationId,
                            patientName = patientName,
                            hospitalId = hospitalId,
                            messages = emptyList(),
                            updatedAt = LocalDateTime.now().toString(),
                        )
                    call.respond(HttpStatusCode.OK, history)
                } catch (e: Exception) {
                    application.log.error("加载会话历史失败", e)
                    call.respond(HttpStatusCode.InternalServerError, mapOf("error" to e.message))
                }
            }

            put("/{conversationId}") {
                if (!call.requireClinicalRole()) return@put
                try {
                    val conversationId = call.parameters["conversationId"] ?: throw IllegalArgumentException("会话ID不能为空")
                    val request = call.receive<ConversationHistoryDocument>()
                    val savedHistory = conversationHistoryStore.saveConversation(
                        request.copy(
                            conversationId = conversationId,
                            hospitalId = call.hospitalScopeOrUnknown(),
                            updatedAt = LocalDateTime.now().toString(),
                        ),
                    )
                    call.respond(HttpStatusCode.OK, savedHistory)
                } catch (e: Exception) {
                    application.log.error("保存会话历史失败", e)
                    call.respond(HttpStatusCode.InternalServerError, mapOf("error" to e.message))
                }
            }

            delete("/{conversationId}") {
                if (!call.requireClinicalRole()) return@delete
                try {
                    val conversationId = call.parameters["conversationId"] ?: throw IllegalArgumentException("会话ID不能为空")
                    val hospitalId = call.hospitalScopeOrUnknown()
                    val deleted = conversationHistoryStore.deleteConversation(conversationId, hospitalId)
                    call.respond(HttpStatusCode.OK, mapOf("deleted" to deleted))
                } catch (e: Exception) {
                    application.log.error("删除会话历史失败", e)
                    call.respond(HttpStatusCode.InternalServerError, mapOf("error" to e.message))
                }
            }
        }
        }

        route("/ai") {
            post("/analyze-and-report") {
                val token = call.extractToken()
                val socketUser = token?.let { buildSocketUser(jwtUtil, it) }
                if (socketUser == null) {
                    call.respond(HttpStatusCode.Unauthorized, mapOf("error" to "未授权访问"))
                    return@post
                }
                if (!UserRoles.isDoctor(socketUser.role) && !UserRoles.isAdmin(socketUser.role)) {
                    call.respond(HttpStatusCode.Forbidden, mapOf("error" to "无权限执行影像分析"))
                    return@post
                }

                try {
                    val request = socketJson.decodeFromString<MetricAiSocketRequest>(call.receiveText())
                    val response = buildAiResponse(
                        request = request,
                        user = socketUser,
                        onExecutionError = { error -> application.log.error("HTTP structured pipeline failed", error) },
                    )
                    call.respond(
                        HttpStatusCode.OK,
                        MetricAiHttpResponse(
                            result = response.analysisResult ?: response.message,
                            message = response.message,
                            confidence = response.confidence,
                        )
                    )
                } catch (e: Exception) {
                    application.log.error("AI 分析失败", e)
                    call.respond(
                        HttpStatusCode.InternalServerError,
                        mapOf("error" to (e.message ?: "未知错误"))
                    )
                }
            }
        }

        webSocket("/ws/ai-agent") {
            val token = call.extractToken()
            val socketUser = token?.let { buildSocketUser(jwtUtil, it) }
            if (socketUser == null) {
                close(CloseReason(CloseReason.Codes.VIOLATED_POLICY, "invalid token"))
                return@webSocket
            }
            if (!UserRoles.isDoctor(socketUser.role) && !UserRoles.isAdmin(socketUser.role)) {
                close(CloseReason(CloseReason.Codes.VIOLATED_POLICY, "role not permitted"))
                return@webSocket
            }

            sendSocketEnvelope(
                MetricAiSocketEnvelope(
                    type = "connected",
                    message = "ai-agent websocket connected",
                    createdAt = LocalDateTime.now().toString(),
                    user = socketUser,
                )
            )

            for (frame in incoming) {
                if (frame !is Frame.Text) {
                    continue
                }

                val rawText = frame.readText()
                val request = try {
                    socketJson.decodeFromString<MetricAiSocketRequest>(rawText)
                } catch (_: Exception) {
                    sendSocketEnvelope(
                        MetricAiSocketEnvelope(
                            type = "error",
                            message = "invalid websocket payload",
                            createdAt = LocalDateTime.now().toString(),
                            user = socketUser,
                        )
                    )
                    continue
                }

                sendSocketEnvelope(
                    MetricAiSocketEnvelope(
                        type = "processing",
                        requestId = request.requestId,
                        message = "ai-agent is processing your request",
                        createdAt = LocalDateTime.now().toString(),
                        user = socketUser,
                    )
                )

                val response = try {
                    buildAiResponse(
                        request = request,
                        user = socketUser,
                        onExecutionError = { error -> application.log.error("WebSocket structured pipeline failed", error) },
                    )
                } catch (e: Exception) {
                    application.log.error("WebSocket AI 分析失败", e)
                    MetricAiSocketEnvelope(
                        type = "error",
                        requestId = request.requestId,
                        message = e.message ?: "AI 分析失败",
                        createdAt = LocalDateTime.now().toString(),
                        user = socketUser,
                    )
                }

                sendSocketEnvelope(response)
            }
        }
    }
}

private fun ApplicationCall.currentRole(): String =
    principal<JWTPrincipal>()?.payload?.getClaim("role")?.asString() ?: ""

/**
 * 写操作仅允许医生与管理员；读取操作只需通过 JWT 认证。
 */
private suspend fun ApplicationCall.requireClinicalRole(): Boolean {
    val currentRole = principal<JWTPrincipal>()?.payload?.getClaim("role")?.asString()
        ?: currentRole()
    if (UserRoles.isDoctor(currentRole) || UserRoles.isAdmin(currentRole)) {
        return true
    }
    respond(HttpStatusCode.Forbidden, mapOf("error" to "无权限执行该操作"))
    return false
}

/**
 * 会话归属以 JWT 中的医院声明为准，不再信任客户端传参。
 */
private fun ApplicationCall.hospitalScopeOrUnknown(): String =
    principal<JWTPrincipal>()?.payload?.getClaim("hospitalId")?.asString()
        ?.takeIf { it.isNotBlank() }
        ?: "unknown-hospital"

private fun ApplicationCall.extractToken(): String? {
    val queryToken = request.queryParameters["token"]?.trim()
    if (!queryToken.isNullOrBlank()) {
        return queryToken
    }

    return request.headers[HttpHeaders.Authorization]
        ?.removePrefix("Bearer ")
        ?.trim()
        ?.takeUnless { it.isBlank() }
}

private fun buildSocketUser(
    jwtUtil: JwtUtil,
    token: String,
): SocketUserContext? {
    if (!jwtUtil.validateToken(token)) {
        return null
    }

    val userId = jwtUtil.getUserIdFromToken(token) ?: return null
    val username = jwtUtil.getUsernameFromToken(token)
    return SocketUserContext(
        userId = userId,
        username = username,
        displayName = username ?: userId,
        role = jwtUtil.getClaimFromToken(token, "role", String::class.java),
    )
}

private suspend fun buildAiResponse(
    request: MetricAiSocketRequest,
    user: SocketUserContext,
    onExecutionError: (Throwable) -> Unit = {},
): MetricAiSocketEnvelope {
    val normalizedRequest = request.normalizeFor(user)
    val hasImage = !normalizedRequest.imageData.isNullOrBlank()
    val hasMessage = !normalizedRequest.message.isNullOrBlank()

    require(hasImage || hasMessage) { "消息与图片不能同时为空" }

    val createdAt = LocalDateTime.now().toString()
    when (determineMetricAiConversationScope(normalizedRequest.message, hasImage)) {
        MetricAiConversationScope.UNSUPPORTED -> {
            return MetricAiSocketEnvelope(
                type = "ai_response",
                requestId = normalizedRequest.requestId,
                message = buildUnsupportedMetricAiPrompt(),
                createdAt = createdAt,
                user = user,
            )
        }

        MetricAiConversationScope.METRIC_DISCUSSION -> {
            return MetricAiSocketEnvelope(
                type = "ai_response",
                requestId = normalizedRequest.requestId,
                message = buildTextReply(normalizedRequest),
                createdAt = createdAt,
                user = user,
            )
        }

        MetricAiConversationScope.IMAGE_ANALYSIS -> Unit
    }

    val pipelineExecution = runCatching {
        runLocalMetricPipeline(normalizedRequest, user.userId)
    }

    if (pipelineExecution.isSuccess) {
        val research = pipelineExecution.getOrNull()?.let {
            metricPayloadJson.decodeFromString(GeneratedReportPayload.serializer(), it).intendedUse == "research"
        } == true
        return MetricAiSocketEnvelope(
            type = "ai_response",
            requestId = normalizedRequest.requestId,
            message = if (research) "科研影像分割与非诊断报告已完成" else "结构化影像分析与正式报告已完成",
            analysisResult = pipelineExecution.getOrNull(),
            confidence = if (research) null else 95,
            createdAt = createdAt,
            user = user,
        )
    }

    val error = pipelineExecution.exceptionOrNull() ?: IllegalStateException("结构化影像分析失败")
    onExecutionError(error)
    return MetricAiSocketEnvelope(
        type = "ai_response",
        requestId = normalizedRequest.requestId,
        message = "结构化影像分析未完成，未启用 LLM 代替医学分析。请复核输入影像或联系人工复核。",
        analysisResult = buildImageFallbackResponse(normalizedRequest, error),
        confidence = 0,
        createdAt = createdAt,
        user = user,
    )
}

private fun MetricAiSocketRequest.normalizeFor(_user: SocketUserContext): MetricAiSocketRequest {
    val imageType = normalizeImageType(imageType)
    return copy(
        requestId = requestId ?: "req-${System.currentTimeMillis()}",
        type = type.trim().ifBlank { "chat" },
        message = message?.trim(),
        imageData = imageData?.trim(),
        imageType = imageType,
        patientId = patientId?.trim().takeUnless { it.isNullOrBlank() } ?: "unknown-patient",
        patientName = patientName?.trim().takeUnless { it.isNullOrBlank() } ?: "未知患者",
        hospitalId = hospitalId?.trim().takeUnless { it.isNullOrBlank() } ?: "unknown-hospital",
    )
}

private fun normalizeImageType(rawType: String?): String {
    return when (rawType?.trim()?.uppercase()?.replace("-", "")?.replace("_", "")) {
        "XRAY" -> "XRAY"
        "CT" -> "CT"
        "MRI" -> "MRI"
        "ULTRASOUND" -> "ULTRASOUND"
        "PATHOLOGY" -> "PATHOLOGY"
        else -> "OTHER"
    }
}

private fun MetricAiSocketRequest.toAgentInput(): String {
    return toAgentInput(socketJson)
}

private fun buildTextReply(request: MetricAiSocketRequest): String {
    val patientLabel = request.patientName ?: request.patientId ?: "当前患者"
    return buildString {
        append("已收到关于")
        append(patientLabel)
        append("的医疗影像/指标分析问题")
        if (!request.message.isNullOrBlank()) {
            append("：")
            append(request.message)
        }
        append("。当前文本助手仅可解释既有影像所见、测量指标和正式报告内容；")
        append("不会执行分割、不会生成诊断性影像结论、不会改写正式结构化分析结果。")
        append("如需正式分析结果和正式报告，请上传医学影像并走受控结构化流水线。")
    }
}

private fun buildImageFallbackResponse(
    request: MetricAiSocketRequest,
    error: Throwable,
): String {
    return buildString {
        appendLine("结构化影像分析状态")
        appendLine("患者: ${request.patientName} (${request.patientId})")
        appendLine("影像类型: ${request.imageType}")
        if (!request.message.isNullOrBlank()) {
            appendLine("补充说明: ${request.message}")
        }
        appendLine("正式结构化分析未成功完成。")
        appendLine("当前系统已阻止 LLM 代替 U-Net/结构化分析工具生成医学分析结论。")
        append("建议: 请结合原始影像、临床表现和人工复核进一步处理。")
        error.message?.takeIf { it.isNotBlank() }?.let {
            append(" 详细原因: ")
            append(it)
        }
    }
}

private suspend fun runLocalMetricPipeline(
    request: MetricAiSocketRequest,
    actorUserId: String?,
): String {
    return executeControlledMetricReportPipeline(
        request.toAgentInput(),
        DatabaseMetricReportRegistration,
        actorUserId,
    )
}

private fun decodeAnalysisResult(rawBody: String): AnalysisResultDto.AnalysisResultComplete {
    runCatching {
        metricPayloadJson.decodeFromString(GeneratedReportPayload.serializer(), rawBody).analysis
    }.getOrNull()?.let { return it }

    runCatching {
        metricPayloadJson.decodeFromString(MedicalImageAnalysisPayload.serializer(), rawBody).analysis
    }.getOrNull()?.let { return it }

    return metricPayloadJson.decodeFromString(AnalysisResultDto.AnalysisResultComplete.serializer(), rawBody)
}

private fun decodeReport(rawBody: String): ReportDto.ReportComplete {
    runCatching {
        metricPayloadJson.decodeFromString(GeneratedReportPayload.serializer(), rawBody).report
    }.getOrNull()?.let { return it }

    runCatching {
        metricPayloadJson.decodeFromString(ReportDto.ReportComplete.serializer(), rawBody)
    }.getOrNull()?.let { return it }

    val createRequest = metricPayloadJson.decodeFromString(ReportDto.ReportCreate.serializer(), rawBody)
    val now = LocalDateTime.now().toString()
    return ReportDto.ReportComplete(
        id = UUID.randomUUID().toString(),
        hospitalId = createRequest.hospitalId,
        patientId = createRequest.patientId,
        patientName = createRequest.patientName,
        analysisIds = createRequest.analysisIds,
        reportType = createRequest.reportType,
        filePath = null,
        fileSize = null,
        status = "generating",
        createdAt = now,
        generatedAt = null,
        errorMessage = null,
    )
}

private suspend fun DefaultWebSocketServerSession.sendSocketEnvelope(
    envelope: MetricAiSocketEnvelope,
) {
    send(Frame.Text(socketJson.encodeToString(envelope)))
}
