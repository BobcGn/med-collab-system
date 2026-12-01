package reference

import aiagent.registration.DatabaseMetricReportRegistration
import aiagent.registration.MetricReportRegistration
import aiagent.strategy.executeControlledMetricReportPipeline
import aiagent.tools.GeneratedReportPayload
import aiagent.tools.toolJson
import com.example.database.repository.ReferenceReportRecord
import com.example.database.repository.ReferenceReportRepository
import database.table.AnalysisResults
import database.table.FormalReportLinks
import database.table.ReferenceReportApprovalEvents
import database.table.ReferenceReports
import database.table.Reports
import dto.ReportDto
import kotlinx.coroutines.runBlocking
import org.jetbrains.exposed.sql.Database
import org.jetbrains.exposed.sql.SchemaUtils
import org.jetbrains.exposed.sql.SqlExpressionBuilder.eq
import org.jetbrains.exposed.sql.selectAll
import org.jetbrains.exposed.sql.transactions.transaction
import org.jetbrains.exposed.sql.update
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
import kotlin.test.assertTrue

class ReferenceApprovalServiceTest {
    private val doctor = ReferenceIdentity("doctor-1", "王医生", "doctor", "H-REG")
    private val repository = ReferenceReportRepository()
    private val service = ReferenceApprovalService(repository)

    @Test
    fun `doctor approval appends an event and updates status`() = runBlocking {
        connect()
        createReferenceTables()
        val seeded = seedReference()
        try {
            val record = service.decide("H-REG", seeded.record.id, "approved", "同意", doctor)
            assertEquals("approved", record.status)

            val event = transaction { repository.latestApprovalEvent(seeded.record.id) }
            assertNotNull(event)
            assertEquals("approved", event.decision)
            assertEquals(doctor.userId, event.actorId)
            assertEquals("王医生", event.actorName)
            assertEquals("doctor", event.actorRole)
            assertEquals("H-REG", event.hospitalId)
            assertEquals(seeded.record.payloadSha256, event.contentSha256)
            assertEquals("同意", event.comment)
        } finally {
            cleanup(seeded)
        }
    }

    @Test
    fun `rejected reference report cannot be approved again`() = runBlocking {
        connect()
        createReferenceTables()
        val seeded = seedReference()
        try {
            service.decide("H-REG", seeded.record.id, "rejected", null, doctor)
            val failure = assertFailsWith<ReferenceFailure> {
                service.decide("H-REG", seeded.record.id, "approved", null, doctor)
            }
            assertEquals(409, failure.status)
            assertEquals("INVALID_STATE", failure.code)
        } finally {
            cleanup(seeded)
        }
    }

    @Test
    fun `promotion creates a formal report linked to the approval event`() = runBlocking {
        connect()
        createReferenceTables()
        val seeded = seedReference()
        var promotedPath: String? = null
        try {
            service.decide("H-REG", seeded.record.id, "approved", null, doctor)
            val reportId = service.promote("H-REG", seeded.record.id)

            transaction {
                val report = Reports.selectAll()
                    .where { Reports.id eq reportId }
                    .singleOrNull()
                assertNotNull(report)
                promotedPath = report[Reports.filePath]
                assertTrue(Files.exists(Path.of(promotedPath!!)))
                assertEquals("completed", report[Reports.status])

                val link = FormalReportLinks.selectAll().single()
                assertEquals(reportId, link[FormalReportLinks.formalReportId])
                assertEquals(seeded.record.id, link[FormalReportLinks.referenceReportId])

                val approval = ReferenceReportApprovalEvents.selectAll().single()
                assertEquals(approval[ReferenceReportApprovalEvents.id], link[FormalReportLinks.approvalEventId])
            }
            assertEquals("formal_registered", referenceStatus(seeded.record.id))
        } finally {
            cleanup(seeded)
            promotedPath?.let { Files.deleteIfExists(Path.of(it)) }
        }
    }

