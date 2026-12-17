import { useState } from 'react'
import { CalendarDays } from 'lucide-react'

export type Profile = {
  name: string | null
  role: string | null
  week: number
  month: number
  shifts: {
    doctor: string | null
    room: string | null
    day: string
    type: string | null
  }[]
}

function slot(type: string | null) {
  if (type === 'morning') return 'Утро'
  if (type === 'evening') return 'Вечер'
  return 'Смена'
}

export function Dashboard({ data }: { data: Profile }) {
  const [index, select] = useState(0)
  const shift = data.shifts[index] ?? data.shifts[0]
  return <aside>
    <small>{data.role || 'Сотрудник'}</small>
    <h2>{data.name || 'Личный кабинет'}</h2>
    <h3>Ближайшие смены</h3>
    {shift ? <>
      <nav aria-label="Выбрать смену">{data.shifts.map((item, i) =>
        <button key={item.day + item.type} aria-pressed={item === shift} onClick={() => select(i)}>
          {new Date(item.day + 'T12:00').toLocaleDateString('ru', {day:'numeric', month:'short'})}
          <br/>{slot(item.type)}
        </button>)}</nav>
      <article aria-live="polite">
        <h2><CalendarDays size={20}/>{shift.doctor || 'Врач не указан'}</h2>
        {shift.room ? 'Кабинет ' + shift.room : 'Кабинет уточняется'} · {slot(shift.type)}
      </article>
    </> : <article>Предстоящих смен нет</article>}
    <div className="counts">
      <article><strong>{data.week}</strong>Смен за неделю</article>
      <article><strong>{data.month}</strong>Смен за месяц</article>
    </div>
  </aside>
}
