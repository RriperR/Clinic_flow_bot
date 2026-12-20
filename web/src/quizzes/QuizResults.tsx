import { useState } from 'react'
import { api, request, type Employee } from '../api'
import { useQuery } from '../hooks/useQuery'
import { groupResults, type Result } from './model'

type Props = {
  busy: boolean
  run: (action: () => Promise<void>) => Promise<void>
  setMessage: (message: string) => void
  refreshAttempts: () => Promise<void>
}

export function QuizResults({ busy, run, setMessage, refreshAttempts }: Props) {
  const [staff, setStaff] = useState<Employee[]>([])
  const { data: results, failed, reload } = useQuery<Result[]>('quizzes/results')
  return (
    <>
      <h2>Результаты сотрудников</h2>
      <button className="link" disabled={busy} onClick={reload}>
        Обновить результаты
      </button>
      {failed && <p role="alert">Не удалось загрузить результаты. Попробуйте обновить.</p>}
      {!results && !failed && <p role="status">Загружаю результаты…</p>}
      {results?.length === 0 && <p>Пока нет назначенных тестов.</p>}
      {groupResults(results ?? []).map(([id, group]) => {
        const assigned = new Set(group.map(row => row.worker))
        const remaining = staff.filter(s => !assigned.has(s.id))
        return (
          <article className="summary" key={id}>
            <strong>{group[0].title}</strong>
            <small>
              {' '}
              · Сдали {group.filter(r => r.score !== null).length} из {group.length}
            </small>
            {group.map(r => (
              <p key={r.id}>
                {r.name} · {r.score === null ? 'Не сдан' : r.score + ' из ' + r.total}
              </p>
            ))}
            <details
              onToggle={e => {
                if (e.currentTarget.open) void run(async () => setStaff(await api.staff()))
              }}
            >
              <summary>Назначить другим сотрудникам ▾</summary>
              {!remaining.length ? (
                <small>{busy ? 'Загрузка…' : 'Нет новых получателей'}</small>
              ) : (
                <form
                  onSubmit={event => {
                    event.preventDefault()
                    const form = event.currentTarget
                    const workers = new FormData(form).getAll('worker').map(Number)
                    if (!workers.length) {
                      setMessage('Выберите сотрудников')
                      return
                    }
                    void run(async () => {
                      await request('quizzes/' + id + '/assign', { workers })
                      form.closest('details')?.removeAttribute('open')
                      await refreshAttempts()
                      reload()
                      setMessage('Тест назначен')
                    })
                  }}
                >
                  <fieldset>
                    <legend>Ещё не получали этот тест</legend>
                    {remaining.map(s => (
                      <label key={s.id}>
                        <input type="checkbox" name="worker" value={s.id} />
                        {s.name}
                      </label>
                    ))}
                  </fieldset>
                  <button className="primary" disabled={busy}>
                    Назначить
                  </button>
                </form>
              )}
            </details>
          </article>
        )
      })}
    </>
  )
}
