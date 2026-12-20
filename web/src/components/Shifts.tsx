import { CalendarDays, Clock3, DoorOpen, Moon, Stethoscope, Sun } from 'lucide-react'
import type { Shift } from '../api'

function dayLabel(day: string, short = false) {
  const date = new Date(day + 'T12:00')
  return date.toLocaleDateString(
    'ru-RU',
    short ? { day: 'numeric', month: 'short' } : { weekday: 'long', day: 'numeric', month: 'long' },
  )
}

function Slot({ type }: Pick<Shift, 'type'>) {
  if (type === 'morning')
    return (
      <>
        <Sun />
        Утро
      </>
    )
  if (type === 'evening')
    return (
      <>
        <Moon />
        Вечер
      </>
    )
  return (
    <>
      <Clock3 />
      Смена
    </>
  )
}

const statuses = {
  planned: 'По графику',
  signed: 'Вы записаны',
  covered: 'Записан другой ассистент',
}

function Team({ team }: { team: NonNullable<Shift['team']> }) {
  return (
    <>
      <strong>{team.actual ? 'Записан ассистент · ' + team.actual : 'Пока никто не записался'}</strong>
      <span className="planned">По графику · {team.planned || 'Ассистент не назначен'}</span>
    </>
  )
}

export function NextShift({ shift }: { shift?: Shift }) {
  return (
    <article className="hero">
      <div className="kicker">
        <CalendarDays />
        Ближайшая смена
      </div>
      {shift ? (
        <>
          <h2>{dayLabel(shift.day)}</h2>
          <span className="slot">
            <Slot type={shift.type} />
          </span>
          <div className="assignment">
            {shift.team ? (
              <Team team={shift.team} />
            ) : (
              <strong>
                <Stethoscope />
                {shift.doctor || 'Врач не указан'}
              </strong>
            )}
            {shift.speciality && <span>{shift.speciality}</span>}
            {shift.status && <span>{statuses[shift.status]}</span>}
            <span>
              <DoorOpen />
              {shift.room ? 'Кабинет ' + shift.room : 'Кабинет уточняется'}
            </span>
          </div>
        </>
      ) : (
        <h2>Пока нет смен</h2>
      )}
    </article>
  )
}

export function ShiftList({ shifts }: { shifts: Shift[] }) {
  if (!shifts.length) return <p>Других смен в расписании пока нет.</p>
  return (
    <ul className="list">
      {shifts.map(item => (
        <li key={item.id}>
          <time dateTime={item.day}>
            {dayLabel(item.day, true)}
            <small>{new Date(item.day + 'T12:00').toLocaleDateString('ru', { weekday: 'short' })}</small>
          </time>
          <div className="doctor">
            {item.team ? <Team team={item.team} /> : <strong>{item.doctor || 'Врач не указан'}</strong>}
            {item.speciality && <small>{item.speciality}</small>}
            {item.status && <small className="shift-status">{statuses[item.status]}</small>}
            <small>{item.room ? 'Кабинет ' + item.room : 'Кабинет уточняется'}</small>
          </div>
          <span className={'slot ' + (item.type || '')}>
            <Slot type={item.type} />
          </span>
        </li>
      ))}
    </ul>
  )
}
