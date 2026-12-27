import { createContext, useContext, useEffect, useRef, useState, type ReactNode } from 'react'
import { useBlocker, useLocation } from 'react-router-dom'

type Question = { message: string; initial?: string; action?: string; destructive?: boolean }
type Pending = Question & { resolve: (value: string | null) => void }
const DialogContext = createContext<((q: Question) => Promise<string | null>) | null>(null)

function Dialog({ question, finish }: { question: Question; finish: (value: string | null) => void }) {
  const dialog = useRef<HTMLDialogElement>(null)
  const editing = question.initial !== undefined
  useEffect(() => {
    const el = dialog.current!
    const opener = document.activeElement
    el.showModal()
    return () => {
      el.close()
      if (opener instanceof HTMLElement && opener.isConnected) opener.focus({ preventScroll: true })
    }
  }, [])
  return (
    <dialog
      ref={dialog}
      className="decision"
      aria-labelledby="question"
      onCancel={event => {
        event.preventDefault()
        finish(null)
      }}
    >
      <form
        onSubmit={event => {
          event.preventDefault()
          finish(editing ? String(new FormData(event.currentTarget).get('value')) : 'yes')
        }}
      >
        <h2 id="question">{question.message}</h2>
        {editing && (
          <input
            name="value"
            className="phone"
            aria-labelledby="question"
            defaultValue={question.initial}
            autoFocus
          />
        )}
        <div>
          <button type="button" className="choice" onClick={() => finish(null)}>
            Отмена
          </button>
          <button className={'primary' + (question.destructive ? ' danger' : '')}>
            {question.action ?? (editing ? 'Готово' : 'Подтвердить')}
          </button>
        </div>
      </form>
    </dialog>
  )
}

export function DialogProvider({ children }: { children: ReactNode }) {
  const [pending, setPending] = useState<Pending>()
  const { key } = useLocation()
  const current = useRef<Pending | undefined>(undefined)
  function finish(value: string | null) {
    current.current?.resolve(value)
    current.current = undefined
    setPending(undefined)
  }
  useEffect(
    () => () => {
      finish(null)
    },
    [key],
  )
  function show(q: Question) {
    if (current.current) return Promise.resolve(null)
    return new Promise<string | null>(resolve => {
      current.current = { ...q, resolve }
      setPending(current.current)
    })
  }
  return (
    <DialogContext.Provider value={show}>
      {children}
      {pending && <Dialog key={pending.message} question={pending} finish={finish} />}
    </DialogContext.Provider>
  )
}
export function useDialog() {
  const show = useContext(DialogContext)!
  return {
    confirm: async (message: string, action?: string, destructive = false) =>
      (await show({ message, action, destructive })) !== null,
    prompt: (message: string, initial = '') => show({ message, initial }),
  }
}

export function useDraft() {
  const dirty = useRef(false)
  const { pathname } = useLocation()
  const blocker = useBlocker(
    ({ currentLocation, nextLocation }) =>
      dirty.current && currentLocation.pathname !== nextLocation.pathname,
  )
  useEffect(() => {
    dirty.current = false
    const warn = (e: BeforeUnloadEvent) => {
      if (dirty.current) {
        e.preventDefault()
        e.returnValue = true
      }
    }
    window.addEventListener('beforeunload', warn)
    return () => window.removeEventListener('beforeunload', warn)
  }, [pathname])
  const clear = () => {
    dirty.current = false
  }
  const guard =
    blocker.state === 'blocked' ? (
      <Dialog
        question={{ message: 'Выйти без сохранения изменений?', action: 'Выйти', destructive: true }}
        finish={answer => {
          if (answer) {
            clear()
            blocker.proceed()
          } else blocker.reset()
        }}
      />
    ) : null
  return {
    guard,
    mark: () => {
      dirty.current = true
    },
    clear,
  }
}
