import { Link } from 'react-router-dom'
import { UsersRound, ChevronRight } from 'lucide-react'
import type { Profile } from '../api'
import { ReviewSummary } from '../reports/ReviewSummary'
import { ReviewJournal } from '../reports/ReviewJournal'
import { EmployeeShifts } from '../reports/ShiftReport'

export function Reports({ profile }: { profile: Profile }) {
  return (
    <div className="reports">
      <h1>Отчёты</h1>
      {profile.can_view_team && (
        <>
          <div className="work-links">
            <Link to="/directory">
              <UsersRound />
              Смены и оценки сотрудников
              <ChevronRight />
            </Link>
          </div>
          {profile.can_manage_roles && <ReviewJournal />}
        </>
      )}
      <h2>Моя статистика</h2>
      <ReviewSummary />
      <EmployeeShifts roles={profile.roles} />
    </div>
  )
}
