import { useEffect, useState } from 'react'
import { api, ApiError, request, type Employee } from '../api'

type Question = { text:string; options:string[] }
type Attempt = {
  id:number; version:number; title:string; questions:Question[]
  answers:(number|null)[]; done:boolean
}
type Result = {id:number; worker:number; quiz:number; name:string; score:number|null; total:number; title:string}
const blank = () => ({text:'', options:['',''], correct:0})

function Launch({staff,submit,busy}:{
  staff:Employee[]; submit:(data:object)=>void; busy:boolean
}) {
  const [questions,setQuestions] = useState([blank()])
  function change(index:number, patch:Partial<ReturnType<typeof blank>>) {
    setQuestions(questions.map((q,i)=>i===index ? {...q,...patch} : q))
  }
  return <form className="editor" onSubmit={event=>{
    event.preventDefault()
    const form = new FormData(event.currentTarget)
    submit({questions,title:form.get('title'),workers:form.getAll('worker').map(Number)})
  }}>
    <label>Название<input name="title" required maxLength={150}/></label>
    {questions.map((q,i)=><fieldset key={i}>
      <legend>Вопрос {i+1}</legend>
      <textarea required maxLength={1000} aria-label="Вопрос" value={q.text} onChange={e=>change(i,{text:e.target.value})}/>
      <p>Отметьте верный ответ</p>
      {q.options.map((o,j)=><label key={j}>
        <input type="radio" name={'key'+i} checked={q.correct===j} onChange={()=>change(i,{correct:j})}/>
        <input type="text" required maxLength={150} placeholder={'Вариант '+(j+1)} value={o}
          onChange={e=>change(i,{options:q.options.map((v,k)=>k===j?e.target.value:v)})}/>
        {q.options.length>2 && <button type="button" aria-label="Удалить вариант"
          onClick={()=>change(i,{options:q.options.filter((_,k)=>k!==j),correct:0})}>×</button>}
      </label>)}
      {q.options.length<8 && <button type="button" className="link" onClick={()=>change(i,{options:[...q.options,'']})}>+ Вариант</button>}
      {questions.length>1 && <button type="button" className="choice" onClick={()=>setQuestions(questions.filter((_,k)=>k!==i))}>Убрать вопрос</button>}
    </fieldset>)}
    {questions.length<50 && <button type="button" className="link" onClick={()=>setQuestions([...questions,blank()])}>+ Вопрос</button>}
    <fieldset><legend>Кому назначить</legend>
      {staff.map(s=><label key={s.id}><input type="checkbox" name="worker" value={s.id}/>{s.name}</label>)}
    </fieldset>
    <button className="primary" disabled={busy}>Назначить тест</button>
  </form>
}

