package com.example

import database.table.Departments
import database.table.Hospitals
import database.table.Users
import io.ktor.client.request.delete
import io.ktor.client.request.get
import io.ktor.client.request.header
import io.ktor.client.request.post
import io.ktor.client.request.put
import io.ktor.client.request.setBody
import io.ktor.client.statement.bodyAsText
import io.ktor.http.ContentType
import io.ktor.http.HttpHeaders
import io.ktor.http.HttpStatusCode
import io.ktor.http.contentType
import io.ktor.server.config.MapApplicationConfig
import io.ktor.server.testing.testApplication
import org.jetbrains.exposed.sql.Database
import org.jetbrains.exposed.sql.SchemaUtils
import org.jetbrains.exposed.sql.insert
import org.jetbrains.exposed.sql.transactions.transaction
import utils.JwtUtil
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertFalse
import kotlin.test.assertTrue

class RoutingAuthTest {
    private val jwtSecret = "test-secret-test-secret-test-secret-test-secret"
    private val audience = "jwt-audience"
    private val issuer = "med-collab-system"

    private fun jdbcUrl(dbName: String) =
        "jdbc:h2:mem:$dbName;MODE=MySQL;DB_CLOSE_DELAY=-1;NON_KEYWORDS=USER,DEPARTMENT,HOSPITAL"

    private fun config(dbName: String) = MapApplicationConfig(
        "database.mysql.url" to jdbcUrl(dbName),
        "database.mysql.user" to "sa",
        "database.mysql.password" to "",
        "database.mysql.driver" to "org.h2.Driver",
        "jwt.secret" to jwtSecret,
        "jwt.expiration" to "3600000",
        "jwt.audience" to audience,
        "jwt.issuer" to issuer,
    )

    private fun seed(dbName: String, withAdmin: Boolean = true) {
        val db = Database.connect(jdbcUrl(dbName), driver = "org.h2.Driver", user = "sa", password = "")
        transaction(db) {
            SchemaUtils.create(Hospitals, Departments, Users)
            Hospitals.insert {
                it[id] = "H-TEST"
                it[name] = "测试医院"
            }
            Hospitals.insert {
                it[id] = "H-OTHER"
                it[name] = "其他医院"
            }
            Departments.insert {
                it[id] = "DEP-A"
                it[hospitalId] = "H-TEST"
                it[name] = "测试科室"
            }
            Departments.insert {
                it[id] = "DEP-B"
                it[hospitalId] = "H-OTHER"
                it[name] = "其他科室"
            }
            Users.insert {
                it[id] = "user-doctor"
                it[hospitalId] = "H-TEST"
                it[deptCode] = "DEP-A"
                it[userSeq] = "100001"
                it[fullName] = "测试医生"
                it[passwordHash] = "hash"
                it[role] = "doctor"
            }
            Users.insert {
                it[id] = "user-other"
                it[hospitalId] = "H-OTHER"
                it[deptCode] = "DEP-B"
                it[userSeq] = "100002"
                it[fullName] = "外院医生"
                it[passwordHash] = "hash"
                it[role] = "doctor"
            }
            Users.insert {
                it[id] = "user-frozen"
                it[hospitalId] = "H-TEST"
                it[deptCode] = "DEP-A"
                it[userSeq] = "100003"
                it[fullName] = "冻结用户"
                it[passwordHash] = "hash"
                it[role] = "doctor"
                it[isFrozen] = true
            }
            if (withAdmin) {
                Users.insert {
                    it[id] = "user-admin"
                    it[userSeq] = "999001"
                    it[fullName] = "管理员"
                    it[passwordHash] = "hash"
                    it[role] = "admin"
                }
                Users.insert {
                    it[id] = "user-admin-frozen"
                    it[userSeq] = "999002"
                    it[fullName] = "冻结管理员"
                    it[passwordHash] = "hash"
                    it[role] = "admin"
                    it[isFrozen] = true
                }
            }
        }
    }

    private fun token(userId: String, role: String): String = JwtUtil(
        MapApplicationConfig(
            "jwt.secret" to jwtSecret,
            "jwt.expiration" to "3600000",
            "jwt.audience" to audience,
            "jwt.issuer" to issuer,
        )
    ).generateToken(userId, "", mapOf("role" to role))

    @Test
    fun `public register rejects self-assigned admin once an admin exists`() = testApplication {
        val dbName = "auth_route_register_${System.nanoTime()}"
        environment { config = config(dbName) }
        application { module() }
        seed(dbName)

        val response = client.post("/register") {
            contentType(ContentType.Application.Json)
            setBody("""{"role":"admin","fullName":"自封管理员","password":"Passw0rd1"}""")
        }

        assertEquals(HttpStatusCode.Forbidden, response.status)
    }

    @Test
    fun `public register allows the first admin for bootstrap`() = testApplication {
        val dbName = "auth_route_bootstrap_${System.nanoTime()}"
        environment { config = config(dbName) }
        application { module() }
        seed(dbName, withAdmin = false)

        val response = client.post("/register") {
            contentType(ContentType.Application.Json)
            setBody("""{"role":"admin","fullName":"首个管理员","password":"Passw0rd1"}""")
        }

        assertEquals(HttpStatusCode.Created, response.status)
        assertTrue(response.bodyAsText().contains("\"role\":\"admin\""))
    }

