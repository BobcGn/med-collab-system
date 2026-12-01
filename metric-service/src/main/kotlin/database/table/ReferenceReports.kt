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
