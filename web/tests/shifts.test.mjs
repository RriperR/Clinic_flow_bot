import test from 'node:test'
import assert from 'node:assert/strict'
import { activeShiftTitle, roomLabel, shiftLabel } from '../src/shifts.ts'

test('known slots keep their labels and future slots are never treated as evening', () => {
  assert.equal(shiftLabel('morning'), 'Утро')
  assert.equal(shiftLabel('evening'), 'Вечер')
  assert.equal(shiftLabel('Дневная'), 'Дневная')
  assert.equal(shiftLabel(undefined), 'Смена')
  assert.equal(activeShiftTitle('evening'), 'Вечерняя смена')
  assert.equal(activeShiftTitle('night'), 'Текущая смена')
  assert.equal(activeShiftTitle(null), 'Текущая смена')
})

test('room label is shared by the next shift and the schedule', () => {
  assert.equal(roomLabel('3'), 'Кабинет 3')
  assert.equal(roomLabel(null), 'Кабинет уточняется')
})
