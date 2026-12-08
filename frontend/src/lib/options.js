export function toHospitalOptions(hospitals) {
  return (Array.isArray(hospitals) ? hospitals : [])
    .filter((hospital) => hospital && hospital.isActive !== false)
    .map((hospital) => ({ value: hospital.id, label: hospital.name || hospital.id }))
}

export function toDepartmentOptions(departments) {
  return (Array.isArray(departments) ? departments : [])
    .filter((department) => department && department.isActive !== false)
    .map((department) => ({ value: department.deptCode || department.id, label: department.name || department.id }))
}

export function toDoctorOptions(doctors) {
  return (Array.isArray(doctors) ? doctors : [])
    .map((doctor) => ({ value: doctor.userId || doctor.id, label: doctor.fullName || doctor.name || doctor.id }))
}

export function resolveHospitalLabel(record, fallback = '-') {
  if (!record) {
    return fallback
  }
  return record.hospitalName || record.hospitalId || fallback
}

export function resolveDepartmentLabel(record, fallback = '-') {
  if (!record) {
    return fallback
  }
  return record.deptName || record.deptCode || fallback
}

export function resolveDoctorLabel(record, fallback = '-') {
  if (!record) {
    return fallback
  }
  return record.attendingDoctorName || record.attendingDoctorId || record.doctorId || fallback
}
