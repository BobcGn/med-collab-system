import { ADMIN_ROLE, DOCTOR_ROLE, NURSE_ROLE, RECEPTIONIST_ROLE } from './constants.js'

export function roleLabel(role) {
  const labels = {
    [ADMIN_ROLE]: '管理员',
    [DOCTOR_ROLE]: '医生',
    [NURSE_ROLE]: '护士',
    [RECEPTIONIST_ROLE]: '前台',
  }

  return labels[role] || role || '未设置'
}

export function formatGender(gender) {
  const labels = { M: '男', F: '女' }
  return labels[gender] || gender || '-'
}

export function formatBloodType(value) {
  const labels = {
    A: 'A型',
    B: 'B型',
    O: 'O型',
    AB: 'AB型',
    Unknown: '未知',
  }

  return labels[value] || value || '-'
}

export function formatPatientStatus(value) {
  const labels = {
    Active: '激活',
    Discharged: '出院',
    Deceased: '死亡',
  }

  return labels[value] || value || '-'
}

export function formatDateTime(value) {
  if (!value) {
    return '-'
  }

  const date = new Date(value)
  if (Number.isNaN(date.getTime())) {
    return value
  }

  return date.toLocaleString('zh-CN', { hour12: false })
}

export function formatDateOnly(value) {
  if (!value) {
    return '-'
  }

  const date = new Date(value)
  if (Number.isNaN(date.getTime())) {
    return value
  }

  return date.toLocaleDateString('zh-CN')
}

export function trimToEmpty(value) {
  return `${value || ''}`.trim()
}

export function activeOptions(items) {
  return (Array.isArray(items) ? items : []).filter((item) => item.isActive !== false)
}

export function statusClassName(value) {
  return `status-pill ${value || 'unknown'}`
}

export function calculateAge(birthDate) {
  if (!birthDate) {
    return '-'
  }

  const birth = new Date(birthDate)
  if (Number.isNaN(birth.getTime())) {
    return '-'
  }

  const today = new Date()
  let age = today.getFullYear() - birth.getFullYear()
  const monthDiff = today.getMonth() - birth.getMonth()

  if (monthDiff < 0 || (monthDiff === 0 && today.getDate() < birth.getDate())) {
    age -= 1
  }

  return age >= 0 ? age : '-'
}
