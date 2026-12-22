import { shiftLabel } from '../shifts'
import { useState } from 'react'
import { request } from '../api'

const actions: Record<string, string> = {
  'staff.create': 'Добавление сотрудника',
  'staff.update': 'Изменение сотрудника',
  'staff.roles': 'Изменение должностей',
  'staff.activate': 'Восстановление сотрудника',
  'staff.deactivate': 'Деактивация сотрудника',
  'admin.grant': 'Назначение администратора',
  'admin.revoke': 'Снятие прав администратора',
  'schedule.sync': 'Обновление графика',
  'shift.signup': 'Запись на смену',
  'shift.cancel': 'Отмена записи',
  'shift.create': 'Создание смены',
  'shift.delete': 'Удаление смены',
  'section.create': 'Создание раздела',
  'article.create': 'Создание статьи',
  'article.update': 'Изменение статьи',
  'article.upload': 'Добавление файла',
  'article.remove_file': 'Удаление файла',
  'article.archive': 'Архивация статьи',
  'article.restore': 'Восстановление статьи',
  'feedback.template': 'Создание анкеты',
  'feedback.assign': 'Назначение анкет',
  'quiz.create': 'Создание теста',
  'quiz.assign': 'Назначение теста',
}
const catalog: Record<string, string> = {
  create: 'Создание',
  rename: 'Переименование',
  update: 'Настройка',
  archive: 'Архивация',
  restore: 'Восстановление',
  delete: 'Удаление',
}
function label(action: string) {
  const [kind, verb] = action.split('.')
  if (kind === 'room' || kind === 'item')
    return catalog[verb] + (kind === 'room' ? ' кабинета' : ' инструмента')
  return actions[action] ?? action
}
type Entry = {
  id: number
  created: string
  source: string
  action: string
  actor: string | null
  actor_id: number | null
  target: string | null
  target_id: number | null
  details: { day?: string; slot?: string; admin_chat_id?: number; target_chat_id?: string }
}
export function AuditLog() {
  const [items, setItems] = useState<Entry[]>([])
  const [more, setMore] = useState(false)
  const [busy, setBusy] = useState(false)
  const [failed, setFailed] = useState(false)
  async function load(before?: number) {
    setBusy(true)
    setFailed(false)
    try {
      const result = await request<{ items: Entry[]; more: boolean }>(
        'admin/audit' + (before ? '?before=' + before : ''),
      )
      setItems(prev => (before ? [...prev, ...result.items] : result.items))
      setMore(result.more)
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
      <summary>Журнал действий ▾</summary>
      <button className="link" disabled={busy} onClick={() => void load()}>
        Обновить
      </button>
      {failed && <p role="alert">Не удалось загрузить журнал.</p>}
      {busy && <p>Загружаю…</p>}
      {!items.length && !busy && !failed && <p>Записей пока нет.</p>}
      {items.map(e => (
        <article key={e.id}>
          <small>
            {new Date(e.created).toLocaleString('ru-RU')} ·{' '}
            {e.source === 'telegram' ? 'Telegram' : 'Приложение'}
          </small>
          <strong>
            {e.actor || 'Telegram ' + e.details.admin_chat_id}
            {e.actor_id != null && ' · №' + e.actor_id}
          </strong>
          <p>
            {label(e.action)} {e.target} {e.target_id != null ? '№' + e.target_id : e.details.target_chat_id}
          </p>
          {e.details.day && (
            <small>
              {e.details.day} · {shiftLabel(e.details.slot)}
            </small>
          )}
        </article>
      ))}
      {more && (
        <button className="link" disabled={busy} onClick={() => void load(items.at(-1)?.id)}>
          Показать ещё
        </button>
      )}
    </details>
  )
}
