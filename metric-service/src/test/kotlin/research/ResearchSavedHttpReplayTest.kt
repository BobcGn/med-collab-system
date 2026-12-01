package com.example.research

import com.example.database.repository.ResearchRepository
import com.sun.net.httpserver.HttpServer
import database.table.ResearchArtifacts
import database.table.ResearchAssociationEvents
import database.table.ResearchResults
import kotlinx.coroutines.runBlocking
import kotlinx.serialization.json.*
import org.jetbrains.exposed.sql.Database
import org.jetbrains.exposed.sql.SchemaUtils
import org.jetbrains.exposed.sql.transactions.transaction
import org.junit.Assume.assumeTrue
import java.net.InetSocketAddress
import java.nio.file.Files
import java.nio.file.Path
import java.util.Base64
import java.util.UUID
import kotlin.test.*

class ResearchSavedHttpReplayTest {
    @Test fun allSavedRealHttpResponsesSurviveKotlinPersistenceAndAuthorizedArtifacts() = runBlocking {
        val configured = System.getenv("RESEARCH_ACCEPTANCE_REPO_ROOT")
        assumeTrue("Opt-in saved HTTP acceptance evidence is required; skip is not passing coverage", !configured.isNullOrBlank())
        val repoRoot = Path.of(configured!!).toAbsolutePath().normalize()
        val evidence = repoRoot.resolve(".data/moe-unet/serving-demo-v1/fixed-batch2-v1/http-gate-state-v2")
        val clientGate = researchJson.parseToJsonElement(Files.readString(evidence.resolve("client-gate.json"))).jsonObject
        assertEquals(JsonPrimitive(true),clientGate["all_281_passed"])
        val manifest = researchJson.parseToJsonElement(Files.readString(repoRoot.resolve(".data/moe-unet/prepared-busbra/manifest.json"))).jsonObject
        val sourceRoot = Path.of(manifest.getValue("dataset_root").jsonPrimitive.content)
        val rows = manifest.getValue("rows").jsonArray.map { it.jsonObject }.filter { it.getValue("split").jsonPrimitive.content == "val" }
        assertEquals(281,rows.size)
        val publicOutput = System.getenv("RESEARCH_PUBLIC_FIXTURE_OUTPUT")?.let { Path.of(it) }
        if (publicOutput != null) Files.createDirectory(publicOutput)
        val responses = mutableMapOf<String,JsonObject>()
        for (row in rows) {
            val id = row.getValue("id").jsonPrimitive.content
            val folder = evidence.resolve("client-artifacts/$id")
            val response = researchJson.parseToJsonElement(Files.readString(folder.resolve("response.json"))).jsonObject
            val original = response.getValue("artifacts").jsonObject
            val blobs = buildJsonObject {
                for (kind in listOf("mask","overlay")) put(kind,JsonObject(original.getValue(kind).jsonObject +
                    ("base64" to JsonPrimitive(Base64.getEncoder().encodeToString(Files.readAllBytes(folder.resolve("$kind.png")))))))
            }
            responses[response.getValue("input_sha256").jsonPrimitive.content] = JsonObject(response + ("artifacts" to blobs))
        }
        val root = Files.createTempDirectory("research-saved-http-replay-").toRealPath()
        Database.connect("jdbc:h2:mem:${UUID.randomUUID()};MODE=MySQL;DB_CLOSE_DELAY=-1",driver="org.h2.Driver")
        transaction { SchemaUtils.create(ResearchResults,ResearchArtifacts,ResearchAssociationEvents) }
        val rpc = HttpServer.create(InetSocketAddress("127.0.0.1",0),0)
        rpc.createContext("/api/v1/research/segment") { exchange ->
            val input = researchJson.parseToJsonElement(exchange.requestBody.bufferedReader().readText()).jsonObject.getValue("image_data_url").jsonPrimitive.content
            val raw = Base64.getDecoder().decode(input.substringAfter(','))
            val body = responses.getValue(researchSha256(raw)).toString().toByteArray()
            exchange.sendResponseHeaders(200,body.size.toLong()); exchange.responseBody.use { it.write(body) }
        }
        rpc.start()
        try {
            val repository = ResearchRepository(); val storage = ResearchArtifactService(root)
            val service = ResearchSegmentationService(ResearchSettings(enabled=true,segmentationUrl="http://127.0.0.1:${rpc.address.port}",
                internalToken="saved-response-replay-not-production-token"),repository,storage)
            val owner = ResearchIdentity(UUID.randomUUID().toString(),"H1")
            val peer = ResearchIdentity(UUID.randomUUID().toString(),"H1")
            for (row in rows) {
                val id = row.getValue("id").jsonPrimitive.content
                val raw = Files.readAllBytes(sourceRoot.resolve(row.getValue("image").jsonPrimitive.content))
                val result = service.segment(owner,"data:image/png;base64," + Base64.getEncoder().encodeToString(raw))
                assertNull(result.error,"$id: ${result.error}")
                if (publicOutput != null) Files.writeString(publicOutput.resolve("$id.json"),researchJson.encodeToString(result))
                assertEquals(3,result.artifacts.size)
                assertEquals("moe_unet_soft_v1",result.model!!.architectureId)
                assertEquals(2,result.model!!.inferenceBatchSize)
                assertEquals("duplicate_single_return_first",result.model!!.singleImagePolicy)
                assertNull(result.measurements!!.confidence)
                assertNull(result.measurements!!.pixelSpacingMm)
                assertEquals(result,ResearchRepository().get(owner,result.id))
                for (info in result.artifacts) {
                    val (metadata,bytes) = service.artifact(owner,info.id)
                    assertEquals(info,metadata); assertEquals(info.sha256,researchSha256(bytes))
                    assertEquals(404,assertFailsWith<ResearchFailure> { service.artifact(peer,info.id) }.status)
                }
            }
            assertEquals(281,repository.list(owner).size)
            assertTrue(repository.list(peer).isEmpty())
            println("Saved real Python HTTP replay:281 through Kotlin+H2+private artifacts; no model forward, no clinical acceptance")
        } finally { rpc.stop(0); root.toFile().deleteRecursively() }
    }
}
