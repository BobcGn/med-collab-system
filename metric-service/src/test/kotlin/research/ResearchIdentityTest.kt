package com.example.research

import com.sun.net.httpserver.HttpServer
import kotlinx.coroutines.runBlocking
import java.net.InetSocketAddress
import kotlin.test.*

class ResearchIdentityTest {
    @Test fun trustedAccountAndHospitalAreCheckedRatherThanClientOrTokenClaims() = runBlocking {
        var userStatus = 200
        var frozen = false
        var deleted = false
        var hospitalActive = true
        var userId = "registered-uploader"
        val server = HttpServer.create(InetSocketAddress("127.0.0.1", 0), 0)
        server.createContext("/user") { exchange ->
            assertEquals("Bearer synthetic-not-a-user-password", exchange.requestHeaders.getFirst("Authorization"))
            val body = """{"id":"$userId","hospitalId":"H1","deptCode":null,"userSeq":"1","username":"test","fullName":"Synthetic fixture","role":"doctor","createdAt":"2026-01-01","updatedAt":null,"isFrozen":$frozen,"isDeleted":$deleted}""".toByteArray()
            exchange.sendResponseHeaders(userStatus, body.size.toLong()); exchange.responseBody.use { it.write(body) }
        }
        server.createContext("/hospitals/H1") { exchange ->
            val body = """{"id":"H1","name":"Synthetic hospital","isActive":$hospitalActive,"createdAt":"2026-01-01","updatedAt":null}""".toByteArray()
            exchange.sendResponseHeaders(200, body.size.toLong()); exchange.responseBody.use { it.write(body) }
        }
        server.start()
        val validator = HttpResearchIdentityValidator(ResearchSettings(authUrl = "http://127.0.0.1:${server.address.port}"))
        suspend fun validate() = validator.validate("registered-uploader", "synthetic-not-a-user-password")
        try {
            assertEquals(ResearchIdentity("registered-uploader", "H1"), validate())
            frozen = true; assertEquals(401, assertFailsWith<ResearchFailure> { validate() }.status); frozen = false
            deleted = true; assertEquals(401, assertFailsWith<ResearchFailure> { validate() }.status); deleted = false
            hospitalActive = false; assertEquals(401, assertFailsWith<ResearchFailure> { validate() }.status); hospitalActive = true
            userId = "different-user"; assertEquals(401, assertFailsWith<ResearchFailure> { validate() }.status); userId = "registered-uploader"
            userStatus = 503; assertEquals(503, assertFailsWith<ResearchFailure> { validate() }.status)
        } finally { server.stop(0) }
        assertEquals(503, assertFailsWith<ResearchFailure> { validate() }.status)
    }
    @Test fun featureAndTestPatientConfigurationAreFailClosed() {
        val defaults = ResearchSettings.fromEnvironment(emptyMap())
        assertFalse(defaults.enabled)
        assertTrue(defaults.approvedTestPatients.isEmpty())
        assertFailsWith<IllegalArgumentException> {
            ResearchSettings.fromEnvironment(mapOf("METRIC_RESEARCH_TEST_PATIENTS" to "H1:not-a-uuid"))
        }
    }
}
