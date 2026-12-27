import { useState } from 'react'
import { request } from '../api'

import { displayDate } from '../dates'
type Entry = {
  id: number
  author: string | null
  recipient: string | null
  title: string | null
  day: string | null
  submitted: string | null
  responses: { question: string | null; value: string | null }[]
}

export function ReviewJournal() {
  const [rows, setRows] = useState<Entry[]>([])
  const [more, setMore] = useState(false)
  const [busy, setBusy] = useState(false)
  const [failed, setFailed] = useState(false)
  const [filters, setFilters] = useState({ author: '', recipient: '' })
  const [submitted, setSubmitted] = useState(filters)
  async function load(before?: number) {
    setBusy(true)
    setFailed(false)
    if (before === undefined) {
      setSubmitted(filters)
      setRows([])
      setMore(false)
    }
    try {
      const result = await request<{ items: Entry[]; more: boolean }>('feedback/journal', {
        ...(before === undefined ? filters : submitted),
        before,
      })
      setRows(old => (before === undefined ? result.items : [...old, ...result.items]))
      setMore(result.more)
    } catch {
      setFailed(true)
    } finally {
      setBusy(false)
    }
  }
  return (
    <details
      className="reviews summary"
      onToggle={e => {
        // React also delivers toggle events from the nested response panels.
        if (e.target === e.currentTarget && e.currentTarget.open && !busy) void load()
      }}
    >
      <summary>Кто кого оценил ▾</summary>
      <p>Только администраторы видят авторов и полные ответы сразу после отправки.</p>
      <form
        className="editor"
        onSubmit={e => {
          e.preventDefault()
          void load()
        }}
      >
        <label>
          Кто оценил
          <input
            type="search"
            placeholder="ФИО автора"
            disabled={busy}
            value={filters.author}
            onChange={e => setFilters({ ...filters, author: e.target.value })}
          />
        </label>
        <label>
          Кого оценили
          <input
            type="search"
            placeholder="ФИО сотрудника"
            disabled={busy}
            value={filters.recipient}
            onChange={e => setFilters({ ...filters, recipient: e.target.value })}
          />
        </label>
        <button className="primary" disabled={busy}>
          Показать ответы
        </button>
      </form>
      {rows.map(row => (
        <article key={row.id}>
          <strong>
            {row.author || 'Автор неизвестен'} → {row.recipient || 'Сотрудник неизвестен'}
          </strong>
          <small>
            {row.title} · Смена {row.day ? displayDate(row.day) : 'без даты'}
          </small>
          {row.submitted && <p>Отправлено {new Date(row.submitted).toLocaleString('ru-RU')}</p>}
          <details>
            <summary>Оценки и комментарии ▾</summary>
            {!row.responses.length && <p>Нет сохранённых ответов.</p>}
            {row.responses.map((item, i) => (
              <div key={i}>
                <p>{item.question || 'Вопрос ' + (i + 1)}</p>
                <strong>{item.value || '—'}</strong>
              </div>
            ))}
          </details>
        </article>
      ))}
      {busy ? (
        <p role="status">Загружаю…</p>
      ) : failed ? (
        <p role="alert">Ошибка загрузки. Повторите запрос.</p>
      ) : (
        !rows.length && <p>Нет ответов по запросу.</p>
      )}
      {more && (
        <button className="link" disabled={busy} onClick={() => void load(rows[rows.length - 1].id)}>
          Показать ещё
        </button>
      )}
    </details>
  )
}
