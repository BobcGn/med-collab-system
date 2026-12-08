package com.example.service

import io.ktor.client.*
import io.ktor.client.call.*
import io.ktor.client.plugins.contentnegotiation.*
import io.ktor.client.request.*
import io.ktor.http.*
import io.ktor.serialization.kotlinx.json.*
import dto.UserDto
import enums.UserRoles
import io.ktor.client.engine.cio.CIO
import io.ktor.client.plugins.logging.*

/**
 * Auth 服务客户端
 * 用于调用 auth-service 的 API 进行用户验证和权限检查
 */
open class AuthClient(
    private val baseUrl: String = "http://localhost:8081",
    private val token: String? = null
) {
    private val httpClient = HttpClient(CIO) {
        install(ContentNegotiation) {
            json()
        }
        install(Logging) {
            level = LogLevel.INFO
        }
    }

    /**
     * 根据ID获取用户信息
     */
    open suspend fun getUserInfo(userId: String, token: String? = null): UserDto.UserInfo? {
        return try {
            httpClient.get("$baseUrl/users/$userId") {
                if (token != null) {
                    header("Authorization", "Bearer $token")
                }
            }.body()
        } catch (e: Exception) {
            return null
        }
    }

    /**
     * 批量获取用户信息
     */
    open suspend fun getUserInfos(userIds: List<String>, token: String? = null): List<UserDto.UserInfo> {
        if (userIds.isEmpty()) {
            return emptyList()
        }
        return try {
            // auth-service 的 POST /users/batch 期望裸数组
            httpClient.post("$baseUrl/users/batch") {
                contentType(ContentType.Application.Json)
                setBody(userIds)
                if (token != null) {
                    header("Authorization", "Bearer $token")
                }
            }.body()
        } catch (e: Exception) {
            return emptyList()
        }
    }

    /**
     * 获取可用用户（不存在/已删除/已冻结返回 null）
     */
    open suspend fun getActiveUser(userId: String, token: String? = null): UserDto.UserInfo? {
        val user = getUserInfo(userId, token) ?: return null
        if (user.isDeleted || user.isFrozen) {
            return null
        }
        return user
    }

    /**
     * 检查用户是否存在
     */
    suspend fun userExists(userId: String, token: String? = null): Boolean {
        return getUserInfo(userId, token) != null
    }

    /**
     * 检查用户是否为管理员
     */
    suspend fun isAdmin(userId: String, token: String? = null): Boolean {
        val user = getUserInfo(userId, token) ?: return false
        return user.role == "admin"
    }

    /**
     * 检查用户是否为医生
     */
    suspend fun isDoctor(userId: String, token: String? = null): Boolean {
        val user = getUserInfo(userId, token) ?: return false
        return user.role == "doctor"
    }

    /**
     * 获取用户角色
     */
    suspend fun getUserRole(userId: String, token: String? = null): String? {
        val user = getUserInfo(userId, token) ?: return null
        return user.role
    }

    /**
     * 获取用户的医院ID
     */
    suspend fun getUserHospitalId(userId: String, token: String? = null): String? {
        val user = getUserInfo(userId, token) ?: return null
        return user.hospitalId
    }

    /**
     * 获取用户的科室ID
     */
    suspend fun getUserDeptCode(userId: String): String? {
        val user = getUserInfo(userId) ?: return null
        return user.deptCode
    }

    /**
     * 获取医院名称；失败返回 null，调用方回退为医院 ID。
     */
    open suspend fun getHospitalName(hospitalId: String, token: String? = null): String? {
        return try {
            httpClient.get("$baseUrl/hospitals/$hospitalId") {
                if (token != null) {
                    header("Authorization", "Bearer $token")
                }
            }.body<dto.HospitalDto.HospitalInfo>().name
        } catch (e: Exception) {
            null
        }
    }

    /**
     * 检查用户是否可以访问患者数据
     * 规则：
     * 1. 管理员可以访问所有患者
     * 2. 其他角色只能访问本院患者
     */
    open suspend fun canAccessPatientData(
        requesterId: String,
        patientHospitalId: String,
        token: String? = null
    ): Boolean {
        val requester = getActiveUser(requesterId, token) ?: return false
        if (UserRoles.isAdmin(requester.role)) {
            return true
        }
        return requester.hospitalId != null && requester.hospitalId == patientHospitalId
    }

    /**
     * 检查用户是否可以修改患者
     * 规则：
     * 1. 管理员/前台可以修改所有患者
     * 2. 医生只能修改自己主治的患者
     * 3. 其他角色不可修改
     */
    open suspend fun canModifyPatient(
        requesterId: String,
        patientAttendingDoctorId: String,
        token: String? = null
    ): Boolean {
        val requester = getActiveUser(requesterId, token) ?: return false

        return when (UserRoles.normalize(requester.role)) {
            UserRoles.ADMIN, UserRoles.RECEPTIONIST -> true
            UserRoles.DOCTOR -> requesterId == patientAttendingDoctorId
            else -> false
        }
    }

    /**
     * 验证医生ID是否有效且存在
     */
    open suspend fun validateDoctor(doctorId: String, token: String? = null): Boolean {
        val user = getActiveUser(doctorId, token) ?: return false
        return UserRoles.isDoctor(user.role)
    }

    /**
     * 获取科室医生列表
     */
    suspend fun getDepartmentDoctors(hospitalId: String, deptCode: String, token: String? = null): List<UserDto.UserInfo> {
        return try {
            httpClient.get("$baseUrl/users/doctors/$hospitalId/$deptCode") {
                if (token != null) {
                    header("Authorization", "Bearer $token")
                }
            }.body()
        } catch (e: Exception) {
            return emptyList()
        }
    }

    /**
     * 获取医生的真实姓名
     */
    open suspend fun getDoctorName(doctorId: String, token: String? = null): String? {
        val user = getUserInfo(doctorId, token) ?: return doctorId // 如果获取失败，返回医生ID作为 fallback
        return user.fullName ?: user.username ?: doctorId
    }

    /**
     * 关闭 HTTP 客户端
     */
    fun close() {
        httpClient.close()
    }
}
