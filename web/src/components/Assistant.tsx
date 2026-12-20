import { useState } from 'react'
import { ChevronDown, MessageCircleQuestion } from 'lucide-react'
import { request } from '../api'

type Result = {
  answer: string | null
  configured?: boolean
  sources: { id: number; title: string; excerpt?: string }[]
}

export function Assistant({ open }: { open: (id: number) => void }) {
  const [result, setResult] = useState<Result>()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState(false)
  async function ask(text: string) {
    setBusy(true)
    setError(false)
    setResult(undefined)
    try {
      setResult(await request<Result>('assistant', { text }, 65000))
    } catch {
      setError(true)
    } finally {
      setBusy(false)
    }
  }
  return (
    <details className="assistant">
      <summary>
        <MessageCircleQuestion />
        Спросить по базе знаний
        <ChevronDown />
      </summary>
      <form
        onSubmit={e => {
          e.preventDefault()
          void ask(String(new FormData(e.currentTarget).get('text')).trim())
        }}
      >
        <textarea
          name="text"
          required
          minLength={2}
          maxLength={1000}
          placeholder="Что хотите найти?"
          aria-label="Ваш вопрос"
        />
        <small>Не указывайте данные пациентов. Сверяйте ответ с оригиналом статьи.</small>
        <button className="primary" disabled={busy}>
          {busy ? 'Ищу материалы…' : 'Задать вопрос'}
        </button>
      </form>
      {error && <p role="alert">Запрос не выполнен. Попробуйте ещё раз.</p>}
      {result && (
        <div role="status">
          <p>
            {result.answer ||
              (result.configured
                ? 'ИИ не дал ответ по статьям. Показываю поиск по тексту.'
                : 'ИИ не настроен. Работает поиск по тексту.')}
          </p>
          {!result.sources.length && <p>Совпадений нет. Попробуйте другие слова.</p>}
          {result.sources.map(s => (
            <button
              className="choice"
              key={s.id}
              onClick={e => {
                e.currentTarget.closest('details')?.removeAttribute('open')
                open(s.id)
              }}
            >
              {s.title} ↗{s.excerpt && <p>{s.excerpt}</p>}
            </button>
          ))}
        </div>
      )}
    </details>
  )
}
