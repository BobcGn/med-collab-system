package reference

import dto.HospitalDto
import dto.UserDto
import kotlinx.serialization.json.Json
import com.example.research.ResearchTrustedHttp

internal class ReferenceFailure(
    val status: Int,
    val code: String,
    message: String,
) : Exception(message)

internal data class ReferenceIdentity(
    val userId: String,
    val fullName: String,
    val role: String,
    val hospitalId: String,
)

internal fun interface ReferenceIdentityValidator {
    suspend fun validate(subject: String, bearer: String): ReferenceIdentity
}

/**
 * 实时校验 JWT 主体对应的账号与医院，不信任 JWT 内自报的医院或角色。
 */
internal class HttpReferenceIdentityValidator(
    private val settings: ReferenceReportSettings,
) : ReferenceIdentityValidator {
    private val http = ResearchTrustedHttp()
    private val json = Json { ignoreUnknownKeys = true }

    override suspend fun validate(subject: String, bearer: String): ReferenceIdentity {
        val token = "Bearer $bearer"
        val userResponse = try {
            http.request(settings.authUrl, "/user", "Authorization", token)
        } catch (error: Exception) {
            throw unavailable()
        }
        when (userResponse.statusCode()) {
            401, 403 -> throw invalid()
            200 -> Unit
            else -> throw unavailable()
        }

        val user = runCatching {
            json.decodeFromString(UserDto.UserInfo.serializer(), userResponse.body())
        }.getOrElse { throw unavailable() }

        val hospitalId = user.hospitalId?.trim().orEmpty()
        if (
            user.id != subject ||
            user.isDeleted ||
            user.isFrozen ||
            !hospitalId.matches(Regex("[A-Za-z0-9_-]{1,20}"))
        ) {
            throw invalid()
        }

        val hospitalResponse = try {
            http.request(settings.authUrl, "/hospitals/$hospitalId", "Authorization", token)
        } catch (error: Exception) {
            throw unavailable()
        }
        if (hospitalResponse.statusCode() != 200) {
            throw unavailable()
        }
        val hospital = runCatching {
            json.decodeFromString(HospitalDto.HospitalInfo.serializer(), hospitalResponse.body())
        }.getOrElse { throw unavailable() }
        if (hospital.id != hospitalId || !hospital.isActive) {
            throw invalid()
        }

        return ReferenceIdentity(
            userId = user.id,
            fullName = user.fullName,
            role = user.role.lowercase(),
            hospitalId = hospitalId,
        )
    }

    private fun invalid() = ReferenceFailure(
        401,
        "REFERENCE_IDENTITY_INVALID",
        "Active user and hospital required",
    )

    private fun unavailable() = ReferenceFailure(
        503,
        "REFERENCE_IDENTITY_UNAVAILABLE",
        "Identity verification unavailable",
    )
}
