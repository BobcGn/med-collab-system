package database.repository

import com.example.database.repository.DepartmentRepository
import com.example.database.repository.HospitalRepository
import com.example.database.repository.UserRepository
import com.example.service.UserService
import database.entity.DepartmentEntity
import database.entity.HospitalEntity
import database.entity.UserEntity
import database.table.Departments
import database.table.Hospitals
import database.table.Users
import dto.UserDto
import io.ktor.server.config.MapApplicationConfig
import kotlinx.coroutines.runBlocking
import org.jetbrains.exposed.sql.Database
import org.jetbrains.exposed.sql.SchemaUtils
import org.jetbrains.exposed.sql.insert
import org.jetbrains.exposed.sql.transactions.transaction
import utils.JwtUtil
import kotlin.test.AfterTest
import kotlin.test.BeforeTest
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertFalse
import kotlin.test.assertNull
import kotlin.test.assertTrue

class AuthUserScopeTest {
    private val databaseName = "auth_scope_${System.nanoTime()}"

    private val repository by lazy {
        UserRepository(HospitalRepository(), DepartmentRepository())
    }

    @BeforeTest
    fun setUp() {
        Database.connect(
            "jdbc:h2:mem:$databaseName;MODE=MySQL;DB_CLOSE_DELAY=-1;NON_KEYWORDS=USER,DEPARTMENT,HOSPITAL",
            driver = "org.h2.Driver",
        )
        transaction {
            SchemaUtils.create(Hospitals, Departments, Users)
            Hospitals.insert {
                it[id] = "H-TEST"
                it[name] = "测试医院"
            }
            Departments.insert {
                it[id] = "DEP-A"
                it[hospitalId] = "H-TEST"
                it[name] = "测试科室"
            }
            Users.insert {
                it[id] = "user-doctor"
                it[hospitalId] = "H-TEST"
                it[deptCode] = "DEP-A"
                it[userSeq] = "123456"
                it[fullName] = "测试医生"
                it[passwordHash] = "hash"
                it[role] = "doctor"
            }
            Users.insert {
                it[id] = "user-receptionist"
                it[hospitalId] = "H-TEST"
                it[deptCode] = "DEP-A"
                it[userSeq] = "888888"
                it[fullName] = "测试前台"
                it[passwordHash] = "hash"
                it[role] = "receptionist"
            }
            Users.insert {
                it[id] = "user-admin-legacy"
                it[hospitalId] = "H-TEST"
                it[deptCode] = "DEP-A"
                it[userSeq] = "777777"
                it[fullName] = "历史管理员"
                it[passwordHash] = "hash"
                it[role] = "admin"
            }
        }
    }

    @AfterTest
    fun tearDown() {
        transaction {
            SchemaUtils.drop(Users, Departments, Hospitals)
        }
    }

    @Test
    fun `username lookup supports hyphenated hospital and department ids`() = runBlocking {
        val username = "DR-H-TEST-DEP-A-123456"

        assertEquals("user-doctor", repository.findUserByUsername(username)?.id)
        assertEquals("user-doctor", repository.findUserByUsernameWithCredentials(username)?.id)
        assertEquals("user-doctor", repository.findUserById("user-doctor")?.id)
        assertTrue(repository.existsByUsername(username))
        assertNull(repository.findUserByUsername("DR-H-TEST-DEP-B-123456"))

        // 前台登录时科室可选：带科室和不带科室的输入都应能匹配同一账号
        assertEquals(
            "user-receptionist",
            repository.findUserByUsernameWithCredentials("RC-H-TEST-DEP-A-888888")?.id,
        )
        assertEquals(
            "user-receptionist",
            repository.findUserByUsernameWithCredentials("RC-H-TEST-888888")?.id,
        )

        // 历史上角色改成 admin 但残留医院/科室的账号仍应使用 ADMIN-seq 登录
        assertEquals(
            "user-admin-legacy",
            repository.findUserByUsernameWithCredentials("ADMIN-777777")?.id,
        )
    }

    @Test
    fun `changing role keeps hospital and department consistent with the computed username`() = runBlocking {
        val service = UserService(repository, testJwtUtil())

        assertTrue(service.updateUser(UserDto.UserUpdate(id = "user-doctor", role = "receptionist")))
        transaction {
            val user = UserEntity.findById("user-doctor")!!
            assertNull(user.deptCode)
            assertEquals("RC-H-TEST-123456", user.username)
        }
        assertEquals(
            "user-doctor",
            repository.findUserByUsernameWithCredentials("RC-H-TEST-123456")?.id,
        )

        assertTrue(
            service.updateUser(
                UserDto.UserUpdate(
                    id = "user-doctor",
                    role = "doctor",
                    hospitalId = "H-TEST",
                    deptCode = "DEP-A",
                )
            )
        )
        transaction {
            val user = UserEntity.findById("user-doctor")!!
            assertEquals("DEP-A", user.deptCode)
            assertEquals("DR-H-TEST-DEP-A-123456", user.username)
        }

        assertTrue(service.updateUser(UserDto.UserUpdate(id = "user-doctor", role = "admin")))
        transaction {
            val user = UserEntity.findById("user-doctor")!!
            assertNull(user.hospitalId)
            assertNull(user.deptCode)
            assertEquals("ADMIN-123456", user.username)
        }
        assertEquals(
            "user-doctor",
            repository.findUserByUsernameWithCredentials("ADMIN-123456")?.id,
        )
    }

    @Test
    fun `deleting a hospital also deactivates its departments`() = runBlocking {
        assertTrue(HospitalRepository().deleteHospital("H-TEST"))

        transaction {
            assertFalse(HospitalEntity.findById("H-TEST")!!.isActive)
            assertFalse(DepartmentEntity.findById("DEP-A")!!.isActive)
        }
    }

    private fun testJwtUtil() = JwtUtil(
        MapApplicationConfig(
            "jwt.secret" to "test-secret-test-secret-test-secret-test-secret",
            "jwt.expiration" to "3600000",
            "jwt.audience" to "test-audience",
            "jwt.issuer" to "test-issuer",
        )
    )
}
