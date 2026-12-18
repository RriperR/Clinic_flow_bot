import { Admin } from './pages/Admin'
import { DemoPicker, switchProfile, useDemo } from './components/Demo'
import { Instruments } from './pages/Instruments'
import { Feedback } from './pages/Feedback'
import { Quizzes } from './pages/Quizzes'
import { useEffect, useState } from 'react'
import { BarChart3, BookOpen, CalendarDays, House, UserRound, WifiOff } from 'lucide-react'
import { ActiveShift } from './components/ActiveShift'
import { Brand } from './components/Brand'
import { ShiftList } from './components/Shifts'
import { useSession } from './hooks/useSession'
import { useInstall } from './hooks/useInstall'
import { Reports } from './pages/Reports'
import { Directory } from './pages/Directory'
import { Home } from './pages/Home'
import { Knowledge } from './pages/Knowledge'
import { Login } from './pages/Login'
import { ProfilePage, initials } from './pages/ProfilePage'

const tabs = [
  { id: 'home', title: 'Главная', icon: House },
  { id: 'shifts', title: 'Смены', icon: CalendarDays },
  { id: 'knowledge', title: 'Знания', icon: BookOpen },
  { id: 'reports', title: 'Отчёты', icon: BarChart3 },
  { id: 'profile', title: 'Профиль', icon: UserRound },
]

function currentTab() {
  if (location.hash === '#admin') return 'admin'
  if (location.hash === '#feedback') return 'feedback'
  if (location.hash === '#instruments') return 'instruments'
  if (location.hash === '#tests') return 'tests'
  if (location.hash === '#directory') return 'directory'
  return tabs.find(tab => '#' + tab.id === location.hash)?.id ?? 'home'
}

export function App() {
  const { profile, failed, online, refresh, logout } = useSession()
  const installation = useInstall()
  const demo = useDemo()
  const [tab, setTab] = useState(currentTab)
  useEffect(() => {
    const navigate = () => {
      setTab(currentTab())
      window.scrollTo(0, 0)
    }
    window.addEventListener('hashchange', navigate)
    return () => window.removeEventListener('hashchange', navigate)
  }, [])

  const notice = (!online || failed) && <div role="status" className="notice">
    <WifiOff size={17}/>{!online ? 'Нет соединения' : 'Не удалось обновить данные'}
    <button onClick={refresh}>Повторить</button>
  </div>

  if (profile === undefined) return <main className="loading">
    <Brand/>{notice || <p role="status">Проверяем вход…</p>}
  </main>
  if (!profile) return <>{notice}<Login refresh={refresh} picker={<DemoPicker demo={demo}/>}/></>

  return <main className="cabinet">
    <header>
      <a href="#home"><Brand/></a>
      <a href="#profile" aria-label="Открыть профиль" className="avatar">{initials(profile.name)}</a>
    </header>
    <DemoPicker demo={demo}/>
    {notice}
    {tab === 'admin' && (profile.can_manage_roles ? <Admin/> : <Home data={profile}/>)}
    {tab === 'directory' && profile.can_view_team && <Directory admin={profile.can_manage_roles}/>}
    {(tab === 'home' || (tab === 'directory' && !profile.can_view_team)) && <Home data={profile}/>}
    {tab === 'shifts' && <>
      <h1>Мои смены</h1>
      {(profile.can_take_shifts || profile.can_manage_roles) && <ActiveShift refresh={refresh}/>}
      <div className="heading">
        <p className="role">Ближайшие смены по графику</p>
        {profile.roles.includes('doctor') && <button className="link" onClick={refresh}>Обновить</button>}
      </div>
      <ShiftList shifts={profile.shifts}/>
    </>}
    {tab === 'instruments' && <Instruments/>}
    {tab === 'feedback' && <Feedback manager={profile.can_view_team}/>}
    {tab === 'tests' && <Quizzes manager={profile.can_view_team}/>}
    {tab === 'knowledge' && <Knowledge edit={profile.can_view_team}/>}
    {tab === 'reports' && <Reports profile={profile} refresh={refresh}/>}
    {tab === 'profile' && <ProfilePage user={profile} logout={demo?.preview ? ()=>switchProfile(0) : logout} installation={installation}/>}
    <nav aria-label="Основное меню">
      {tabs.map(({ id, title, icon: Icon }) =>
        <a key={id} href={'#' + id} aria-current={tab === id ? 'page' : undefined}>
          <Icon/>{title}
        </a>)}
    </nav>
  </main>
}
