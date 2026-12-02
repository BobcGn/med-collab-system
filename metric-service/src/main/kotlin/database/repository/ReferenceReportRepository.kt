package com.example.database.repository

import database.table.FormalReportLinks
import database.table.ReferenceReportApprovalEvents
import database.table.ReferenceReports
import org.jetbrains.exposed.sql.ResultRow
import org.jetbrains.exposed.sql.SortOrder
import org.jetbrains.exposed.sql.SqlExpressionBuilder.eq
import org.jetbrains.exposed.sql.and
import org.jetbrains.exposed.sql.insert
import org.jetbrains.exposed.sql.selectAll
import org.jetbrains.exposed.sql.transactions.transaction
import org.jetbrains.exposed.sql.update
import java.time.LocalDateTime
import java.time.format.DateTimeFormatter

internal data class ReferenceReportDraft(
    val id: String,
    val analysisId: String,
    val hospitalId: String,
    val patientId: String,
    val patientName: String,
    val intendedUse: String,
    val reportType: String,
    val payloadJson: String,
    val payloadSha256: String,
    val schemaVersion: Int,
    val createdBy: String?,
)

internal data class ReferenceReportRecord(
    val id: String,
    val analysisId: String,
    val hospitalId: String,
    val patientId: String,
    val patientName: String,
    val intendedUse: String,
    val reportType: String,
    val status: String,
    val payloadJson: String,
    val payloadSha256: String,
    val schemaVersion: Int,
    val createdBy: String?,
    val createdAt: String,
)

internal data class ApprovalEventDraft(
    val id: String,
    val referenceReportId: String,
    val actorId: String,
    val actorName: String,
    val actorRole: String,
    val hospitalId: String,
    val decision: String,
    val comment: String?,
    val contentSha256: String,
)

internal data class ApprovalEventRecord(
    val id: String,
    val referenceReportId: String,
    val actorId: String,
    val actorName: String,
    val actorRole: String,
    val hospitalId: String,
    val decision: String,
    val comment: String?,
    val contentSha256: String,
    val createdAt: String,
)

internal data class FormalReportLinkDraft(
    val formalReportId: String,
    val referenceReportId: String,
    val approvalEventId: String,
)

internal class ReferenceReportRepository {
    /**
     * Insert a draft version inside an ambient transaction.
     * Re-registering the same analysis and payload hash is a no-op.
     */
    internal fun insertDraft(draft: ReferenceReportDraft) {
        val exists = ReferenceReports.selectAll()
            .where {
                (ReferenceReports.analysisId eq draft.analysisId) and
                    (ReferenceReports.payloadSha256 eq draft.payloadSha256)
            }
            .any()
        if (exists) {
            return
        }

        ReferenceReports.insert {
            it[ReferenceReports.id] = draft.id
            it[ReferenceReports.analysisId] = draft.analysisId
            it[ReferenceReports.hospitalId] = draft.hospitalId
            it[ReferenceReports.patientId] = draft.patientId
            it[ReferenceReports.patientName] = draft.patientName
            it[ReferenceReports.intendedUse] = draft.intendedUse
            it[ReferenceReports.reportType] = draft.reportType
            it[ReferenceReports.status] = "draft"
            it[ReferenceReports.payload] = draft.payloadJson
            it[ReferenceReports.payloadSha256] = draft.payloadSha256
            it[ReferenceReports.schemaVersion] = draft.schemaVersion
            it[ReferenceReports.createdBy] = draft.createdBy
            it[ReferenceReports.createdAt] = LocalDateTime.now()
        }
    }

    suspend fun findByAnalysisId(hospitalId: String, analysisId: String): List<ReferenceReportRecord> {
        return transaction {
            ReferenceReports.selectAll()
                .where {
                    (ReferenceReports.hospitalId eq hospitalId) and
                        (ReferenceReports.analysisId eq analysisId)
                }
                .orderBy(ReferenceReports.createdAt to SortOrder.DESC)
                .map(::toRecord)
        }
    }

    suspend fun get(hospitalId: String, id: String): ReferenceReportRecord? {
        return transaction {
            ReferenceReports.selectAll()
                .where {
                    (ReferenceReports.hospitalId eq hospitalId) and
                        (ReferenceReports.id eq id)
                }
                .singleOrNull()
                ?.let(::toRecord)
        }
    }

