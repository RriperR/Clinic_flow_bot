import { Navigate, useNavigate, useParams } from 'react-router-dom'
import { Back, State, useOpen } from '../components/Navigation'
import { useDialog, useDraft } from '../components/Dialog'
import { useEffect, useState } from 'react'
import { ApiError, request } from '../api'

import { QuizAttempt } from '../quizzes/QuizAttempt'
import { QuizEditor } from '../quizzes/QuizEditor'
import { QuizResults } from '../quizzes/QuizResults'
import { type Attempt, type Template, mergeAttempts } from '../quizzes/model'

export function Quizzes({ manager, assign }: { manager: boolean; assign: boolean }) {
  const [mine, setMine] = useState<Attempt[]>([])
  const [resultsRevision, refreshResults] = useState(0)
  const [template, setTemplate] = useState<Template>()
  const [saving, setSaving] = useState<number>()
  const [unsaved, setUnsaved] = useState<number>()
  const { testId, copyId } = useParams()
  const draft = useDraft()
  const { confirm } = useDialog()
  const open = useOpen()
  const navigate = useNavigate()
  const base = assign ? '/assign-test' : '/tests'
  const creating = testId === 'new'
  const selected = testId && !creating ? mine.find(a => String(a.id) === testId) : undefined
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
          ? 'Проверьте введённые данные.'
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
    let current = true
    setTemplate(undefined)
    if (creating && manager && copyId && /^\d+$/.test(copyId)) {
      void run(async () => {
        const data = await request<Template>('quizzes/' + copyId + '/template')
        if (current) setTemplate(data)
      })
    } else if (!creating && !assign) void run(load, false)
    return () => {
      current = false
    }
  }, [manager, assign, creating, copyId])
  useEffect(() => {
    if (unsaved !== undefined && String(unsaved) !== testId) {
      setUnsaved(undefined)
      setMine([])
      void run(load)
    }
  }, [testId, unsaved])
  async function save(a: Attempt, finish: boolean) {
    if (finish && !(await confirm('Сдать тест? Изменить ответы после сдачи нельзя.'))) return
    draft.mark()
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
        draft.clear()
        setUnsaved(undefined)
        if (finish) setMessage('Тест сдан')
        if (finish || !a.version) refreshResults(n => n + 1)
      } catch (e) {
        if (e instanceof ApiError && [404, 409].includes(e.status)) {
          draft.clear()
          setUnsaved(undefined)
          throw e
        }
        draft.mark()
        setUnsaved(a.id)
      } finally {
        setSaving(undefined)
      }
    })
  }
  function openEditor(id?: number) {
    setMessage('')
    void open(base + '/new' + (id ? '/' + id : ''))
  }
  if (
    (creating && !manager) ||
    (copyId && (!creating || !/^\d+$/.test(copyId))) ||
    (testId && !creating && (assign || !/^\d+$/.test(testId)))
  )
    return <Navigate to={base} replace />
  return (
    <div className="reports quizzes">
      {draft.guard}
      {testId ? (
        <Back to={base}>{creating ? 'Отменить создание' : 'Мои тесты'}</Back>
      ) : assign ? (
        <Back to="/tests">Все тесты</Back>
      ) : (
        <Back to="/knowledge">База знаний</Back>
      )}
      <h1>{creating ? 'Создание теста' : assign ? 'Назначить тест' : 'Тестирование'}</h1>
      {manager && !testId && (
        <button className="choice" disabled={busy || unsaved !== undefined} onClick={() => openEditor()}>
          + Создать тест
        </button>
      )}
      {creating && copyId && !template && !message && <State>Загружаю вопросы…</State>}
      {manager && creating && (!copyId || template) && (
        <QuizEditor
          key={copyId ?? 'new'}
          dirty={draft.mark}
          template={copyId ? template : undefined}
          busy={busy}
          submit={data =>
            void run(async () => {
              await request('quizzes', data)
              draft.clear()
              void navigate(base, { replace: true })
              setMessage('Тест сохранён. Его можно назначить позже.')
            })
          }
        />
      )}
      {message && <p role="status">{message}</p>}
      {manager && !testId && (
        <QuizResults
          assignmentOnly={assign}
          copy={openEditor}
          key={resultsRevision}
          run={run}
          busy={busy || unsaved !== undefined}
          setMessage={setMessage}
          refreshAttempts={load}
        />
      )}
      {!creating && !assign && (
        <>
          {!testId && <h2>Мои тесты</h2>}
          {!busy && !message && testId && !selected && <State empty>Тест не найден</State>}
          {!busy && !testId && !mine.length && <State empty>Вам пока не назначили тесты</State>}
          {!testId &&
            mine.map(a => (
              <button key={a.id} className="choice" onClick={() => open('/tests/' + a.id)}>
                {a.title}
                <small>
                  {a.done
                    ? 'Сдан · ' + a.score + ' из ' + a.questions.length
                    : a.version
                      ? 'Продолжить'
                      : 'Пройти тест'}
                </small>
              </button>
            ))}
          {selected && (
            <QuizAttempt
              key={selected.id}
              attempt={selected}
              busy={busy || (unsaved !== undefined && unsaved !== selected.id)}
              saving={saving === selected.id}
              failed={unsaved === selected.id}
              save={save}
            />
          )}
        </>
      )}
    </div>
  )
}
