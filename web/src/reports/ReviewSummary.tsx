import { useState } from 'react'
import { request } from '../api'

type CommentBatch = {
  period: string
  comments: { title: string; question: string; value: string }[]
}

type Ratings = CommentBatch & {
  history: CommentBatch[]
  ratings: {
    title: string
    question: string
    month: number | null
    half: number | null
    total: number
    count: number
  }[]
}

function CommentHistory({ data }: { data: Ratings }) {
  const [period, setPeriod] = useState('')
  const batches = data.comments.length ? [data, ...data.history] : data.history
  const selected = batches.find(batch => batch.period === period) ?? batches[0]
  if (!selected) return null
  return (
    <>
      <h3>Комментарии коллег</h3>
      <label>
        Месяц сводки
        <select value={selected.period} onChange={e => setPeriod(e.target.value)}>
          {batches.map(batch => (
            <option key={batch.period}>{batch.period}</option>
          ))}
        </select>
      </label>
      {selected.comments.map((r, i) => (
        <article key={i}>
          <small>{r.title}</small>
          <strong>{r.question}</strong>
          <p>{r.value}</p>
        </article>
      ))}
    </>
  )
}

export function ReviewSummary({ worker }: { worker?: number }) {
  const [data, setData] = useState<Ratings>()
  const [failed, setFailed] = useState(false)
  const [busy, setBusy] = useState(false)
  async function load() {
    setFailed(false)
    setBusy(true)
    try {
      setData(
        await request<Ratings>('feedback/summary' + (worker === undefined ? '' : '?worker_id=' + worker)),
      )
    } catch {
      setFailed(true)
    } finally {
      setBusy(false)
    }
  }
  return (
    <details
      className="reviews"
      onToggle={e => {
        if (e.currentTarget.open) void load()
      }}
    >
      <summary>{worker === undefined ? 'Как меня оценивают коллеги' : 'Оценки коллег'} ▾</summary>
      <p>
        Сводка обновляется 8-го числа. По каждому вопросу копим ответы до тех пор, пока не ответят три разных
        коллеги. Все накопленные оценки учитываем вместе в том месяце, когда набралось три автора.
      </p>
      {failed ? (
        <button className="link" onClick={() => void load()}>
          Не удалось загрузить · Повторить
        </button>
      ) : busy ? (
        <p>Загружаю…</p>
      ) : (
        data && (
          <>
            {!data.ratings.length && !data.comments.length && !data.history.length && (
              <p>Пока нет опубликованных ответов.</p>
            )}
            {data.ratings.map((r, i) => (
              <article key={i}>
                <small>{r.title}</small>
                <strong>{r.question}</strong>
                <p>
                  {data.period} · {r.month ?? '—'}　6 месяцев · {r.half ?? '—'}
                </p>
                <p>
                  За всё время · {r.total} из 5 ({r.count} оценок)
                </p>
              </article>
            ))}
            <CommentHistory data={data} />
          </>
        )
      )}
    </details>
  )
}
