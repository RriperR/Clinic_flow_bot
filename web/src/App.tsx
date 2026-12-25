import { Passkeys } from './components/Passkeys'
import { Avatar } from './components/Avatar'
import { Admin } from './pages/Admin'
import { DemoPicker, switchProfile, useDemo } from './components/Demo'
import { Instruments } from './pages/Instruments'
import { Feedback } from './pages/Feedback'
import { Quizzes } from './pages/Quizzes'
import { usePage, type Page } from './hooks/usePage'
import { BarChart3, BookOpen, CalendarDays, House, UserRound, WifiOff } from 'lucide-react'
import { ShiftsPage } from './pages/ShiftsPage'
import { Brand } from './components/Brand'
import { useSession } from './hooks/useSession'
import { useInstall } from './hooks/useInstall'
import { Reports } from './pages/Reports'
import { Directory } from './pages/Directory'
import { Home } from './pages/Home'
import { Knowledge } from './pages/Knowledge'
import { Login } from './pages/Login'
import { ProfilePage } from './pages/ProfilePage'

const tabs = [
  { id: 'home', title: 'Главная', icon: House },
  { id: 'shifts', title: 'Смены', icon: CalendarDays },
  { id: 'knowledge', title: 'Знания', icon: BookOpen },
  { id: 'reports', title: 'Отчёты', icon: BarChart3 },
  { id: 'profile', title: 'Профиль', icon: UserRound },
] satisfies { id: Page; title: string; icon: typeof House }[]

export function App() {
  const { profile, failed, online, refresh, logout } = useSession()
  const installation = useInstall()
  const demo = useDemo()
  const tab = usePage(profile)

  const notice = (!online || failed) && (
    <div role="status" className="notice">
      <WifiOff size={17} />
      {!online ? 'Нет соединения' : 'Не удалось обновить данные'}
      <button onClick={refresh}>Повторить</button>
    </div>
  )

  if (profile === undefined)
    return (
      <main className="loading">
        <Brand />
        {notice || <p role="status">Проверяем вход…</p>}
      </main>
    )
  if (!profile)
    return (
      <>
        {notice}
        <Login refresh={refresh} picker={<DemoPicker demo={demo} />} />
      </>
    )

  return (
    <main className="cabinet">
      <header>
        <a href="#home">
          <Brand />
        </a>
        <a href="#profile" aria-label="Открыть профиль">
          <Avatar photo={profile.avatar} name={profile.name || 'Я'} />
        </a>
      </header>
      <DemoPicker demo={demo} />
      {notice}
      {!demo?.preview && tab === 'home' && <Passkeys offer />}
      {tab === 'admin' && <Admin />}
      {tab === 'directory' && <Directory admin={profile.can_manage_roles} />}
      {tab === 'home' && <Home data={profile} />}
      {tab === 'shifts' && <ShiftsPage profile={profile} refresh={refresh} />}
      {tab === 'instruments' && <Instruments />}
      {tab === 'feedback' && <Feedback manager={profile.can_view_team} />}
      {(tab === 'tests' || tab === 'assign-test') && (
        <Quizzes manager={profile.can_view_team} assign={tab === 'assign-test'} />
      )}
      {tab === 'knowledge' && <Knowledge edit={profile.can_view_team} />}
      {tab === 'reports' && <Reports profile={profile} refresh={refresh} />}
      {tab === 'profile' && (
        <ProfilePage
          refresh={refresh}
          preview={demo?.preview}
          user={profile}
          logout={demo?.preview ? () => switchProfile(0) : logout}
          installation={installation}
        />
      )}
      <nav aria-label="Основное меню">
        {tabs.map(({ id, title, icon: Icon }) => (
          <a key={id} href={'#' + id} aria-current={tab === id ? 'page' : undefined}>
            <Icon />
            {title}
          </a>
        ))}
      </nav>
    </main>
  )
}
