import { useEffect, useState } from 'react'
import { Check, ChevronDown } from 'lucide-react'
import { request } from '../api'

type Demo = {
  preview: boolean
  rows: { id: number; name: string; label: string; active: boolean }[]
}

export function useDemo() {
  const [demo, setDemo] = useState<Demo>()
  useEffect(() => {
    if (!['localhost', '127.0.0.1', '[::1]'].includes(location.hostname)) return
    request<Demo>('demo')
      .then(setDemo)
      .catch(() => {})
    if (!('BroadcastChannel' in window)) return
    const channel = new BroadcastChannel('clinic-demo')
    channel.onmessage = () => location.reload()
    return () => channel.close()
  }, [])
  return demo
}

export async function switchProfile(id: number) {
  await request('demo/' + id, {})
  if ('BroadcastChannel' in window) {
    const channel = new BroadcastChannel('clinic-demo')
    channel.postMessage('changed')
    channel.close()
  }
  history.replaceState(null, '', location.pathname)
  location.reload()
}

export function DemoPicker({ demo }: { demo?: Demo }) {
  const [busy, setBusy] = useState(false)
  const [failed, setFailed] = useState(false)
  if (!demo || (!demo.rows.length && !demo.preview)) return null
  const active = demo.rows.find(row => row.active)
  async function choose(id: number) {
    setBusy(true)
    try {
      await switchProfile(id)
    } catch {
      setBusy(false)
      setFailed(true)
    }
  }
  return (
    <details className="demo-picker">
      <summary>
        <b>Демо</b>
        {active?.label || 'Выбрать тестовый профиль'}
        <ChevronDown />
      </summary>
      {demo.rows.map(row => (
        <button key={row.id} disabled={busy || row.active} onClick={() => choose(row.id)}>
          <span>
            {row.label}
            <small>{row.name}</small>
          </span>
          {row.active && <Check size={18} />}
        </button>
      ))}
      {demo.preview && (
        <button disabled={busy} onClick={() => choose(0)}>
          Выйти из деморежима
        </button>
      )}
      {failed && <p role="alert">Не удалось сменить профиль. Обновите страницу.</p>}
    </details>
  )
}
