import { ReviewSummary, ReviewJournal } from '../components/ReviewTools'
import { useEffect, useState } from 'react'
import { api, positions, type Employee, type Position, type Profile, request } from '../api'

const metrics = [
  ['shifts', 'Всего смен'],
  ['given', 'Отдано смен'],
  ['replacement', 'Выходов на замену'],
  ['manual', 'Выбрано вручную'],
] as const

const periods = { today:'Сегодня', week:'Неделя', month:'Месяц' } as const
type Period = keyof typeof periods
type Metric = typeof metrics[number][0]
type Range = { start:string; end:string }
type Details = {
  today:string
  starts:{ week:string; month:string }
  rows:{
    id:number; day:string; type:string|null; doctor:string|null; doctor_id:number|null; speciality:string|null; room:string|null
    actual:string|null; planned:string|null; metrics:Metric[]; manual:boolean
  }[]
}

const display = (date:string) => date.split('-').reverse().join('.')

function Summary({ worker }: { worker?:number }) {
  const [data,setData] = useState<Details>()
  const [range,setRange] = useState<Range>()
  const [metric,setMetric] = useState<Metric>('shifts')
  const [period,setPeriod] = useState<Period>('week')
  const [failed,setFailed] = useState(false)
  const [revision,setRevision] = useState(0)
  useEffect(()=>{
    let current = true
    const params = new URLSearchParams(range)
    if (worker !== undefined) params.set('worker_id',String(worker))
    setFailed(false)
    setData(undefined)
    request<Details>('staff/report?'+params).then(result=>{
      if (current) setData(result)
    }).catch(()=>{if (current) setFailed(true)})
    return ()=>{current=false}
  },[range,worker,revision])

  if (!data) return failed ? <button className="link" onClick={()=>setRevision(revision+1)}>Ошибка загрузки · Повторить</button>
    : <p role="status">Загружаю отчёт…</p>
  const starts = { today:data.today, ...data.starts }
  const columns:Period[] = range ? [period] : ['today','week','month']
  const filter = (key:Metric, col:Period) => data.rows.filter(row=>
    (range || row.day >= starts[col]) && row.metrics.includes(key))
  const rows = filter(metric,period)
  const doctors = new Map<string,{name:string;n:number}>()
  for (const row of filter('shifts',period)) {
    const name = row.doctor?.trim() || 'Врач не указан'
    const id=row.doctor_id===null?'legacy-'+name:String(row.doctor_id)
    doctors.set(id,{name:row.doctor_id===null?name:name+' · №'+id,n:(doctors.get(id)?.n??0)+1})
  }
  const start = range?.start ?? starts[period]
  const end = range?.end ?? data.today

  return <section className="summary shift-report">
    {range && <p>{display(start)} — {display(end)}</p>}
    <table>
      <thead><tr><th>Смены</th>{columns.map(col=><th key={col} scope="col">{range?'Итого':periods[col]}</th>)}</tr></thead>
      <tbody>{metrics.map(([key,title])=><tr key={key}>
        <th>{title}</th>
        {columns.map(col=><td key={col}><button aria-pressed={metric===key && period===col}
          aria-label={title+' · '+(range?'период':periods[col])}
          onClick={()=>{setMetric(key);setPeriod(col)}}>{filter(key,col).length}</button></td>)}
      </tr>)}</tbody>
    </table>
    <small>Нажмите на число, чтобы увидеть смены.</small>
    <div className="report-actions">
      <button aria-label="Обновить отчёт" onClick={()=>setRevision(revision+1)}>↻</button>
      {range && <button onClick={()=>setRange(undefined)}>Сбросить даты</button>}
    </div>
    <details key={period}>
      <summary>Выбрать даты ▾</summary>
      <form onSubmit={event=>{
        event.preventDefault()
        const form = new FormData(event.currentTarget)
        setRange({start:String(form.get('start')),end:String(form.get('end'))})
      }}>
        <label>С<input type="date" name="start" required max={data.today} defaultValue={start}
          onChange={event=>{
            const to = event.currentTarget.form?.elements.namedItem('end') as HTMLInputElement
            to.min = event.target.value
          }}/></label>
        <label>По<input type="date" name="end" required min={start} max={data.today} defaultValue={end}/></label>
        <button className="primary">Показать</button>
      </form>
    </details>
    <h3>{metrics.find(([key])=>key===metric)?.[1]}</h3>
    <p>{display(start)}{end!==start && ' — '+display(end)}</p>
    {metric==='shifts' && doctors.size>0 && <details>
      <summary>Смены по врачам ▾</summary>
      {[...doctors].sort((a,b)=>b[1].n-a[1].n).map(([id,{name,n}])=><p key={id}>{name} · {n}</p>)}
    </details>}
    {!rows.length && <p>За этот период таких смен нет.</p>}
    {rows.map(row=><article key={row.id}>
      <strong>{display(row.day)} · {row.type==='morning'?'Утро':row.type==='evening'?'Вечер':row.type || 'Смена'}</strong>
      <p>{row.doctor || 'Врач не указан'}{row.speciality && ' · '+row.speciality}{row.room && ' · каб. '+row.room}</p>
      <small>По графику · {row.planned || 'Не назначен'}</small>
      <small>По записи · {row.actual || 'Имя не указано'}</small>
      {row.manual && <small>Ручной выбор</small>}
    </article>)}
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
      <Summary key={selected.id} worker={selected.id}/>
      <ReviewSummary key={'review-'+selected.id} worker={selected.id}/>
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
    {props.profile.can_manage_roles && <ReviewJournal/>}
    <Summary/>
    <ReviewSummary/>
    {props.profile.can_view_team && <Team {...props}/>}
  </div>
}
