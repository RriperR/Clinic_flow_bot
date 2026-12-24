type Slot = string | null | undefined

export function shiftLabel(slot: Slot) {
  if (slot === 'morning') return 'Утро'
  if (slot === 'evening') return 'Вечер'
  return slot || 'Смена'
}

export function activeShiftTitle(slot: Slot) {
  if (slot === 'morning') return 'Утренняя смена'
  if (slot === 'evening') return 'Вечерняя смена'
  return 'Текущая смена'
}

export function roomLabel(room: string | null) {
  return room ? 'Кабинет ' + room : 'Кабинет уточняется'
}
