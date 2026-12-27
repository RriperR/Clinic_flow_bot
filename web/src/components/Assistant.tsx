import { useDialog } from '../components/Dialog'
import { useEffect, useRef, useState } from 'react'
import { ChevronDown } from 'lucide-react'
import { request } from '../api'

type Turn = {
  question: string
  answer: string | null
  configured?: boolean
  unanswered?: boolean
  sources: { id: number; title: string; excerpt?: string }[]
}

function fallback(turn: Turn) {
  if (turn.unanswered) return 'В базе знаний пока нет ответа. Вопрос передан без имени.'
  return turn.configured
    ? 'Помощник не ответил. Показываю поиск по тексту.'
    : 'ИИ не настроен. Работает поиск по тексту.'
}

export function Assistant({ edit, open }: { edit: boolean; open: (id: number) => void }) {
  const { confirm } = useDialog()
  const [turns, setTurns] = useState<Turn[]>([])
  const [text, setText] = useState('')
  const [busy, setBusy] = useState(false)
  const [loaded, setLoaded] = useState(false)
  const [error, setError] = useState('')
  const transcript = useRef<HTMLDivElement>(null)
  useEffect(() => {
    const node = transcript.current
    if (node) node.scrollTop = node.scrollHeight
  }, [turns, busy])
  async function run(action: () => Promise<void>) {
    setBusy(true)
    setError('')
    try {
      await action()
    } catch {
      setError('Не удалось выполнить запрос. Попробуйте ещё раз.')
    } finally {
      setBusy(false)
    }
  }
  function load() {
    void run(async () => {
      setTurns(await request<Turn[]>('assistant/history'))
      setLoaded(true)
    })
  }
  useEffect(load, [])
  return (
    <section className="assistant">
      <div className="chat-tools">
        <details>
          <summary>
            О чате <ChevronDown />
          </summary>
          <p>ИИ отвечает по статьям клиники и может ошибаться. Проверяйте источники.</p>
          {!!turns.length && (
            <button
              className="link"
              disabled={busy}
              onClick={async () => {
                if (await confirm('Удалить историю своего чата?'))
                  void run(async () => {
                    await request('assistant/clear', {})
                    setTurns([])
                    setText('')
                  })
              }}
            >
              Очистить чат
            </button>
          )}
        </details>
        {edit && <KnowledgeGaps />}
      </div>
      <div className="dialogue" ref={transcript} role="log" aria-label="Диалог с ИИ-помощником">
        {turns.map((turn, i) => (
          <div key={i}>
            <div className="question">
              <small>Вы</small>
              <p>{turn.question}</p>
            </div>
            <div className="reply">
              <small>ИИ-помощник</small>
              <p>{turn.answer || fallback(turn)}</p>
              {!!turn.sources.length && <small>{turn.answer ? 'Источники' : 'Похожие статьи'}</small>}
              {turn.sources.map(s => (
                <button
                  className="choice"
                  key={s.id}
                  onClick={() => {
                    open(s.id)
                  }}
                >
                  {s.title} ↗{s.excerpt && <small>{s.excerpt}</small>}
                </button>
              ))}
            </div>
          </div>
        ))}
        {loaded && !busy && !turns.length && <p>Спросите о правилах или инструкциях клиники.</p>}
        {busy && <p>{!loaded ? 'Загружаю историю…' : 'Подождите…'}</p>}
      </div>
      {error && <p role="alert">{error}</p>}
      {!loaded && error && (
        <button className="link" onClick={load} disabled={busy}>
          Загрузить чат
        </button>
      )}
      <form
        onSubmit={e => {
          e.preventDefault()
          const question = text.trim()
          if (!loaded || busy || question.length < 2) return
          void run(async () => {
            const result = await request<Omit<Turn, 'question'>>('assistant', { text: question }, 65000)
            setTurns(prev => [...prev, { ...result, question }].slice(-30))
            setText('')
          })
        }}
      >
        <textarea
          rows={2}
          required
          minLength={2}
          maxLength={1000}
          value={text}
          onChange={e => setText(e.target.value)}
          disabled={busy}
          placeholder={turns.length ? 'Что уточнить?' : 'Задайте вопрос по базе знаний'}
          aria-label="Ваш вопрос"
        />
        <small>
          Без личных данных. Вопросы без ответа видны администраторам и старшим медсёстрам без имени автора.
        </small>
        <button className="primary" disabled={!loaded || busy || text.trim().length < 2}>
          Отправить
        </button>
      </form>
    </section>
  )
}

type Gap = { id: number; question: string; count: number }

function KnowledgeGaps() {
  const { confirm } = useDialog()
  const [rows, setRows] = useState<Gap[]>([])
  const [busy, setBusy] = useState(false)
  const [failed, setFailed] = useState(false)
  async function load(id?: number) {
    setBusy(true)
    setFailed(false)
    try {
      if (id !== undefined) await request('assistant/gaps/' + id + '/resolve', {})
      setRows(await request<Gap[]>('assistant/gaps'))
    } catch {
      setFailed(true)
    } finally {
      setBusy(false)
    }
  }
  return (
    <details
      className="reviews"
      onToggle={e => {
        if (e.currentTarget.open && !busy) void load()
      }}
    >
      <summary>
        Вопросы без ответа <ChevronDown />
      </summary>
      {failed ? (
        <button className="link" disabled={busy} onClick={() => void load()}>
          Повторить загрузку
        </button>
      ) : busy ? (
        <p>Обновляю…</p>
      ) : !rows.length ? (
        <p>Открытых вопросов нет.</p>
      ) : (
        rows.map(row => (
          <article key={row.id}>
            <p>{row.question}</p>
            <small>Запросов · {row.count}</small>
            <button
              className="link"
              disabled={busy}
              onClick={async () => {
                if (await confirm('Убрать вопрос из списка?')) void load(row.id)
              }}
            >
              Вопрос решён
            </button>
          </article>
        ))
      )}
    </details>
  )
}
