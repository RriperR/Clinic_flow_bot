import {
  UsersRound,
  ArrowUpRight,
  MessageSquareText,
  PackageOpen,
  ClipboardList,
  CalendarDays,
  CalendarRange,
} from 'lucide-react'
import { usePendingReviews } from '../hooks/usePendingReviews'
import type { Profile } from '../api'
import { NextShift, ShiftList } from '../components/Shifts'

export function Home({ data }: { data: Profile }) {
  const doctor = data.roles.includes('doctor')
  const pending = usePendingReviews()
  return (
    <>
      <h1>{data.name || 'Личный кабинет'}</h1>
      <p className="role">{data.role || 'Сотрудник'}</p>
      <NextShift shift={data.shifts[0]} />
      {doctor && <small>Смены врача с записью ассистента</small>}
      <div className="stats">
        <article>
          <CalendarRange />
          <b>{data.week}</b>
          <small>Смен с начала недели</small>
        </article>
        <article>
          <CalendarDays />
          <b>{data.month}</b>
          <small>Смен с начала месяца</small>
        </article>
      </div>
      <div className="work-links">
        {data.can_view_team && (
          <a href="#directory">
            <UsersRound />
            Сотрудники
            <ArrowUpRight />
          </a>
        )}
        <a href="#feedback">
          <MessageSquareText />
          Оценить коллегу{pending > 0 && <b>{pending}</b>}
          <ArrowUpRight />
        </a>
        {data.can_view_team && (
          <a href="#assign-test">
            <ClipboardList />
            Назначить тест
            <ArrowUpRight />
          </a>
        )}
        <a href="#instruments">
          <PackageOpen />
          Инструменты
          <ArrowUpRight />
        </a>
      </div>
      {data.shifts.length > 1 && (
        <>
          <div className="heading">
            <h2>Дальше по графику</h2>
            <a href="#shifts">
              Все
              <ArrowUpRight size={17} />
            </a>
          </div>
          <ShiftList shifts={data.shifts.slice(1, 3)} />
        </>
      )}
    </>
  )
}
