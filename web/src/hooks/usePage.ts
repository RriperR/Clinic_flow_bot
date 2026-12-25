import { useEffect, useState } from 'react'
import type { Profile } from '../api'

const pages = [
  'home',
  'shifts',
  'knowledge',
  'reports',
  'profile',
  'feedback',
  'instruments',
  'tests',
  'assign-test',
  'admin',
  'directory',
] as const
export type Page = (typeof pages)[number]

function currentPage(): Page {
  return pages.find(page => '#' + page === location.hash) ?? 'home'
}

export function usePage(profile?: Profile | null): Page {
  const [page, setPage] = useState(currentPage)
  useEffect(() => {
    const navigate = () => {
      setPage(currentPage())
      window.scrollTo(0, 0)
    }
    window.addEventListener('hashchange', navigate)
    return () => window.removeEventListener('hashchange', navigate)
  }, [])
  if ((page === 'directory' || page === 'assign-test') && !profile?.can_view_team) return 'home'
  if (page === 'admin' && !profile?.can_manage_roles) return 'home'
  return page
}
