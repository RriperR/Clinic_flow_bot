import { useEffect, useState } from 'react'
import { api, type ActiveSlot } from '../api'

export function ActiveShift({ refresh }: { refresh: () => Promise<unknown> }) {
  const [data, setData] = useState<ActiveSlot>()
  const [message, setMessage] = useState('')
  const [busy, setBusy] = useState(false)
  const [doctor, setDoctor] = useState('')

  async function reload() {
    try {
      setData(await api.slot())
      setDoctor('')
    } catch {
      setData(undefined)
      setMessage('Не удалось получить текущую смену.')
    }
  }

  useEffect(() => { void reload() }, [])

  async function change(action: 'take'|'manual'|'cancel'|'create'|'delete', target: number, question: string) {
    if (!data || busy || !confirm(question)) return
    setBusy(true)
    try {
      await api.changeSlot({ day:data.day, slot:data.slot, action, target, position_id:action==='manual'||action==='create'?target:undefined })
      setMessage('Изменения сохранены')
    } catch {
      setMessage('Не удалось изменить смену. Проверьте актуальное расписание.')
    } finally {
      await Promise.all([reload(),refresh()])
      setBusy(false)
    }
  }

  return <section className="active-shift">
    <h2>{data?.slot ? (data.slot === 'morning' ? 'Утренняя смена' : 'Вечерняя смена') : 'Текущая смена'}</h2>
    <p role="status">{busy ? 'Сохраняем…' : message}</p>
    {data && !data.slot && <p>Сейчас нет активной смены.</p>}
    {data?.slot && <>
      {data.assistant && (data.current ? <>
        <p>Вы записаны к врачу {data.current.name}</p>
        <button className="logout" disabled={busy}
          onClick={() => change('cancel',data.current!.id,'Отменить вашу запись на текущую смену?')}>Отменить запись</button>
      </> : <>
        <p>Выберите врача по расписанию</p>
        {data.free.map(item => <button key={item.shift_id} className="choice" disabled={busy}
          onClick={() => change('take',item.shift_id,'Выбрать смену — '+item.label+'?')}>{item.label}</button>)}
        {!data.free.length && <p>Свободных мест нет.</p>}
      </>)}
      {(data.manager || (data.assistant && !data.current)) && data.doctors.length > 0 && <>
        <select className="phone" aria-label="Врач" value={doctor} onChange={e=>setDoctor(e.target.value)}>
          <option value="">Выбрать врача вручную</option>
          {data.doctors.map(d => <option key={d.id} value={d.id}>{d.name}</option>)}
        </select>
        {data.assistant && !data.current && <button className="primary" disabled={!doctor || busy}
          onClick={() => change('manual',Number(doctor),'Записаться к выбранному врачу, даже если его нет в графике?')}>Записаться</button>}
        {data.manager && <button className="link" disabled={!doctor || busy}
          onClick={() => change('create',Number(doctor),'Создать смену для выбранного врача?')}>Создать смену</button>}
      </>}
      {data.manager && <details><summary>Управление сменами</summary>
        {data.slots.map(row => <button key={row.id} className="choice" disabled={busy}
          onClick={()=>change('delete',row.id,'Удалить смену '+row.name+(row.occupied?' вместе с записью ассистента?':'?'))}>
          Удалить · {row.name} {row.occupied && '(занято)'}</button>)}
      </details>}
    </>}
    <button className="link" disabled={busy} onClick={()=>{setMessage(''); void reload()}}>Обновить</button>
  </section>
}
