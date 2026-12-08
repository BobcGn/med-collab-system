package com.example

import com.auth0.jwt.JWT
import com.auth0.jwt.algorithms.Algorithm
import com.sun.net.httpserver.HttpServer
import io.ktor.client.request.*
import io.ktor.http.*
import io.ktor.server.application.*
import io.ktor.server.config.MapApplicationConfig
import io.ktor.server.testing.testApplication
import java.net.InetSocketAddress
import java.util.Date
import java.util.concurrent.atomic.AtomicInteger
import kotlin.test.*

class ResearchGatewayTest {
    @Test fun authenticatedResearchGetHeadAndRangeReachDownstreamWithoutGrantingOwnership() = testApplication {
        val hits = AtomicInteger()
        val upstream = HttpServer.create(InetSocketAddress("127.0.0.1",0),0)
        upstream.createContext("/research/") { exchange ->
            hits.incrementAndGet()
            val token = exchange.requestHeaders.getFirst("Authorization").removePrefix("Bearer ")
            val owner = JWT.decode(token).subject == "owner"
            exchange.responseHeaders.add("Cache-Control","private, no-store")
            exchange.responseHeaders.add("Content-Type","image/png")
            val body = if (owner) byteArrayOf(0,1,2,3) else "not found".toByteArray()
            if (exchange.requestMethod == "HEAD") exchange.sendResponseHeaders(if (owner) 200 else 404,-1)
            else { exchange.sendResponseHeaders(if (owner) 200 else 404,body.size.toLong()); exchange.responseBody.use { it.write(body) } }
            exchange.close()
        }
        upstream.start()
        val secret = "synthetic-gateway-jwt-not-production"
        val configuration = MapApplicationConfig("jwt.secret" to secret,"jwt.issuer" to "research-test","jwt.audience" to "research-test","jwt.realm" to "research-test")
        for ((service,prefix) in listOf("auth" to "/api/auth","patient" to "/patients","metric" to "/metric","report" to "/report")) {
            configuration.put("services.$service.baseUrl","http://127.0.0.1:${upstream.address.port}")
            configuration.put("services.$service.pathPrefix",prefix)
        }
        environment { config = configuration }
        application {
            installGatewayWebSockets()
            ServiceConfig.initConfig(configuration)
            configureSecurity()
            configureSerialization()
            configureRouting()
        }
        fun token(subject: String, expiry: Long = 60_000) = JWT.create().withIssuer("research-test").withAudience("research-test")
            .withSubject(subject).withExpiresAt(Date(System.currentTimeMillis()+expiry)).sign(Algorithm.HMAC256(secret))
        try {
            val path = "/metric/research/artifacts/synthetic-resource"
            assertEquals(HttpStatusCode.Unauthorized,client.get(path).status)
            assertEquals(HttpStatusCode.Unauthorized,client.get(path) { bearerAuth(token("owner",-10_000)) }.status)
            assertEquals(0,hits.get())
            for (method in listOf(HttpMethod.Get,HttpMethod.Head)) {
                val own = client.request(path) { this.method=method; bearerAuth(token("owner")); header(HttpHeaders.Range,"bytes=0-1") }
                assertEquals(HttpStatusCode.OK,own.status)
                assertEquals("private, no-store",own.headers[HttpHeaders.CacheControl])
                val peer = client.request(path) { this.method=method; bearerAuth(token("same-hospital-nonowner")) }
                assertEquals(HttpStatusCode.NotFound,peer.status)
            }
            assertEquals(4,hits.get())
        } finally { upstream.stop(0) }
    }
}

private fun io.ktor.server.application.Application.installGatewayWebSockets() {
    install(io.ktor.server.websocket.WebSockets)
}
