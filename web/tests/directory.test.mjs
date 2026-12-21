import test from 'node:test'
import assert from 'node:assert/strict'
import { matchesEmployee, missingPhone, phoneKey } from '../src/directory.ts'

test('only active cards with an empty phone need a number', () => {
  assert.ok(missingPhone({ active: true, phone: null }))
  assert.ok(missingPhone({ active: true, phone: ' ' }))
  assert.ok(!missingPhone({ active: false, phone: null }))
  assert.ok(!missingPhone({ active: true, phone: '79000000123' }))
})

test('directory search and change confirmation ignore phone formatting', () => {
  const row = { name: 'Тестовый Врач', phone: '8 (900) 000-01-23' }
  assert.equal(phoneKey(row.phone), phoneKey('+79000000123'))
  assert.ok(matchesEmployee(row, ' ВРАЧ '))
  assert.ok(matchesEmployee(row, '9000000123'))
  assert.ok(matchesEmployee(row, '01-23'))
  assert.ok(!matchesEmployee(row, 'другой'))
})
