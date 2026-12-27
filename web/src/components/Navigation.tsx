import { useLayoutEffect, useRef, type ReactNode } from 'react'
import { Link, useLocation, useNavigate } from 'react-router-dom'
import {
  ArrowLeft,
  BarChart3,
  BookOpen,
  CalendarDays,
  House,
  UserRound,
  UsersRound,
  Inbox,
  LoaderCircle,
  CircleAlert,
} from 'lucide-react'

const tabs = [
  { to: '/home', title: 'Главная', icon: House },
  { to: '/shifts', title: 'Смены', icon: CalendarDays },
  { to: '/knowledge', title: 'Знания', icon: BookOpen },
  { to: '/reports', title: 'Отчёты', icon: BarChart3 },
]
export function Navigation({ manager }: { manager: boolean }) {
  const { pathname } = useLocation()
  const menu = [...tabs]
  if (manager) menu.splice(2, 0, { to: '/directory', title: 'Сотрудники', icon: UsersRound })
  else menu.push({ to: '/profile', title: 'Профиль', icon: UserRound })
  return (
    <nav aria-label="Основное меню">
      {menu.map(({ to, title, icon: Icon }) => (
        <Link
          key={to}
          to={to}
          aria-current={
            pathname.split('/')[1] === to.slice(1) ||
            (to === '/knowledge' && /^\/(tests|assign-test|results|test-library)/.test(pathname))
              ? 'page'
              : undefined
          }
        >
          <Icon />
          {title}
        </Link>
      ))}
    </nav>
  )
}

export function Back({ to, children }: { to: string; children: ReactNode }) {
  const { state } = useLocation()
  const navigate = useNavigate()
  if (state?.parent === to)
    return (
      <button type="button" className="back link" onClick={() => navigate(-1)}>
        <ArrowLeft size={18} />
        {children}
      </button>
    )
  return (
    <Link className="back link" to={to} replace>
      <ArrowLeft size={18} />
      {children}
    </Link>
  )
}

export function useOpen() {
  const navigate = useNavigate()
  const { pathname } = useLocation()
  return (to: string) => navigate(to, { state: { parent: pathname } })
}

export function usePagePosition() {
  const { key } = useLocation()
  const positions = useRef(new Map<string, number>())
  useLayoutEffect(() => {
    const title = Array.from(document.querySelectorAll('main h1'))
      .find(h => !h.closest('[hidden]'))
      ?.textContent?.trim()
    document.title = title && !document.querySelector('.dashboard') ? title + ' · Clinic Flow' : 'Clinic Flow'
    history.scrollRestoration = 'manual'
    const remember = () => positions.current.set(key, window.scrollY)
    const top = positions.current.get(key) ?? 0
    window.scrollTo(0, top)
    window.addEventListener('scroll', remember)
    return () => window.removeEventListener('scroll', remember)
  }, [key])
}

export function State({
  children,
  retry,
  empty = false,
}: {
  children: ReactNode
  retry?: () => void
  empty?: boolean
}) {
  const Icon = retry ? CircleAlert : empty ? Inbox : LoaderCircle
  return (
    <div className="view-state" role={retry ? 'alert' : 'status'}>
      <Icon size={20} aria-hidden="true" />
      <span>{children}</span>
      {retry && (
        <button className="link" onClick={retry}>
          Повторить
        </button>
      )}
    </div>
  )
}
