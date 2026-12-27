import { Avatar } from './Avatar'
import { roomLabel, shiftLabel } from '../shifts'
import { Clock3, Moon, Sun } from 'lucide-react'
import type { Shift } from '../api'

function dayLabel(day: string, short = false) {
  const date = new Date(day + 'T12:00')
  return date.toLocaleDateString(
    'ru-RU',
    short ? { day: 'numeric', month: 'short' } : { weekday: 'long', day: 'numeric', month: 'long' },
  )
}

function Slot({ type }: Pick<Shift, 'type'>) {
  const Icon = type === 'morning' ? Sun : type === 'evening' ? Moon : Clock3
  return (
    <>
      <Icon />
      {shiftLabel(type)}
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
      <strong>
        <Avatar photo={team.actual_avatar} />
        {team.actual
          ? 'Записан ассистент · ' + team.actual
          : team.assistant_required === false
            ? 'Ассистент не требуется'
            : 'Пока никто не записался'}
      </strong>
      <span className="planned">
        <Avatar photo={team.planned_avatar !== team.actual_avatar ? team.planned_avatar : undefined} />
        {team.assistant_required === false
          ? team.actual
            ? 'По графику ассистент не требуется'
            : ''
          : 'По графику · ' + (team.planned || 'Ассистент не назначен')}
      </span>
    </>
  )
}

export function NextShift({ shift }: { shift: Shift }) {
  return (
    <article className="hero">
      <div className="hero-line">
        <span>Ближайшая смена · {dayLabel(shift.day, true)}</span>
        <span className="slot">
          <Slot type={shift.type} />
        </span>
      </div>
      <h2>
        <Avatar photo={shift.avatar} />
        {shift.doctor || 'Врач не указан'}
      </h2>
      <div className="hero-line">
        {roomLabel(shift.room)} {shift.status && <b>{statuses[shift.status]}</b>}
      </div>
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
            {item.team ? (
              <Team team={item.team} />
            ) : (
              <strong>
                <Avatar photo={item.avatar} />
                {item.doctor || 'Врач не указан'}
              </strong>
            )}
            {item.speciality && <small>{item.speciality}</small>}
            {item.status && <small className="shift-status">{statuses[item.status]}</small>}
            <small>{roomLabel(item.room)}</small>
          </div>
          <span className={'slot ' + (item.type || '')}>
            <Slot type={item.type} />
          </span>
        </li>
      ))}
    </ul>
  )
}
