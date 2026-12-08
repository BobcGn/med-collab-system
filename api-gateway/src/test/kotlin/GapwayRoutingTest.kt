package com.example

import com.auth0.jwt.JWT
import com.auth0.jwt.algorithms.Algorithm
import io.ktor.client.plugins.websocket.*
import io.ktor.client.request.*
import io.ktor.client.statement.bodyAsText
import io.ktor.http.*
import io.ktor.server.application.*
import io.ktor.server.config.MapApplicationConfig
import io.ktor.server.engine.embeddedServer
import io.ktor.server.netty.Netty
import io.ktor.server.request.receiveText
import io.ktor.server.response.respondText
import io.ktor.server.routing.*
import io.ktor.server.testing.testApplication
import io.ktor.server.websocket.*
import io.ktor.websocket.*
import java.net.ServerSocket
import java.net.Socket
import java.util.Date
import kotlin.test.Test
import kotlin.test.assertEquals

class GapwayRoutingTest {

    private fun freePort(): Int = ServerSocket(0).use { it.localPort }

    private fun waitForPort(port: Int) {
        repeat(60) {
            try {
                Socket("127.0.0.1", port).use { return }
            } catch (_: Exception) {
                Thread.sleep(50)
            }
        }
    }

    @Test
    fun `auth endpoints are whitelisted and management endpoints require a token`() = testApplication {
        val downstream = embeddedServer(Netty, port = 0) {
            routing {
                post("/login") { call.respondText("login-ok") }
                get("/hospitals") { call.respondText("hospitals") }
                get("/users") { call.respondText("users") }
                delete("/users/batch") { call.respondText(call.receiveText()) }
            }
        }.start(wait = false)
        val port = kotlinx.coroutines.runBlocking { downstream.engine.resolvedConnectors().first().port }
        waitForPort(port)

        try {
            val secret = "synthetic-gateway-jwt-not-production"
            environment {
                config = MapApplicationConfig(
                    "jwt.secret" to secret,
                    "jwt.expiration" to "3600000",
                    "jwt.issuer" to "gateway-test",
                    "jwt.audience" to "gateway-test",
                    "jwt.realm" to "gateway-test",
                    "services.auth.baseUrl" to "http://127.0.0.1:$port",
                    "services.auth.pathPrefix" to "/api/auth",
                    "services.patient.baseUrl" to "http://127.0.0.1:$port",
                    "services.patient.pathPrefix" to "/patients",
                    "services.metric.baseUrl" to "http://127.0.0.1:$port",
                    "services.metric.pathPrefix" to "/metric",
                )
            }
            application { module() }

            // 公开端点无需 token
            assertEquals(HttpStatusCode.OK, client.post("/api/auth/login").status)
            assertEquals(HttpStatusCode.OK, client.get("/api/auth/hospitals").status)

            // 用户管理接口在网关层即要求 JWT
            assertEquals(HttpStatusCode.Unauthorized, client.get("/api/auth/users").status)
            assertEquals(HttpStatusCode.Unauthorized, client.get("/api/auth/users/batch").status)

            val token = JWT.create()
                .withIssuer("gateway-test")
                .withAudience("gateway-test")
                .withSubject("admin-1")
                .withExpiresAt(Date(System.currentTimeMillis() + 60_000))
                .sign(Algorithm.HMAC256(secret))

            assertEquals(
                HttpStatusCode.OK,
                client.get("/api/auth/users") {
                    header(HttpHeaders.Authorization, "Bearer $token")
                }.status,
            )

            // DELETE 请求体必须被网关转发
            val deleteResponse = client.delete("/api/auth/users/batch") {
                header(HttpHeaders.Authorization, "Bearer $token")
                contentType(ContentType.Application.Json)
                setBody("""["a","b"]""")
            }
            assertEquals(HttpStatusCode.OK, deleteResponse.status)
            assertEquals("""["a","b"]""", deleteResponse.bodyAsText())

            // 患者路由仍然要求 JWT
            assertEquals(HttpStatusCode.Unauthorized, client.get("/patients/anything").status)
        } finally {
            downstream.stop(1000, 2000)
        }
    }

    @Test
    fun `websocket notifications are proxied to the auth service`() = testApplication {
        val downstream = embeddedServer(Netty, port = 0) {
            install(io.ktor.server.websocket.WebSockets)
            routing {
                webSocket("/ws/notifications") {
                    for (frame in incoming) {
                        if (frame is Frame.Text) {
                            send(Frame.Text("echo:${frame.readText()}"))
                        }
                    }
                }
            }
        }.start(wait = false)
        val port = kotlinx.coroutines.runBlocking { downstream.engine.resolvedConnectors().first().port }
        waitForPort(port)

        try {
            environment {
                config = MapApplicationConfig(
                    "jwt.secret" to "synthetic-gateway-jwt-not-production",
                    "jwt.expiration" to "3600000",
                    "jwt.issuer" to "gateway-test",
                    "jwt.audience" to "gateway-test",
                    "jwt.realm" to "gateway-test",
                    "services.auth.baseUrl" to "http://127.0.0.1:$port",
                    "services.auth.pathPrefix" to "/api/auth",
                    "services.patient.baseUrl" to "http://127.0.0.1:$port",
                    "services.patient.pathPrefix" to "/patients",
                    "services.metric.baseUrl" to "http://127.0.0.1:$port",
                    "services.metric.pathPrefix" to "/metric",
                )
            }
            application { module() }

            val wsClient = createClient { install(io.ktor.client.plugins.websocket.WebSockets) }
            wsClient.webSocket("/ws/notifications?token=test-token") {
                send(Frame.Text("hello"))
                val reply = incoming.receive()
                assertEquals("echo:hello", (reply as Frame.Text).readText())
            }
        } finally {
            downstream.stop(1000, 2000)
        }
    }
}
