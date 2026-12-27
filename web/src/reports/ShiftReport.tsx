import { shiftLabel } from '../shifts'
import { useRef, useState } from 'react'
import { useQuery } from '../hooks/useQuery'
import { displayDate } from '../dates'
import {
  metrics,
  periods,
  doctorCounts,
  periodRows,
  reportPath,
  type Range,
  type Details,
  type Metric,
  type Period,
} from './model'
import type { Position } from '../api'

export function EmployeeShifts({ roles, worker }: { roles: Position[]; worker?: number }) {
  const [doctor, setDoctor] = useState(roles.includes('doctor'))
  const both = roles.includes('doctor') && roles.some(role => role !== 'doctor')
  return (
    <>
      {both && (
        <div className="staff-tabs">
          <button aria-pressed={doctor} onClick={() => setDoctor(true)}>
            Как врач
          </button>
          <button aria-pressed={!doctor} onClick={() => setDoctor(false)}>
            Как ассистент
          </button>
        </div>
      )}
      {doctor && <p>Учитываем все смены по графику, даже если ассистент не нужен или никто не записался.</p>}
      <ShiftReport key={String(doctor)} worker={worker} doctor={doctor} />
    </>
  )
}

function Dates({
  start,
  end,
  today,
  setRange,
}: Range & { today?: string; setRange: (value: Range) => void }) {
  return (
    <details key={start + end}>
      <summary>Выбрать даты ▾</summary>
      <form
        onSubmit={event => {
          event.preventDefault()
          const form = new FormData(event.currentTarget)
          setRange({ start: String(form.get('start')), end: String(form.get('end')) })
        }}
      >
        <label>
          С
          <input
            type="date"
            name="start"
            required
            max={today}
            defaultValue={start}
            onChange={event => {
              const to = event.currentTarget.form?.elements.namedItem('end') as HTMLInputElement
              to.min = event.target.value
            }}
          />
        </label>
        <label>
          По
          <input type="date" name="end" required min={start} max={today} defaultValue={end} />
        </label>
        <button className="primary">Показать</button>
      </form>
    </details>
  )
}
function ShiftReport({ worker, doctor }: { worker?: number; doctor: boolean }) {
  const detail = useRef<HTMLHeadingElement>(null)
  const [range, setRange] = useState<Range>()
  const [metric, setMetric] = useState<Metric>('shifts')
  const [period, setPeriod] = useState<Period>('week')
  const { data, failed, reload } = useQuery<Details>(reportPath(worker, range, doctor))
  if (!data)
    return failed ? (
      <section className="summary shift-report">
        {range && (
          <>
            <p>
              {displayDate(range.start)} — {displayDate(range.end)}
            </p>
            <Dates {...range} setRange={setRange} />
            <button className="link" onClick={() => setRange(undefined)}>
              Сбросить даты
            </button>
          </>
        )}
        <button className="link" onClick={reload}>
          Ошибка загрузки · Повторить
        </button>
      </section>
    ) : (
      <p role="status">Загружаю отчёт…</p>
    )
  const columns = periodRows(data, range)
  const selected = columns.find(c => c.period === period) ?? columns[0]
  const { start, end } = selected
  const rows = selected.byMetric[metric]
  const visibleMetrics = doctor ? [['shifts', 'По графику'] as const] : metrics
  const doctors = !doctor && metric === 'shifts' ? doctorCounts(rows) : []

  return (
    <section className="summary shift-report">
      {range && (
        <p>
          {displayDate(start)} — {displayDate(end)}
        </p>
      )}
      <table>
        <thead>
          <tr>
            <th>Смены</th>
            {columns.map(({ period: col }) => (
              <th key={col} scope="col">
                {range ? 'Итого' : periods[col]}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {visibleMetrics.map(([key, title]) => (
            <tr key={key}>
              <th>{title}</th>
              {columns.map(({ period: col, byMetric }) => (
                <td key={col}>
                  <button
                    aria-pressed={metric === key && selected.period === col}
                    aria-label={title + ' · ' + (range ? 'период' : periods[col])}
                    onClick={() => {
                      setMetric(key)
                      if (!range) setPeriod(col)
                    }}
                  >
                    {byMetric[key].length}
                  </button>
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
      <button className="link report-jump" onClick={() => detail.current?.scrollIntoView({ block: 'start' })}>
        К деталям · {visibleMetrics.find(([key]) => key === metric)?.[1]} ·{' '}
        {range ? 'Период' : periods[selected.period]} · {rows.length} ↓
      </button>
      <div className="report-actions">
        <button aria-label="Обновить отчёт" onClick={reload}>
          ↻
        </button>
        {range && <button onClick={() => setRange(undefined)}>Сбросить даты</button>}
      </div>
      <Dates start={start} end={end} today={data.today} setRange={setRange} />{' '}
      <h3 ref={detail}>{visibleMetrics.find(([key]) => key === metric)?.[1]}</h3>
      <p>
        {displayDate(start)}
        {end !== start && ' — ' + displayDate(end)}
      </p>
      {metric === 'shifts' && doctors.length > 0 && (
        <details>
          <summary>Смены по врачам ▾</summary>
          {doctors.map(([id, { name, n }]) => (
            <p key={id}>
              {name} · {n}
            </p>
          ))}
        </details>
      )}
      {!rows.length && <p>За этот период таких смен нет.</p>}
      {rows.map(row => (
        <article key={row.id}>
          <strong>
            {displayDate(row.day)} · {shiftLabel(row.type)}
          </strong>
          {row.team ? (
            row.team.map((member, i) => (
              <p key={i}>
                {member.name ||
                  (member.assistant_required === false ? 'Ассистент не требуется' : 'Нет записи ассистента')}
                {member.room && ' · каб. ' + member.room}
              </p>
            ))
          ) : (
            <>
              <p>
                {row.doctor || 'Врач не указан'}
                {row.speciality && ' · ' + row.speciality}
                {row.room && ' · каб. ' + row.room}
              </p>
              <small>
                По графику ·{' '}
                {row.assistant_required === false ? 'Ассистент не требуется' : row.planned || 'Не назначен'}
              </small>
              <small>По записи · {row.actual || 'Имя не указано'}</small>
              {row.manual && <small>Ручной выбор</small>}
            </>
          )}
        </article>
      ))}
    </section>
  )
}
