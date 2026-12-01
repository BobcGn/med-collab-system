package database.table

import org.jetbrains.exposed.sql.ColumnType
import org.jetbrains.exposed.sql.Table

private class ResearchPayloadType : ColumnType<String>() {
    override fun sqlType(): String = "LONGTEXT"
    override fun valueFromDB(value: Any): String = when (value) {
        is String -> value
        is java.sql.Clob -> value.characterStream.use { it.readText() }
        else -> error("Invalid research payload column")
    }
}

object ResearchResults : Table("research_results") {
    val id = varchar("id", 36)
    val ownerId = varchar("owner_id", 36)
    val hospitalId = varchar("hospital_id", 20)
    val createdAt = varchar("created_at", 40)
    val payload = registerColumn<String>("payload", ResearchPayloadType())
    override val primaryKey = PrimaryKey(id)
    init { index(false, ownerId, hospitalId) }
}

object ResearchArtifacts : Table("research_artifacts") {
    val id = varchar("id", 36)
    val resultId = varchar("result_id", 36).references(ResearchResults.id)
    val kind = varchar("kind", 16)
    val mimeType = varchar("mime_type", 64)
    val sha256 = varchar("sha256", 64)
    val bytes = long("bytes")
    val rasterSha256 = varchar("raster_sha256", 64).nullable()
    override val primaryKey = PrimaryKey(id)
}

object ResearchAssociationEvents : Table("research_association_events") {
    val id = varchar("id", 36)
    val resultId = varchar("result_id", 36).references(ResearchResults.id)
    val actorId = varchar("actor_id", 36)
    val previousPatientId = varchar("previous_patient_id", 36).nullable()
    val patientId = varchar("patient_id", 36).nullable()
    val createdAt = varchar("created_at", 40)
    override val primaryKey = PrimaryKey(id)
}
