import { trimToEmpty } from './display.js'
import { ADMIN_ROLE, DOCTOR_ROLE, NURSE_ROLE, RECEPTIONIST_ROLE } from './constants.js'

const UUID_PATTERN = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i
const FULL_USERNAME_PATTERN = /^(ADMIN|DR|NR|RC|USR)-.+/i
export const SERIAL_PATTERN = /^\d{6}$/

export function isFullAccountIdentifier(value) {
  return UUID_PATTERN.test(value) || FULL_USERNAME_PATTERN.test(value)
}

export function buildLoginUsername({ role, hospitalId, deptCode, serialNumber }) {
  const normalizedSerialNumber = trimToEmpty(serialNumber)
  if (!normalizedSerialNumber) {
    return ''
  }

  if (role === ADMIN_ROLE) {
    return `ADMIN-${normalizedSerialNumber}`
  }

  const normalizedHospitalId = trimToEmpty(hospitalId)
  if (!normalizedHospitalId) {
    return ''
  }

  const prefix = {
    [DOCTOR_ROLE]: 'DR',
    [NURSE_ROLE]: 'NR',
    [RECEPTIONIST_ROLE]: 'RC',
  }[role] || 'DR'
  const normalizedDeptCode = trimToEmpty(deptCode)
  if (normalizedDeptCode) {
    return `${prefix}-${normalizedHospitalId}-${normalizedDeptCode}-${normalizedSerialNumber}`
  }
  return `${prefix}-${normalizedHospitalId}-${normalizedSerialNumber}`
}

export function getLoginErrorMessage(error) {
  if (error?.code === 1001 || error?.status === 404) {
    return '账号不存在。请确认医院、科室和序列号与注册结果一致，或先完成注册。'
  }

  if (error?.code === 2001 || error?.status === 401) {
    return '密码错误。请输入注册时设置的密码。'
  }

  if (error?.code === 6002) {
    return '账户已被冻结，请联系管理员处理。'
  }

  if (error?.code === 6001 || error?.status === 403) {
    return '账户当前不可用，请联系管理员。'
  }

  return error?.message || '登录失败，请检查输入信息。'
}

export function buildLoginPrefillSearch(account) {
  const params = new URLSearchParams()
  const role = account?.role || DOCTOR_ROLE

  params.set('role', role)
  if (role !== ADMIN_ROLE) {
    if (account?.hospitalId) {
      params.set('hospitalId', account.hospitalId)
    }
    if (account?.deptCode) {
      params.set('deptCode', account.deptCode)
    }
  }
  if (account?.serialNumber) {
    params.set('serialNumber', account.serialNumber)
  }

  return params.toString()
}
