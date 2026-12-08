export const ADMIN_ROLE = 'admin'
export const DOCTOR_ROLE = 'doctor'
export const NURSE_ROLE = 'nurse'
export const RECEPTIONIST_ROLE = 'receptionist'

export const CLINICAL_ROLES = [DOCTOR_ROLE, ADMIN_ROLE]
export const PATIENT_WRITE_ROLES = [ADMIN_ROLE, RECEPTIONIST_ROLE, DOCTOR_ROLE]

export const PUBLIC_PATHS = new Set(['/login', '/register'])
