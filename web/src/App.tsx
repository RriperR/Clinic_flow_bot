import { useEffect, useState } from 'react'
import { CalendarDays, House, UserRound, WifiOff } from 'lucide-react'
import { Brand } from './components/Brand'
import { ShiftList } from './components/Shifts'
import { useSession } from './hooks/useSession'
import { useInstall } from './hooks/useInstall'
import { Home } from './pages/Home'
import { Login } from './pages/Login'
import { ProfilePage, initials } from './pages/ProfilePage'

const tabs = [
  { id: 'home', title: 'Главная', icon: House },
  { id: 'shifts', title: 'Смены', icon: CalendarDays },
  { id: 'profile', title: 'Профиль', icon: UserRound },
]

function currentTab() {
  return tabs.find(tab => '#' + tab.id === location.hash)?.id ?? 'home'
}

export function App() {
  const { profile, failed, online, refresh, logout } = useSession()
  const installation = useInstall()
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
  if (!profile) return <>{notice}<Login refresh={refresh}/></>

  return <main className="cabinet">
    <header>
      <a href="#home"><Brand/></a>
      <a href="#profile" aria-label="Открыть профиль" className="avatar">{initials(profile.name)}</a>
    </header>
    {notice}
    {tab === 'home' && <Home data={profile}/>}
    {tab === 'shifts' && <>
      <h1>Мои смены</h1>
      <p className="role">Ближайшие смены по графику</p>
      <ShiftList shifts={profile.shifts}/>
    </>}
    {tab === 'profile' && <ProfilePage user={profile} logout={logout} installation={installation}/>}
    <nav aria-label="Основное меню">
      {tabs.map(({ id, title, icon: Icon }) =>
        <a key={id} href={'#' + id} aria-current={tab === id ? 'page' : undefined}>
          <Icon/>{title}
        </a>)}
    </nav>
  </main>
}
