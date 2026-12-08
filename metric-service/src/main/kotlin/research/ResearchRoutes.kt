package com.example.research

import com.example.database.repository.ResearchRepository
import io.ktor.http.*
import io.ktor.http.content.OutgoingContent
import io.ktor.server.application.*
import io.ktor.server.auth.*
import io.ktor.server.auth.jwt.*
import io.ktor.server.request.*
import io.ktor.server.response.*
import io.ktor.server.routing.*
import enums.UserRoles
import io.ktor.utils.io.readRemaining
import kotlinx.io.readByteArray
import kotlinx.serialization.SerializationException
import kotlinx.serialization.json.*

fun Application.configureResearchRoutes() {
    val settings = ResearchSettings.fromEnvironment()
    if (!settings.enabled) return
    val identity = HttpResearchIdentityValidator(settings)
    val service = ResearchSegmentationService(settings, ResearchRepository(), ResearchArtifactService(settings.storageDir))
    routing {
        researchRoutes("/research", identity, service)
        researchRoutes("/metric/research", identity, service)
    }
}

internal fun Route.researchRoutes(prefix: String, validator: ResearchIdentityValidator, service: ResearchSegmentationService) {
    suspend fun protect(call: ApplicationCall, action: suspend (ResearchIdentity, String) -> Unit) {
        call.response.headers.append(HttpHeaders.CacheControl, "private, no-store")
        call.response.headers.append("X-Content-Type-Options", "nosniff")
        try {
            val subject = call.principal<JWTPrincipal>()?.payload?.subject
                ?: throw ResearchFailure(401, "RESEARCH_IDENTITY_INVALID", "Authenticated user required")
            val header = call.request.headers[HttpHeaders.Authorization].orEmpty()
            if (!header.startsWith("Bearer ")) throw ResearchFailure(401, "RESEARCH_IDENTITY_INVALID", "Authenticated user required")
            val bearer = header.removePrefix("Bearer ")
            val identity = validator.validate(subject, bearer)
            if (!UserRoles.isDoctor(identity.role) && !UserRoles.isAdmin(identity.role)) {
                throw ResearchFailure(403, "RESEARCH_ROLE_NOT_PERMITTED", "Clinician role required")
            }
            action(identity, bearer)
        } catch (failure: ResearchFailure) {
            call.respondText(researchJson.encodeToString(ResearchError(failure.code, failure.message)), ContentType.Application.Json, HttpStatusCode.fromValue(failure.status))
        } catch (_: SerializationException) {
            call.respondText(researchJson.encodeToString(ResearchError("INVALID_RESEARCH_REQUEST", "Invalid research request")), ContentType.Application.Json, HttpStatusCode.BadRequest)
        } catch (_: Exception) {
            call.respondText(researchJson.encodeToString(ResearchError("RESEARCH_UNAVAILABLE", "Private research service unavailable")), ContentType.Application.Json, HttpStatusCode.ServiceUnavailable)
        }
    }
    suspend fun body(call: ApplicationCall): String {
        val limit = 16 * 1024 * 1024
        if ((call.request.headers[HttpHeaders.ContentLength]?.toLongOrNull() ?: 0L) > limit) invalidRequest()
        val bytes = call.receiveChannel().readRemaining(limit.toLong() + 1).readByteArray()
        if (bytes.size > limit) invalidRequest()
        return bytes.toString(Charsets.UTF_8)
    }
    suspend fun artifact(call: ApplicationCall, head: Boolean) = protect(call) { identity, _ ->
        val (info, bytes) = service.artifact(identity, call.parameters["artifactId"] ?: invalidRequest())
        call.response.headers.append(HttpHeaders.ContentDisposition, "inline; filename=\"research-${info.kind}\"")
        call.respond(object : OutgoingContent.ByteArrayContent() {
            override val contentType = ContentType.parse(info.mimeType)
            override val contentLength = bytes.size.toLong()
            override fun bytes(): ByteArray = if (head) byteArrayOf() else bytes
        })
    }
    route(prefix) {
        authenticate("jwt") {
            post("/segment") {
                protect(call) { identity, _ ->
                    val request = researchJson.decodeFromString<ResearchSegmentRequest>(body(call))
                    val result = service.segment(identity, request.imageDataUrl)
                    val error = result.error
                    if (error == null) call.respondText(researchJson.encodeToString(result), ContentType.Application.Json)
                    else {
                        val status = when (error.code) { "INVALID_RESEARCH_REQUEST" -> 400; "SEGMENTATION_CONTRACT_MISMATCH" -> 502; else -> 503 }
                        val response = buildJsonObject {
                            put("code", error.code); put("message", error.message)
                            put("result", researchJson.encodeToJsonElement(result))
                        }
                        call.respondText(response.toString(), ContentType.Application.Json, HttpStatusCode.fromValue(status))
                    }
                }
            }
            get("/results") { protect(call) { identity, _ ->
                call.respondText(researchJson.encodeToString(service.list(identity)), ContentType.Application.Json)
            } }
            get("/results/{resultId}") { protect(call) { identity, _ ->
                call.respondText(researchJson.encodeToString(service.get(identity, call.parameters["resultId"] ?: invalidRequest())), ContentType.Application.Json)
            } }
            head("/results/{resultId}") { protect(call) { identity, _ ->
                val bytes = researchJson.encodeToString(service.get(identity, call.parameters["resultId"] ?: invalidRequest())).toByteArray()
                call.respond(object : OutgoingContent.ByteArrayContent() {
                    override val contentType = ContentType.Application.Json
                    override val contentLength = bytes.size.toLong()
                    override fun bytes(): ByteArray = byteArrayOf()
                })
            } }
            get("/test-patients") { protect(call) { identity, bearer ->
                call.respondText(researchJson.encodeToString(service.testPatients(identity, bearer)), ContentType.Application.Json)
            } }
            put("/results/{resultId}/patient") { protect(call) { identity, bearer ->
                val request = researchJson.decodeFromString<ResearchAssociationRequest>(body(call))
                val result = service.bind(identity, call.parameters["resultId"] ?: invalidRequest(), request.patientId, bearer)
                call.respondText(researchJson.encodeToString(result), ContentType.Application.Json)
            } }
            delete("/results/{resultId}") { protect(call) { identity, _ ->
                service.delete(identity, call.parameters["resultId"] ?: invalidRequest())
                call.respond(HttpStatusCode.NoContent)
            } }
            get("/artifacts/{artifactId}") { artifact(call, false) }
            head("/artifacts/{artifactId}") { artifact(call, true) }
        }
    }
}
