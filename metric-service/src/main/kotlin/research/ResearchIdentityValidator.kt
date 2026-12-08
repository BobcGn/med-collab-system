package com.example.research

import dto.HospitalDto
import dto.PatientDto
import dto.UserDto
import enums.UserRoles
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import kotlinx.serialization.json.Json
import java.net.URI
import java.net.http.HttpClient
import java.net.http.HttpRequest
import java.net.http.HttpResponse
import java.nio.file.Path
import java.time.Duration
import java.util.UUID

internal data class ResearchSettings(
    val enabled: Boolean = false,
    val authUrl: String = "http://127.0.0.1:8081",
    val patientUrl: String = "http://127.0.0.1:8082",
    val segmentationUrl: String = "http://127.0.0.1:8099",
    val internalToken: String = "",
    val storageDir: Path = Path.of(".data/metric-research"),
    val approvedTestPatients: Set<Pair<String, String>> = emptySet(),
) {
    companion object {
        fun fromEnvironment(env: Map<String, String> = System.getenv()) = ResearchSettings(
            enabled = env["METRIC_RESEARCH_SEGMENTATION_ENABLED"] == "true",
            authUrl = env["METRIC_RESEARCH_AUTH_URL"] ?: "http://127.0.0.1:8081",
            patientUrl = env["METRIC_RESEARCH_PATIENT_URL"] ?: "http://127.0.0.1:8082",
            segmentationUrl = env["METRIC_RESEARCH_SEGMENTATION_BASE_URL"] ?: "http://127.0.0.1:8099",
            internalToken = env["METRIC_RESEARCH_INTERNAL_TOKEN"].orEmpty(),
            storageDir = Path.of(env["METRIC_RESEARCH_STORAGE_DIR"] ?: ".data/metric-research"),
            approvedTestPatients = env["METRIC_RESEARCH_TEST_PATIENTS"].orEmpty().split(',')
                .filter { it.isNotBlank() }.map { entry ->
                    val parts = entry.trim().split(':')
                    require(parts.size == 2 && parts[0].matches(Regex("[A-Za-z0-9_-]{1,20}")))
                    require(parts[1] == UUID.fromString(parts[1]).toString())
                    parts[0] to parts[1]
                }.toSet(),
        )
    }
}

internal data class ResearchIdentity(
    val ownerId: String,
    val hospitalId: String,
    val role: String = UserRoles.DOCTOR,
)
internal fun interface ResearchIdentityValidator {
    suspend fun validate(subject: String, bearer: String): ResearchIdentity
}

internal class ResearchTrustedHttp {
    private val client = HttpClient.newBuilder().version(HttpClient.Version.HTTP_1_1)
        .followRedirects(HttpClient.Redirect.NEVER).connectTimeout(Duration.ofSeconds(5)).build()
    suspend fun request(base: String, path: String, tokenHeader: String, token: String, body: String? = null): HttpResponse<String> =
        withContext(Dispatchers.IO) {
            val uri = URI(base.trimEnd('/') + path)
            require(uri.scheme == "https" || (uri.scheme == "http" && uri.host in setOf("localhost", "127.0.0.1", "::1")))
            require(uri.userInfo == null && uri.fragment == null)
            val builder = HttpRequest.newBuilder(uri).timeout(Duration.ofSeconds(120))
                .header(tokenHeader, token).header("Accept", "application/json")
            if (body == null) builder.GET() else builder.header("Content-Type", "application/json")
                .POST(HttpRequest.BodyPublishers.ofString(body))
            client.send(builder.build(), HttpResponse.BodyHandlers.ofString())
        }
}

internal class HttpResearchIdentityValidator(private val settings: ResearchSettings) : ResearchIdentityValidator {
    private val http = ResearchTrustedHttp()
    private val json = Json { ignoreUnknownKeys = true }
    override suspend fun validate(subject: String, bearer: String): ResearchIdentity {
        try {
            val response = http.request(settings.authUrl, "/user", "Authorization", "Bearer $bearer")
            if (response.statusCode() == 401 || response.statusCode() == 403) denied()
            if (response.statusCode() != 200) identityUnavailable()
            val user = json.decodeFromString<UserDto.UserInfo>(response.body())
            val hospitalId = user.hospitalId
            if (user.id != subject || user.isDeleted || user.isFrozen || hospitalId == null ||
                !hospitalId.matches(Regex("[A-Za-z0-9_-]{1,20}"))) denied()
            val hospitalResponse = http.request(settings.authUrl, "/hospitals/$hospitalId", "Authorization", "Bearer $bearer")
            if (hospitalResponse.statusCode() != 200) identityUnavailable()
            val hospital = json.decodeFromString<HospitalDto.HospitalInfo>(hospitalResponse.body())
            if (hospital.id != hospitalId || !hospital.isActive) denied()
            return ResearchIdentity(user.id, hospitalId, UserRoles.normalize(user.role))
        } catch (failure: ResearchFailure) { throw failure }
        catch (_: Exception) { identityUnavailable() }
    }
    private fun denied(): Nothing = throw ResearchFailure(401, "RESEARCH_IDENTITY_INVALID", "Active user and hospital required")
    private fun identityUnavailable(): Nothing = throw ResearchFailure(503, "RESEARCH_IDENTITY_UNAVAILABLE", "Identity verification unavailable")
}

internal class ResearchPatientValidator(private val settings: ResearchSettings) {
    private val http = ResearchTrustedHttp()
    private val json = Json { ignoreUnknownKeys = true }
    suspend fun validate(identity: ResearchIdentity, patientId: String, bearer: String): ResearchTestPatient {
        if ((identity.hospitalId to patientId) !in settings.approvedTestPatients)
            throw ResearchFailure(403, "PATIENT_NOT_APPROVED_FOR_RESEARCH", "Patient is not an approved fictional test record")
        try {
            val response = http.request(settings.patientUrl, "/patients/$patientId", "Authorization", "Bearer $bearer")
            if (response.statusCode() != 200) throw ResearchFailure(503, "RESEARCH_PATIENT_UNAVAILABLE", "Test patient validation unavailable")
            val patient = json.decodeFromString<PatientDto.PatientInfo>(response.body())
            if (patient.id != patientId || patient.hospitalId != identity.hospitalId || patient.isDeleted)
                throw ResearchFailure(403, "PATIENT_NOT_APPROVED_FOR_RESEARCH", "Patient is not an approved fictional test record")
            return ResearchTestPatient(patient.id, patient.hospitalId, "虚构测试记录 ${patient.patientId}")
        } catch (failure: ResearchFailure) { throw failure }
        catch (_: Exception) { throw ResearchFailure(503, "RESEARCH_PATIENT_UNAVAILABLE", "Test patient validation unavailable") }
    }
}
