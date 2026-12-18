import { useState } from 'react'
import { api, positions, type Employee, type Position, type Profile, type Report } from '../api'

const metrics = [
  ['shifts', 'Всего смен'],
  ['given', 'Отдано смен'],
  ['replacement', 'Выходов на замену'],
  ['manual', 'Выбрано вручную'],
] as const

function Summary({ report }: { report: Report }) {
  return <section className="summary">
    <table>
      <thead><tr><th>Смены</th><th>7 дней</th><th>30 дней</th></tr></thead>
      <tbody>{metrics.map(([key, title]) =>
        <tr key={key}><th>{title}</th><td>{report[`${key}_week`]}</td><td>{report[`${key}_month`]}</td></tr>
      )}</tbody>
    </table>
    <small>Без сегодняшних смен. Замены учитываются при однозначном совпадении ФИО в графике.</small>
  </section>
}

type Props = { profile: Profile; refresh: () => Promise<unknown> }

function Team({ profile, refresh }: Props) {
  const [staff, setStaff] = useState<Employee[]>([])
  const [search, setSearch] = useState('')
  const [selected, setSelected] = useState<Employee>()
  const [roles, setRoles] = useState<Position[]>([])
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState('')

  async function load() {
    setBusy(true)
    setMessage('')
    setSelected(undefined)
    setStaff([])
    try {
      const result = await api.staff()
      setStaff(result)
      if (!result.length) setMessage('Нет активных сотрудников.')
    } catch {
      setMessage('Не удалось загрузить список. Проверьте подключение и права доступа.')
      void refresh()
    } finally { setBusy(false) }
  }

  async function save() {
    if (!selected) return
    setBusy(true)
    try {
      const saved = await api.assign(selected.id, roles)
      const updated = { ...selected, roles: saved }
      setStaff(staff.map(row => row.id === updated.id ? updated : row))
      setSelected(updated)
      setMessage('Должности сохранены.')
      await refresh()
    } catch {
      setMessage('Не удалось сохранить должности.')
      void refresh()
    } finally { setBusy(false) }
  }

  return <>
    <button className="primary" disabled={busy} onClick={load}>
      {busy ? 'Загрузка…' : staff.length ? 'Обновить список' : 'Отчёты сотрудников'}
    </button>
    {selected ? <>
      <button className="link" disabled={busy} onClick={() => {setSelected(undefined); setMessage('')}}>← К списку</button>
      <h2>{selected.name}</h2>
      <Summary report={selected.report}/>
      {profile.can_manage_roles && <fieldset disabled={busy}>
        <legend>Должности</legend>
        {(Object.keys(positions) as Position[]).map(role =>
          <label key={role}>
            <input type="checkbox" disabled={role==='assistant' && roles.includes('head_nurse')}
            checked={roles.includes(role) || (role==='assistant' && roles.includes('head_nurse'))} onChange={event => {
              setMessage('')
              setRoles(event.target.checked ? [...roles, role] : roles.filter(r => r !== role))
            }}/>
            {positions[role]}{role==='head_nurse' && ' (включает права ассистента)'}
          </label>)}
        <button className="primary" onClick={save}>Сохранить должности</button>
      </fieldset>}
    </> : staff.length > 0 && <>
      <input className="phone" type="search" aria-label="Поиск сотрудника" placeholder="Поиск по имени"
        value={search} onChange={e => setSearch(e.target.value)}/>
      <ul className="list">{staff.filter(row => (row.name || '').toLowerCase().includes(search.trim().toLowerCase()))
        .map(row => <li key={row.id}><button onClick={() => {
          setSelected(row); setRoles(row.roles); setMessage('')
        }}>{row.name || 'Сотрудник'}<small>{row.roles.map(r => positions[r]).join(' · ')}</small></button></li>)}</ul>
    </>}
    <p role="status">{message}</p>
  </>
}

export function Reports(props: Props) {
  return <div className="reports">
    <h1>Мой отчёт</h1>
    <Summary report={props.profile.report}/>
    {props.profile.can_view_team && <Team {...props}/>}
  </div>
}
