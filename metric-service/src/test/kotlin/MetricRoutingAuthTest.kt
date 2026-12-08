package com.example

import com.auth0.jwt.JWT
import com.auth0.jwt.algorithms.Algorithm
import database.table.AnalysisResults
import database.table.MedicalImages
import database.table.Reports
import io.ktor.client.request.bearerAuth
import io.ktor.client.request.get
import io.ktor.client.request.post
import io.ktor.client.request.setBody
import io.ktor.http.ContentType
import io.ktor.http.HttpStatusCode
import io.ktor.http.contentType
import io.ktor.server.config.MapApplicationConfig
import io.ktor.server.testing.testApplication
import org.jetbrains.exposed.sql.Database
import org.jetbrains.exposed.sql.SchemaUtils
import org.jetbrains.exposed.sql.transactions.transaction
import java.util.Date
import java.util.UUID
import kotlin.test.Test
import kotlin.test.assertEquals

class MetricRoutingAuthTest {
    @Test
    fun `metric CRUD requires authentication and clinical roles for writes`() = testApplication {
        val secret = "synthetic-metric-jwt-not-production"
        environment {
            config = MapApplicationConfig(
                "jwt.secret" to secret,
                "jwt.expiration" to "3600000",
                "jwt.issuer" to "metric-test",
                "jwt.audience" to "metric-test",
                "jwt.realm" to "metric-test",
            )
        }

        Database.connect(
            "jdbc:h2:mem:${UUID.randomUUID()};MODE=MySQL;DB_CLOSE_DELAY=-1",
            driver = "org.h2.Driver",
        )
        transaction { SchemaUtils.create(MedicalImages, AnalysisResults, Reports) }

        application {
            configureSecurity()
            configureWebSockets()
            configureSerialization()
            configureRouting()
        }

        fun token(id: String, role: String) = JWT.create()
            .withIssuer("metric-test")
            .withAudience("metric-test")
            .withSubject(id)
            .withClaim("role", role)
            .withExpiresAt(Date(System.currentTimeMillis() + 60_000))
            .sign(Algorithm.HMAC256(secret))

        val doctor = token("doctor-1", "doctor")
        val nurse = token("nurse-1", "nurse")
        val receptionist = token("receptionist-1", "receptionist")
        val createBody =
            """{"hospitalId":"H-1","patientId":"P-1","patientName":"测试患者","imageType":"XRAY","filePath":"/tmp/not-used.png"}"""

        // 未认证访问整组路由一律 401
        assertEquals(HttpStatusCode.Unauthorized, client.get("/images").status)
        assertEquals(
            HttpStatusCode.Unauthorized,
            client.post("/images") {
                contentType(ContentType.Application.Json)
                setBody(createBody)
            }.status,
        )
        assertEquals(HttpStatusCode.Unauthorized, client.get("/analyses").status)
        assertEquals(HttpStatusCode.Unauthorized, client.get("/reports").status)

        // 读取对任意已认证角色开放
        assertEquals(HttpStatusCode.OK, client.get("/images") { bearerAuth(nurse) }.status)
        assertEquals(HttpStatusCode.OK, client.get("/analyses") { bearerAuth(nurse) }.status)
        assertEquals(HttpStatusCode.OK, client.get("/reports") { bearerAuth(receptionist) }.status)

        // 写操作仅允许 doctor/admin
        assertEquals(
            HttpStatusCode.Forbidden,
            client.post("/images") {
                bearerAuth(nurse)
                contentType(ContentType.Application.Json)
                setBody(createBody)
            }.status,
        )
        assertEquals(
            HttpStatusCode.Forbidden,
            client.post("/reports") {
                bearerAuth(receptionist)
                contentType(ContentType.Application.Json)
                setBody(
                    """{"hospitalId":"H-1","patientId":"P-1","patientName":"测试患者","analysisIds":[],"reportType":"general"}"""
                )
            }.status,
        )

        assertEquals(
            HttpStatusCode.Created,
            client.post("/images") {
                bearerAuth(doctor)
                contentType(ContentType.Application.Json)
                setBody(createBody)
            }.status,
        )
    }
}