export function Quizzes({manager}:{manager:boolean}) {
  const [mine,setMine] = useState<Attempt[]>([])
  const [results,setResults] = useState<Result[]>([])
  const [staff,setStaff] = useState<Employee[]>([])
  const [creating,setCreating] = useState(false)
  const [busy,setBusy] = useState(false)
  const [message,setMessage] = useState('')
  async function run(action:()=>Promise<void>) {
    setBusy(true)
    setMessage('')
    try { await action() }
    catch (e) {
      setMessage(e instanceof ApiError && e.status===422
        ? 'Проверьте вопросы, варианты ответов и выбор сотрудников.'
        : 'Обновите страницу и проверьте состояние теста.')
    } finally { setBusy(false) }
  }
  async function load() {
    setMine(await request<Attempt[]>('quizzes'))
    if (manager) setResults(await request<Result[]>('quizzes/results'))
  }
  useEffect(()=>{void run(load)},[manager])
  function save(a:Attempt, finish:boolean) {
    if (finish && !window.confirm('Сдать тест? Изменить ответы после сдачи нельзя.')) return
    void run(async()=>{
      await request('quizzes/'+a.id,{answers:a.answers,version:a.version,finish})
      setMine(old=>old.map(t=>t.id===a.id ? {...t,done:finish,version:a.version+1}:t))
      setMessage(finish?'Тест сдан':'Черновик сохранён')
      if (manager) setResults(await request<Result[]>('quizzes/results'))
    })
  }
  return <div className="reports quizzes">
    <a className="link" href="#knowledge">← База знаний</a>
    <h1>Тестирование</h1>
    {manager && <button className="choice" disabled={busy} onClick={()=>void run(async()=>{
      if (!creating) setStaff(await api.staff())
      setCreating(!creating)
    })}>{creating?'Отменить создание':'+ Создать тест'}</button>}
    {creating && <Launch staff={staff} busy={busy} submit={data=>void run(async()=>{
      await request('quizzes',data)
      setCreating(false)
      await load()
      setMessage('Тест назначен')
    })}/>}
    {message && <p role="status">{message}</p>}
    {!creating && <>
      <h2>Мои тесты</h2>
      {!busy && !mine.length && <p>Вам пока не назначили тесты</p>}
      {mine.map(a=><article key={a.id} className="summary">
        <strong>{a.title}</strong>
        {a.done ? <p>Сдан</p> : <>
          <p>Одна попытка. Перед выходом сохраните черновик.</p>
          {a.questions.map((q,i)=><fieldset key={i} disabled={busy}>
            <legend>{q.text}</legend>
            {q.options.map((o,j)=><label key={j}>
              <input type="radio" name={a.id+'-'+i} checked={a.answers[i]===j}
                onChange={()=>setMine(mine.map(t=>t===a ? {...a,answers:a.answers.map((v,k)=>k===i?j:v)}:t))}/>{o}
            </label>)}
          </fieldset>)}
          <button className="link" disabled={busy} onClick={()=>save(a,false)}>Сохранить черновик</button>
          <button className="primary" disabled={busy||a.answers.includes(null)} onClick={()=>save(a,true)}>Сдать тест</button>
        </>}
      </article>)}
      {manager && <><h2>Результаты сотрудников</h2>
        <button className="link" disabled={busy} onClick={()=>void run(load)}>Обновить результаты</button>
        {!results.length && <p>Пока нет назначенных тестов.</p>}
        {[...new Set(results.map(r=>r.quiz))].map(id=>{
          const group = results.filter(r=>r.quiz===id)
          const remaining = staff.filter(s=>!group.some(r=>r.worker===s.id))
          return <article className="summary" key={id}>
            <strong>{group[0].title}</strong>
            <small> · Сдали {group.filter(r=>r.score!==null).length} из {group.length}</small>
            {group.map(r=><p key={r.id}>{r.name} · {r.score===null?'Не сдан':r.score+' из '+r.total}</p>)}
            <details onToggle={e=>{
              if(e.currentTarget.open) void run(async()=>setStaff(await api.staff()))
            }}>
              <summary>Назначить другим сотрудникам ▾</summary>
              {!remaining.length ? <small>{busy?'Загрузка…':'Нет новых получателей'}</small> :
              <form onSubmit={event=>{
                event.preventDefault()
                const form=event.currentTarget
                const workers=new FormData(form).getAll('worker').map(Number)
                if(!workers.length) {setMessage('Выберите сотрудников');return}
                void run(async()=>{
                  await request('quizzes/'+id+'/assign',{workers})
                  form.closest('details')?.removeAttribute('open')
                  await load()
                  setMessage('Тест назначен')
                })
              }}>
                <fieldset><legend>Ещё не получали этот тест</legend>
                  {remaining.map(s=><label key={s.id}><input type="checkbox" name="worker" value={s.id}/>{s.name}</label>)}
                </fieldset>
                <button className="primary" disabled={busy}>Назначить</button>
              </form>}
            </details>
          </article>
        })}
      </>}
    </>}
  </div>
}
