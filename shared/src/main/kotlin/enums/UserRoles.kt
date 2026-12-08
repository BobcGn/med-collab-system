package enums

/**
 * 统一用户角色定义。
 *
 * DTO 与 JWT 中角色仍以字符串传输，这里只提供常量与归一化/映射工具，
 * 避免各服务散落字面量造成漂移。
 */
object UserRoles {
    const val ADMIN = "admin"
    const val DOCTOR = "doctor"
    const val NURSE = "nurse"
    const val RECEPTIONIST = "receptionist"

    /** 允许写入数据库/注册的全部角色 */
    val VALID_ROLES: Set<String> = linkedSetOf(ADMIN, DOCTOR, NURSE, RECEPTIONIST)

    /** 默认用户名前缀；USR 用于无法识别的角色 */
    const val DEFAULT_PREFIX = "USR"

    private val ROLE_PREFIXES: Map<String, String> = mapOf(
        ADMIN to "ADMIN",
        DOCTOR to "DR",
        NURSE to "NR",
        RECEPTIONIST to "RC",
    )

    fun normalize(role: String?): String = role?.trim()?.lowercase().orEmpty()

    fun isValid(role: String?): Boolean = normalize(role) in VALID_ROLES

    fun isAdmin(role: String?): Boolean = normalize(role) == ADMIN

    fun isDoctor(role: String?): Boolean = normalize(role) == DOCTOR

    /** 角色 -> 用户名前缀 */
    fun prefixFor(role: String?): String = ROLE_PREFIXES[normalize(role)] ?: DEFAULT_PREFIX

    /** 用户名前缀 -> 角色；无法识别返回 null */
    fun roleForPrefix(prefix: String): String? =
        ROLE_PREFIXES.entries.firstOrNull { it.value == prefix.trim() }?.key
}
