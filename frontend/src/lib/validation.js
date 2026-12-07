export function formatPhoneNumber(value) {
  const cleaned = `${value || ''}`.replace(/\D/g, '').slice(0, 11)
  if (cleaned.length <= 3) {
    return cleaned
  }
  if (cleaned.length <= 7) {
    return `${cleaned.slice(0, 3)} ${cleaned.slice(3)}`
  }
  return `${cleaned.slice(0, 3)} ${cleaned.slice(3, 7)} ${cleaned.slice(7)}`
}

export function validatePhoneNumber(value) {
  return /^1\d{10}$/.test(`${value || ''}`.replace(/\D/g, ''))
}

export function formatIdCard(value) {
  const cleaned = `${value || ''}`.replace(/[^0-9Xx]/g, '').slice(0, 18)
  if (cleaned.length <= 6) {
    return cleaned
  }
  if (cleaned.length <= 10) {
    return `${cleaned.slice(0, 6)} ${cleaned.slice(6)}`
  }
  if (cleaned.length <= 14) {
    return `${cleaned.slice(0, 6)} ${cleaned.slice(6, 10)} ${cleaned.slice(10)}`
  }
  return `${cleaned.slice(0, 6)} ${cleaned.slice(6, 10)} ${cleaned.slice(10, 14)} ${cleaned.slice(14)}`
}

export function deriveBirthDateFromIdCard(value) {
  const cleaned = `${value || ''}`.replace(/[^0-9Xx]/g, '')
  if (cleaned.length === 18) {
    return `${cleaned.slice(6, 10)}/${cleaned.slice(10, 12)}/${cleaned.slice(12, 14)}`
  }
  if (cleaned.length === 15) {
    return `19${cleaned.slice(6, 8)}/${cleaned.slice(8, 10)}/${cleaned.slice(10, 12)}`
  }
  return ''
}

export function formatBirthDateForBackend(value) {
  return value ? value.replace(/\//g, '-') : ''
}

export function formatDateTimeForInput(value) {
  if (!value) {
    return ''
  }

  const date = new Date(value)
  if (Number.isNaN(date.getTime())) {
    return ''
  }

  const year = date.getFullYear()
  const month = `${date.getMonth() + 1}`.padStart(2, '0')
  const day = `${date.getDate()}`.padStart(2, '0')
  const hours = `${date.getHours()}`.padStart(2, '0')
  const minutes = `${date.getMinutes()}`.padStart(2, '0')

  return `${year}-${month}-${day}T${hours}:${minutes}`
}

export function formatDateTimeForBackend(value) {
  if (!value) {
    return ''
  }

  return /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$/.test(value) ? `${value}:00` : value
}
