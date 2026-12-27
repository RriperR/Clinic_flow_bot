import { useState } from 'react'
import { Link } from 'react-router-dom'
import {
  UsersRound,
  ChevronRight,
  MessageSquareText,
  PackageOpen,
  ClipboardList,
  CalendarPlus,
  ChartColumn,
  Smartphone,
  X,
  Settings,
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
    <Link to={to} state={{ parent: '/home' }}>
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
      <div className="quick-tasks">
        <Action to="/feedback" label="Оценить коллегу" icon={MessageSquareText} count={pending} />
        <Action to="/tests" label="Мои тесты" icon={ListChecks} count={data?.length} />
        <Action to="/instruments" icon={PackageOpen} label="Инструменты" />
      </div>
      <div className="work-links">
        {data?.slice(0, 2).map(t => (
          <Action
            key={t.id}
            to={'/tests/' + t.id}
            label={(t.started ? 'Продолжить · ' : 'Пройти тест · ') + t.title}
            icon={ListChecks}
          />
        ))}
        {failed && <State retry={reload}>Не удалось проверить назначения</State>}
      </div>
    </>
  )
}

function InstallHint() {
  const [hidden, hide] = useState(() => {
    try {
      return localStorage.getItem('clinic-install-seen') === '1'
    } catch {
      return false
    }
  })
  function dismiss() {
    hide(true)
    try {
      localStorage.setItem('clinic-install-seen', '1')
    } catch {
      /* Private browsing */
    }
  }
  if (hidden) return null
  return (
    <div className="install-hint">
      <Link className="link" to="/profile" state={{ installation: true }} onClick={dismiss}>
        <Smartphone size={18} />
        Установить на телефон
      </Link>
      <button aria-label="Скрыть предложение установки" onClick={dismiss}>
        <X size={18} />
      </button>
    </div>
  )
}

export function Home({ data, installed }: { data: Profile; installed: boolean }) {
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
      <Tasks />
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
            {data.can_manage_roles && <Action to="/admin" icon={Settings} label="Настройки клиники" />}
          </div>
        </>
      )}
      <div className="work-links">
        <Action to="/reports/ratings" icon={MessageSquareText} label="Мои оценки" />
      </div>
      {!installed && <InstallHint />}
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
