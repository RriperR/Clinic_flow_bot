import { useDialog } from '../components/Dialog'
import { useState } from 'react'
import { ChevronDown, MonitorSmartphone } from 'lucide-react'
import { request } from '../api'

const methods = {
  telegram: 'Telegram',
  flash_call: 'Входящий звонок',
  call_check: 'Исходящий звонок',
  passkey: 'Ключ доступа',
}
type Session = { id: string; device: string; current: boolean; method: keyof typeof methods; started: number }

export function Sessions({ pending, logoutAll }: { pending: boolean; logoutAll: () => void }) {
  const { confirm } = useDialog()
  const [rows, setRows] = useState<Session[]>([])
  const [busy, setBusy] = useState(false)
  const [failed, setFailed] = useState(false)
  async function load(id?: string) {
    setBusy(true)
    setFailed(false)
    try {
      if (id) await request('auth/sessions/' + id + '/revoke', {})
      setRows(await request<Session[]>('auth/sessions'))
    } catch {
      setFailed(true)
    } finally {
      setBusy(false)
    }
  }
  return (
    <details
      className="key-settings"
      onToggle={e => {
        if (e.currentTarget.open) void load()
      }}
    >
      <summary>
        <MonitorSmartphone />
        Активные сеансы
        <ChevronDown />
      </summary>
      {busy && <p>Обновляю…</p>}
      {failed && (
        <button className="link" disabled={busy} onClick={() => void load()}>
          Не удалось обновить. Повторить
        </button>
      )}
      {rows.map(row => (
        <div className="access-row" key={row.id}>
          <strong>
            {row.device}
            {row.current ? ' · Этот сеанс' : ''}
          </strong>
          <small>
            {methods[row.method] || row.method} · {new Date(row.started * 1000).toLocaleString('ru-RU')}
          </small>
          {!row.current && (
            <button
              className="link"
              disabled={busy || pending}
              onClick={async () => {
                if (await confirm('Завершить сеанс «' + row.device + '»?')) void load(row.id)
              }}
            >
              Завершить сеанс
            </button>
          )}
        </div>
      ))}
      <button
        className="logout"
        disabled={busy || pending}
        onClick={async () => {
          if (
            await confirm('Выйти из приложения на всех устройствах, включая это? Ключи доступа сохранятся.')
          )
            logoutAll()
        }}
      >
        Выйти на всех устройствах
      </button>
    </details>
  )
}
