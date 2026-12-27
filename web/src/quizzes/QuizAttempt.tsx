import { type Attempt, changeAnswer, selectedOptions } from './model'

type Props = {
  preview?: boolean
  attempt: Attempt
  busy: boolean
  saving: boolean
  failed: boolean
  save: (attempt: Attempt, finish: boolean) => void
}

export function QuizAttempt({ preview, attempt: a, busy, saving, failed, save }: Props) {
  return (
    <article className="summary">
      <strong>{a.title}</strong>
      {a.done ? (
        <p>
          Сдан · {a.score} из {a.questions.length} баллов
        </p>
      ) : a.version === 0 ? (
        <>
          <p>Вопросов · {a.questions.length}. Одна попытка.</p>
          <button className="primary" disabled={busy} onClick={() => save(a, false)}>
            {saving ? 'Открываю…' : 'Начать тест'}
          </button>
          {failed && <p role="alert">Не удалось начать тест. Попробуйте ещё раз.</p>}
        </>
      ) : (
        <>
          <p>
            {!preview && (
              <>
                Одна попытка. Балл за вопрос начисляется за все верные варианты без лишних. Ответы сохраняются
                автоматически.
              </>
            )}
          </p>
          {!preview && (
            <div className="attempt-status" role={failed ? 'alert' : 'status'}>
              <span>
                Отвечено {a.answers.filter(x => x !== null).length} из {a.questions.length}
              </span>
              {failed ? (
                <>
                  <strong>Не сохранено</strong>
                  <button className="link" disabled={busy} onClick={() => save(a, false)}>
                    Повторить сохранение
                  </button>
                </>
              ) : saving ? (
                'Сохраняю…'
              ) : (
                'Сохранено'
              )}
            </div>
          )}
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
                    onChange={() => save(changeAnswer(a, i, j), false)}
                  />
                  {o}
                </label>
              ))}
            </fieldset>
          ))}
          {!preview && (
            <>
              <button
                className="primary"
                disabled={busy || failed || a.answers.includes(null)}
                onClick={() => save(a, true)}
              >
                Сдать тест
              </button>
            </>
          )}
        </>
      )}
    </article>
  )
}