    /** Lock the row for approval/promotion inside an ambient transaction. */
    internal fun lockForUpdate(hospitalId: String, id: String): ReferenceReportRecord? {
        return ReferenceReports.selectAll()
            .where {
                (ReferenceReports.hospitalId eq hospitalId) and
                    (ReferenceReports.id eq id)
            }
            .forUpdate()
            .singleOrNull()
            ?.let(::toRecord)
    }

    internal fun getInTransaction(hospitalId: String, id: String): ReferenceReportRecord? {
        return ReferenceReports.selectAll()
            .where {
                (ReferenceReports.hospitalId eq hospitalId) and
                    (ReferenceReports.id eq id)
            }
            .singleOrNull()
            ?.let(::toRecord)
    }

    internal fun insertApprovalEvent(draft: ApprovalEventDraft) {
        ReferenceReportApprovalEvents.insert {
            it[ReferenceReportApprovalEvents.id] = draft.id
            it[ReferenceReportApprovalEvents.referenceReportId] = draft.referenceReportId
            it[ReferenceReportApprovalEvents.actorId] = draft.actorId
            it[ReferenceReportApprovalEvents.actorName] = draft.actorName
            it[ReferenceReportApprovalEvents.actorRole] = draft.actorRole
            it[ReferenceReportApprovalEvents.hospitalId] = draft.hospitalId
            it[ReferenceReportApprovalEvents.decision] = draft.decision
            it[ReferenceReportApprovalEvents.comment] = draft.comment
            it[ReferenceReportApprovalEvents.contentSha256] = draft.contentSha256
            it[ReferenceReportApprovalEvents.createdAt] = LocalDateTime.now()
        }
    }

    internal fun latestApprovalEvent(referenceReportId: String): ApprovalEventRecord? {
        return ReferenceReportApprovalEvents.selectAll()
            .where { ReferenceReportApprovalEvents.referenceReportId eq referenceReportId }
            .orderBy(ReferenceReportApprovalEvents.createdAt to SortOrder.DESC)
            .limit(1)
            .singleOrNull()
            ?.let(::toApprovalEventRecord)
    }

    internal fun updateStatus(id: String, status: String) {
        ReferenceReports.update({ ReferenceReports.id eq id }) {
            it[ReferenceReports.status] = status
            it[ReferenceReports.updatedAt] = LocalDateTime.now()
        }
    }

    internal fun insertFormalLink(draft: FormalReportLinkDraft) {
        FormalReportLinks.insert {
            it[FormalReportLinks.formalReportId] = draft.formalReportId
            it[FormalReportLinks.referenceReportId] = draft.referenceReportId
            it[FormalReportLinks.approvalEventId] = draft.approvalEventId
            it[FormalReportLinks.createdAt] = LocalDateTime.now()
        }
    }

    private fun toApprovalEventRecord(row: ResultRow): ApprovalEventRecord {
        val createdAt = row[ReferenceReportApprovalEvents.createdAt]
        return ApprovalEventRecord(
            id = row[ReferenceReportApprovalEvents.id],
            referenceReportId = row[ReferenceReportApprovalEvents.referenceReportId],
            actorId = row[ReferenceReportApprovalEvents.actorId],
            actorName = row[ReferenceReportApprovalEvents.actorName],
            actorRole = row[ReferenceReportApprovalEvents.actorRole],
            hospitalId = row[ReferenceReportApprovalEvents.hospitalId],
            decision = row[ReferenceReportApprovalEvents.decision],
            comment = row[ReferenceReportApprovalEvents.comment],
            contentSha256 = row[ReferenceReportApprovalEvents.contentSha256],
            createdAt = createdAt.format(DateTimeFormatter.ISO_LOCAL_DATE_TIME),
        )
    }

    private fun toRecord(row: ResultRow): ReferenceReportRecord {
        val createdAt = row[ReferenceReports.createdAt]
        return ReferenceReportRecord(
            id = row[ReferenceReports.id],
            analysisId = row[ReferenceReports.analysisId],
            hospitalId = row[ReferenceReports.hospitalId],
            patientId = row[ReferenceReports.patientId],
            patientName = row[ReferenceReports.patientName],
            intendedUse = row[ReferenceReports.intendedUse],
            reportType = row[ReferenceReports.reportType],
            status = row[ReferenceReports.status],
            payloadJson = row[ReferenceReports.payload],
            payloadSha256 = row[ReferenceReports.payloadSha256],
            schemaVersion = row[ReferenceReports.schemaVersion],
            createdBy = row[ReferenceReports.createdBy],
            createdAt = createdAt.format(DateTimeFormatter.ISO_LOCAL_DATE_TIME),
        )
    }
}
