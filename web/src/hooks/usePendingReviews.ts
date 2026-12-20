import { useEffect, useState } from 'react'
import { request } from '../api'

export function usePendingReviews() {
  const [pending, setPending] = useState(0)
  useEffect(() => {
    let active = true
    const refresh = () => {
      if (!document.hidden)
        request<{ count: number }>('feedback/count')
          .then(result => {
            if (active) setPending(result.count)
          })
          .catch(() => {})
    }
    refresh()
    const timer = window.setInterval(refresh, 60000)
    document.addEventListener('visibilitychange', refresh)
    return () => {
      active = false
      window.clearInterval(timer)
      document.removeEventListener('visibilitychange', refresh)
    }
  }, [])
  return pending
}
