import { useDialog } from '../components/Dialog'
import { useState } from 'react'
import { ChevronDown } from 'lucide-react'
import { request } from '../api'

type Gap = { id: number; question: string; count: number }

export function KnowledgeGaps() {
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
