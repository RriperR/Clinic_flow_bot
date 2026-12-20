import { useState } from 'react'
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
export function ShiftReport({ worker }: { worker?: number }) {
  const [range, setRange] = useState<Range>()
  const [metric, setMetric] = useState<Metric>('shifts')
  const [period, setPeriod] = useState<Period>('week')
  const { data, failed, reload } = useQuery<Details>(reportPath(worker, range))
  if (!data)
    return failed ? (
      <button className="link" onClick={reload}>
        Ошибка загрузки · Повторить
      </button>
    ) : (
      <p role="status">Загружаю отчёт…</p>
    )
  const columns = periodRows(data, range)
  const selected = columns.find(c => c.period === period) ?? columns[0]
  const { start, end } = selected
  const rows = selected.byMetric[metric]
  const doctors = metric === 'shifts' ? doctorCounts(rows) : []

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
          {metrics.map(([key, title]) => (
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
      <small>Нажмите на число, чтобы увидеть смены.</small>
      <div className="report-actions">
        <button aria-label="Обновить отчёт" onClick={reload}>
          ↻
        </button>
        {range && <button onClick={() => setRange(undefined)}>Сбросить даты</button>}
      </div>
      <details key={period}>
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
              max={data.today}
              defaultValue={start}
              onChange={event => {
                const to = event.currentTarget.form?.elements.namedItem('end') as HTMLInputElement
                to.min = event.target.value
              }}
            />
          </label>
          <label>
            По
            <input type="date" name="end" required min={start} max={data.today} defaultValue={end} />
          </label>
          <button className="primary">Показать</button>
        </form>
      </details>
      <h3>{metrics.find(([key]) => key === metric)?.[1]}</h3>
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
            {displayDate(row.day)} ·{' '}
            {row.type === 'morning' ? 'Утро' : row.type === 'evening' ? 'Вечер' : row.type || 'Смена'}
          </strong>
          <p>
            {row.doctor || 'Врач не указан'}
            {row.speciality && ' · ' + row.speciality}
            {row.room && ' · каб. ' + row.room}
          </p>
          <small>По графику · {row.planned || 'Не назначен'}</small>
          <small>По записи · {row.actual || 'Имя не указано'}</small>
          {row.manual && <small>Ручной выбор</small>}
        </article>
      ))}
    </section>
  )
}
