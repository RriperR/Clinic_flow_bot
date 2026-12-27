import { Link, useLocation } from 'react-router-dom'
import { useDialog } from '../components/Dialog'
import { Back } from '../components/Navigation'
import { AuditLog } from '../components/AuditLog'
import { useEffect, useState } from 'react'
import { ChevronDown } from 'lucide-react'
import { ApiError, request } from '../api'

type Entry = {
  id: number
  name: string
  active: boolean
  branch_id?: number
  protected?: boolean
  aliases?: string[] | null
  room?: number
}
type Overview = {
  people: { id: number; name: string; admin: boolean; locked: boolean }[]
  branches: { id: number; name: string }[]
  rooms: Entry[]
  items: Entry[]
}

export function Admin() {
  const parent = useLocation().state?.parent
  const personId = useLocation().state?.worker
  const [query, search] = useState('')
  const [all, showAll] = useState(false)
  const { confirm, prompt } = useDialog()
  const [data, setData] = useState<Overview>()
  const [branch, setBranch] = useState(1)
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState('')
  async function load(path?: string, body?: object) {
    setBusy(true)
    setMessage('')
    try {
      if (path) await request('admin/' + path, body)
      setData(await request<Overview>('admin'))
      if (path) setMessage('Сохранено')
    } catch (e) {
      setMessage(
        e instanceof ApiError && e.status === 409
          ? 'Проверьте название, обозначения в графике, назначенные смены и перемещения инструментов.'
          : 'Не удалось выполнить запрос. Проверьте права и обновите список.',
      )
    } finally {
      setBusy(false)
    }
  }
  useEffect(() => {
    void load()
  }, [])
  const focused = !!personId && !all
  const people = data?.people.filter(p =>
    focused ? p.id === personId : (p.name ?? '').toLowerCase().includes(query.trim().toLowerCase()),
  )
  const locationName = data?.branches.find(b => b.id === branch)?.name ?? 'Филиал'
  async function edit(action: string, entry?: Entry, room?: number) {
    const kind = room === undefined ? 'room' : 'item'
    let name = ''
    if (action === 'create' || action === 'rename') {
      name =
        (
          await prompt(
            locationName + ' · ' + (kind === 'room' ? 'Название кабинета' : 'Название инструмента'),
            entry?.name,
          )
        )?.trim() || ''
      if (!name) return
    } else if (
      action === 'delete' &&
      !(await confirm('Удалить «' + entry?.name + '» навсегда?', 'Удалить', true))
    )
      return
    void load('catalog', { branch_id: branch, kind, room, id: entry?.id, action, name })
  }
  async function configureRoom(entry?: Entry) {
    const name = entry?.protected
      ? entry.name
      : (
          await prompt(locationName + ' · Название стерилизационной', entry?.name ?? 'Стерилизационная №')
        )?.trim()
    if (!name) return
    const input = await prompt(
      'Обозначения кабинета в графике через запятую. Укажите только подтверждённые обозначения или оставьте поле пустым.',
      entry?.aliases?.join(', ') ?? '',
    )
    if (input === null) return
    void load('sterilization', {
      branch_id: branch,
      id: entry?.id,
      name,
      aliases: input
        .split(',')
        .map(s => s.trim())
        .filter(Boolean),
    })
  }
  function actions(entry: Entry) {
    return (
      <div className="admin-actions">
        {entry.aliases && (
          <button disabled={busy} onClick={() => configureRoom(entry)}>
            Настроить
          </button>
        )}
        {!entry.protected && !entry.aliases && (
          <button disabled={busy} onClick={() => edit('rename', entry, entry.room)}>
            Переименовать
          </button>
        )}
        {(!entry.protected || !entry.active) && (
          <button
            disabled={busy}
            onClick={() => edit(entry.active ? 'archive' : 'restore', entry, entry.room)}
          >
            {entry.active ? 'В архив' : 'Восстановить'}
          </button>
        )}
        {!entry.active && !entry.protected && !entry.aliases && (
          <button disabled={busy} onClick={() => edit('delete', entry, entry.room)}>
            Удалить
          </button>
        )}
      </div>
    )
  }
  return (
    <div className="workflow admin">
      {personId && parent === '/directory/' + personId + '/access' ? (
        <Back to={parent}>К правам сотрудника</Back>
      ) : parent === '/home' ? (
        <Back to="/home">Главная</Back>
      ) : (
        <Back to="/profile">Профиль</Back>
      )}
      <h1>Управление</h1>
      <Link to="/admin/status" className="choice">
        Состояние системы →
      </Link>
      <button className="link" disabled={busy} onClick={() => void load()}>
        Обновить список
      </button>
      {message && <p role="status">{message}</p>}
      {data && (
        <>
          <details open={!!personId}>
            <summary>
              Права администратора
              <ChevronDown />
            </summary>
            <p>Только зарегистрированные сотрудники. Изменения действуют в приложении и боте.</p>
            {focused ? (
              <button className="link" onClick={() => showAll(true)}>
                Показать всех
              </button>
            ) : (
              <input
                className="phone"
                type="search"
                aria-label="Поиск по ФИО"
                placeholder="Поиск по ФИО"
                value={query}
                onChange={e => search(e.target.value)}
              />
            )}
            {!people?.length && (
              <p>
                {focused ? 'Сотрудник недоступен для назначения. Проверьте регистрацию.' : 'Никого не нашли.'}
              </p>
            )}
            {people?.map(person => (
              <div key={person.id} className="heading">
                <span>
                  {person.name}
                  <small style={{ display: 'block' }}>
                    {person.admin ? 'Администратор' : 'Без прав администратора'} · №{person.id}
                  </small>
                </span>
                {!person.locked && (
                  <button
                    className="link"
                    disabled={busy}
                    onClick={async () => {
                      if (
                        await confirm(
                          (person.admin
                            ? 'Снять права администратора у сотрудника '
                            : 'Назначить администратором сотрудника ') +
                            person.name +
                            ' · №' +
                            person.id +
                            '?',
                        )
                      )
                        void load('rights/' + person.id + '?grant=' + !person.admin, {})
                    }}
                  >
                    {person.admin ? 'Снять права' : 'Назначить'}
                  </button>
                )}
              </div>
            ))}
          </details>
          <AuditLog />
          <h2>Кабинеты и инструменты</h2>
          {data.branches.length > 1 && (
            <select
              className="phone"
              value={branch}
              aria-label="Филиал"
              onChange={e => setBranch(Number(e.target.value))}
            >
              {data.branches.map(b => (
                <option value={b.id} key={b.id}>
                  {b.name}
                </option>
              ))}
            </select>
          )}
          <button className="link" disabled={busy} onClick={() => edit('create')}>
            + Кабинет
          </button>
          <button className="link" disabled={busy} onClick={() => configureRoom()}>
            + Стерилизационная
          </button>
          {data.rooms
            .filter(r => r.branch_id === branch)
            .map(room => (
              <details key={room.id}>
                <summary>
                  {room.name}
                  {!room.active && ' · Архив'}
                  <ChevronDown />
                </summary>
                {room.aliases && (
                  <p>Обозначения в графике · {room.aliases.join(', ') || 'только название кабинета'}</p>
                )}
                {actions(room)}
                {room.active && !room.aliases && (
                  <button disabled={busy} className="link" onClick={() => edit('create', undefined, room.id)}>
                    + Инструмент
                  </button>
                )}
                {data.items
                  .filter(item => item.room === room.id)
                  .map(item => (
                    <article key={item.id}>
                      <strong>
                        {item.name}
                        {!item.active && ' · Архив'}
                      </strong>
                      {room.aliases ? <small>Сначала верните в исходный кабинет</small> : actions(item)}
                    </article>
                  ))}
              </details>
            ))}

          <small>Удалять можно только архивные записи без истории перемещений.</small>
        </>
      )}
    </div>
  )
}
