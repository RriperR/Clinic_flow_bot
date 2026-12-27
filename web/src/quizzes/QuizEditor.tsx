import { useState } from 'react'
import { toggle, type Template } from './model'
const blank = () => ({ text: '', options: ['', ''], correct: [] as number[] })

export function QuizEditor({
  dirty,
  template,
  submit,
  busy,
}: {
  dirty: () => void
  template?: Template
  submit: (data: Template) => void
  busy: boolean
}) {
  const [questions, updateQuestions] = useState(template?.questions ?? [blank()])
  function setQuestions(value: typeof questions) {
    dirty()
    updateQuestions(value)
  }
  function change(index: number, patch: Partial<ReturnType<typeof blank>>) {
    setQuestions(questions.map((q, i) => (i === index ? { ...q, ...patch } : q)))
  }
  return (
    <form
      className="editor"
      onChange={dirty}
      onSubmit={event => {
        event.preventDefault()
        const form = new FormData(event.currentTarget)
        submit({ questions, title: String(form.get('title')) })
      }}
    >
      <label>
        Название
        <input
          name="title"
          defaultValue={template && ('Копия · ' + template.title).slice(0, 150)}
          required
          maxLength={150}
        />
      </label>
      {questions.map((q, i) => (
        <fieldset key={i}>
          <legend>Вопрос {i + 1}</legend>
          <textarea
            required
            maxLength={1000}
            aria-label="Вопрос"
            value={q.text}
            onChange={e => change(i, { text: e.target.value })}
          />
          <p>Отметьте все верные ответы</p>
          {q.options.map((o, j) => (
            <label key={j}>
              <input
                type="checkbox"
                aria-label={'Верный вариант ' + (j + 1)}
                checked={q.correct.includes(j)}
                onChange={() => change(i, { correct: toggle(q.correct, j) })}
              />
              <input
                type="text"
                required
                maxLength={150}
                placeholder={'Вариант ' + (j + 1)}
                value={o}
                onChange={e =>
                  change(i, { options: q.options.map((v, k) => (k === j ? e.target.value : v)) })
                }
              />
              {q.options.length > 2 && (
                <button
                  type="button"
                  aria-label="Удалить вариант"
                  onClick={() =>
                    change(i, {
                      options: q.options.filter((_, k) => k !== j),
                      correct: q.correct.filter(k => k !== j).map(k => (k > j ? k - 1 : k)),
                    })
                  }
                >
                  ×
                </button>
              )}
            </label>
          ))}
          {q.options.length < 8 && (
            <button type="button" className="link" onClick={() => change(i, { options: [...q.options, ''] })}>
              + Вариант
            </button>
          )}
          {questions.length > 1 && (
            <button
              type="button"
              className="choice"
              onClick={() => setQuestions(questions.filter((_, k) => k !== i))}
            >
              Убрать вопрос
            </button>
          )}
        </fieldset>
      ))}
      {questions.length < 50 && (
        <button type="button" className="link" onClick={() => setQuestions([...questions, blank()])}>
          + Вопрос
        </button>
      )}
      <button className="primary" disabled={busy || questions.some(q => !q.correct.length)}>
        Сохранить тест
      </button>
    </form>
  )
}
