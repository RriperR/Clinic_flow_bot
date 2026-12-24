import { useState } from 'react'
import { api, request, type Employee } from '../api'
import { useQuery } from '../hooks/useQuery'
import { type Result } from './model'
import { Recipients } from './Recipients'

type Props = {
  busy: boolean
  run: (action: () => Promise<void>) => Promise<void>
  setMessage: (message: string) => void
  refreshAttempts: () => Promise<void>
  copy: (id: number) => void
}
type Quiz = { id: number; title: string; archived: boolean; locked: boolean; results: Result[] }
type Review = { text: string; chosen: string[]; correct: string[]; ok: boolean }

function Breakdown({ id }: { id: number }) {
  const { data, failed, reload } = useQuery<Review[]>('quizzes/results/' + id)
  if (failed)
    return (
      <button className="link" onClick={reload}>
        Не удалось загрузить. Повторить
      </button>
    )
  if (!data) return <small>Загружаю ответы…</small>
  return (
    <ol>
      {data.map((item, i) => (
        <li key={i}>
          <strong>{item.text}</strong>
          <p>
            {item.ok ? 'Верно' : 'Ошибка'} · {item.chosen.join(', ')}
          </p>
          {!item.ok && <p>Правильный ответ · {item.correct.join(', ')}</p>}
        </li>
      ))}
    </ol>
  )
}

export function QuizResults({ busy, run, setMessage, refreshAttempts, copy }: Props) {
  const [staff, setStaff] = useState<Employee[]>([])
  const [archive, setArchive] = useState(false)
  const [selected, select] = useState<number>()
  const { data, failed, reload } = useQuery<Quiz[]>('quizzes/results?grouped=true')
  const visible = data?.filter(q => q.archived === archive)

  function update(path: string, body: object, message: string) {
    void run(async () => {
      await request('quizzes/' + path, body)
      reload()
      await refreshAttempts()
      setMessage(message)
    })
  }
  return (
    <>
      <h2>Тесты и результаты</h2>
      <div className="quiz-actions">
        <button className="link" disabled={busy} onClick={() => setArchive(!archive)}>
          {archive ? '← К активным тестам' : 'Архив тестов'}
        </button>
        <button className="link" disabled={busy} onClick={reload}>
          Обновить
        </button>
      </div>
      {failed && <p role="alert">Не удалось загрузить результаты. Попробуйте обновить.</p>}
      {!data && !failed && <p role="status">Загружаю результаты…</p>}
      {visible?.length === 0 && <p>{archive ? 'Архив пуст.' : 'Активных тестов нет.'}</p>}
      {visible?.map(({ id, title, results, locked }) => {
        const assigned = new Set(results.map(row => row.worker))
        const remaining = staff.filter(s => !assigned.has(s.id))
        return (
          <article className="summary quiz-results" key={id}>
            <strong>{title}</strong>
            <small>
              №{id} · Сдали {results.filter(r => r.score !== null).length} из {results.length}
            </small>
            <div className="quiz-actions">
              <button className="link" disabled={busy || locked} onClick={() => copy(id)}>
                Создать копию
              </button>
              <button
                className="link"
                disabled={busy}
                onClick={() => {
                  if (archive || confirm('Убрать тест в архив? Ранее назначенные тесты останутся доступны.'))
                    update(
                      id + '/archive?archived=' + !archive,
                      {},
                      archive ? 'Тест восстановлен' : 'Тест в архиве',
                    )
                }}
              >
                {archive ? 'Восстановить' : 'В архив'}
              </button>
            </div>
            {locked && <small>Копирование и разбор ответов доступны после сдачи вашего теста.</small>}
            {results.map(r => (
              <div className="quiz-row" key={r.id}>
                {r.name} ·{' '}
                {r.score === null ? (r.started ? 'В процессе' : 'Не начат') : r.score + ' из ' + r.total}
                {!r.started && (
                  <button
                    className="link"
                    disabled={busy}
                    onClick={() => {
                      if (confirm('Отменить назначение для сотрудника «' + r.name + '»?'))
                        update('attempts/' + r.id + '/cancel', {}, 'Назначение отменено')
                    }}
                  >
                    Отменить назначение
                  </button>
                )}
                {r.score !== null && !locked && (
                  <button
                    className="link"
                    aria-expanded={selected === r.id}
                    onClick={() => select(selected === r.id ? undefined : r.id)}
                  >
                    {selected === r.id ? 'Скрыть ответы' : 'Разбор ответов'}
                  </button>
                )}
                {selected === r.id && !locked && r.score !== null && <Breakdown id={r.id} />}
              </div>
            ))}
            {!archive && (
              <details
                onToggle={e => {
                  if (e.currentTarget.open) void run(async () => setStaff(await api.staff()))
                }}
              >
                <summary>Назначить сотрудникам ▾</summary>
                {!remaining.length ? (
                  <small>{busy ? 'Загрузка…' : 'Нет новых получателей'}</small>
                ) : (
                  <form
                    onSubmit={event => {
                      event.preventDefault()
                      const workers = new FormData(event.currentTarget).getAll('worker').map(Number)
                      if (workers.length) update(id + '/assign', { workers }, 'Тест назначен')
                    }}
                  >
                    <Recipients staff={remaining} busy={busy} label="Назначить" />
                  </form>
                )}
              </details>
            )}
          </article>
        )
      })}
    </>
  )
}
