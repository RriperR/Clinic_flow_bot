import { ArrowUpRight, MessageSquareText, PackageOpen, CalendarDays, CalendarRange } from 'lucide-react'
import { useEffect, useState } from 'react'
import { request, type Profile } from '../api'
import { NextShift, ShiftList } from '../components/Shifts'

export function Home({ data }: { data: Profile }) {
  const [pending,setPending] = useState(0)
  useEffect(()=>{
    let active=true
    const refresh=()=>{
      if (!document.hidden) request<{count:number}>('feedback/count')
        .then(result=>{if(active) setPending(result.count)}).catch(()=>{})
    }
    refresh()
    const timer=window.setInterval(refresh,60000)
    document.addEventListener('visibilitychange',refresh)
    return ()=>{active=false; window.clearInterval(timer); document.removeEventListener('visibilitychange',refresh)}
  },[data])
  return <>
    <h1>{data.name || 'Личный кабинет'}</h1>
    <p className="role">{data.role || 'Сотрудник'}</p>
    <NextShift shift={data.shifts[0]}/>
    <div className="stats">
      <article><CalendarRange/><b>{data.week}</b><small>Смен с начала недели</small></article>
      <article><CalendarDays/><b>{data.month}</b><small>Смен с начала месяца</small></article>
    </div>
    <div className="work-links">
      <a href="#feedback"><MessageSquareText/>Оценить коллегу{pending>0 && <b>{pending}</b>}<ArrowUpRight/></a>
      <a href="#instruments"><PackageOpen/>Инструменты<ArrowUpRight/></a>
    </div>
    {data.shifts.length > 1 && <>
      <div className="heading"><h2>Дальше по графику</h2>
        <a href="#shifts">Все<ArrowUpRight size={17}/></a>
      </div>
      <ShiftList shifts={data.shifts.slice(1, 3)}/>
    </>}
  </>
}
