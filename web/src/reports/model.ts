export const metrics = [
  ['shifts', 'Всего смен'],
  ['given', 'Отдано смен'],
  ['replacement', 'Выходов на замену'],
  ['manual', 'Выбрано вручную'],
] as const

export const periods = { today: 'Сегодня', week: 'Неделя', month: 'Месяц' } as const
export type Period = keyof typeof periods
export type Metric = (typeof metrics)[number][0]
export type Range = { start: string; end: string }
export type Details = {
  today: string
  starts: { week: string; month: string }
  rows: {
    id: number
    day: string
    type: string | null
    doctor: string | null
    doctor_id: number | null
    speciality: string | null
    room: string | null
    actual: string | null
    assistant_required?: boolean | null
    planned: string | null
    metrics: Metric[]
    team?: { assistant_required?: boolean | null; name: string | null; room: string | null }[]
    manual: boolean
  }[]
}

export function reportPath(worker?: number, range?: Range, doctor = false) {
  const params = new URLSearchParams(range)
  if (worker !== undefined) params.set('worker_id', String(worker))
  if (doctor) params.set('doctor', 'true')
  return 'staff/report?' + params
}

export function periodRows(data: Details, range?: Range) {
  const starts = { today: data.today, ...data.starts }
  const columns: Period[] = range ? ['today'] : ['today', 'week', 'month']
  return columns.map(period => {
    const start = range?.start ?? starts[period]
    const end = range?.end ?? data.today
    const rows = data.rows.filter(row => row.day >= start && row.day <= end)
    const byMetric: Record<Metric, Details['rows']> = { shifts: [], given: [], replacement: [], manual: [] }
    for (const row of rows) {
      for (const key of row.metrics) byMetric[key].push(row)
    }
    return { period, start, end, byMetric }
  })
}

export function doctorCounts(rows: Details['rows']) {
  const doctors = new Map<string, { name: string; n: number }>()
  for (const row of rows) {
    const name = row.doctor?.trim() || 'Врач не указан'
    const id = row.doctor_id === null ? 'legacy-' + name : String(row.doctor_id)
    doctors.set(id, {
      name: row.doctor_id === null ? name : name + ' · №' + id,
      n: (doctors.get(id)?.n ?? 0) + 1,
    })
  }
  return [...doctors].sort((a, b) => b[1].n - a[1].n)
}
