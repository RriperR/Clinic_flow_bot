import { Navigate, useLocation, useNavigate, useParams } from 'react-router-dom'
import { Back, State, useOpen } from '../components/Navigation'
import { useDialog, useDraft } from '../components/Dialog'
import { useEffect, useState } from 'react'
import { ApiError, request } from '../api'

import { QuizTabs } from '../quizzes/QuizTabs'
import { clearDraft } from '../quizzes/draft'
import { QuizAttempt } from '../quizzes/QuizAttempt'
import { QuizEditor } from '../quizzes/QuizEditor'
import { QuizResults } from '../quizzes/QuizResults'
import { type Attempt, type Template, mergeAttempts } from '../quizzes/model'

export function Quizzes({
  manager,
  assign,
  worker,
  library = false,
}: {
  manager: boolean
  assign: boolean
  worker: number
  library?: boolean
}) {
  const [listStatus, setListStatus] = useState<'loading' | 'ready' | 'failed'>('loading')
  const [mine, setMine] = useState<Attempt[]>([])
  const [resultsRevision, refreshResults] = useState(0)
  const [template, setTemplate] = useState<Template>()
  const [saving, setSaving] = useState<number>()
  const [unsaved, setUnsaved] = useState<number>()
  const { testId, copyId } = useParams()
  const fromHome = useLocation().state?.parent === '/home'
  const draft = useDraft()
  const { confirm } = useDialog()
  const open = useOpen()
  const navigate = useNavigate()
  const base = assign ? '/assign-test' : library ? '/test-library' : '/tests'
  const editing = library && testId === 'edit'
  const creating = testId === 'new' || editing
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
    setListStatus('loading')
    try {
      const attempts = await request<Attempt[]>('quizzes')
      setMine(previous => mergeAttempts(previous, attempts))
      setListStatus('ready')
    } catch {
      setListStatus('failed')
    }
  }
  useEffect(() => {
    let current = true
    setTemplate(undefined)
    if (creating && manager && copyId && /^\d+$/.test(copyId)) {
      void run(async () => {
        const data = await request<Template>(
          'quizzes/' + copyId + '/template' + (editing ? '?editing=true' : ''),
        )
        if (current) setTemplate(data)
      })
    } else if (!creating && !assign && !library) void run(load, false)
    return () => {
      current = false
    }
  }, [manager, assign, library, editing, creating, copyId])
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
    (editing && !copyId) ||
    (creating && !manager) ||
    (copyId && (!creating || !/^\d+$/.test(copyId))) ||
    (testId && !creating && (assign || library || !/^\d+$/.test(testId)))
  )
    return <Navigate to={base} replace />
  return (
    <div className="reports quizzes">
      {draft.guard}
      {fromHome && !creating ? (
        <Back to="/home">Главная</Back>
      ) : testId ? (
        <Back to={base}>
          {editing ? 'Отменить редактирование' : creating ? 'Отменить создание' : 'Мои тесты'}
        </Back>
      ) : assign ? (
        <Back to="/tests">Все тесты</Back>
      ) : (
        <Back to="/knowledge">База знаний</Back>
      )}
      <h1>{editing ? 'Изменить тест' : creating ? 'Создание теста' : 'Тестирование'}</h1>
      {manager && !testId && <QuizTabs />}
      {(library || assign) && !testId && (
        <button className="choice" disabled={busy || unsaved !== undefined} onClick={() => openEditor()}>
          + Создать тест
        </button>
      )}
      {creating && copyId && !template && !message && <State>Загружаю вопросы…</State>}
      {manager && creating && (!copyId || template) && (
        <QuizEditor
          worker={worker}
          editing={editing}
          key={copyId ?? 'new'}
          dirty={draft.mark}
          template={copyId ? template : undefined}
          busy={busy}
          submit={data =>
            void run(async () => {
              if (editing)
                await request('quizzes/' + copyId + '/edit', { ...data, version: template?.version })
              else await request('quizzes', data)
              if (!copyId) clearDraft()
              draft.clear()
              void navigate(base, { replace: true })
              setMessage('Тест сохранён. Его можно назначить позже.')
            })
          }
        />
      )}
      {message && <p role="status">{message}</p>}
      {(library || assign) && !testId && (
        <QuizResults
          assignmentOnly={assign}
          copy={openEditor}
          key={resultsRevision}
          run={run}
          busy={busy || unsaved !== undefined}
          setMessage={setMessage}
        />
      )}
      {!creating && !assign && !library && (
        <>
          {!testId && <h2>Мои тесты</h2>}
          {listStatus === 'failed' && <State retry={load}>Не удалось загрузить тесты</State>}
          {listStatus === 'loading' && <State>Загружаю тесты…</State>}
          {listStatus === 'ready' && !busy && !message && testId && !selected && (
            <State empty>Тест не найден</State>
          )}
          {listStatus === 'ready' && !busy && !testId && !mine.length && (
            <State empty>Вам пока не назначили тесты</State>
          )}
          {listStatus === 'ready' &&
            !testId &&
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
          {listStatus === 'ready' && selected && (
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
