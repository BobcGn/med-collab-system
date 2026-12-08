package service

import com.example.database.repository.PatientRepository
import com.example.service.AuthClient
import com.example.service.PatientService
import database.table.Patients
import dto.PatientDto
import dto.UserDto
import enums.Gender
import enums.UserRoles
import exception.PatientException
import kotlinx.coroutines.runBlocking
import org.jetbrains.exposed.sql.Database
import org.jetbrains.exposed.sql.SchemaUtils
import org.jetbrains.exposed.sql.insert
import org.jetbrains.exposed.sql.transactions.transaction
import kotlin.test.BeforeTest
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertFailsWith
import kotlin.test.assertTrue

class PatientServiceAuthTest {
    private val jdbcUrl = "jdbc:h2:mem:patient_auth_${System.nanoTime()};MODE=MySQL;DB_CLOSE_DELAY=-1"

    private lateinit var repository: PatientRepository
    private lateinit var service: PatientService

    private val fakeAuth = FakeAuthClient(
        mapOf(
            "doc-1" to user("doc-1", UserRoles.DOCTOR, "H-1", "DEP-A"),
            "doc-2" to user("doc-2", UserRoles.DOCTOR, "H-1", "DEP-A"),
            "doc-outsider" to user("doc-outsider", UserRoles.DOCTOR, "H-2", "DEP-B"),
            "nurse-1" to user("nurse-1", UserRoles.NURSE, "H-1", "DEP-A"),
            "receptionist-1" to user("receptionist-1", UserRoles.RECEPTIONIST, "H-1", "DEP-A"),
            "admin-1" to user("admin-1", UserRoles.ADMIN, null),
            "frozen-admin" to user("frozen-admin", UserRoles.ADMIN, null, frozen = true),
        )
    )

    @BeforeTest
    fun setUp() {
        val db = Database.connect(jdbcUrl, driver = "org.h2.Driver", user = "sa", password = "")
        transaction(db) {
            SchemaUtils.create(Patients)
            Patients.insert {
                it[id] = "patient-own"
                it[hospitalId] = "H-1"
                it[patientId] = "P-1001"
                it[name] = "患者甲"
                it[gender] = "M"
                it[department] = "DEP-A"
                it[attendingDoctorId] = "doc-1"
            }
            Patients.insert {
                it[id] = "patient-same-hospital"
                it[hospitalId] = "H-1"
                it[patientId] = "P-1002"
                it[name] = "患者乙"
                it[gender] = "F"
                it[department] = "DEP-A"
                it[attendingDoctorId] = "doc-2"
            }
            Patients.insert {
                it[id] = "patient-other-hospital"
                it[hospitalId] = "H-2"
                it[patientId] = "P-2001"
                it[name] = "外院患者"
                it[gender] = "M"
                it[department] = "DEP-B"
                it[attendingDoctorId] = "doc-outsider"
            }
        }
        repository = PatientRepository()
        service = PatientService(repository, fakeAuth)
    }

    @Test
    fun `doctor can create a patient assigned to itself`(): Unit = runBlocking {
        val created = service.createPatient(
            createPatient(id = "P-3001", attendingDoctorId = "doc-1"),
            operatorId = "doc-1",
        )

        assertEquals("doc-1", created.attendingDoctorId)
    }

    @Test
    fun `doctor cannot assign another doctor when creating a patient`(): Unit = runBlocking {
        assertFailsWith<PatientException.PermissionDeniedException> {
            service.createPatient(
                createPatient(id = "P-3002", attendingDoctorId = "doc-2"),
                operatorId = "doc-1",
            )
        }
    }

    @Test
    fun `nurse cannot create a patient`(): Unit = runBlocking {
        assertFailsWith<PatientException.PermissionDeniedException> {
            service.createPatient(
                createPatient(id = "P-3003", attendingDoctorId = "doc-1"),
                operatorId = "nurse-1",
            )
        }
    }

    @Test
    fun `receptionist cannot create a patient in another hospital`(): Unit = runBlocking {
        assertFailsWith<PatientException.PermissionDeniedException> {
            service.createPatient(
                createPatient(id = "P-3004", hospitalId = "H-2", attendingDoctorId = "doc-outsider"),
                operatorId = "receptionist-1",
            )
        }
    }

    @Test
    fun `doctor can modify the patient they attend`(): Unit = runBlocking {
        val success = service.updatePatient(
            "patient-own",
            PatientDto.UpdatePatient(id = "patient-own", phone = "13800000000"),
            operatorId = "doc-1",
        )

        assertTrue(success)
    }

    @Test
    fun `doctor cannot modify a patient attended by another doctor`(): Unit = runBlocking {
        assertFailsWith<PatientException.PermissionDeniedException> {
            service.updatePatient(
                "patient-same-hospital",
                PatientDto.UpdatePatient(id = "patient-same-hospital", phone = "13800000001"),
                operatorId = "doc-1",
            )
        }
    }

