// API calendar dates have no timezone. Preserve the clinic day on every device.
export function displayDate(day: string) {
  return day.split('-').reverse().join('.')
}
