import { Preview } from './Preview'
import { readDraft, storeDraft, clearDraft } from './draft'
import { useDialog } from '../components/Dialog'
import { useState } from 'react'
import { toggle, type Template } from './model'
const blank = () => ({ text: '', options: ['', ''], correct: [] as number[] })

export function QuizEditor({
  worker,
  editing,
  dirty,
  template,
  submit,
  busy,
}: {
  worker: number
  editing: boolean
  dirty: () => void
  template?: Template
  submit: (data: Template) => void
  busy: boolean
}) {
  const { confirm } = useDialog()
  const [restored] = useState(() => (!template ? readDraft(worker) : undefined))
  const [title, setTitle] = useState(
    restored?.title ??
      (template ? (editing ? template.title : ('Копия · ' + template.title).slice(0, 150)) : ''),
  )
  const [questions, updateQuestions] = useState(restored?.questions ?? template?.questions ?? [blank()])
  const [preview, show] = useState(false)
  const [saved, mark] = useState<boolean | undefined>(restored ? true : undefined)
  function persist(data: Template) {
    dirty()
    if (!template) mark(storeDraft(worker, data))
  }
  function setQuestions(value: typeof questions) {
    persist({ title, questions: value })
    updateQuestions(value)
  }
  function change(index: number, patch: Partial<ReturnType<typeof blank>>) {
    setQuestions(questions.map((q, i) => (i === index ? { ...q, ...patch } : q)))
  }
  if (preview)
    return (
      <>
        <button className="link" onClick={() => show(false)}>
          Вернуться к редактированию
        </button>
        <Preview template={{ title, questions }} />
      </>
    )
  const complete =
    !!title.trim() &&
    questions.every(
      q =>
        q.text.trim() &&
        q.correct.length &&
        q.options.every(o => o.trim()) &&
        new Set(q.options.map(o => o.trim())).size === q.options.length,
    )
  return (
    <form
      className="editor"
      inert={busy}
      onSubmit={event => {
        event.preventDefault()
        if (complete && !busy) submit({ questions, title })
      }}
    >
      {saved === true && (
        <div>
          <small role="status">Черновик сохранён в этой вкладке</small>
          <button
            className="link"
            type="button"
            disabled={busy}
            onClick={async () => {
              if (await confirm('Очистить черновик теста?', 'Очистить', true)) {
                clearDraft()
                setTitle('')
                updateQuestions([blank()])
                mark(undefined)
              }
            }}
          >
            Очистить черновик
          </button>
        </div>
      )}
      {saved === false && <p role="alert">Черновик не удалось сохранить в браузере.</p>}
      <label>
        Название
        <input
          name="title"
          value={title}
          onChange={e => {
            setTitle(e.target.value)
            persist({ title: e.target.value, questions })
          }}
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
      <button type="button" className="choice" disabled={!complete || busy} onClick={() => show(true)}>
        Предпросмотр
      </button>
      {!complete && (
        <small>Заполните название, вопросы и разные варианты ответов. Отметьте верные варианты.</small>
      )}
      <button className="primary" disabled={busy || !complete}>
        Сохранить тест
      </button>
    </form>
  )
}
