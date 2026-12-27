import type { Profile } from '../api'
import { ActiveShift } from '../components/ActiveShift'
import { ShiftList } from '../components/Shifts'

export function ShiftsPage({ profile, refresh }: { profile: Profile; refresh: () => Promise<unknown> }) {
  const active = profile.can_take_shifts || profile.can_manage_roles
  const personal = profile.can_take_shifts || profile.roles.includes('doctor')
  return (
    <>
      <h1>{personal ? 'Мои смены' : 'Управление сменами'}</h1>
      {active && <ActiveShift refresh={refresh} />}
      {personal && (
        <>
          <div className="heading">
            <p className="role">Ближайшие смены по графику</p>
            {!active && (
              <button className="link" onClick={refresh}>
                Обновить
              </button>
            )}
          </div>
          <ShiftList shifts={profile.shifts} />
        </>
      )}
    </>
  )
}
