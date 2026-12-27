import { useDraft } from '../components/Dialog'
import { Back, State } from '../components/Navigation'
import { displayDate } from '../dates'
import { ReviewLaunch } from '../components/ReviewLaunch'
import { useEffect, useState, useRef } from 'react'
import { ApiError, request } from '../api'

type Survey = {
  day: string
  id: number
  survey_id: number
  colleague: string
  title: string
  questions: { text: string; rating: boolean }[]
}

function Review({ survey, done, changed }: { survey: Survey; done: () => void; changed: () => void }) {
  const [answers, setAnswers] = useState(survey.questions.map(() => ''))
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const complete = answers.some(a => a.trim()) && survey.questions.every((q, i) => !q.rating || answers[i])
  async function submit() {
    setBusy(true)
    try {
      await request('feedback/' + survey.id, { survey_id: survey.survey_id, answers })
      done()
    } catch (e) {
      setError(
        e instanceof ApiError && e.status === 409
          ? 'Анкета уже закрыта. Обновите страницу.'
          : 'Не удалось отправить. Проверьте ответы и соединение.',
      )
    } finally {
      setBusy(false)
    }
  }
  return (
    <form
      className="summary feedback"
      onSubmit={e => {
        e.preventDefault()
        void submit()
      }}
    >
      <h2>{survey.colleague}</h2>
      <p>
        {displayDate(survey.day)} · {survey.title}
      </p>

      {survey.questions.every(q => !q.rating) && <p>Дайте хотя бы один ответ.</p>}
      {survey.questions.map((q, i) => {
        const update = (v: string) => {
          changed()
          setAnswers(old => old.map((a, j) => (i === j ? v : a)))
        }
        return (
          <fieldset key={i} disabled={busy}>
            <legend>
              {i + 1}. {q.text}
            </legend>
            {q.rating ? (
              <>
                <div className="rating">
                  {['1', '2', '3', '4', '5'].map(n => (
                    <button type="button" key={n} aria-pressed={answers[i] === n} onClick={() => update(n)}>
                      {n}
                    </button>
                  ))}
                </div>
                <div className="scale">
                  <small>Низкая оценка</small>
                  <small>Высокая оценка</small>
                </div>
              </>
            ) : (
              <textarea
                aria-label={q.text}
                placeholder="Необязательно"
                maxLength={4000}
                value={answers[i]}
                onChange={e => update(e.target.value)}
              />
            )}
          </fieldset>
        )
      })}
      {error && <p role="alert">{error}</p>}
      <button className="primary" disabled={busy || !complete}>
        Отправить оценку
      </button>
    </form>
  )
}

export function Feedback({ manager }: { manager: boolean }) {
  const dirty = useRef(new Set<number>())
  const draft = useDraft()
  const [rows, setRows] = useState<Survey[]>()
  const [sent, setSent] = useState(false)
  const [failed, setFailed] = useState(false)
  function load() {
    setFailed(false)
    request<Survey[]>('feedback')
      .then(setRows)
      .catch(() => setFailed(true))
  }
  useEffect(load, [])
  return (
    <div className="workflow">
      {draft.guard}
      <Back to="/home">Главная</Back>
      <h1>Оценить коллегу</h1>
      {manager && <ReviewLaunch refresh={load} />}
      {!failed && !!rows?.length && (
        <>
          <p>
            Администраторы видят автора и все ответы. Коллеге и старшей медсестре доступна сводка без имён.
          </p>
          <details>
            <summary>Когда появятся оценки?</summary>
            <p>
              Сводка обновляется 8-го числа. По каждому вопросу нужны ответы минимум трёх разных коллег. Не
              указывайте имена, даты или детали конкретной смены.
            </p>
          </details>
        </>
      )}
      {sent && <p role="status">Спасибо! Оценка сохранена.</p>}
      {failed ? (
        <State retry={load}>Не удалось загрузить анкеты</State>
      ) : !rows ? (
        <State>Загружаю анкеты…</State>
      ) : !rows.length ? (
        <State empty>Нет открытых анкет за сегодня и вчера.</State>
      ) : (
        rows.map(s => (
          <Review
            key={s.id}
            survey={s}
            changed={() => {
              dirty.current.add(s.id)
              draft.mark()
            }}
            done={() => {
              dirty.current.delete(s.id)
              if (!dirty.current.size) draft.clear()
              setRows(old => old?.filter(a => a.id !== s.id))
              setSent(true)
            }}
          />
        ))
      )}
    </div>
  )
}
