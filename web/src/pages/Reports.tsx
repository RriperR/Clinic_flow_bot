import { Link, Navigate, useParams } from 'react-router-dom'
import { UsersRound, ChevronRight, MessageSquareText, BookOpen, ClipboardList } from 'lucide-react'
import type { Profile } from '../api'
import { ReviewSummary } from '../reports/ReviewSummary'
import { ReviewJournal } from '../reports/ReviewJournal'
import { EmployeeShifts } from '../reports/ShiftReport'
import { Back } from '../components/Navigation'

export function Reports({ profile }: { profile: Profile }) {
  const { view } = useParams()
  if (view) {
    const journal = view === 'journal' && profile.can_manage_roles
    if (!journal && view !== 'ratings') return <Navigate to="/reports" replace />
    return (
      <div className="reports">
        <Back to="/reports">К отчётам</Back>
        <h1>{journal ? 'Журнал оценок' : 'Мои оценки'}</h1>
        {journal ? <ReviewJournal /> : <ReviewSummary />}
      </div>
    )
  }
  return (
    <div className="reports">
      <h1>Отчёты</h1>
      <div className="work-links">
        <Link to="/feedback">
          <ClipboardList />
          Оценить коллегу
          <ChevronRight />
        </Link>
        <Link to="/reports/ratings">
          <MessageSquareText />
          Мои оценки
          <ChevronRight />
        </Link>
        {profile.can_manage_roles && (
          <Link to="/reports/journal">
            <BookOpen />
            Журнал оценок
            <ChevronRight />
          </Link>
        )}
        {profile.can_view_team && (
          <Link to="/directory">
            <UsersRound />
            Статистика сотрудников
            <ChevronRight />
          </Link>
        )}
      </div>
      {(!profile.can_manage_roles || profile.roles.length > 0) && (
        <>
          <h2>Мои смены</h2>
          <EmployeeShifts roles={profile.roles} />
        </>
      )}
    </div>
  )
}
