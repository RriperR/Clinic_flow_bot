import { useState } from 'react'
import type { Employee } from '../api'
import { Recipients } from './Recipients'
import { toggle, type Template } from './model'
const blank = () => ({ text: '', options: ['', ''], correct: [] as number[] })

export function QuizEditor({
  staff,
  template,
  submit,
  busy,
}: {
  staff: Employee[]
  template?: Template
  submit: (data: object) => void
  busy: boolean
}) {
  const [questions, setQuestions] = useState(template?.questions ?? [blank()])
  function change(index: number, patch: Partial<ReturnType<typeof blank>>) {
    setQuestions(questions.map((q, i) => (i === index ? { ...q, ...patch } : q)))
  }
  return (
    <form
      className="editor"
      onSubmit={event => {
        event.preventDefault()
        const form = new FormData(event.currentTarget)
        const workers = form.getAll('worker').map(Number)
        if (!workers.length) return
        submit({ questions, title: form.get('title'), workers })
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
      <Recipients
        staff={staff}
        busy={busy || questions.some(q => !q.correct.length)}
        label="Назначить тест"
      />
    </form>
  )
}
