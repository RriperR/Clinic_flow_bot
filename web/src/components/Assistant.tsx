import { useDialog } from '../components/Dialog'
import { useEffect, useRef, useState } from 'react'
import { Markdown } from '../knowledge/Markdown'
import { History, SquarePen, Trash2, ArrowLeft, MessageCircle, Send, MessagesSquare } from 'lucide-react'
import { request } from '../api'

type Turn = {
  question: string
  answer: string | null
  configured?: boolean
  unanswered?: boolean
  sources: { id: number; title: string; excerpt?: string }[]
}

type Chat = { id: string; title: string }
type Reply = Omit<Turn, 'question'> & { chat_id: string }

function fallback(turn: Turn) {
  if (turn.unanswered) return 'В статьях пока нет точного ответа.'
  return turn.sources.length ? 'Нашёл похожие материалы.' : 'Не удалось ответить. Попробуйте позже.'
}

export function Assistant({ open }: { open: (id: number) => void }) {
  const { confirm } = useDialog()
  const [chats, setChats] = useState<Chat[]>([])
  const [active, select] = useState('new')
  const [listing, list] = useState(false)
  const [turns, setTurns] = useState<Turn[]>([])
  const [drafts, setDrafts] = useState<Record<string, string>>({})
  const [pending, setPending] = useState<'load' | 'reply' | 'remove' | null>('load')
  const [error, setError] = useState('')
  const [ready, setReady] = useState(false)
  const [filter, search] = useState('')
  const text = drafts[active] ?? ''
  const busy = pending !== null
  const transcript = useRef<HTMLDivElement>(null)
  const input = useRef<HTMLTextAreaElement>(null)
  const current = chats.find(c => c.id === active)
  function draft(value: string) {
    setDrafts(prev => ({ ...prev, [active]: value }))
  }
  function bottom() {
    const node = transcript.current
    if (node) node.scrollTop = node.scrollHeight
  }
  useEffect(bottom, [turns, pending, listing])
  function start() {
    select('new')
    setTurns([])
    list(false)
    setError('')
    requestAnimationFrame(() => input.current?.focus())
  }
  async function load(id?: string) {
    setPending('load')
    setError('')
    try {
      const rows = await request<Chat[]>('assistant/chats')
      setChats(rows)
      const chat = id && rows.some(row => row.id === id) ? id : rows[0]?.id
      if (chat) {
        const history = await request<Turn[]>('assistant/history?chat_id=' + chat)
        setTurns(history)
        select(chat)
      } else {
        select('new')
        setTurns([])
      }
      list(false)
      setReady(true)
    } catch {
      setError('Не удалось открыть переписку.')
    } finally {
      setPending(null)
    }
  }
  useEffect(() => {
    void load()
  }, [])
  async function showHistory() {
    search('')
    setError('')
    if (listing) {
      list(false)
      return
    }
    setPending('load')
    try {
      const latest = await request<Chat[]>('assistant/chats')
      setChats(latest)
      if (active !== 'new' && !latest.some(chat => chat.id === active)) {
        select('new')
        setTurns([])
      }
      list(true)
    } catch {
      setError('Не удалось обновить историю. Попробуйте ещё раз.')
    } finally {
      setPending(null)
    }
  }
  async function remove(chat: Chat) {
    if (!(await confirm('Удалить чат «' + chat.title + '»?', 'Удалить', true))) return
    setPending('remove')
    setError('')
    try {
      await request('assistant/clear?chat_id=' + chat.id, {})
      setChats(prev => prev.filter(c => c.id !== chat.id))
      setDrafts(prev => {
        const next = { ...prev }
        delete next[chat.id]
        return next
      })
      if (chat.id === active) {
        select('new')
        setTurns([])
      }
    } catch {
      setError('Не удалось удалить чат.')
    } finally {
      setPending(null)
    }
  }
  async function send() {
    const question = text.trim()
    if (busy || !ready || question.length < 2) return
    setPending('reply')
    setError('')
    try {
      const result = await request<Reply>('assistant', { text: question, chat_id: active }, 65000)
      const chat = current ?? { id: result.chat_id, title: question.slice(0, 90) }
      setChats(prev => [chat, ...prev.filter(c => c.id !== chat.id)])
      setTurns(prev => [...prev, { ...result, question }])
      draft('')
      select(chat.id)
    } catch {
      setError('Не удалось отправить вопрос. Попробуйте ещё раз.')
    } finally {
      setPending(null)
    }
  }
  const visible = chats.filter(c => c.title.toLowerCase().includes(filter.trim().toLowerCase()))
  return (
    <section className="assistant">
      <div className="chat-tools">
        <button className="kb-button" disabled={busy || !ready} onClick={showHistory}>
          {listing ? (
            <>
              <ArrowLeft size={17} />К диалогу
            </>
          ) : (
            <>
              <History size={17} />
              История
            </>
          )}
        </button>
        <button className="kb-button solid" disabled={busy || !ready} onClick={start}>
          <SquarePen size={17} />
          Новый чат
        </button>
      </div>
      {error && <p role="alert">{error}</p>}
      {!ready && error && (
        <button className="link" onClick={() => load()}>
          Повторить
        </button>
      )}
      {listing ? (
        <div className="chat-list">
          {chats.length > 5 && (
            <input
              type="search"
              className="phone"
              aria-label="Поиск чатов"
              placeholder="Поиск по названию"
              value={filter}
              onChange={e => search(e.target.value)}
            />
          )}
          {!visible.length && <p>{filter ? 'Ничего не найдено' : 'Здесь появятся ваши диалоги.'}</p>}
          {visible.map(chat => (
            <div className="chat-row" key={chat.id} data-current={chat.id === active}>
              <button disabled={busy} onClick={() => load(chat.id)}>
                <MessageCircle size={17} />
                <span>{chat.title}</span>
              </button>
              <button
                className="kb-icon"
                aria-label={'Удалить чат «' + chat.title + '»'}
                disabled={busy}
                onClick={() => remove(chat)}
              >
                <Trash2 size={17} />
              </button>
            </div>
          ))}
        </div>
      ) : (
        <>
          <div className="dialogue" ref={transcript} role="log" aria-label="Диалог с ИИ-помощником">
            {pending === 'load' && <p>Открываю чат…</p>}
            {ready && !turns.length && !busy && (
              <div className="empty-chat">
                <MessagesSquare size={32} />
                <h2>{current ? 'Нет доступных сообщений' : 'Что подсказать?'}</h2>
                <p>
                  {current ? 'Статьи из этого диалога недоступны.' : 'Задайте вопрос по базе знаний клиники.'}
                </p>
              </div>
            )}
            {turns.map((turn, i) => (
              <div key={i}>
                <div className="question">
                  <p>{turn.question}</p>
                </div>
                <div className="reply">
                  <small>ИИ-помощник</small>
                  {turn.answer ? <Markdown text={turn.answer} /> : <p>{fallback(turn)}</p>}
                  {!!turn.sources.length && <small>{turn.answer ? 'Источники' : 'Похожие статьи'}</small>}
                  {turn.sources.map(source => (
                    <button className="choice" key={source.id} onClick={() => open(source.id)}>
                      {source.title} ↗{source.excerpt && <small>{source.excerpt}</small>}
                    </button>
                  ))}
                </div>
              </div>
            ))}
            {pending === 'reply' && (
              <>
                <div className="question">
                  <p>{text}</p>
                </div>
                <p role="status">Ищу ответ…</p>
              </>
            )}
          </div>
          <form
            onSubmit={e => {
              e.preventDefault()
              void send()
            }}
          >
            <textarea
              ref={input}
              rows={2}
              maxLength={1000}
              value={pending === 'reply' ? '' : text}
              onChange={e => draft(e.target.value)}
              disabled={busy || !ready}
              placeholder={turns.length ? 'Что уточнить?' : 'Ваш вопрос'}
              aria-label="Ваш вопрос"
              onKeyDown={e => {
                if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) {
                  e.preventDefault()
                  void send()
                }
              }}
            />
            <button
              className="primary"
              aria-label="Отправить"
              disabled={!ready || busy || text.trim().length < 2}
            >
              <Send size={20} />
            </button>
            <small>ИИ может ошибаться</small>
          </form>
        </>
      )}
    </section>
  )
}
