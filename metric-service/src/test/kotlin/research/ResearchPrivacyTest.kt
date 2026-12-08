package com.example.research

import com.auth0.jwt.JWT
import com.auth0.jwt.algorithms.Algorithm
import com.example.configureSecurity
import com.example.database.repository.ResearchRepository
import database.table.ResearchArtifacts
import database.table.ResearchAssociationEvents
import database.table.ResearchResults
import io.ktor.client.request.*
import io.ktor.client.statement.*
import io.ktor.http.*
import io.ktor.server.config.MapApplicationConfig
import io.ktor.server.routing.routing
import io.ktor.server.testing.testApplication
import kotlinx.serialization.json.*
import org.jetbrains.exposed.sql.Database
import org.jetbrains.exposed.sql.SchemaUtils
import org.jetbrains.exposed.sql.transactions.transaction
import java.nio.file.Files
import java.nio.file.Path
import java.time.Instant
import java.util.Date
import java.util.UUID
import kotlin.test.*

class ResearchPrivacyTest {
    private val owner = ResearchIdentity(UUID.randomUUID().toString(), "H1")
    private val peer = ResearchIdentity(UUID.randomUUID().toString(), "H1")
    private val otherHospital = ResearchIdentity(UUID.randomUUID().toString(), "H2")
    private val repository = ResearchRepository()
    private lateinit var directory: Path
    private lateinit var storage: ResearchArtifactService
    private lateinit var result: ResearchResult

    @BeforeTest fun setup() {
        Database.connect("jdbc:h2:mem:${UUID.randomUUID()};MODE=MySQL;DB_CLOSE_DELAY=-1", driver = "org.h2.Driver")
        transaction { SchemaUtils.create(ResearchResults, ResearchArtifacts, ResearchAssociationEvents) }
        directory = Files.createTempDirectory("private-research-software-test-").toRealPath()
        storage = ResearchArtifactService(directory)
        val blob = storage.write(byteArrayOf(0, 1, 2, 3), "original", "image/png")
        val now = Instant.now().toString()
        result = ResearchResult(UUID.randomUUID().toString(), "failed", now, now, 2, 2, blob.sha256, listOf(blob),
            measurements = ResearchMeasurements(0, 0, 0, 0, null),
            error = ResearchError("SYNTHETIC_TEST", "Software fixture, not model inference"))
        repository.create(owner, result)
    }
    @AfterTest fun cleanup() { directory.toFile().deleteRecursively() }

    @Test fun ownerAndHospitalPredicatesSurviveRepositoryReconstruction() {
        assertEquals(result, ResearchRepository().get(owner, result.id))
        for (identity in listOf(peer, otherHospital, owner.copy(hospitalId = "H2"))) {
            assertEquals(404, assertFailsWith<ResearchFailure> { repository.get(identity, result.id) }.status)
            assertEquals(404, assertFailsWith<ResearchFailure> { repository.artifact(identity, result.artifacts[0].id) }.status)
            assertTrue(repository.list(identity).isEmpty())
        }
        assertEquals(1, repository.list(owner).size)
    }
    @Test fun legacyLocalFileReadersCannotBypassPrivateArtifactAuthorization() = kotlinx.coroutines.runBlocking {
        val path = directory.resolve("${result.artifacts[0].id}.bin")
        for (reference in listOf(path.toString(), path.toUri().toString())) {
            val raw = aiagent.tools.MedicalImageAnalyzerTool.execute(aiagent.tools.MedicalImageAnalyzerTool.Args(
                reference, enums.ImageType.ULTRASOUND, "H1", "synthetic-patient", "Synthetic fixture"))
            val error = researchJson.parseToJsonElement(raw).jsonObject
            assertEquals("ANALYSIS_FAILED", error["errorCode"]?.jsonPrimitive?.content)
            assertContains(error["detail"]!!.jsonPrimitive.content, "Private research artifacts")
        }
        val alias = Files.createTempFile("private-research-legacy-alias", ".bin")
        try {
            Files.delete(alias); Files.createSymbolicLink(alias, path)
            assertFailsWith<IllegalArgumentException> { requireNonResearchLocalFile(alias) }
        } finally { Files.deleteIfExists(alias) }
        Unit
    }
    @Test fun hashMismatchAndSymlinkAreNotServed() {
        val info = result.artifacts[0]
        assertContentEquals(byteArrayOf(0, 1, 2, 3), storage.read(info))
        val path = directory.resolve("${info.id}.bin")
        Files.write(path, byteArrayOf(4, 5, 6, 7))
        assertEquals(409, assertFailsWith<ResearchFailure> { storage.read(info) }.status)
        Files.delete(path)
        val outside = Files.createTempFile("research-outside-sentinel", ".bin")
        try {
            Files.write(outside, byteArrayOf(0, 1, 2, 3))
            Files.createSymbolicLink(path, outside)
            assertEquals(409, assertFailsWith<ResearchFailure> { storage.read(info) }.status)
            assertContentEquals(byteArrayOf(0, 1, 2, 3), Files.readAllBytes(outside))
        } finally { Files.deleteIfExists(outside) }
    }
    @Test fun associationAuditChangesNoArtifactOrModelProvenance() {
        val patient = UUID.randomUUID().toString()
        val bound = repository.bind(owner, result.id, patient)
        val unbound = repository.bind(owner, result.id, null)
        assertEquals(result.artifacts, bound.artifacts)
        assertEquals(result.sourceImageSha256, unbound.sourceImageSha256)
        assertEquals(result.model, unbound.model)
        assertNull(unbound.patientId)
        assertEquals(2, unbound.associationEvents.size)
        assertEquals(patient, unbound.associationEvents.last().previousPatientId)
        assertEquals(404, assertFailsWith<ResearchFailure> { repository.bind(peer, result.id, patient) }.status)
        assertEquals(404, assertFailsWith<ResearchFailure> { repository.delete(otherHospital, result.id) { error("Unauthorized cleanup must not run") } }.status)
    }
    @Test fun serializationKeepsUncalibratedNullsAndZeroForegroundDistinct() {
        val json = researchJson.parseToJsonElement(researchJson.encodeToString(repository.get(owner, result.id))).jsonObject
        val measurements = json.getValue("measurements").jsonObject
        assertEquals(JsonPrimitive(0), measurements["foregroundPixels"])
        assertEquals(JsonNull, measurements["meanForegroundProbability"])
        assertEquals(JsonNull, measurements["confidence"])
        assertEquals(JsonPrimitive(false), measurements["confidenceCalibrated"])
        for (key in listOf("estimatedSizeMm", "pixelSpacingMm", "physicalAreaMm2")) assertEquals(JsonNull, measurements[key])
        assertEquals(JsonNull, json["patientId"])
    }
    @Test fun researchRoutesRejectNonClinicalRoles() = testApplication {
        val secret = "synthetic-research-jwt-not-production"
        environment {
            config = MapApplicationConfig("jwt.secret" to secret, "jwt.issuer" to "research-test", "jwt.audience" to "research-test", "jwt.realm" to "research-test")
        }
        val service = ResearchSegmentationService(ResearchSettings(), repository, storage)
        val nurse = owner.copy(role = "nurse")
        application {
            configureSecurity()
            routing { researchRoutes("/research", ResearchIdentityValidator { _, _ -> nurse }, service) }
        }
        val token = JWT.create().withIssuer("research-test").withAudience("research-test")
            .withSubject(owner.ownerId).withExpiresAt(Date(System.currentTimeMillis() + 60_000)).sign(Algorithm.HMAC256(secret))

        val response = client.get("/research/results") { bearerAuth(token) }
        assertEquals(HttpStatusCode.Forbidden, response.status)
        assertEquals("RESEARCH_ROLE_NOT_PERMITTED", researchJson.parseToJsonElement(response.bodyAsText()).jsonObject["code"]?.jsonPrimitive?.content)
    }