    @Test
    fun `content changed after approval blocks promotion`() = runBlocking {
        connect()
        createReferenceTables()
        val seeded = seedReference()
        try {
            service.decide("H-REG", seeded.record.id, "approved", null, doctor)
            transaction {
                ReferenceReports.update({ ReferenceReports.id eq seeded.record.id }) {
                    it[ReferenceReports.payload] = seeded.record.payloadJson + " "
                }
            }
            val failure = assertFailsWith<ReferenceFailure> {
                service.promote("H-REG", seeded.record.id)
            }
            assertEquals(409, failure.status)
            assertEquals("REFERENCE_CONTENT_CHANGED", failure.code)
        } finally {
            cleanup(seeded)
        }
    }

    @Test
    fun `approval required flag skips the legacy report row`() = runBlocking {
        connect()
        transaction { SchemaUtils.create(AnalysisResults, Reports, ReferenceReports) }
        val imagePath = createSampleImage()
        var payload: GeneratedReportPayload? = null

        try {
            val registrar = MetricReportRegistration { decoded, actor ->
                DatabaseMetricReportRegistration.register(
                    decoded,
                    actor,
                    ReferenceReportSettings(approvalRequired = true),
                )
            }
            val result = executeControlledMetricReportPipeline(
                inputFor(imagePath),
                registrar,
                "user-1",
            )
            payload = toolJson.decodeFromString(GeneratedReportPayload.serializer(), result)

            transaction {
                assertEquals(1L, AnalysisResults.selectAll().count())
                assertEquals(0L, Reports.selectAll().count())
                assertEquals(1L, ReferenceReports.selectAll().count())
            }
        } finally {
            Files.deleteIfExists(imagePath)
            payload?.report?.filePath?.let { Files.deleteIfExists(Path.of(it)) }
        }
    }

    @Test
    fun `approval policy only blocks non-research report types when enabled`() {
        val formal = reportComplete("XRAY_AI_REPORT")
        val research = reportComplete("ULTRASOUND_RESEARCH_REPORT")

        enforceReportApproval(formal, ReferenceReportSettings(approvalRequired = false))
        enforceReportApproval(research, ReferenceReportSettings(approvalRequired = true))

        val failure = assertFailsWith<ReferenceFailure> {
            enforceReportApproval(formal, ReferenceReportSettings(approvalRequired = true))
        }
        assertEquals(409, failure.status)
        assertEquals("APPROVAL_REQUIRED", failure.code)
    }

    private fun reportComplete(reportType: String) = ReportDto.ReportComplete(
        id = "REP-${UUID.randomUUID()}",
        hospitalId = "H-REG",
        patientId = "P-REG",
        patientName = "测试患者",
        analysisIds = listOf(UUID.randomUUID().toString()),
        reportType = reportType,
        filePath = null,
        fileSize = null,
        status = "generated",
        createdAt = "2026-01-01T00:00:00",
        generatedAt = "2026-01-01T00:00:00",
        errorMessage = null,
    )

    private fun referenceStatus(id: String): String = transaction {
        ReferenceReports.selectAll()
            .where { ReferenceReports.id eq id }
            .single()[ReferenceReports.status]
    }

    private fun createReferenceTables() {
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
            Seeded(repository.get("H-REG", id)!!, payload)
        } finally {
            Files.deleteIfExists(imagePath)
        }
    }

    private fun cleanup(seeded: Seeded) {
        seeded.payload.report.filePath?.let { Files.deleteIfExists(Path.of(it)) }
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
          "patientName": "审批测试患者"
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

        val path = Files.createTempFile("reference-approval-", ".png")
        ImageIO.write(image, "png", path.toFile())
        return path
    }

    private fun toDataUrl(path: Path): String {
        val bytes = Files.readAllBytes(path)
        return "data:image/png;base64,${Base64.getEncoder().encodeToString(bytes)}"
    }
}
