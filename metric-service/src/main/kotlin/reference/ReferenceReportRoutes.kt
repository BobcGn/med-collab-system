package reference

import com.example.database.repository.ReferenceReportRecord
import com.example.database.repository.ReferenceReportRepository
import io.ktor.http.HttpStatusCode
import io.ktor.server.application.Application
import io.ktor.server.application.ApplicationCall
import io.ktor.server.application.call
import io.ktor.server.auth.authenticate
import io.ktor.server.auth.jwt.JWTPrincipal
import io.ktor.server.auth.principal
import io.ktor.server.request.*
import io.ktor.server.response.header
import io.ktor.server.response.respond
import io.ktor.server.routing.*
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonElement

private val referenceJson = Json { ignoreUnknownKeys = true }
private val uuidPattern = Regex(
    "[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"
)

private fun normalizeAnalysisId(raw: String): String =
    uuidPattern.find(raw)?.value ?: raw

fun Application.configureReferenceReportRoutes() {
    val settings = ReferenceReportSettings.fromEnvironment()
    val validator = HttpReferenceIdentityValidator(settings)
    val repository = ReferenceReportRepository()
    val service = ReferenceApprovalService(repository)

    routing {
        referenceReportRoutes(settings, validator, repository, service)
    }
}

internal fun Route.referenceReportRoutes(
    settings: ReferenceReportSettings,
    validator: ReferenceIdentityValidator,
    repository: ReferenceReportRepository,
    service: ReferenceApprovalService,
) {
    route("/reference-reports") {
        authenticate("jwt") {
            get {
                respondReference(call, validator) { identity ->
                    val analysisId = normalizeAnalysisId(
                        call.request.queryParameters["analysisId"]?.trim().orEmpty(),
                    )
                    if (analysisId.isEmpty()) {
                        throw ReferenceFailure(
                            400,
                            "INVALID_REFERENCE_REQUEST",
                            "analysisId is required",
                        )
                    }
                    call.response.header("Cache-Control", "private, no-store")
                    call.respond(repository.findByAnalysisId(identity.hospitalId, analysisId).map(::toResponse))
                }
            }

            get("/{id}") {
                respondReference(call, validator) { identity ->
                    val id = requireReferenceId(call)
                    val record = repository.get(identity.hospitalId, id)
                        ?: throw ReferenceFailure(
                            404,
                            "REFERENCE_REPORT_NOT_FOUND",
                            "Reference report not found",
                        )
                    call.response.header("Cache-Control", "private, no-store")
                    call.respond(toResponse(record))
                }
            }

            post("/{id}/approval") {
                respondReference(call, validator) { identity ->
                    requireApprover(identity, settings)
                    val id = requireReferenceId(call)
                    val request = runCatching {
                        referenceJson.decodeFromString(ApprovalRequest.serializer(), call.receiveText())
                    }.getOrElse {
                        throw ReferenceFailure(400, "INVALID_REFERENCE_REQUEST", "Invalid approval request")
                    }
                    if (request.decision != "approved" && request.decision != "rejected") {
                        throw ReferenceFailure(
                            400,
                            "INVALID_REFERENCE_REQUEST",
                            "decision must be approved or rejected",
                        )
                    }
                    val record = service.decide(
                        identity.hospitalId,
                        id,
                        request.decision,
                        request.comment,
                        identity,
                    )
                    call.response.header("Cache-Control", "private, no-store")
                    call.respond(toResponse(record))
                }
            }

            post("/{id}/formal-report") {
                respondReference(call, validator) { identity ->
                    requireApprover(identity, settings)
                    val id = requireReferenceId(call)
                    val reportId = service.promote(identity.hospitalId, id)
                    call.response.header("Cache-Control", "private, no-store")
                    call.respond(HttpStatusCode.Created, mapOf("reportId" to reportId))
                }
            }
        }
    }
}

private fun requireReferenceId(call: ApplicationCall): String {
    return call.parameters["id"]?.trim().orEmpty().ifEmpty {
        throw ReferenceFailure(400, "INVALID_REFERENCE_REQUEST", "Reference report id is required")
    }
}

private fun requireApprover(identity: ReferenceIdentity, settings: ReferenceReportSettings) {
    if (identity.role !in settings.approverRoles) {
        throw ReferenceFailure(
            403,
            "APPROVAL_ROLE_NOT_PERMITTED",
            "Role not permitted to approve reports",
        )
    }
}

private suspend fun respondReference(
    call: ApplicationCall,
    validator: ReferenceIdentityValidator,
    block: suspend (ReferenceIdentity) -> Unit,
) {
    val subject = call.principal<JWTPrincipal>()?.payload?.subject
    val header = call.request.headers["Authorization"].orEmpty()
    if (subject == null || !header.startsWith("Bearer ")) {
        call.respond(
            HttpStatusCode.Unauthorized,
            mapOf("code" to "REFERENCE_IDENTITY_INVALID", "message" to "Authenticated user required"),
        )
        return
    }

    try {
        block(validator.validate(subject, header.removePrefix("Bearer ")))
    } catch (failure: ReferenceFailure) {
        call.respond(
            HttpStatusCode.fromValue(failure.status),
            mapOf("code" to failure.code, "message" to failure.message),
        )
    } catch (error: Exception) {
        call.respond(
            HttpStatusCode.ServiceUnavailable,
            mapOf("code" to "REFERENCE_UNAVAILABLE", "message" to "Reference report service unavailable"),
        )
    }
}

@Serializable
private data class ApprovalRequest(
    val decision: String,
    val comment: String? = null,
)

@Serializable
private data class ReferenceReportResponse(
    val id: String,
    val analysisId: String,
    val hospitalId: String,
    val patientId: String,
    val patientName: String,
    val intendedUse: String,
    val reportType: String,
    val status: String,
    val payloadSha256: String,
    val schemaVersion: Int,
    val createdBy: String?,
    val createdAt: String,
    val payload: JsonElement,
)

private fun toResponse(record: ReferenceReportRecord): ReferenceReportResponse = ReferenceReportResponse(
    id = record.id,
    analysisId = record.analysisId,
    hospitalId = record.hospitalId,
    patientId = record.patientId,
    patientName = record.patientName,
    intendedUse = record.intendedUse,
    reportType = record.reportType,
    status = record.status,
    payloadSha256 = record.payloadSha256,
    schemaVersion = record.schemaVersion,
    createdBy = record.createdBy,
    createdAt = record.createdAt,
    payload = referenceJson.parseToJsonElement(record.payloadJson),
)
