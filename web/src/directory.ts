import type { StaffRecord } from './api'

export function phoneKey(phone: string | null) {
  const value = (phone ?? '').replace(/[\s()-]/g, '')
  if (/^\d{10}$/.test(value)) return '7' + value
  return value.replace(/^(?:8|\+7)(?=\d{10}$)/, '7')
}

export function missingPhone(row: StaffRecord) {
  return row.active && !row.phone?.trim()
}

export function matchesEmployee(row: StaffRecord, query: string) {
  const text = query.trim().toLowerCase()
  if (!text || row.name?.toLowerCase().includes(text)) return true
  const digits = phoneKey(text)
  return /^\d+$/.test(digits) && phoneKey(row.phone).includes(digits)
}
