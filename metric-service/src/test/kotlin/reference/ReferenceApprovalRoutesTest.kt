package reference

import aiagent.registration.DatabaseMetricReportRegistration
import aiagent.strategy.executeControlledMetricReportPipeline
import aiagent.tools.GeneratedReportPayload
import aiagent.tools.toolJson
import com.auth0.jwt.JWT
import com.auth0.jwt.algorithms.Algorithm
import com.example.configureSecurity
import com.example.configureSerialization
import com.example.database.repository.ReferenceReportRecord
import com.example.database.repository.ReferenceReportRepository
import database.table.AnalysisResults
import database.table.FormalReportLinks
import database.table.ReferenceReportApprovalEvents
import database.table.ReferenceReports
import database.table.Reports
import io.ktor.client.request.*
import io.ktor.client.statement.*
import io.ktor.http.*
import io.ktor.server.config.MapApplicationConfig
import io.ktor.server.routing.routing
import io.ktor.server.testing.testApplication
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import org.jetbrains.exposed.sql.Database
import org.jetbrains.exposed.sql.SchemaUtils
import org.jetbrains.exposed.sql.SqlExpressionBuilder.eq
import org.jetbrains.exposed.sql.selectAll
import org.jetbrains.exposed.sql.transactions.transaction
import java.awt.Color
import java.awt.image.BufferedImage
import java.nio.file.Files
import java.nio.file.Path
import java.util.Base64
import java.util.Date
import java.util.UUID
import javax.imageio.ImageIO
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertNotNull

class ReferenceApprovalRoutesTest {
    @Test
    fun `approval routes enforce identity role and hospital scope`() = testApplication {
        val secret = "synthetic-reference-jwt-not-production"
        environment {
            config = MapApplicationConfig(
                "jwt.secret" to secret,
                "jwt.issuer" to "reference-test",
                "jwt.audience" to "reference-test",
                "jwt.realm" to "reference-test",
            )
        }

        connect()
        createTables()
        val seeded = seedReference()
        val repository = ReferenceReportRepository()
        val service = ReferenceApprovalService(repository)
        val settings = ReferenceReportSettings(approverRoles = setOf("doctor"))
        val identities = mapOf(
            "doctor-1" to ReferenceIdentity("doctor-1", "王医生", "doctor", "H-REG"),
            "nurse-1" to ReferenceIdentity("nurse-1", "李护士", "nurse", "H-REG"),
            "other-doctor" to ReferenceIdentity("other-doctor", "赵医生", "doctor", "H-OTHER"),
        )

        application {
            configureSecurity()
            configureSerialization()
            routing {
                referenceReportRoutes(
                    settings,
                    ReferenceIdentityValidator { subject, _ -> identities.getValue(subject) },
                    repository,
                    service,
                )
            }
        }

        fun token(id: String) = JWT.create()
            .withIssuer("reference-test")
            .withAudience("reference-test")
            .withSubject(id)
            .withExpiresAt(Date(System.currentTimeMillis() + 60_000))
            .sign(Algorithm.HMAC256(secret))

        var promotedPath: String? = null
        try {
            val referenceId = seeded.record.id
            val approvalPath = "/reference-reports/$referenceId/approval"

            assertEquals(
                HttpStatusCode.Unauthorized,
                client.get("/reference-reports/$referenceId").status,
            )

            val nurse = client.post(approvalPath) {
                bearerAuth(token("nurse-1"))
                contentType(ContentType.Application.Json)
                setBody("""{"decision":"approved"}""")
            }
            assertEquals(HttpStatusCode.Forbidden, nurse.status)
            assertEquals("APPROVAL_ROLE_NOT_PERMITTED", errorCode(nurse.bodyAsText()))

            val otherHospital = client.post(approvalPath) {
                bearerAuth(token("other-doctor"))
                contentType(ContentType.Application.Json)
                setBody("""{"decision":"approved"}""")
            }
            assertEquals(HttpStatusCode.NotFound, otherHospital.status)

            val approved = client.post(approvalPath) {
                bearerAuth(token("doctor-1"))
                contentType(ContentType.Application.Json)
                setBody("""{"decision":"approved","comment":"同意"}""")
            }
            assertEquals(HttpStatusCode.OK, approved.status)
            assertEquals("approved", status(approved.bodyAsText()))

            val promote = client.post("/reference-reports/$referenceId/formal-report") {
                bearerAuth(token("doctor-1"))
            }
            assertEquals(HttpStatusCode.Created, promote.status)
            val reportId = Json.parseToJsonElement(promote.bodyAsText())
                .jsonObject["reportId"]?.jsonPrimitive?.content
            assertNotNull(reportId)
            assertEquals("formal_registered", repository.get("H-REG", referenceId)?.status)

            promotedPath = transaction {
                Reports.selectAll()
                    .where { Reports.id eq reportId }
                    .single()[Reports.filePath]
            }
            assertNotNull(promotedPath)
        } finally {
            cleanup(seeded, promotedPath)
        }
    }

    private fun status(body: String): String? =
        Json.parseToJsonElement(body).jsonObject["status"]?.jsonPrimitive?.content

    private fun errorCode(body: String): String? =
        Json.parseToJsonElement(body).jsonObject["code"]?.jsonPrimitive?.content

    private fun connect() {
        Database.connect(
            "jdbc:h2:mem:${UUID.randomUUID()};MODE=MySQL;DB_CLOSE_DELAY=-1",
            driver = "org.h2.Driver",
        )
    }

    private fun createTables() {
        transaction {
            SchemaUtils.create(
                AnalysisResults,
                Reports,
                ReferenceReports,
                ReferenceReportApprovalEvents,
                FormalReportLinks,
            )
        }
    }

    private data class Seeded(val record: ReferenceReportRecord, val payload: GeneratedReportPayload)

    private suspend fun seedReference(): Seeded {
        val imagePath = createSampleImage()
        return try {
            val result = executeControlledMetricReportPipeline(
                inputFor(imagePath),
                DatabaseMetricReportRegistration,
                "seed-user",
            )
            val payload = toolJson.decodeFromString(GeneratedReportPayload.serializer(), result)
            val id = transaction {
                ReferenceReports.selectAll().single()[ReferenceReports.id]
            }
            Seeded(ReferenceReportRepository().get("H-REG", id)!!, payload)
        } finally {
            Files.deleteIfExists(imagePath)
        }
    }

    private fun cleanup(seeded: Seeded, promotedPath: String?) {
        seeded.payload.report.filePath?.let { Files.deleteIfExists(Path.of(it)) }
        promotedPath?.let { Files.deleteIfExists(Path.of(it)) }
    }

    private fun inputFor(imagePath: Path): String = """
        {
          "imagePath": "${toDataUrl(imagePath)}",
          "imageType": "XRAY",
          "hospitalId": "H-REG",
          "patientId": "P-REG",
          "patientName": "审批路由测试患者"
        }
    """.trimIndent()

    private fun createSampleImage(): Path {
        val image = BufferedImage(96, 96, BufferedImage.TYPE_INT_RGB)
        for (y in 0 until image.height) {
            for (x in 0 until image.width) {
                val color = if (x in 24..68 && y in 18..60) {
                    Color(230, 230, 230)
                } else {
                    Color(25, 25, 25)
                }
                image.setRGB(x, y, color.rgb)
            }
        }

        val path = Files.createTempFile("reference-approval-route-", ".png")
        ImageIO.write(image, "png", path.toFile())
        return path
    }

    private fun toDataUrl(path: Path): String {
        val bytes = Files.readAllBytes(path)
        return "data:image/png;base64,${Base64.getEncoder().encodeToString(bytes)}"
    }
}
