import { useEffect, useState } from 'react'
import { api, ApiError, request, type Employee } from '../api'

import { QuizAttempt } from '../quizzes/QuizAttempt'
import { QuizEditor } from '../quizzes/QuizEditor'
import { QuizResults } from '../quizzes/QuizResults'
import { type Attempt, type Template, mergeAttempts } from '../quizzes/model'

export function Quizzes({ manager, assign }: { manager: boolean; assign: boolean }) {
  const [mine, setMine] = useState<Attempt[]>([])
  const [resultsRevision, refreshResults] = useState(0)
  const [staff, setStaff] = useState<Employee[]>([])
  const [template, setTemplate] = useState<Template>()
  const [saving, setSaving] = useState<number>()
  const [unsaved, setUnsaved] = useState<number>()
  const [creating, setCreating] = useState(false)
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState('')
  async function run(action: () => Promise<void>, clearMessage = true) {
    setBusy(true)
    if (clearMessage) setMessage('')
    try {
      await action()
    } catch (e) {
      if (e instanceof ApiError && [404, 409].includes(e.status)) {
        setMessage('Состояние теста изменилось. Проверьте обновлённые данные.')
        refreshResults(n => n + 1)
        await load().catch(() => setMessage('Обновите страницу для загрузки тестов.'))
        return
      }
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
    if (manager && assign) {
      openEditor()
    } else {
      setCreating(false)
      void run(load, false)
    }
  }, [manager, assign])
  function save(a: Attempt, finish: boolean) {
    if (finish && !window.confirm('Сдать тест? Изменить ответы после сдачи нельзя.')) return
    setSaving(a.id)
    setMine(old => old.map(t => (t.id === a.id ? a : t)))
    void run(async () => {
      try {
        const result = await request<{ score: number | null }>('quizzes/' + a.id, {
          answers: a.answers,
          version: a.version,
          finish,
        })
        setMine(old =>
          old.map(t =>
            t.id === a.id ? { ...a, done: finish, score: result.score, version: a.version + 1 } : t,
          ),
        )
        setUnsaved(undefined)
        if (finish) setMessage('Тест сдан')
        if (finish || !a.version) refreshResults(n => n + 1)
      } catch (e) {
        if (e instanceof ApiError && [404, 409].includes(e.status)) {
          setUnsaved(undefined)
          throw e
        }
        setUnsaved(a.id)
      } finally {
        setSaving(undefined)
      }
    })
  }
  function closeEditor() {
    setCreating(false)
    if (assign) location.replace('#tests')
  }
  function openEditor(id?: number) {
    void run(async () => {
      const [people, source] = await Promise.all([
        api.staff(),
        id ? request<Template>('quizzes/' + id + '/template') : undefined,
      ])
      setStaff(people)
      setTemplate(source)
      setCreating(true)
      window.scrollTo(0, 0)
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
          disabled={busy || unsaved !== undefined}
          onClick={() => (creating ? closeEditor() : openEditor())}
        >
          {creating ? 'Отменить создание' : '+ Создать тест'}
        </button>
      )}
      {manager && creating && (
        <QuizEditor
          template={template}
          staff={staff}
          busy={busy}
          submit={data =>
            void run(async () => {
              await request('quizzes', data)
              closeEditor()
              if (!assign) await load()
              setMessage('Тест назначен')
            })
          }
        />
      )}
      {message && <p role="status">{message}</p>}
      {!creating && !assign && (
        <>
          <h2>Мои тесты</h2>
          {!busy && !mine.length && <p>Вам пока не назначили тесты</p>}
          {mine.map(a => (
            <QuizAttempt
              key={a.id}
              attempt={a}
              busy={busy || (unsaved !== undefined && unsaved !== a.id)}
              saving={saving === a.id}
              failed={unsaved === a.id}
              save={save}
            />
          ))}
          {manager && (
            <QuizResults
              copy={openEditor}
              key={resultsRevision}
              run={run}
              busy={busy || unsaved !== undefined}
              setMessage={setMessage}
              refreshAttempts={load}
            />
          )}
        </>
      )}
    </div>
  )
}
