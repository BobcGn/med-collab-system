package com.example.service

import com.example.database.repository.PatientRepository
import dto.PatientDto
import enums.Status
import enums.UserRoles
import exception.PatientException

class PatientService(
    private val patientRepository: PatientRepository,
    private val authClient: AuthClient
) {
    // ==================== 业务方法 ====================

    /**
     * 创建新患者
     *
     * 业务规则：
     * 1. 管理员、前台/挂号人员和医生可以创建
     * 2. 医生只能将自己设为主治医生，且只能在本院建档
     * 3. 检查患者是否已存在（同一医院下病历号唯一）
     * 4. 验证主治医生有效且与患者同院
     */
    suspend fun createPatient(patient: PatientDto.CreatePatient, operatorId: String, token: String? = null): PatientDto.PatientInfo {
        val operator = authClient.getActiveUser(operatorId, token)
            ?: throw PatientException.PermissionDeniedException()
        val operatorRole = UserRoles.normalize(operator.role)
        if (operatorRole !in setOf(UserRoles.ADMIN, UserRoles.RECEPTIONIST, UserRoles.DOCTOR)) {
            throw PatientException.PermissionDeniedException()
        }
        if (!UserRoles.isAdmin(operatorRole) && operator.hospitalId != patient.hospitalId) {
            throw PatientException.PermissionDeniedException()
        }
        if (operatorRole == UserRoles.DOCTOR && patient.attendingDoctorId != operatorId) {
            throw PatientException.PermissionDeniedException()
        }

        // 检查患者是否已存在
        if (patientRepository.existsByHospitalAndPatientId(patient.hospitalId, patient.patientId)) {
            throw PatientException.PatientAlreadyExistsException()
        }

        // 主治医生复用操作者信息，避免重复查询
        val attendingDoctor = if (patient.attendingDoctorId == operatorId) {
            operator
        } else {
            authClient.getActiveUser(patient.attendingDoctorId, token)
                ?: throw PatientException.DoctorIdInvalidException()
        }
        if (!UserRoles.isDoctor(attendingDoctor.role)) {
            throw PatientException.DoctorIdInvalidException()
        }
        if (attendingDoctor.hospitalId != patient.hospitalId) {
            throw PatientException.HospitalIdInvalidException()
        }

        // 创建患者
        val patientId = patientRepository.createPatient(patient)

        val created = patientRepository.findPatientById(patientId)
            ?: throw PatientException.CreatePatientFailedException()
        return enrichPatientInfo(created, token)
    }

    /**
     * 获取患者详情（非管理员只能访问本院患者）
     */
    suspend fun getPatientInfo(patientId: String, operatorId: String, token: String? = null): PatientDto.PatientInfo {
        val patient = patientRepository.findPatientById(patientId)
            ?: throw PatientException.PatientNotFoundException()

        if (!authClient.canAccessPatientData(operatorId, patient.hospitalId, token)) {
            throw PatientException.PermissionDeniedException()
        }

        return enrichPatientInfo(patient, token)
    }

    /**
     * 根据医院和病历号获取患者
     */
    suspend fun getPatientByHospitalAndPatientId(
        hospitalId: String,
        patientId: String,
        operatorId: String,
        token: String? = null,
    ): PatientDto.PatientInfo {
        val patient = patientRepository.findPatientByHospitalAndPatientId(hospitalId, patientId)
            ?: throw PatientException.PatientNotFoundException()

        if (!authClient.canAccessPatientData(operatorId, patient.hospitalId, token)) {
            throw PatientException.PermissionDeniedException()
        }

        return enrichPatientInfo(patient, token)
    }

    /**
     * 更新患者信息
     *
     * 业务规则：
     * 1. 验证患者是否存在
     * 2. 验证操作者是否有权限修改（主治医生或管理员）
     * 3. 更新患者信息
     */
    suspend fun updatePatient(
        patientId: String,
        patientUpdate: PatientDto.UpdatePatient,
        operatorId: String,
        token: String? = null
    ): Boolean {
        // 验证患者是否存在
        val existingPatient = patientRepository.findPatientById(patientId)
            ?: throw PatientException.PatientNotFoundException()

        // 权限验证 - 确保操作者有权修改该患者
        if (!authClient.canModifyPatient(operatorId, existingPatient.attendingDoctorId, token)) {
            throw PatientException.PermissionDeniedException()
        }

        // 如果要修改主治医生，验证新医生ID是否有效
        patientUpdate.attendingDoctorId?.let { newDoctorId ->
            if (!authClient.validateDoctor(newDoctorId, token)) {
                throw PatientException.DoctorIdInvalidException()
            }
        }

        val updatedPatient = patientUpdate.copy(id = patientId)
        return patientRepository.updatePatient(updatedPatient)
    }

    /**
     * 删除患者（软删除，仅管理员）
     */
    suspend fun deletePatient(patientId: String, operatorId: String, token: String? = null): Boolean {
        requireAdmin(operatorId, token)

        // 验证患者是否存在
        patientRepository.findPatientById(patientId)
            ?: throw PatientException.PatientNotFoundException()

        return patientRepository.deletePatient(patientId)
    }

    /**
     * 获取医院患者列表（分页）
     */
    suspend fun getHospitalPatients(hospitalId: String, page: Int = 0, size: Int = 20, token: String? = null): List<PatientDto.PatientListItem> {
        val patients = patientRepository.findPatientsByHospital(hospitalId, page, size)
        return enrichPatientItems(patients, token)
    }

    /**
     * 获取科室患者列表（分页，scopeHospitalId 用于非管理员的医院范围收敛）
     */
    suspend fun getDepartmentPatients(
        department: String,
        scopeHospitalId: String? = null,
        page: Int = 0,
        size: Int = 20,
        token: String? = null,
    ): List<PatientDto.PatientListItem> {
        val patients = patientRepository.findPatientsByDepartment(department, page, size, scopeHospitalId)
        return enrichPatientItems(patients, token)
    }

    /**
     * 获取医生负责的患者列表（分页，scopeHospitalId 用于非管理员的医院范围收敛）
     */
    suspend fun getDoctorPatients(
        doctorId: String,
        scopeHospitalId: String? = null,
        page: Int = 0,
        size: Int = 20,
        token: String? = null,
    ): List<PatientDto.PatientListItem> {
        val patients = patientRepository.findPatientsByAttendingDoctor(doctorId, page, size, scopeHospitalId)
        return enrichPatientItems(patients, token)
    }

    /**
     * 搜索患者（scopeHospitalId 用于非管理员的医院范围收敛）
     */
    suspend fun searchPatients(
        keyword: String,
        scopeHospitalId: String? = null,
        page: Int = 0,
        size: Int = 20,
        token: String? = null,
    ): List<PatientDto.PatientListItem> {
        val patients = patientRepository.searchPatients(keyword, page, size, scopeHospitalId)
        return enrichPatientItems(patients, token)
    }

    /**
     * 获取最近就诊的患者（scopeHospitalId 用于非管理员的医院范围收敛）
     */
    suspend fun getRecentPatients(
        days: Int = 7,
        limit: Int = 20,
        scopeHospitalId: String? = null,
        token: String? = null,
    ): List<PatientDto.PatientListItem> {
        val patients = patientRepository.getRecentPatients(days, limit, scopeHospitalId)
        return enrichPatientItems(patients, token)
    }

    /**
     * 获取患者统计信息
     */
    suspend fun getPatientStatistics(hospitalId: String? = null, token: String? = null): PatientDto.PatientStatistics {
        val statistics = patientRepository.getPatientStatistics(hospitalId)

        // 为最近患者列表填充医生姓名
        val recentPatientsWithDoctorName = enrichPatientItems(statistics.recentPatients, token)

        return statistics.copy(recentPatients = recentPatientsWithDoctorName)
    }

    // ==================== 患者状态管理 ====================

    /**
     * 更新患者状态（出院、死亡等）
     */
    suspend fun updatePatientStatus(patientId: String, status: Status, operatorId: String, token: String? = null): Boolean {
        // 验证患者是否存在
        val patient = patientRepository.findPatientById(patientId)
            ?: throw PatientException.PatientNotFoundException()

        // 权限验证 - 只有主治医生或管理员可以修改患者状态
        if (!authClient.canModifyPatient(operatorId, patient.attendingDoctorId, token)) {
            throw PatientException.PermissionDeniedException()
        }

        return patientRepository.updatePatient(
            PatientDto.UpdatePatient(
                id = patientId,
                status = status
            )
        )
    }

    /**
     * 更新患者就诊信息（主诉、最近就诊时间等）
     */
    suspend fun updatePatientVisit(
        patientId: String,
        chiefComplaint: String? = null,
        department: String? = null,
        attendingDoctorId: String? = null,
        operatorId: String,
        token: String? = null,
    ): Boolean {
        // 验证患者是否存在
        val patient = patientRepository.findPatientById(patientId)
            ?: throw PatientException.PatientNotFoundException()

        if (!authClient.canModifyPatient(operatorId, patient.attendingDoctorId, token)) {
            throw PatientException.PermissionDeniedException()
        }
        if (attendingDoctorId != null && !authClient.validateDoctor(attendingDoctorId, token)) {
            throw PatientException.DoctorIdInvalidException()
        }

        val lastVisitDate = java.time.LocalDateTime.now().toString()

        return patientRepository.updatePatient(
            PatientDto.UpdatePatient(
                id = patientId,
                chiefComplaint = chiefComplaint,
                department = department,
                attendingDoctorId = attendingDoctorId,
                lastVisitDate = lastVisitDate
            )
        )
    }

    /**
     * 更新患者体征信息（身高、体重、血型等）
     */
    suspend fun updatePatientVitals(
        patientId: String,
        heightCm: Int? = null,
        weightKg: Float? = null,
        bloodType: enums.BloodType? = null,
        operatorId: String,
        token: String? = null,
    ): Boolean {
        // 验证患者是否存在
        val patient = patientRepository.findPatientById(patientId)
            ?: throw PatientException.PatientNotFoundException()

        if (!authClient.canModifyPatient(operatorId, patient.attendingDoctorId, token)) {
            throw PatientException.PermissionDeniedException()
        }

        return patientRepository.updatePatient(
            PatientDto.UpdatePatient(
                id = patientId,
                heightCm = heightCm,
                weightKg = weightKg,
                bloodType = bloodType
            )
        )
    }

    /**
     * 更新患者医疗信息（过敏史、病史等）
     */
    suspend fun updatePatientMedicalInfo(
        patientId: String,
        allergies: String? = null,
        medicalHistory: String? = null,
        familyHistory: String? = null,
        operatorId: String,
        token: String? = null,
    ): Boolean {
        // 验证患者是否存在
        val patient = patientRepository.findPatientById(patientId)
            ?: throw PatientException.PatientNotFoundException()

        if (!authClient.canModifyPatient(operatorId, patient.attendingDoctorId, token)) {
            throw PatientException.PermissionDeniedException()
        }

        return patientRepository.updatePatient(
            PatientDto.UpdatePatient(
                id = patientId,
                allergies = allergies,
                medicalHistory = medicalHistory,
                familyHistory = familyHistory
            )
        )
    }

    /**
     * 转移患者（更换主治医生或科室）
     */
    suspend fun transferPatient(
        patientId: String,
        newDepartment: String,
        newAttendingDoctorId: String,
        operatorId: String,
        token: String? = null
    ): Boolean {
        // 验证患者是否存在
        val patient = patientRepository.findPatientById(patientId)
            ?: throw PatientException.PatientNotFoundException()

        // 验证新医生ID是否有效（必须是医生角色且未被删除/冻结）
        val newDoctor = authClient.getActiveUser(newAttendingDoctorId, token)
            ?: throw PatientException.DoctorIdInvalidException()
        if (!UserRoles.isDoctor(newDoctor.role)) {
            throw PatientException.DoctorIdInvalidException()
        }
        if (newDoctor.hospitalId != patient.hospitalId) {
            throw PatientException.HospitalIdInvalidException()
        }

        // 权限验证 - 只有主治医生或管理员可以转移患者
        if (!authClient.canModifyPatient(operatorId, patient.attendingDoctorId, token)) {
            throw PatientException.PermissionDeniedException()
        }

        return patientRepository.updatePatient(
            PatientDto.UpdatePatient(
                id = patientId,
                department = newDepartment,
                attendingDoctorId = newAttendingDoctorId
            )
        )
    }

    // ==================== 批量操作 ====================

    /**
     * 批量删除患者（仅管理员）
     */
    suspend fun batchDeletePatients(patientIds: List<String>, operatorId: String, token: String? = null): Int {
        requireAdmin(operatorId, token)
        var successCount = 0
        for (id in patientIds) {
            try {
                if (patientRepository.deletePatient(id)) {
                    successCount++
                }
            } catch (e: Exception) {
                // 记录日志，但不中断批量操作
                continue
            }
        }
        return successCount
    }

    /**
     * 根据条件查询患者
     */
    suspend fun findPatientsByParams(
        hospitalId: String? = null,
        department: String? = null,
        attendingDoctorId: String? = null,
        status: Status? = null,
        page: Int = 0,
        size: Int = 20,
        token: String? = null,
    ): PatientDto.PatientPageResponse {
        // 根据参数调用不同的查询方法，并用相同过滤条件计算总数
        val patients: List<PatientDto.PatientListItem>
        val total: Long
        when {
            attendingDoctorId != null -> {
                patients = patientRepository.findPatientsByAttendingDoctor(attendingDoctorId, page, size, hospitalId)
                total = patientRepository.countPatientsByAttendingDoctor(attendingDoctorId, hospitalId)
            }
            department != null -> {
                patients = patientRepository.findPatientsByDepartment(department, page, size, hospitalId)
                total = patientRepository.countPatientsByDepartment(department, hospitalId)
            }
            hospitalId != null -> {
                patients = patientRepository.findPatientsByHospital(hospitalId, page, size)
                total = patientRepository.countPatientsByHospital(hospitalId)
            }
            else -> {
                patients = patientRepository.findAllPatients(page, size)
                total = patientRepository.countAllPatients()
            }
        }

        return PatientDto.PatientPageResponse(
            patients = enrichPatientItems(patients, token),
            total = total.toInt(),
            page = page,
            size = size,
        )
    }

    // ==================== 私有辅助方法 ====================

    private suspend fun requireAdmin(operatorId: String, token: String?) {
        val operator = authClient.getActiveUser(operatorId, token)
            ?: throw PatientException.PermissionDeniedException()
        if (!UserRoles.isAdmin(operator.role)) {
            throw PatientException.PermissionDeniedException()
        }
    }

    /**
     * 回填单个患者的医院名与主治医生姓名；查询失败回退为 ID。
     */
    private suspend fun enrichPatientInfo(
        patient: PatientDto.PatientInfo,
        token: String?,
    ): PatientDto.PatientInfo {
        val doctor = authClient.getUserInfo(patient.attendingDoctorId, token)
        val doctorName = doctor?.fullName ?: doctor?.username ?: patient.attendingDoctorId
        val hospitalName = authClient.getHospitalName(patient.hospitalId, token) ?: patient.hospitalId
        return patient.copy(attendingDoctorName = doctorName, hospitalName = hospitalName)
    }

    /**
     * 批量回填列表项的医院名与主治医生姓名，避免逐条查询造成 N+1。
     * 批量接口失败时回退为 ID，保持既有降级语义。
     */
    private suspend fun enrichPatientItems(
        patients: List<PatientDto.PatientListItem>,
        token: String?,
    ): List<PatientDto.PatientListItem> {
        if (patients.isEmpty()) {
            return patients
        }
        val doctorIds = patients.map { it.attendingDoctorId }.distinct()
        val nameById = authClient.getUserInfos(doctorIds, token)
            .associate { user -> user.id to (user.fullName ?: user.username ?: user.id) }
        val hospitalNameById = patients.map { it.hospitalId }.distinct()
            .associateWith { hospitalId -> authClient.getHospitalName(hospitalId, token) ?: hospitalId }

        return patients.map { patient ->
            patient.copy(
                attendingDoctorName = nameById[patient.attendingDoctorId] ?: patient.attendingDoctorId,
                hospitalName = hospitalNameById[patient.hospitalId],
            )
        }
    }
}
