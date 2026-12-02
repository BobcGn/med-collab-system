package com.example.database.repository

import database.table.ReferenceReports
import org.jetbrains.exposed.sql.ResultRow
import org.jetbrains.exposed.sql.SortOrder
import org.jetbrains.exposed.sql.SqlExpressionBuilder.eq
import org.jetbrains.exposed.sql.and
import org.jetbrains.exposed.sql.insert
import org.jetbrains.exposed.sql.selectAll
import org.jetbrains.exposed.sql.transactions.transaction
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
