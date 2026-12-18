import { useState } from 'react'
import { api, ApiError, positions, type StaffRecord, type Position } from '../api'

const blank: StaffRecord = {
  id: null, name: '', phone: '', speciality: '', active: true, roles: [], self: false,
}

export function Directory({ admin }: {admin: boolean}) {
  const [rows, setRows] = useState<StaffRecord[]>()
  const [person, setPerson] = useState<StaffRecord>()
  const [query, setQuery] = useState('')
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState('')

  async function load(change?: () => Promise<unknown>) {
    setBusy(true)
    setMessage('')
    try {
      if (change) {
        await change()
        setPerson(undefined)
        setRows(undefined)
      }
      setRows(await api.directory())
      if (change) setMessage('Изменения сохранены')
    } catch (e) {
      setMessage(e instanceof ApiError && e.status === 403 ? 'Изменение этой записи запрещено'
        : e instanceof ApiError && e.status === 409 ? 'Проверьте, не занят ли номер, и обновите список'
        : e instanceof ApiError && e.status === 422 ? 'Проверьте имя и номер телефона'
        : 'Не удалось выполнить запрос. Обновите список.')
    } finally { setBusy(false) }
  }

  const original = rows?.find(row => row.id === person?.id)

  return <div className="reports">
    <h1>Сотрудники</h1>
    {person ? <>
      <button className="link" disabled={busy} onClick={() => {setPerson(undefined); setMessage('')}}>← Назад</button>
      {person.active && <form className="editor" onSubmit={event => {
        event.preventDefault()
        if (original && original.phone !== person.phone &&
          !confirm('При смене номера сотруднику потребуется заново привязать Telegram. Продолжить?')) return
        void load(() => api.save(person))
      }}>
        <h2>{person.id ? 'Карточка сотрудника' : 'Новый сотрудник'}</h2>
        <label>ФИО<input required value={person.name ?? ''} onChange={e => setPerson({...person,name:e.target.value})}/></label>
        <label>Телефон<input required type="tel" value={person.phone ?? ''} onChange={e => setPerson({...person,phone:e.target.value})}/></label>
        <label>Специальность<input maxLength={255} value={person.speciality ?? ''} onChange={e => setPerson({...person,speciality:e.target.value})}/></label>
        <fieldset><legend>Должности</legend>
          {(Object.keys(positions) as Position[]).filter(key => admin || key !== 'head_nurse').map(role =>
            <label key={role}><input type="checkbox" disabled={role==='assistant' && person.roles.includes('head_nurse')}
              checked={person.roles.includes(role) || (role==='assistant' && person.roles.includes('head_nurse'))}
              onChange={e => setPerson({...person,roles:e.target.checked ? [...person.roles,role] : person.roles.filter(r=>r!==role)})}/>
              {positions[role]}{role==='head_nurse' && ' (включает права ассистента)'}</label>)}
        </fieldset>
        <button className="primary" disabled={busy}>Сохранить</button>
      </form>}
      {original && <button className="logout" disabled={busy} onClick={() => {
        if (confirm((original.active ? 'Закрыть доступ' : 'Восстановить доступ') + ' — ' + original.name + '?'))
          void load(() => api.toggle(original))
      }}>{original.active ? 'Деактивировать' : 'Восстановить'}</button>}
    </> : <>
      <button className="primary" disabled={busy} onClick={() => {setPerson(blank);setMessage('')}}>Добавить сотрудника</button>
      <button className="link" disabled={busy} onClick={() => load()}>{rows ? 'Обновить список' : 'Открыть список'}</button>
      {rows && <>
        <input type="search" className="phone" placeholder="Поиск по имени" aria-label="Поиск по имени" value={query} onChange={e=>setQuery(e.target.value)}/>
        <ul className="list">{rows.filter(row => (row.name ?? '').toLowerCase().includes(query.trim().toLowerCase())).map(row =>
          <li key={row.id}><button disabled={row.self || (!admin && row.roles.includes('head_nurse'))}
            onClick={()=>{setPerson(row);setMessage('')}}>{row.name}
            <small>{row.active ? row.roles.map(role=>positions[role]).join(' · ') || row.speciality : 'Неактивен'}</small>
          </button></li>)}</ul>
      </>}
    </>}
    <p role="status">{busy ? 'Загрузка…' : message}</p>
  </div>
}