    @Test
    fun `non-admin cannot change a role through the info endpoint`() = testApplication {
        val dbName = "auth_route_info_${System.nanoTime()}"
        environment { config = config(dbName) }
        application { module() }
        seed(dbName)

        val response = client.put("/users/user-doctor/info") {
            header(HttpHeaders.Authorization, "Bearer ${token("user-doctor", "doctor")}")
            contentType(ContentType.Application.Json)
            setBody("""{"role":"admin"}""")
        }

        assertEquals(HttpStatusCode.Forbidden, response.status)
    }

    @Test
    fun `non-admin cannot delete users`() = testApplication {
        val dbName = "auth_route_delete_${System.nanoTime()}"
        environment { config = config(dbName) }
        application { module() }
        seed(dbName)

        val response = client.delete("/users/user-other") {
            header(HttpHeaders.Authorization, "Bearer ${token("user-doctor", "doctor")}")
        }

        assertEquals(HttpStatusCode.Forbidden, response.status)
    }

    @Test
    fun `admin cannot delete itself`() = testApplication {
        val dbName = "auth_route_delete_self_${System.nanoTime()}"
        environment { config = config(dbName) }
        application { module() }
        seed(dbName)

        val response = client.delete("/users/user-admin") {
            header(HttpHeaders.Authorization, "Bearer ${token("user-admin", "admin")}")
        }

        assertEquals(HttpStatusCode.BadRequest, response.status)
    }

    @Test
    fun `non-admin user listing is confined to the own hospital`() = testApplication {
        val dbName = "auth_route_scope_${System.nanoTime()}"
        environment { config = config(dbName) }
        application { module() }
        seed(dbName)

        val response = client.get("/users?page=0&size=100") {
            header(HttpHeaders.Authorization, "Bearer ${token("user-doctor", "doctor")}")
        }

        assertEquals(HttpStatusCode.OK, response.status)
        val body = response.bodyAsText()
        assertTrue(body.contains("user-doctor"))
        assertFalse(body.contains("user-other"))
        // 标准分页响应：users 数组 + total
        assertTrue(body.contains("\"total\":"))
        assertTrue(body.contains("\"users\":"))
    }

    @Test
    fun `non-admin cannot request another hospital scope`() = testApplication {
        val dbName = "auth_route_scope_denied_${System.nanoTime()}"
        environment { config = config(dbName) }
        application { module() }
        seed(dbName)

        val response = client.get("/users?hospitalId=H-OTHER") {
            header(HttpHeaders.Authorization, "Bearer ${token("user-doctor", "doctor")}")
        }

        assertEquals(HttpStatusCode.Forbidden, response.status)
    }

    @Test
    fun `frozen admin loses administrative rights`() = testApplication {
        val dbName = "auth_route_frozen_admin_${System.nanoTime()}"
        environment { config = config(dbName) }
        application { module() }
        seed(dbName)

        val response = client.put("/users/user-doctor/role") {
            header(HttpHeaders.Authorization, "Bearer ${token("user-admin-frozen", "admin")}")
            contentType(ContentType.Application.Json)
            setBody("""{"newRole":"nurse"}""")
        }

        assertEquals(HttpStatusCode.Forbidden, response.status)
    }

    @Test
    fun `refresh rejects frozen accounts`() = testApplication {
        val dbName = "auth_route_refresh_${System.nanoTime()}"
        environment { config = config(dbName) }
        application { module() }
        seed(dbName)

        val response = client.post("/refresh") {
            header(HttpHeaders.Authorization, "Bearer ${token("user-frozen", "doctor")}")
        }

        assertEquals(HttpStatusCode.Unauthorized, response.status)
    }

    @Test
    fun `admin can create users through the admin endpoint`() = testApplication {
        val dbName = "auth_route_admin_create_${System.nanoTime()}"
        environment { config = config(dbName) }
        application { module() }
        seed(dbName)

        val response = client.post("/users") {
            header(HttpHeaders.Authorization, "Bearer ${token("user-admin", "admin")}")
            contentType(ContentType.Application.Json)
            setBody(
                """{"role":"nurse","hospitalId":"H-TEST","deptCode":"DEP-A","fullName":"新护士","password":"Passw0rd1"}"""
            )
        }

        assertEquals(HttpStatusCode.Created, response.status)
        assertTrue(response.bodyAsText().contains("\"role\":\"nurse\""))
    }

    @Test
    fun `non-admin cannot create users through the admin endpoint`() = testApplication {
        val dbName = "auth_route_admin_create_denied_${System.nanoTime()}"
        environment { config = config(dbName) }
        application { module() }
        seed(dbName)

        val response = client.post("/users") {
            header(HttpHeaders.Authorization, "Bearer ${token("user-doctor", "doctor")}")
            contentType(ContentType.Application.Json)
            setBody(
                """{"role":"nurse","hospitalId":"H-TEST","deptCode":"DEP-A","fullName":"新护士","password":"Passw0rd1"}"""
            )
        }

        assertEquals(HttpStatusCode.Forbidden, response.status)
    }
}
