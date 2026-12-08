import { useState } from 'react'
import { authApi } from '../lib/api'
import { authStore } from '../lib/auth'
import { createEmptyPatientForm } from '../lib/patientForms'

export function useCurrentMedicalContext() {
  const [currentHospital, setCurrentHospital] = useState(null)
  const [currentDoctor, setCurrentDoctor] = useState(null)

  const loadCurrentUserInfo = async () => {
    const currentUser = authStore.getCurrentUser()
    if (!currentUser) {
      setCurrentDoctor(null)
      setCurrentHospital(null)
      return createEmptyPatientForm()
    }

    const doctor = {
      ...currentUser,
      realName: currentUser.fullName || currentUser.realName || currentUser.name || currentUser.userName || '医生',
    }
    setCurrentDoctor(doctor)

    if (currentUser.hospitalId) {
      try {
        const hospital = await authApi.getHospitalById(currentUser.hospitalId)
        setCurrentHospital(hospital)
      } catch (_error) {
        setCurrentHospital({
          id: currentUser.hospitalId,
          name: `医院 ${currentUser.hospitalId}`,
        })
      }
    } else {
      setCurrentHospital({
        id: '',
        name: '未知医院',
      })
    }

    return {
      ...createEmptyPatientForm(),
      doctorId: currentUser.id || '',
      attendingDoctorId: currentUser.id || '',
      attendingDoctorName: doctor.realName,
      hospitalId: currentUser.hospitalId || '',
      department: currentUser.deptCode || '',
    }
  }

  return {
    currentHospital,
    currentDoctor,
    loadCurrentUserInfo,
  }
}