    @Test fun getHeadRangeAndMutationRequireUploaderEvenWithinHospital() = testApplication {
        val secret = "synthetic-research-jwt-not-production"
        environment {
            config = MapApplicationConfig("jwt.secret" to secret, "jwt.issuer" to "research-test", "jwt.audience" to "research-test", "jwt.realm" to "research-test")
        }
        val service = ResearchSegmentationService(ResearchSettings(), repository, storage)
        val identities = listOf(owner, peer, otherHospital).associateBy { it.ownerId }
        application {
            configureSecurity()
            routing { researchRoutes("/research", ResearchIdentityValidator { subject, _ -> identities.getValue(subject) }, service) }
        }
        fun token(id: String) = JWT.create().withIssuer("research-test").withAudience("research-test")
            .withSubject(id).withExpiresAt(Date(System.currentTimeMillis() + 60_000)).sign(Algorithm.HMAC256(secret))
        val artifact = "/research/artifacts/${result.artifacts[0].id}"
        assertEquals(HttpStatusCode.Unauthorized, client.get(artifact).status)
        for (who in listOf(peer, otherHospital)) {
            for (method in listOf(HttpMethod.Get, HttpMethod.Head)) {
                val response = client.request(artifact) { this.method = method; bearerAuth(token(who.ownerId)); header(HttpHeaders.Range, "bytes=0-1") }
                assertEquals(HttpStatusCode.NotFound, response.status)
            }
            assertEquals(HttpStatusCode.NotFound, client.get("/research/results/${result.id}") { bearerAuth(token(who.ownerId)) }.status)
            assertEquals(HttpStatusCode.NotFound, client.delete("/research/results/${result.id}") { bearerAuth(token(who.ownerId)) }.status)
            assertEquals(HttpStatusCode.NotFound, client.put("/research/results/${result.id}/patient") { bearerAuth(token(who.ownerId)); setBody("{\"patientId\":null}") }.status)
        }
        val own = client.get(artifact) { bearerAuth(token(owner.ownerId)); header(HttpHeaders.Range, "bytes=0-1") }
        assertEquals(HttpStatusCode.OK, own.status)
        assertEquals("private, no-store", own.headers[HttpHeaders.CacheControl])
        assertEquals(HttpStatusCode.OK, client.head(artifact) { bearerAuth(token(owner.ownerId)) }.status)
        val forged = client.post("/research/segment") {
            bearerAuth(token(owner.ownerId)); contentType(ContentType.Application.Json)
            setBody("{\"imageDataUrl\":\"irrelevant\",\"ownerId\":\"forged\",\"hospitalId\":\"H2\"}")
        }
        assertEquals(HttpStatusCode.BadRequest, forged.status)
        assertEquals("INVALID_RESEARCH_REQUEST", researchJson.parseToJsonElement(forged.bodyAsText()).jsonObject["code"]?.jsonPrimitive?.content)
        assertEquals(HttpStatusCode.NoContent, client.delete("/research/results/${result.id}") { bearerAuth(token(owner.ownerId)) }.status)
        assertEquals(HttpStatusCode.NotFound, client.get(artifact) { bearerAuth(token(owner.ownerId)) }.status)
    }
}
