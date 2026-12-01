package reference

import aiagent.registration.ReferencePayloadCodec
import aiagent.registration.deleteGeneratedReportFile
import aiagent.tools.GeneratedReportPayload
import aiagent.tools.toolJson
import aiagent.tools.writeReportPdf
import com.example.database.repository.ApprovalEventDraft
import com.example.database.repository.FormalReportLinkDraft
import com.example.database.repository.ReferenceReportRecord
import com.example.database.repository.ReferenceReportRepository
import com.example.database.repository.ReportRepository
import dto.ReportDto
import org.jetbrains.exposed.sql.transactions.transaction
import java.nio.file.Files
import java.time.LocalDateTime
import java.util.UUID

/**
 * 单级审批与正式报告晋升。
 *
 * 审批绑定参考报告版本（payload_sha256）；晋升时重新计算哈希并比对审批事件，
 * 用已批准的 canonical payload 重新渲染正式 PDF，再把正式报告行与审批事件绑定。
 */
internal class ReferenceApprovalService(
    private val repository: ReferenceReportRepository = ReferenceReportRepository(),
    private val reportRepository: ReportRepository = ReportRepository(),
) {
    suspend fun decide(
        hospitalId: String,
        referenceId: String,
        decision: String,
        comment: String?,
        identity: ReferenceIdentity,
    ): ReferenceReportRecord {
        require(decision == "approved" || decision == "rejected") {
            "decision must be approved or rejected"
        }

        return transaction {
            val current = repository.lockForUpdate(hospitalId, referenceId)
                ?: throw ReferenceFailure(404, "REFERENCE_REPORT_NOT_FOUND", "Reference report not found")
            if (current.status != "draft") {
                throw ReferenceFailure(409, "INVALID_STATE", "Reference report is not awaiting approval")
            }

            repository.insertApprovalEvent(
                ApprovalEventDraft(
                    id = UUID.randomUUID().toString(),
                    referenceReportId = referenceId,
                    actorId = identity.userId,
                    actorName = identity.fullName,
                    actorRole = identity.role,
                    hospitalId = identity.hospitalId,
                    decision = decision,
                    comment = comment?.trim()?.takeIf { it.isNotEmpty() },
                    contentSha256 = current.payloadSha256,
                ),
            )
            repository.updateStatus(referenceId, decision)
            repository.getInTransaction(hospitalId, referenceId)
                ?: throw ReferenceFailure(404, "REFERENCE_REPORT_NOT_FOUND", "Reference report not found")
        }
    }

    suspend fun promote(hospitalId: String, referenceId: String): String {
        var generatedFile: String? = null
        try {
            return transaction {
                val current = repository.lockForUpdate(hospitalId, referenceId)
                    ?: throw ReferenceFailure(404, "REFERENCE_REPORT_NOT_FOUND", "Reference report not found")
                if (current.status != "approved") {
                    throw ReferenceFailure(409, "INVALID_STATE", "Reference report is not approved")
                }

                val approval = repository.latestApprovalEvent(referenceId)
                    ?: throw ReferenceFailure(409, "INVALID_STATE", "Approval event is missing")
                val actualSha = ReferencePayloadCodec.sha256(current.payloadJson)
                if (
                    actualSha != current.payloadSha256 ||
                    approval.decision != "approved" ||
                    approval.contentSha256 != actualSha
                ) {
                    throw ReferenceFailure(
                        409,
                        "REFERENCE_CONTENT_CHANGED",
                        "Reference content changed after approval",
                    )
                }

                val payload = runCatching {
                    toolJson.decodeFromString(GeneratedReportPayload.serializer(), current.payloadJson)
                }.getOrElse {
                    throw ReferenceFailure(
                        409,
                        "REFERENCE_CONTENT_INVALID",
                        "Reference payload cannot be decoded",
                    )
                }

                val generatedAt = LocalDateTime.now()
                val storedReportId = UUID.randomUUID().toString()
                val displayReportId = "REP-$storedReportId"
                val path = writeReportPdf(displayReportId, payload.report.patientId, payload.reportContent)
                generatedFile = path.toAbsolutePath().normalize().toString()

                reportRepository.upsertReport(
                    ReportDto.ReportComplete(
                        id = storedReportId,
                        hospitalId = payload.report.hospitalId,
                        patientId = payload.report.patientId,
                        patientName = payload.report.patientName,
                        analysisIds = payload.report.analysisIds,
                        reportType = payload.report.reportType,
                        filePath = generatedFile,
                        fileSize = Files.size(path),
                        status = "generated",
                        createdAt = generatedAt.toString(),
                        generatedAt = generatedAt.toString(),
                        errorMessage = null,
                    ),
                )
                repository.insertFormalLink(
                    FormalReportLinkDraft(
                        formalReportId = storedReportId,
                        referenceReportId = referenceId,
                        approvalEventId = approval.id,
                    ),
                )
                repository.updateStatus(referenceId, "formal_registered")
                storedReportId
            }
        } catch (failure: Exception) {
            deleteGeneratedReportFile(generatedFile)
            throw failure
        }
    }
}
