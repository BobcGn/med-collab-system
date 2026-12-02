package aiagent.registration

import aiagent.strategy.executeControlledMetricReportPipeline
import aiagent.tools.GeneratedReportPayload
import aiagent.tools.toolJson
import database.table.AnalysisResults
import database.table.ReferenceReports
import database.table.Reports
import kotlinx.coroutines.runBlocking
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
import java.util.UUID
import javax.imageio.ImageIO
import kotlin.test.Test
import kotlin.test.assertContains
import kotlin.test.assertEquals
import kotlin.test.assertFailsWith
import kotlin.test.assertFalse
import kotlin.test.assertNotNull
import kotlin.test.assertTrue

class MetricReportRegistrationTest {
    @Test
    fun `successful pipeline registers analysis and report in one transaction`() = runBlocking {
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

            val reportPath = Path.of(decoded.report.filePath!!)
            assertTrue(Files.exists(reportPath))

            val analysisId = uuidOf(decoded.analysis.id)
            val reportId = uuidOf(decoded.report.id)
            transaction {
                val analysis = AnalysisResults.selectAll()
                    .where { AnalysisResults.id eq analysisId }
                    .single()
                assertEquals("success", analysis[AnalysisResults.status])
                assertNotNull(analysis[AnalysisResults.completedAt])
                assertFalse(analysis[AnalysisResults.isDeleted])

                val report = Reports.selectAll()
                    .where { Reports.id eq reportId }
                    .single()
                assertEquals("completed", report[Reports.status])
                assertEquals(decoded.report.filePath, report[Reports.filePath])
                assertEquals(decoded.report.fileSize, report[Reports.fileSize])
                assertNotNull(report[Reports.generatedAt])
                assertContains(report[Reports.analysisIds], analysisId)
            }

            // Re-registering the same payload must not create a second row.
            DatabaseMetricReportRegistration.register(decoded, "user-1")
            transaction {
                assertEquals(1L, AnalysisResults.selectAll().count())
                assertEquals(1L, Reports.selectAll().count())
                assertEquals(1L, ReferenceReports.selectAll().count())
            }
        } finally {
            Files.deleteIfExists(imagePath)
            payload?.report?.filePath?.let { Files.deleteIfExists(Path.of(it)) }
        }
    }

    @Test
    fun `registration failure deletes the generated report file`() = runBlocking {
        val imagePath = createSampleImage()
        var captured: GeneratedReportPayload? = null

        try {
            val failing = MetricReportRegistration { decoded, _ ->
                captured = decoded
                throw IllegalStateException("database unavailable")
            }
            val error = assertFailsWith<IllegalStateException> {
                executeControlledMetricReportPipeline(inputFor(imagePath), failing)
            }
            assertContains(error.message.orEmpty(), "正式报告数据库登记失败")

            val reportPath = captured?.report?.filePath?.let(Path::of)
            assertNotNull(reportPath)
            assertFalse(Files.exists(reportPath))
        } finally {
            Files.deleteIfExists(imagePath)
        }
    }

    @Test
    fun `report failure rolls back the analysis row`() = runBlocking {
        connect()
        transaction { SchemaUtils.create(AnalysisResults) }
        val imagePath = createSampleImage()

        try {
            assertFailsWith<IllegalStateException> {
                executeControlledMetricReportPipeline(
                    inputFor(imagePath),
                    DatabaseMetricReportRegistration,
                )
            }
            transaction {
                assertEquals(0L, AnalysisResults.selectAll().count())
            }
        } finally {
            Files.deleteIfExists(imagePath)
        }
    }

    private fun connect() {
        Database.connect(
            "jdbc:h2:mem:${UUID.randomUUID()};MODE=MySQL;DB_CLOSE_DELAY=-1",
            driver = "org.h2.Driver",
        )
    }

    private fun uuidOf(raw: String): String {
        val match = Regex(
            "[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"
        ).find(raw)?.value
        return match ?: raw
    }

    private fun inputFor(imagePath: Path): String = """
        {
          "imagePath": "${toDataUrl(imagePath)}",
          "imageType": "XRAY",
          "hospitalId": "H-REG",
          "patientId": "P-REG",
          "patientName": "登记测试患者"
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

        val path = Files.createTempFile("metric-registration-", ".png")
        ImageIO.write(image, "png", path.toFile())
        return path
    }

    private fun toDataUrl(path: Path): String {
        val bytes = Files.readAllBytes(path)
        return "data:image/png;base64,${Base64.getEncoder().encodeToString(bytes)}"
    }
}
