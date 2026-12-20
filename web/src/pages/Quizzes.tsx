import { useEffect, useState } from 'react'
import { api, ApiError, request, type Employee } from '../api'

import { QuizAttempt } from '../quizzes/QuizAttempt'
import { QuizEditor } from '../quizzes/QuizEditor'
import { QuizResults } from '../quizzes/QuizResults'
import { type Attempt, mergeAttempts } from '../quizzes/model'

export function Quizzes({ manager }: { manager: boolean }) {
  const [mine, setMine] = useState<Attempt[]>([])
  const [resultsRevision, refreshResults] = useState(0)
  const [staff, setStaff] = useState<Employee[]>([])
  const [creating, setCreating] = useState(false)
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState('')
  async function run(action: () => Promise<void>) {
    setBusy(true)
    setMessage('')
    try {
      await action()
    } catch (e) {
      setMessage(
        e instanceof ApiError && e.status === 422
          ? 'Проверьте вопросы, варианты ответов и выбор сотрудников.'
          : 'Обновите страницу и проверьте состояние теста.',
      )
    } finally {
      setBusy(false)
    }
  }
  async function load() {
    const attempts = await request<Attempt[]>('quizzes')
    setMine(previous => mergeAttempts(previous, attempts))
  }
  useEffect(() => {
    if (!manager) setCreating(false)
    void run(load)
  }, [manager])
  function save(a: Attempt, finish: boolean) {
    if (finish && !window.confirm('Сдать тест? Изменить ответы после сдачи нельзя.')) return
    void run(async () => {
      const result = await request<{ score: number | null }>('quizzes/' + a.id, {
        answers: a.answers,
        version: a.version,
        finish,
      })
      setMine(old =>
        old.map(t =>
          t.id === a.id ? { ...t, done: finish, score: result.score, version: a.version + 1 } : t,
        ),
      )
      setMessage(finish ? 'Тест сдан' : 'Черновик сохранён')
      if (finish) refreshResults(n => n + 1)
    })
  }
  return (
    <div className="reports quizzes">
      <a className="link" href="#knowledge">
        ← База знаний
      </a>
      <h1>Тестирование</h1>
      {manager && (
        <button
          className="choice"
          disabled={busy}
          onClick={() =>
            void run(async () => {
              if (!creating) setStaff(await api.staff())
              setCreating(!creating)
            })
          }
        >
          {creating ? 'Отменить создание' : '+ Создать тест'}
        </button>
      )}
      {manager && creating && (
        <QuizEditor
          staff={staff}
          busy={busy}
          submit={data =>
            void run(async () => {
              await request('quizzes', data)
              setCreating(false)
              await load()
              setMessage('Тест назначен')
            })
          }
        />
      )}
      {message && <p role="status">{message}</p>}
      {!creating && (
        <>
          <h2>Мои тесты</h2>
          {!busy && !mine.length && <p>Вам пока не назначили тесты</p>}
          {mine.map(a => (
            <QuizAttempt
              key={a.id}
              attempt={a}
              busy={busy}
              save={save}
              onChange={next => setMine(old => old.map(item => (item.id === next.id ? next : item)))}
            />
          ))}
          {manager && (
            <QuizResults
              key={resultsRevision}
              run={run}
              busy={busy}
              setMessage={setMessage}
              refreshAttempts={load}
            />
          )}
        </>
      )}
    </div>
  )
}
