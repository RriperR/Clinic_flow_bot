import type { Profile } from '../api'
import { ActiveShift } from '../components/ActiveShift'
import { ShiftList } from '../components/Shifts'

export function ShiftsPage({ profile, refresh }: { profile: Profile; refresh: () => Promise<unknown> }) {
  return (
    <>
      <h1>Мои смены</h1>
      {(profile.can_take_shifts || profile.can_manage_roles) && <ActiveShift refresh={refresh} />}
      <div className="heading">
        <p className="role">Ближайшие смены по графику</p>
        {profile.roles.includes('doctor') && (
          <button className="link" onClick={refresh}>
            Обновить
          </button>
        )}
      </div>
      <ShiftList shifts={profile.shifts} />
    </>
  )
}
