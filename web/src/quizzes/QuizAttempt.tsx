import { type Attempt, changeAnswer, selectedOptions } from './model'

type Props = {
  attempt: Attempt
  busy: boolean
  onChange: (attempt: Attempt) => void
  save: (attempt: Attempt, finish: boolean) => void
}

export function QuizAttempt({ attempt: a, busy, onChange, save }: Props) {
  return (
    <article className="summary">
      <strong>{a.title}</strong>
      {a.done ? (
        <p>
          Сдан · {a.score} из {a.questions.length} баллов
        </p>
      ) : (
        <>
          <p>
            Одна попытка. Балл за вопрос начисляется за все верные варианты без лишних. Перед выходом
            сохраните черновик.
          </p>
          {a.questions.map((q, i) => (
            <fieldset key={i} disabled={busy}>
              <legend>{q.text}</legend>
              {q.multiple && <small>Выберите все верные варианты</small>}
              {q.options.map((o, j) => (
                <label key={j}>
                  <input
                    type={q.multiple ? 'checkbox' : 'radio'}
                    name={a.id + '-' + i}
                    checked={selectedOptions(a.answers[i]).includes(j)}
                    onChange={() => onChange(changeAnswer(a, i, j))}
                  />
                  {o}
                </label>
              ))}
            </fieldset>
          ))}
          <button className="link" disabled={busy} onClick={() => save(a, false)}>
            Сохранить черновик
          </button>
          <button
            className="primary"
            disabled={busy || a.answers.includes(null)}
            onClick={() => save(a, true)}
          >
            Сдать тест
          </button>
        </>
      )}
    </article>
  )
}
