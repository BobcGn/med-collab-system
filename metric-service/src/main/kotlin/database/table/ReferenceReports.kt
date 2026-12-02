package database.table

import org.jetbrains.exposed.sql.ColumnType
import org.jetbrains.exposed.sql.Table
import org.jetbrains.exposed.sql.javatime.CurrentDateTime
import org.jetbrains.exposed.sql.javatime.datetime

private class ReferencePayloadType : ColumnType<String>() {
    override fun sqlType(): String = "LONGTEXT"

    override fun valueFromDB(value: Any): String = when (value) {
        is String -> value
        is java.sql.Clob -> value.characterStream.use { it.readText() }
        else -> error("Invalid reference report payload column")
    }
}

/**
 * 版本化参考报告：由受控流水线在登记分析/报告的同一次事务中生成。
 *
 * 只保存上报所需的 canonical payload（GeneratedReportPayload 不含图像字节），
 * 审批与正式报告晋升由后续流程消费该版本。
 */
object ReferenceReports : Table("reference_reports") {
    val id = varchar("id", 36)
    val analysisId = varchar("analysis_id", 36)
    val hospitalId = varchar("hospital_id", 20)
    val patientId = varchar("patient_id", 36)
    val patientName = varchar("patient_name", 100)
    val intendedUse = varchar("intended_use", 20)
    val reportType = varchar("report_type", 30)
    val status = varchar("status", 20).default("draft")
    val payload = registerColumn<String>("payload", ReferencePayloadType())
    val payloadSha256 = varchar("payload_sha256", 64)
    val schemaVersion = integer("schema_version").default(1)
    val createdBy = varchar("created_by", 36).nullable()
    val createdAt = datetime("created_at").defaultExpression(CurrentDateTime)
    val updatedAt = datetime("updated_at").nullable()

    override val primaryKey = PrimaryKey(id)

    init {
        index(false, analysisId)
        index(false, hospitalId)
        index(true, analysisId, payloadSha256)
    }
}

/**
 * 审批事件：append-only，记录审批人、角色、医院、决定与被审版本的 SHA-256。
 */
object ReferenceReportApprovalEvents : Table("reference_report_approval_events") {
    val id = varchar("id", 36)
    val referenceReportId = varchar("reference_report_id", 36).references(ReferenceReports.id)
    val actorId = varchar("actor_id", 36)
    val actorName = varchar("actor_name", 100)
    val actorRole = varchar("actor_role", 20)
    val hospitalId = varchar("hospital_id", 20)
    val decision = varchar("decision", 20)
    val comment = text("comment").nullable()
    val contentSha256 = varchar("content_sha256", 64)
    val createdAt = datetime("created_at").defaultExpression(CurrentDateTime)

    override val primaryKey = PrimaryKey(id)

    init {
        index(false, referenceReportId)
    }
}

/**
 * 正式报告与已批准参考报告版本的 1:1 绑定。
 */
object FormalReportLinks : Table("formal_report_links") {
    val formalReportId = varchar("formal_report_id", 36)
    val referenceReportId = varchar("reference_report_id", 36).references(ReferenceReports.id)
    val approvalEventId = varchar("approval_event_id", 36).references(ReferenceReportApprovalEvents.id)
    val createdAt = datetime("created_at").defaultExpression(CurrentDateTime)

    override val primaryKey = PrimaryKey(formalReportId)

    init {
        index(true, referenceReportId)
        index(true, approvalEventId)
    }
}
