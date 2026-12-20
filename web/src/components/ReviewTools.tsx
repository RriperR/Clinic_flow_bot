import { useState } from 'react'
import { request } from '../api'

type Ratings = {
  period:string
  ratings:{title:string;question:string;month:number|null;half:number|null;total:number;count:number}[]
  comments:{title:string;question:string;value:string}[]
}

export function ReviewSummary({worker}:{worker?:number}) {
  const [data,setData] = useState<Ratings>()
  const [failed,setFailed] = useState(false)
  const [busy,setBusy] = useState(false)
  async function load() {
    setFailed(false)
    setBusy(true)
    try { setData(await request<Ratings>('feedback/summary'+(worker===undefined?'':'?worker_id='+worker))) }
    catch { setFailed(true) }
    finally { setBusy(false) }
  }
  return <details className="reviews" onToggle={e=>{if(e.currentTarget.open) void load()}}>
    <summary>{worker===undefined?'Как меня оценивают коллеги':'Оценки коллег'} ▾</summary>
    <p>Обновление 8-го числа за предыдущий месяц. Ответы на вопрос видны, только если за месяц ответили хотя бы три разных коллеги.</p>
    {failed ? <button className="link" onClick={()=>void load()}>Не удалось загрузить · Повторить</button> :
      busy ? <p>Загружаю…</p> : data && <>
        {!data.ratings.length && !data.comments.length && <p>Пока нет опубликованных ответов.</p>}
        {data.ratings.map((r,i)=><article key={i}>
          <small>{r.title}</small><strong>{r.question}</strong>
          <p>{data.period} · {r.month??'—'}　6 месяцев · {r.half??'—'}</p>
          <p>За всё время · {r.total} из 5 ({r.count} оценок)</p>
        </article>)}
        {data.comments.length>0 && <h3>Отзывы за {data.period}</h3>}
        {data.comments.map((r,i)=><article key={i}><strong>{r.question}</strong><p>{r.value}</p></article>)}
      </>}
  </details>
}

type Preview = {
  pairs:{id:number;day:string;doctor:string;assistant:string;targets:string[]}[]
  skipped:number
  templates:{id:number;title:string;questions:{text:string}[]}[]
}

export function ReviewLaunch({refresh}:{refresh:()=>void}) {
  const [data,setData]=useState<Preview>()
  const [busy,setBusy]=useState(false)
  const [message,setMessage]=useState('')
  async function load(body?:object) {
    setBusy(true)
    setMessage('')
    try {
      if(body) {
        const result=await request<{count:number}>('feedback/assign',body)
        setMessage('Назначено анкет · '+result.count)
        refresh()
      }
      setData(await request<Preview>('feedback/preview'))
    } catch {setMessage('Не удалось выполнить запрос. Обновите список.')}
    finally {setBusy(false)}
  }
  return <details className="reviews" onToggle={e=>{if(e.currentTarget.open) void load()}}>
    <summary>Назначить анкеты вручную ▾</summary>
    <p>Анкеты выдаются автоматически в 14:00 и 21:00 по Москве. Здесь доступны оставшиеся завершённые смены за сегодня и вчера. Одна оценка в каждом направлении за день.</p>
    <button className="link" disabled={busy} onClick={()=>void load()}>Обновить список</button>
    {message && <p role="status">{message}</p>}
    <details>
      <summary>Новая анкета ▾</summary>
      <form className="editor" onSubmit={async e=>{
        e.preventDefault()
        const form=e.currentTarget
        const values=new FormData(form)
        setBusy(true)
        try {
          await request('feedback/templates',{title:values.get('title'),questions:values.getAll('question'),
            ratings:values.getAll('kind').map(k=>k==='rating')})
          form.reset()
          await load()
          setMessage('Анкета создана')
        } catch {setMessage('Проверьте вопросы и уникальность названия.')}
        finally {setBusy(false)}
      }}>
        <label>Название<input name="title" maxLength={100} required/></label>
        {[1,2,3,4,5].map(i=><label key={i}>Вопрос {i}
          <input required name="question" maxLength={500}/>
          <select name="kind" defaultValue={i<4?'rating':'text'}>
            <option value="rating">Оценка от 1 до 5</option><option value="text">Текст</option>
          </select>
        </label>)}
        <small>После сохранения вопросы изменить нельзя. Для новой версии создайте другую анкету.</small>
        <button disabled={busy} className="primary">Сохранить анкету</button>
      </form>
    </details>
    {data && <>
      {data.skipped>0 && <p>Не удалось сопоставить сотрудников в сменах · {data.skipped}. Проверьте ФИО и должности.</p>}
      {!data.templates.length ? <p>Нет анкет. Создайте первую анкету.</p> :
      !data.pairs.length ? <p>Новых пар для оценки пока нет.</p> :
      <form className="editor" onSubmit={e=>{
        e.preventDefault()
        const values=new FormData(e.currentTarget)
        const shifts=values.getAll('shift').map(Number)
        if(!shifts.length) {setMessage('Выберите пары');return}
        void load({shifts,for_doctor:Number(values.get('doctor')),for_assistant:Number(values.get('assistant'))})
      }}>
        {['doctor','assistant'].map(kind=><label key={kind}>
          {kind==='doctor'?'Ассистент оценивает врача':'Врач оценивает ассистента'}
          <select required name={kind} defaultValue=""><option disabled value="">Выберите анкету</option>
            {data.templates.map(t=><option key={t.id} value={t.id}>{t.title}</option>)}
          </select>
        </label>)}
        {data.templates.map(t=><details key={t.id}><summary>{t.title} ▾</summary>
          {t.questions.map((q,i)=><p key={i}>{i+1}. {q.text}</p>)}</details>)}
        {data.pairs.map(p=><label key={p.id} className="pair">
          <input type="checkbox" name="shift" value={p.id}/>
          <span>{p.day.split('-').reverse().join('.')} · {p.doctor} / {p.assistant}
            <small>{p.targets.length===2?'Взаимная оценка':p.targets[0]==='doctor'?'Оценка врача':'Оценка ассистента'}</small>
          </span>
        </label>)}
        <button disabled={busy} className="primary">Назначить выбранным парам</button>
      </form>}
    </>}
  </details>
}

