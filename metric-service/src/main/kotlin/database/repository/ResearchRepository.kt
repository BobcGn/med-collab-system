package com.example.database.repository

import com.example.research.*
import database.table.ResearchArtifacts
import database.table.ResearchAssociationEvents
import database.table.ResearchResults
import org.jetbrains.exposed.sql.*
import org.jetbrains.exposed.sql.SqlExpressionBuilder.eq
import org.jetbrains.exposed.sql.transactions.transaction
import java.time.Instant
import java.util.UUID

internal class ResearchRepository {
    private fun owned(identity: ResearchIdentity, id: String) = ResearchResults.selectAll().where {
        (ResearchResults.id eq id) and (ResearchResults.ownerId eq identity.ownerId) and
            (ResearchResults.hospitalId eq identity.hospitalId)
    }.forUpdate().singleOrNull()
    private fun event(row: ResultRow) = ResearchAssociationEvent(
        row[ResearchAssociationEvents.id], row[ResearchAssociationEvents.actorId],
        row[ResearchAssociationEvents.previousPatientId], row[ResearchAssociationEvents.patientId],
        row[ResearchAssociationEvents.createdAt],
    )
    private fun decode(row: ResultRow): ResearchResult = researchJson.decodeFromString(row[ResearchResults.payload])
    private fun events(id: String) = ResearchAssociationEvents.selectAll().where {
        ResearchAssociationEvents.resultId eq id
    }.orderBy(ResearchAssociationEvents.createdAt).map(::event)
    fun get(identity: ResearchIdentity, id: String): ResearchResult = transaction {
        val result = decode(owned(identity, id) ?: missingResult())
        result.copy(associationEvents = events(id))
    }
    fun list(identity: ResearchIdentity): List<ResearchResult> = transaction {
        ResearchResults.selectAll().where {
            (ResearchResults.ownerId eq identity.ownerId) and (ResearchResults.hospitalId eq identity.hospitalId)
        }.orderBy(ResearchResults.createdAt, SortOrder.DESC).map(::decode)
    }
    private fun addArtifact(resultId: String, item: ResearchArtifact) {
        ResearchArtifacts.insert {
            it[id] = item.id; it[ResearchArtifacts.resultId] = resultId; it[kind] = item.kind
            it[mimeType] = item.mimeType; it[sha256] = item.sha256; it[bytes] = item.bytes
            it[rasterSha256] = item.rasterSha256
        }
    }
    fun create(identity: ResearchIdentity, result: ResearchResult) = transaction {
        ResearchResults.insert {
            it[id] = result.id; it[ownerId] = identity.ownerId; it[hospitalId] = identity.hospitalId
            it[createdAt] = result.createdAt; it[payload] = researchJson.encodeToString(result)
        }
        result.artifacts.forEach { addArtifact(result.id, it) }
    }
    fun complete(identity: ResearchIdentity, result: ResearchResult, added: List<ResearchArtifact>): ResearchResult = transaction {
        val previous = decode(owned(identity, result.id) ?: missingResult())
        check(previous.sourceImageSha256 == result.sourceImageSha256 && previous.createdAt == result.createdAt)
        check(previous.model == null && previous.measurements == null)
        val next = result.copy(patientId = previous.patientId, associationEvents = emptyList(), updatedAt = Instant.now().toString())
        ResearchResults.update({ (ResearchResults.id eq result.id) and (ResearchResults.ownerId eq identity.ownerId) and
            (ResearchResults.hospitalId eq identity.hospitalId) }) { it[payload] = researchJson.encodeToString(next) }
        added.forEach { addArtifact(result.id, it) }
        next.copy(associationEvents = events(result.id))
    }
    fun bind(identity: ResearchIdentity, id: String, patientId: String?): ResearchResult = transaction {
        val previous = decode(owned(identity, id) ?: missingResult())
        val now = Instant.now().toString()
        ResearchAssociationEvents.insert {
            it[ResearchAssociationEvents.id] = UUID.randomUUID().toString()
            it[resultId] = id; it[actorId] = identity.ownerId
            it[previousPatientId] = previous.patientId; it[ResearchAssociationEvents.patientId] = patientId
            it[createdAt] = now
        }
        val next = previous.copy(patientId = patientId, updatedAt = now, associationEvents = emptyList())
        ResearchResults.update({ (ResearchResults.id eq id) and (ResearchResults.ownerId eq identity.ownerId) and
            (ResearchResults.hospitalId eq identity.hospitalId) }) { it[payload] = researchJson.encodeToString(next) }
        next.copy(associationEvents = events(id))
    }
    fun artifact(identity: ResearchIdentity, id: String): ResearchArtifact = transaction {
        val row = (ResearchArtifacts innerJoin ResearchResults).selectAll().where {
            (ResearchArtifacts.id eq id) and (ResearchResults.ownerId eq identity.ownerId) and
                (ResearchResults.hospitalId eq identity.hospitalId)
        }.singleOrNull() ?: missingResult()
        artifactMetadata(row)
    }
    private fun artifactMetadata(row: ResultRow) = ResearchArtifact(row[ResearchArtifacts.id], row[ResearchArtifacts.kind],
        row[ResearchArtifacts.mimeType], row[ResearchArtifacts.sha256], row[ResearchArtifacts.bytes], row[ResearchArtifacts.rasterSha256])
    fun delete(identity: ResearchIdentity, id: String, removeFiles: (List<ResearchArtifact>) -> Unit) = transaction {
        owned(identity, id) ?: missingResult()
        val current = ResearchArtifacts.selectAll().where { ResearchArtifacts.resultId eq id }.map(::artifactMetadata)
        removeFiles(current)
        ResearchAssociationEvents.deleteWhere { resultId eq id }
        ResearchArtifacts.deleteWhere { resultId eq id }
        ResearchResults.deleteWhere { (ResearchResults.id eq id) and (ownerId eq identity.ownerId) and
            (hospitalId eq identity.hospitalId) }
    }
}
