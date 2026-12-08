package com.example

import com.example.GatewayUtil.forwardRequest
import io.ktor.client.*
import io.ktor.client.engine.cio.*
import io.ktor.client.plugins.websocket.*
import io.ktor.http.*
import io.ktor.server.application.*
import io.ktor.server.auth.*
import io.ktor.server.request.*
import io.ktor.server.response.*
import io.ktor.server.routing.*
import io.ktor.server.websocket.*
import io.ktor.websocket.*
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.launch
import kotlinx.serialization.Serializable



/**
 * 路由配置
 * 定义网关的所有路由规则
 */
fun Application.configureRouting() {
    routing{
        // 健康检查端点
        get("/health") {
            call.respond(
                HealthResponse(
                    status = "UP",
                    service = "api-gateway",
                    timestamp = System.currentTimeMillis()
                )
            )
        }

        // 测试JWT端点（用于调试）
        get("/test-jwt") {
            val authHeader = call.request.headers["Authorization"]
            call.application.environment.log.info("测试JWT: Authorization=$authHeader")
            call.respond(
                mapOf(
                    "hasAuthorization" to (authHeader != null),
                    "authorizationHeader" to (authHeader?.take(50) ?: "null")
                )
            )
        }

        // 指标端点 (用于 Prometheus 监控)
        get("/metrics") {
            call.respondText("Prometheus metrics endpoint", ContentType.Text.Plain)
        }
        // 服务路由 - 认证服务
        // 仅登录/注册/刷新/账号解析与医院科室只读列表公开，其余用户管理接口需要 JWT。
        route("/api/auth") {
            post("/login") { forwardToService(call, "auth") }
            post("/register") { forwardToService(call, "auth") }
            post("/refresh") { forwardToService(call, "auth") }
            post("/resolve-account") { forwardToService(call, "auth") }
            get("/hospitals") { forwardToService(call, "auth") }
            get("/hospitals/{...}") { forwardToService(call, "auth") }
            get("/departments/{...}") { forwardToService(call, "auth") }

            authenticate("jwt") {
                get("/{...}") { forwardToService(call, "auth") }
                post("/{...}") { forwardToService(call, "auth") }
                put("/{...}") { forwardToService(call, "auth") }
                delete("/{...}") { forwardToService(call, "auth") }
            }
        }

        // 服务路由 - 患者服务(需要认证)
        route("/patients") {
            authenticate("jwt") {
                get("/{...}") {
                    call.application.environment.log.info("患者服务GET请求: ${call.request.path()}")
                    forwardToService(call, "patient")
                }
                post("/{...}") {
                    call.application.environment.log.info("患者服务POST请求: ${call.request.path()}")
                    forwardToService(call, "patient")
                }
                put("/{...}") {
                    call.application.environment.log.info("患者服务PUT请求: ${call.request.path()}")
                    forwardToService(call, "patient")
                }
                delete("/{...}") {
                    call.application.environment.log.info("患者服务DELETE请求: ${call.request.path()}")
                    forwardToService(call, "patient")
                }
            }
        }

        // 服务路由 - 指标服务(需要认证)
        route("/metric") {
            authenticate("jwt") {
                head("/research/{...}") {
                    forwardToService(call, "metric")
                }
                get("/{...}") {
                    forwardToService(call, "metric")
                }
                post("/{...}") {
                    forwardToService(call, "metric")
                }
                put("/{...}") {
                    forwardToService(call, "metric")
                }
                delete("/{...}") {
                    forwardToService(call, "metric")
                }
            }
        }

        // WebSocket 代理 - 通知(auth) 与 AI Agent(metric)
        webSocket("/ws/notifications") { proxyWebSocket(this, "auth") }
        webSocket("/ws/ai-agent") { proxyWebSocket(this, "metric") }

        // 404处理 - 支持所有HTTP方法
        route("{...}") {
            handle {
                call.respond(
                    HttpStatusCode.NotFound,
                    StandardResponse(
                        success = false,
                        code = 404,
                        message = "接口不存在",
                        data = null
                    )
                )
            }
        }
    }
}

/**
 * 转发请求到指定服务
 */
private suspend fun forwardToService(
    call: ApplicationCall,
    serviceName: String,
) {
    val service = ServiceConfig.services[serviceName]
        ?: run {
            call.application.environment.log.error("服务未注册: $serviceName")
            call.respond(
                HttpStatusCode.InternalServerError,
                StandardResponse(
                    success = false,
                    code = 500,
                    message = "服务未注册",
                    data = null
                )
            )
            return
        }

    // 构建目标URL
    val originalPath = call.request.path()
    val pathWithoutPrefix = originalPath.substring(service.pathPrefix.length)

    // 修复路径拼接问题，避免双斜杠
    // 特别处理：当pathWithoutPrefix为空时，确保目标路径正确
    val targetPath = if (pathWithoutPrefix.isEmpty()) {
        // 当路径前缀与原始路径完全匹配时，保持服务的基本路径结构
        service.baseUrl
    } else if (pathWithoutPrefix.startsWith("/") || service.baseUrl.endsWith("/")) {
        "${service.baseUrl}$pathWithoutPrefix"
    } else {
        "${service.baseUrl}/$pathWithoutPrefix"
    }

    // 对于患者服务，确保请求转发到正确的路径
    val normalizedPath = if (serviceName == "patient") {
        if (targetPath == service.baseUrl) {
            "${service.baseUrl}/patients"
        } else if (!targetPath.contains("/patients")) {
            "${service.baseUrl}/patients${pathWithoutPrefix}"
        } else {
            targetPath
        }
    } else {
        targetPath
    }
    val targetUrl = "$normalizedPath${if (!call.request.queryString().isNullOrEmpty()) "?${call.request.queryString()}" else ""}"

    call.application.environment.log.info("转发请求: $serviceName, 原始路径: $originalPath, 目标URL: $targetUrl")

    // 转发请求
    call.forwardRequest(targetUrl, call.request.headers)
}
/**
 * 把客户端 WebSocket 会话透明代理到后端服务，保留查询串（含 token）。
 */
private suspend fun proxyWebSocket(
    session: DefaultWebSocketServerSession,
    serviceName: String,
) {
    val service = ServiceConfig.services[serviceName]
    if (service == null) {
        session.close(CloseReason(CloseReason.Codes.INTERNAL_ERROR, "service not registered"))
        return
    }

    val wsBase = service.baseUrl
        .replaceFirst("https://", "wss://")
        .replaceFirst("http://", "ws://")
    val targetUrl = "$wsBase${session.call.request.uri}"
    val client = HttpClient(CIO) { install(io.ktor.client.plugins.websocket.WebSockets) }

    try {
        val upstream = client.webSocketSession(targetUrl)
        try {
            coroutineScope {
                launch {
                    for (frame in session.incoming) {
                        upstream.send(frame)
                    }
                }
                launch {
                    for (frame in upstream.incoming) {
                        session.send(frame)
                    }
                }
            }
        } finally {
            runCatching { upstream.close() }
        }
    } catch (e: Exception) {
        session.call.application.log.error("WebSocket 代理失败: $targetUrl", e)
        runCatching {
            session.close(CloseReason(CloseReason.Codes.INTERNAL_ERROR, "upstream unavailable"))
        }
    } finally {
        client.close()
    }
}
