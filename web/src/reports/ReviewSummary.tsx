import { useState } from 'react'
import { request } from '../api'

type Ratings = {
  period: string
  ratings: {
    title: string
    question: string
    month: number | null
    half: number | null
    total: number
    count: number
  }[]
  comments: { title: string; question: string; value: string }[]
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
            {!data.ratings.length && !data.comments.length && <p>Пока нет опубликованных ответов.</p>}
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
            {data.comments.length > 0 && <h3>Отзывы из последней сводки</h3>}
            {data.comments.map((r, i) => (
              <article key={i}>
                <strong>{r.question}</strong>
                <p>{r.value}</p>
              </article>
            ))}
          </>
        )
      )}
    </details>
  )
}
