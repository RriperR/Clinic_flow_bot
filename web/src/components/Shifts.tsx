import { CalendarDays, Clock3, DoorOpen, Moon, Stethoscope, Sun } from 'lucide-react'
import type { Shift } from '../api'

function dayLabel(day: string, short = false) {
  const date = new Date(day + 'T12:00')
  return date.toLocaleDateString('ru-RU', short
    ? { day: 'numeric', month: 'short' }
    : { weekday: 'long', day: 'numeric', month: 'long' })
}

function Slot({ type }: Pick<Shift, 'type'>) {
  if (type === 'morning') return <><Sun/>Утро</>
  if (type === 'evening') return <><Moon/>Вечер</>
  return <><Clock3/>Смена</>
}

export function NextShift({ shift }: { shift?: Shift }) {
  return <article className="hero">
    <div className="kicker"><CalendarDays/>Ближайшая смена</div>
    {shift ? <>
      <h2>{dayLabel(shift.day)}</h2>
      <span className="slot"><Slot type={shift.type}/></span>
      <div className="assignment">
        <strong><Stethoscope/>{shift.doctor || 'Врач не указан'}</strong>
        <span><DoorOpen/>{shift.room ? 'Кабинет ' + shift.room : 'Кабинет уточняется'}</span>
      </div>
    </> : <h2>Пока нет смен</h2>}
  </article>
}

export function ShiftList({ shifts }: { shifts: Shift[] }) {
  if (!shifts.length) return <p>Других смен в расписании пока нет.</p>
  return <ul className="list">
    {shifts.map(item => <li key={item.day + item.type}>
      <time dateTime={item.day}>{dayLabel(item.day, true)}
        <small>{new Date(item.day + 'T12:00').toLocaleDateString('ru', {weekday:'short'})}</small>
      </time>
      <div className="doctor"><strong>{item.doctor || 'Врач не указан'}</strong>
        <small>{item.room ? 'Кабинет ' + item.room : 'Кабинет уточняется'}</small>
      </div>
      <span className={'slot ' + (item.type || '')}><Slot type={item.type}/></span>
    </li>)}
  </ul>
}
