import { useState } from 'react'
import { Link } from 'react-router-dom'
import { useQuery } from '../hooks/useQuery'
import { QuizTabs } from './QuizTabs'
import { Back, State } from '../components/Navigation'
import { type Result } from './model'
import { Breakdown, type Quiz } from './QuizResults'

type Summary = Pick<Result, 'id' | 'score' | 'started' | 'title' | 'total'>
function status(t: Summary) {
  return t.score === null ? (t.started ? 'В процессе' : 'Не начат') : 'Сдан · ' + t.score + ' из ' + t.total
}

export function EmployeeTests({ worker }: { worker: number }) {
  const { data, failed, reload } = useQuery<Summary[]>('quizzes/worker/' + worker)
  if (failed) return <State retry={reload}>Не удалось загрузить тесты</State>
  if (!data) return <State>Загружаю тесты…</State>
  return (
    <>
      <h2>Назначенные тесты · {data.length}</h2>
      {!data.length && <State empty>Тестов пока нет</State>}
      {data.map(t => (
        <article className="summary" key={t.id}>
          <b>{t.title}</b>
          <p>{status(t)}</p>
        </article>
      ))}
    </>
  )
}

export function Results() {
  const { data, failed, reload } = useQuery<Quiz[]>('quizzes/results?grouped=true')
  const [selected, select] = useState<number>()
  const [quiz, setQuiz] = useState('')
  const [worker, setWorker] = useState('')
  const workers = new Map(data?.flatMap(q => q.results.map(t => [String(t.worker), t.name] as const)))
  const groups = data
    ?.filter(q => !quiz || String(q.id) === quiz)
    .map(q => ({ ...q, results: q.results.filter(t => !worker || String(t.worker) === worker) }))
    .filter(q => q.results.length)
  return (
    <div className="reports quizzes">
      <Back to="/home">Главная</Back>
      <h1>Результаты тестирования</h1>
      <QuizTabs />
      {!!workers.size && (
        <div className="editor">
          <label>
            Тест
            <select value={quiz} onChange={e => setQuiz(e.target.value)}>
              <option value="">Все тесты</option>
              {data
                ?.filter(q => q.results.length)
                .map(q => (
                  <option key={q.id} value={q.id}>
                    {q.title} · №{q.id}
                  </option>
                ))}
            </select>
          </label>
          <label>
            Сотрудник
            <select value={worker} onChange={e => setWorker(e.target.value)}>
              <option value="">Все сотрудники</option>
              {[...workers].map(([id, name]) => (
                <option key={id} value={id}>
                  {name} · №{id}
                </option>
              ))}
            </select>
          </label>
        </div>
      )}
      {failed ? (
        <State retry={reload}>Не удалось загрузить результаты</State>
      ) : !groups ? (
        <State>Загружаю результаты…</State>
      ) : !groups.length ? (
        <State empty>{worker || quiz ? 'Нет результатов по этим условиям' : 'Тесты ещё не назначали'}</State>
      ) : (
        groups.map(q => (
          <details key={q.id} className="summary">
            <summary>
              {q.title}
              {q.archived ? ' · Архив' : ''} · Сдали {q.results.filter(t => t.score !== null).length} из{' '}
              {q.results.length}
            </summary>
            {q.results.map(t => (
              <div key={t.id} className="quiz-row">
                <Link className="link" to={'/directory/' + t.worker + '/tests'}>
                  {t.name}
                </Link>
                {status(t)}
                {t.score !== null && !q.locked && (
                  <>
                    <button
                      className="link"
                      aria-expanded={selected === t.id}
                      onClick={() => select(selected === t.id ? undefined : t.id)}
                    >
                      {selected === t.id ? 'Скрыть ответы' : 'Разбор ответов'}
                    </button>
                    {selected === t.id && <Breakdown id={t.id} />}
                  </>
                )}
              </div>
            ))}
          </details>
        ))
      )}
    </div>
  )
}
