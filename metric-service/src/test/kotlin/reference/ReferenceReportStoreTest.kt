package reference

import aiagent.registration.DatabaseMetricReportRegistration
import aiagent.registration.ReferencePayloadCodec
import aiagent.strategy.executeControlledMetricReportPipeline
import aiagent.tools.GeneratedReportPayload
import aiagent.tools.toolJson
import com.example.database.repository.ReferenceReportRepository
import database.table.AnalysisResults
import database.table.ReferenceReports
import database.table.Reports
import kotlinx.coroutines.runBlocking
import org.jetbrains.exposed.sql.Database
import org.jetbrains.exposed.sql.SchemaUtils
import org.jetbrains.exposed.sql.selectAll
import org.jetbrains.exposed.sql.transactions.transaction
import java.awt.Color
import java.awt.image.BufferedImage
import java.nio.file.Files
import java.nio.file.Path
import java.util.Base64
import java.util.UUID
import javax.imageio.ImageIO
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertFailsWith
import kotlin.test.assertNotNull
import kotlin.test.assertNull
import kotlin.test.assertTrue

class ReferenceReportStoreTest {
    @Test
    fun `pipeline stores a versioned reference report with the registration`() = runBlocking {
        connect()
        transaction { SchemaUtils.create(AnalysisResults, Reports, ReferenceReports) }
        val imagePath = createSampleImage()
        var payload: GeneratedReportPayload? = null

        try {
            val result = executeControlledMetricReportPipeline(
                inputFor(imagePath),
                DatabaseMetricReportRegistration,
                "user-1",
            )
            val decoded = toolJson.decodeFromString(GeneratedReportPayload.serializer(), result)
            payload = decoded

            val canonical = ReferencePayloadCodec.canonical(decoded)
            val expectedSha = ReferencePayloadCodec.sha256(canonical)

            val storedAnalysisId = uuidOf(decoded.analysisId.ifBlank { decoded.analysis.id })
            transaction {
                val row = ReferenceReports.selectAll().single()
                assertEquals("draft", row[ReferenceReports.status])
                assertEquals(1, row[ReferenceReports.schemaVersion])
                assertEquals("user-1", row[ReferenceReports.createdBy])
                assertEquals(expectedSha, row[ReferenceReports.payloadSha256])
                assertEquals(canonical, row[ReferenceReports.payload])
                assertEquals(storedAnalysisId, row[ReferenceReports.analysisId])
                assertEquals(decoded.intendedUse, row[ReferenceReports.intendedUse])
                assertEquals(decoded.report.reportType, row[ReferenceReports.reportType])
            }
        } finally {
            Files.deleteIfExists(imagePath)
            payload?.report?.filePath?.let { Files.deleteIfExists(Path.of(it)) }
        }
    }

    @Test
    fun `repository scopes reads by hospital and analysis id`() = runBlocking {
        connect()
        transaction { SchemaUtils.create(AnalysisResults, Reports, ReferenceReports) }
        val imagePath = createSampleImage()
        var payload: GeneratedReportPayload? = null

        try {
            val result = executeControlledMetricReportPipeline(
                inputFor(imagePath),
                DatabaseMetricReportRegistration,
                "user-1",
            )
            val decoded = toolJson.decodeFromString(GeneratedReportPayload.serializer(), result)
            payload = decoded

            val analysisId = uuidOf(decoded.analysisId.ifBlank { decoded.analysis.id })
            val referenceId = transaction {
                ReferenceReports.selectAll().single()[ReferenceReports.id]
            }
            val repository = ReferenceReportRepository()

            assertEquals(1, repository.findByAnalysisId("H-REG", analysisId).size)
            assertTrue(repository.findByAnalysisId("H-OTHER", analysisId).isEmpty())
            assertNotNull(repository.get("H-REG", referenceId))
            assertNull(repository.get("H-OTHER", referenceId))
        } finally {
            Files.deleteIfExists(imagePath)
            payload?.report?.filePath?.let { Files.deleteIfExists(Path.of(it)) }
        }
    }

    @Test
    fun `registration failure rolls back the reference report row`() = runBlocking {
        connect()
        transaction { SchemaUtils.create(AnalysisResults, ReferenceReports) }
        val imagePath = createSampleImage()

        try {
            assertFailsWith<IllegalStateException> {
                executeControlledMetricReportPipeline(
                    inputFor(imagePath),
                    DatabaseMetricReportRegistration,
                    "user-1",
                )
            }
            transaction {
                assertEquals(0L, AnalysisResults.selectAll().count())
                assertEquals(0L, ReferenceReports.selectAll().count())
            }
        } finally {
            Files.deleteIfExists(imagePath)
        }
    }

    private fun uuidOf(raw: String): String {
        val match = Regex(
            "[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"
        ).find(raw)?.value
        return match ?: raw
    }

    private fun connect() {
        Database.connect(
            "jdbc:h2:mem:${UUID.randomUUID()};MODE=MySQL;DB_CLOSE_DELAY=-1",
            driver = "org.h2.Driver",
        )
    }

    private fun inputFor(imagePath: Path): String = """
        {
          "imagePath": "${toDataUrl(imagePath)}",
          "imageType": "XRAY",
          "hospitalId": "H-REG",
          "patientId": "P-REG",
          "patientName": "参考报告测试患者"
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

        val path = Files.createTempFile("reference-report-", ".png")
        ImageIO.write(image, "png", path.toFile())
        return path
    }

    private fun toDataUrl(path: Path): String {
        val bytes = Files.readAllBytes(path)
        return "data:image/png;base64,${Base64.getEncoder().encodeToString(bytes)}"
    }
}