type Entry = {
  id:number
  author:string|null
  recipient:string|null
  title:string|null
  day:string|null
  submitted:string|null
  responses:{question:string|null; value:string|null}[]
}

export function ReviewJournal() {
  const [rows,setRows]=useState<Entry[]>([])
  const [more,setMore]=useState(false)
  const [busy,setBusy]=useState(false)
  const [failed,setFailed]=useState(false)
  const [filters,setFilters]=useState({author:'',recipient:''})
  const [submitted,setSubmitted]=useState(filters)
  async function load(before?:number) {
    setBusy(true)
    setFailed(false)
    if(before===undefined) {setSubmitted(filters); setRows([]); setMore(false)}
    try {
      const result=await request<{items:Entry[];more:boolean}>('feedback/journal',{...(before===undefined?filters:submitted),before})
      setRows(old=>before===undefined?result.items:[...old,...result.items])
      setMore(result.more)
    } catch {setFailed(true)}
    finally {setBusy(false)}
  }
  return <details className="reviews summary" onToggle={e=>{if(e.currentTarget.open && !busy) void load()}}>
    <summary>Все оценки с авторами ▾</summary>
    <p>Только для администраторов. Ответы видны сразу после отправки.</p>
    <form className="editor" onSubmit={e=>{e.preventDefault(); void load()}}>
      <label>Кто оценил<input type="search" placeholder="ФИО автора" disabled={busy} value={filters.author}
        onChange={e=>setFilters({...filters,author:e.target.value})}/></label>
      <label>Кого оценили<input type="search" placeholder="ФИО сотрудника" disabled={busy} value={filters.recipient}
        onChange={e=>setFilters({...filters,recipient:e.target.value})}/></label>
      <button className="primary" disabled={busy}>Показать ответы</button>
    </form>
    {rows.map(row=><article key={row.id}>
      <strong>{row.author || 'Автор неизвестен'} → {row.recipient || 'Сотрудник неизвестен'}</strong>
      <small>{row.title} · Смена {row.day?.split('-').reverse().join('.') || 'без даты'}</small>
      {row.submitted && <p>Отправлено {new Date(row.submitted).toLocaleString('ru-RU')}</p>}
      <details>
        <summary>Оценки и комментарии ▾</summary>
        {row.responses.map((item,i)=><div key={i}>
          <p>{item.question || 'Вопрос '+(i+1)}</p><strong>{item.value || '—'}</strong>
        </div>)}
      </details>
    </article>)}
    {busy ? <p role="status">Загружаю…</p> : failed ? <p role="alert">Ошибка загрузки. Повторите запрос.</p>
      : !rows.length && <p>Нет ответов по запросу.</p>}
    {more && <button className="link" disabled={busy} onClick={()=>void load(rows[rows.length-1].id)}>Показать ещё</button>}
  </details>
}
