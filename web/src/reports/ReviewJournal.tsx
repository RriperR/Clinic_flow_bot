import { useSearchParams } from 'react-router-dom'
import { useQuery } from '../hooks/useQuery'
import { State } from '../components/Navigation'
import type { StaffRecord } from '../api'
import { useEffect, useState } from 'react'
import { request } from '../api'

import { displayDate } from '../dates'
type Entry = {
  id: number
  author_id: number | null
  recipient_id: number | null
  author: string | null
  recipient: string | null
  title: string | null
  day: string | null
  submitted: string | null
  responses: { question: string | null; value: string | null }[]
}

export function ReviewJournal() {
  const [params, setParams] = useSearchParams()
  const directory = useQuery<StaffRecord[]>('staff/directory?include_archived=true')
  return (
    <Journal
      directory={directory}
      key={params.toString()}
      params={params}
      apply={next => setParams(next, { replace: true })}
    />
  )
}
function Journal({
  directory,
  params,
  apply,
}: {
  directory: ReturnType<typeof useQuery<StaffRecord[]>>
  params: URLSearchParams
  apply: (params: URLSearchParams) => void
}) {
  const [rows, setRows] = useState<Entry[]>([])
  const [more, setMore] = useState(false)
  const [busy, setBusy] = useState(false)
  const [failed, setFailed] = useState(false)

  const { data, failed: directoryFailed, reload } = directory
  const people = data?.slice().sort((a, b) => (a.name ?? '').localeCompare(b.name ?? '', 'ru'))
  const author = params.get('author') || ''
  const recipient = params.get('recipient') || ''
  const start = params.get('start') || ''
  const end = params.get('end') || ''
  const [revision, retry] = useState(0)
  const [before, setBefore] = useState<number>()
  useEffect(() => {
    let current = true
    setBusy(true)
    setFailed(false)
    if (!before) {
      setRows([])
      setMore(false)
    }
    request<{ items: Entry[]; more: boolean }>('feedback/journal', {
      author_id: author ? Number(author) : undefined,
      recipient_id: recipient ? Number(recipient) : undefined,
      start: start || undefined,
      end: end || undefined,
      before,
    })
      .then(result => {
        if (!current) return
        setRows(old => (before ? [...old, ...result.items] : result.items))
        setMore(result.more)
      })
      .catch(() => {
        if (current) setFailed(true)
      })
      .finally(() => {
        if (current) setBusy(false)
      })
    return () => {
      current = false
    }
  }, [author, recipient, start, end, before, revision])
  return (
    <section className="reviews summary">
      <p>Только администраторы видят авторов и полные ответы сразу после отправки.</p>
      {directoryFailed && <State retry={reload}>Не удалось загрузить список сотрудников</State>}
      <form
        className="editor"
        onSubmit={e => {
          e.preventDefault()
          const form = new FormData(e.currentTarget)
          const next = new URLSearchParams()
          form.forEach((value, key) => {
            if (value) next.set(key, String(value))
          })
          if (next.toString() === params.toString()) {
            setBefore(undefined)
            retry(n => n + 1)
          } else apply(next)
        }}
      >
        {(['author', 'recipient'] as const).map(field => (
          <label key={field}>
            {field === 'author' ? 'Кто оценил' : 'Кого оценили'}
            <select
              name={field}
              disabled={busy || !people}
              key={String(!!people)}
              defaultValue={params.get(field) || ''}
            >
              <option value="">Все сотрудники</option>
              {people?.map(p => (
                <option key={p.id} value={String(p.id)}>
                  {p.name} · №{p.id}
                  {!p.active ? ' · архив' : ''}
                </option>
              ))}
            </select>
          </label>
        ))}
        <label>
          Дата смены с
          <input
            type="date"
            name="start"
            defaultValue={start}
            onChange={e => {
              const to = e.currentTarget.form?.elements.namedItem('end') as HTMLInputElement
              to.min = e.target.value
            }}
          />
        </label>
        <label>
          По включительно
          <input type="date" name="end" min={start} defaultValue={end} />
        </label>
        <button className="primary" disabled={busy || !people}>
          Показать ответы
        </button>
        <button
          type="button"
          className="link"
          onClick={e => {
            e.currentTarget.form?.reset()
            apply(new URLSearchParams())
          }}
        >
          Сбросить фильтры
        </button>
      </form>
      {rows.map(row => (
        <article key={row.id}>
          <strong>
            {row.author || 'Автор неизвестен'}
            {row.author_id && ' №' + row.author_id} → {row.recipient || 'Сотрудник неизвестен'}
            {row.recipient_id && ' №' + row.recipient_id}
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
        <State retry={() => retry(n => n + 1)}>Ошибка загрузки</State>
      ) : (
        !rows.length && <p>Нет ответов по запросу.</p>
      )}
      {more && (
        <button className="link" disabled={busy} onClick={() => setBefore(rows[rows.length - 1].id)}>
          Показать ещё
        </button>
      )}
    </section>
  )
}
