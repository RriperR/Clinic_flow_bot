import test from 'node:test'
import assert from 'node:assert/strict'
import { periodRows, doctorCounts, reportPath } from '../src/reports/model.ts'
import { displayDate } from '../src/dates.ts'

const range = { start: '2026-11-30', end: '2026-12-01' }
const data = {
  today: '2026-12-02',
  starts: { week: '2026-11-30', month: '2026-12-01' },
  rows: [
    { day: '2026-11-30', metrics: ['shifts', 'manual'] },
    { day: '2026-12-01', metrics: ['given'] },
    { day: '2026-12-02', metrics: ['shifts', 'replacement'] },
  ],
}
test('week spans two months and today is included in both', () => {
  const [today, week, month] = periodRows(data)
  assert.deepEqual(today.byMetric.shifts, [data.rows[2]])
  assert.deepEqual(week.byMetric.shifts, [data.rows[0], data.rows[2]])
  assert.deepEqual(month.byMetric.shifts, today.byMetric.shifts)
  assert.deepEqual(month.byMetric.given, [data.rows[1]])
  assert.equal(month.byMetric.manual.length, 0)
  assert.deepEqual(today.byMetric.replacement, today.byMetric.shifts)
})
test('custom dates are inclusive, preserve worker id and use calendar dates', () => {
  const columns = periodRows(data, range)
  assert.equal(columns.length, 1)
  assert.deepEqual(columns[0].byMetric.manual, [data.rows[0]])
  assert.deepEqual(columns[0].byMetric.given, [data.rows[1]])
  assert.equal(columns[0].byMetric.replacement.length, 0)
  assert.equal(reportPath(-303, range), 'staff/report?start=2026-11-30&end=2026-12-01&worker_id=-303')
  assert.equal(displayDate(range.end), '01.12.2026')
})
test('doctor grouping keeps namesakes and legacy rows separate', () => {
  const rows = [1, 2, null, 2].map(doctor_id => ({ doctor_id, doctor: 'Иванов' }))
  assert.deepEqual(
    doctorCounts(rows).map(([id, row]) => [id, row.n]),
    [
      ['2', 2],
      ['1', 1],
      ['legacy-Иванов', 1],
    ],
  )
})
