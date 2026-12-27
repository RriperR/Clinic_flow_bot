import { Link } from 'react-router-dom'
import {
  UsersRound,
  ChevronRight,
  MessageSquareText,
  PackageOpen,
  ClipboardList,
  CalendarPlus,
  ChartColumn,
  BookOpen,
  ListChecks,
  type LucideIcon,
} from 'lucide-react'
import { usePendingReviews } from '../hooks/usePendingReviews'
import { useQuery } from '../hooks/useQuery'
import type { Profile } from '../api'
import { NextShift, ShiftList } from '../components/Shifts'
import { Today } from '../components/Today'
import { State } from '../components/Navigation'

function Action({
  to,
  icon: Icon,
  label,
  count,
}: {
  to: string
  icon: LucideIcon
  label: string
  count?: number
}) {
  return (
    <Link to={to}>
      <Icon />
      <span>{label}</span>
      {!!count && <b>{count}</b>}
      <ChevronRight />
    </Link>
  )
}

function Tasks() {
  const pending = usePendingReviews()
  const { data, failed, reload } =
    useQuery<{ id: number; title: string; started: boolean }[]>('quizzes/pending')
  return (
    <>
      <h2>Мои задачи</h2>
      <div className="work-links">
        <Action to="/feedback" label="Оценить коллегу" icon={MessageSquareText} count={pending} />
        {data?.slice(0, 2).map(t => (
          <Action
            key={t.id}
            to={'/tests/' + t.id}
            label={(t.started ? 'Продолжить · ' : 'Пройти тест · ') + t.title}
            icon={ListChecks}
          />
        ))}
        {failed && <State retry={reload}>Не удалось проверить назначения</State>}
        {(!data?.length || data.length > 2) && (
          <Action to="/tests" label="Мои тесты" icon={ListChecks} count={data?.length} />
        )}
      </div>
    </>
  )
}

export function Home({ data }: { data: Profile }) {
  const doctor = data.roles.includes('doctor')
  const assistant = data.can_take_shifts
  const team = data.can_view_team
  const today = data.shifts.filter(s => s.day === data.today && s.team)
  const next = data.shifts.find(s => !s.team && !s.finished && s.status !== 'covered')
  const personal = doctor || assistant
  return (
    <div className="dashboard">
      <h1>{data.name || 'Личный кабинет'}</h1>
      <p className="role">
        {[data.can_manage_roles ? 'Администратор' : '', data.role].filter(Boolean).join(' · ') || 'Сотрудник'}
      </p>
      {team && <Today key={data.today} />}
      {assistant && (
        <>
          {next ? <NextShift shift={next} /> : <p>Нет предстоящих смен по графику.</p>}
          <Link className="primary" to="/shifts">
            <CalendarPlus />
            {next?.status === 'signed' && next.day === data.today
              ? 'Мои смены и запись'
              : 'Записаться на смену'}
          </Link>
        </>
      )}
      {doctor && (
        <>
          <div className="heading">
            <h2>Приём сегодня</h2>
            <Link to="/shifts">
              Все смены <ChevronRight size={17} />
            </Link>
          </div>
          {today.length ? <ShiftList shifts={today} /> : <p>Сегодня приёмов по графику нет.</p>}
        </>
      )}
      {team && (
        <>
          <h2>Управление</h2>
          <div className="work-links">
            <Action to="/directory" icon={UsersRound} label="Сотрудники" />
            <Action to="/assign-test" icon={ClipboardList} label="Назначить тест" />
            <Action to="/results" icon={ChartColumn} label="Результаты тестирования" />
            <Action to="/knowledge" icon={BookOpen} label="Управление базой знаний" />
          </div>
        </>
      )}
      <Tasks />
      <div className="work-links">
        <Action to="/instruments" icon={PackageOpen} label="Инструменты" />
        <Action to="/reports/ratings" icon={MessageSquareText} label="Мои оценки" />
      </div>
      {personal && (
        <Link className="summary personal-counts" to="/reports">
          <b>{doctor ? 'Смены врача по графику' : 'Мои смены'}</b>
          <span>
            За неделю · {data.week}　За месяц · {data.month}
          </span>
          <ChevronRight size={18} />
        </Link>
      )}
    </div>
  )
}
