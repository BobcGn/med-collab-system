package reference

import enums.UserRoles

private val DEFAULT_APPROVER_ROLES = setOf(UserRoles.DOCTOR, UserRoles.ADMIN)

internal data class ReferenceReportSettings(
    val authUrl: String = "http://127.0.0.1:8081",
    val approvalRequired: Boolean = false,
    val approverRoles: Set<String> = DEFAULT_APPROVER_ROLES,
) {
    companion object {
        fun fromEnvironment(): ReferenceReportSettings {
            val authUrl = System.getenv("METRIC_REFERENCE_AUTH_URL")
                ?.trim()
                ?.takeIf { it.isNotEmpty() }
                ?: "http://127.0.0.1:8081"
            val approvalRequired = System.getenv("METRIC_REPORT_APPROVAL_REQUIRED")
                ?.trim()
                ?.lowercase() == "true"
            val roles = System.getenv("METRIC_APPROVAL_ROLES")
                ?.split(',')
                ?.map { it.trim().lowercase() }
                ?.filter { it.isNotEmpty() }
                ?.toSet()
                ?.takeIf { it.isNotEmpty() }
                ?: DEFAULT_APPROVER_ROLES
            return ReferenceReportSettings(authUrl, approvalRequired, roles)
        }
    }
}