    @Test
    fun `doctor cannot delete patients`(): Unit = runBlocking {
        assertFailsWith<PatientException.PermissionDeniedException> {
            service.deletePatient("patient-own", operatorId = "doc-1")
        }
    }

    @Test
    fun `admin can delete patients`(): Unit = runBlocking {
        assertTrue(service.deletePatient("patient-own", operatorId = "admin-1"))
    }

    @Test
    fun `frozen admin cannot delete patients`(): Unit = runBlocking {
        assertFailsWith<PatientException.PermissionDeniedException> {
            service.deletePatient("patient-own", operatorId = "frozen-admin")
        }
    }

    @Test
    fun `transfer rejects a doctor from another hospital`(): Unit = runBlocking {
        assertFailsWith<PatientException.HospitalIdInvalidException> {
            service.transferPatient(
                patientId = "patient-own",
                newDepartment = "DEP-B",
                newAttendingDoctorId = "doc-outsider",
                operatorId = "admin-1",
            )
        }
    }

    @Test
    fun `patient detail is scoped to the operator hospital`(): Unit = runBlocking {
        assertFailsWith<PatientException.PermissionDeniedException> {
            service.getPatientInfo("patient-own", operatorId = "doc-outsider")
        }
    }

    @Test
    fun `patient detail is enriched with hospital and doctor names`(): Unit = runBlocking {
        val patient = service.getPatientInfo("patient-own", operatorId = "doc-1")

        assertEquals("医院-H-1", patient.hospitalName)
        assertEquals("doc-1", patient.attendingDoctorName)
    }

    @Test
    fun `patient page response reports total and enriched items`(): Unit = runBlocking {
        val page = service.findPatientsByParams(hospitalId = "H-1", page = 0, size = 20)

        assertEquals(2, page.total)
        assertEquals(0, page.page)
        assertEquals(20, page.size)
        assertEquals(2, page.patients.size)
        assertTrue(page.patients.all { it.hospitalName == "医院-H-1" })
        assertEquals(setOf("doc-1", "doc-2"), page.patients.map { it.attendingDoctorName }.toSet())
    }

    @Test
    fun `department listing is confined to the given hospital scope`(): Unit = runBlocking {
        val patients = service.getDepartmentPatients("DEP-A", scopeHospitalId = "H-1")

        assertEquals(2, patients.size)
        assertTrue(patients.all { it.hospitalId == "H-1" })
    }

    private fun createPatient(
        id: String,
        hospitalId: String = "H-1",
        attendingDoctorId: String,
    ) = PatientDto.CreatePatient(
        hospitalId = hospitalId,
        patientId = id,
        name = "新患者",
        gender = Gender.M,
        department = "DEP-A",
        attendingDoctorId = attendingDoctorId,
    )

    private fun user(
        id: String,
        role: String,
        hospitalId: String?,
        deptCode: String? = null,
        frozen: Boolean = false,
    ) = UserDto.UserInfo(
        id = id,
        hospitalId = hospitalId,
        deptCode = deptCode,
        userSeq = "000001",
        username = id,
        fullName = id,
        role = role,
        createdAt = "2026-01-01T00:00:00",
        updatedAt = null,
        isDeleted = false,
        isFrozen = frozen,
    )

    private class FakeAuthClient(
        private val users: Map<String, UserDto.UserInfo>,
    ) : AuthClient(baseUrl = "http://127.0.0.1:1") {
        override suspend fun getUserInfo(userId: String, token: String?): UserDto.UserInfo? = users[userId]

        override suspend fun getUserInfos(userIds: List<String>, token: String?): List<UserDto.UserInfo> =
            userIds.mapNotNull { users[it] }

        override suspend fun getActiveUser(userId: String, token: String?): UserDto.UserInfo? =
            users[userId]?.takeUnless { it.isDeleted || it.isFrozen }

        override suspend fun canAccessPatientData(
            requesterId: String,
            patientHospitalId: String,
            token: String?,
        ): Boolean {
            val requester = users[requesterId] ?: return false
            return UserRoles.isAdmin(requester.role) || requester.hospitalId == patientHospitalId
        }

        override suspend fun canModifyPatient(
            requesterId: String,
            patientAttendingDoctorId: String,
            token: String?,
        ): Boolean {
            val requester = users[requesterId] ?: return false
            return when (UserRoles.normalize(requester.role)) {
                UserRoles.ADMIN, UserRoles.RECEPTIONIST -> true
                UserRoles.DOCTOR -> requesterId == patientAttendingDoctorId
                else -> false
            }
        }

        override suspend fun validateDoctor(doctorId: String, token: String?): Boolean {
            val doctor = users[doctorId] ?: return false
            return UserRoles.isDoctor(doctor.role) && !doctor.isDeleted && !doctor.isFrozen
        }

        override suspend fun getDoctorName(doctorId: String, token: String?): String? =
            users[doctorId]?.fullName ?: doctorId

        override suspend fun getHospitalName(hospitalId: String, token: String?): String? =
            "医院-$hospitalId" 
    }
}
