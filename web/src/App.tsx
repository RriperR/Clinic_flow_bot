import { Passkeys } from './components/Passkeys'
import { Avatar } from './components/Avatar'
import { SystemStatus } from './pages/SystemStatus'
import { Admin } from './pages/Admin'
import { DemoPicker, switchProfile, useDemo } from './components/Demo'
import { Instruments } from './pages/Instruments'
import { Feedback } from './pages/Feedback'
import { Quizzes } from './pages/Quizzes'
import { Link, Navigate, Route, Routes } from 'react-router-dom'
import { Navigation, usePagePosition } from './components/Navigation'
import { DialogProvider } from './components/Dialog'
import { WifiOff } from 'lucide-react'
import { ShiftsPage } from './pages/ShiftsPage'
import { Brand } from './components/Brand'
import { useSession } from './hooks/useSession'
import { useInstall } from './hooks/useInstall'
import { Results } from './quizzes/Results'
import { Reports } from './pages/Reports'
import { Directory } from './pages/Directory'
import { Home } from './pages/Home'
import { lazy, Suspense } from 'react'
import { Login } from './pages/Login'
import { ProfilePage } from './pages/ProfilePage'

const Knowledge = lazy(async () => ({ default: (await import('./pages/Knowledge')).Knowledge }))

export function App() {
  const { profile, failed, online, refresh, logout } = useSession()
  const installation = useInstall()
  const demo = useDemo()
  usePagePosition()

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
    <DialogProvider>
      <main className="cabinet">
        <header>
          <Link to="/home">
            <Brand />
          </Link>
          <Link to="/profile" aria-label="Открыть профиль">
            <Avatar photo={profile.avatar} name={profile.name || 'Я'} />
          </Link>
        </header>
        <DemoPicker demo={demo} />
        {notice}
        <Routes>
          <Route
            path="/home"
            element={
              <>
                {!demo?.preview && <Passkeys offer />}
                <Home data={profile} installed={installation.installed} />
              </>
            }
          />
          <Route path="/shifts" element={<ShiftsPage profile={profile} refresh={refresh} />} />
          <Route path="/instruments/:itemId?" element={<Instruments />} />
          <Route path="/feedback" element={<Feedback manager={profile.can_view_team} />} />
          <Route
            path="/tests/:testId?/:copyId?"
            element={<Quizzes worker={profile.worker_id} manager={profile.can_view_team} assign={false} />}
          />
          <Route
            path="/knowledge/:articleId?/:mode?"
            element={
              <Suspense fallback={<p role="status">Открываю базу знаний…</p>}>
                <Knowledge key={profile.worker_id} edit={profile.can_view_team} />
              </Suspense>
            }
          />
          <Route path="/reports/:view?" element={<Reports profile={profile} />} />
          <Route
            path="/profile"
            element={
              <ProfilePage
                refresh={refresh}
                preview={demo?.preview}
                user={profile}
                logout={demo?.preview ? () => switchProfile(0) : logout}
                installation={installation}
              />
            }
          />
          {profile.can_view_team && (
            <>
              <Route
                path="/directory/:personId?/:mode?"
                element={<Directory admin={profile.can_manage_roles} />}
              />
              <Route path="/results" element={<Results />} />
              <Route
                path="/test-library/:testId?/:copyId?"
                element={<Quizzes key="library" worker={profile.worker_id} manager library assign={false} />}
              />
              <Route
                path="/assign-test/:testId?/:copyId?"
                element={<Quizzes key="assign" worker={profile.worker_id} manager assign />}
              />
            </>
          )}
          {profile.can_manage_roles && <Route path="/admin/status" element={<SystemStatus />} />}
          {profile.can_manage_roles && <Route path="/admin" element={<Admin />} />}
          <Route path="*" element={<Navigate to="/home" replace />} />
        </Routes>
        <Navigation manager={profile.can_view_team} />
      </main>
    </DialogProvider>
  )
}
