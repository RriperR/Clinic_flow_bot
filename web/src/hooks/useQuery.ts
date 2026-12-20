import { useEffect, useState } from 'react'
import { request } from '../api'

// Key the result by URL and revision so an old response never appears under a new employee or period.
export function useQuery<T>(path: string) {
  const [revision, setRevision] = useState(0)
  const [result, setResult] = useState<{ path: string; revision: number; data?: T; failed: boolean }>()
  useEffect(() => {
    let current = true
    request<T>(path).then(
      data => {
        if (current) setResult({ path, revision, data, failed: false })
      },
      () => {
        if (current) setResult({ path, revision, failed: true })
      },
    )
    return () => {
      current = false
    }
  }, [path, revision])
  const active = result?.path === path && result.revision === revision ? result : undefined
  return { data: active?.data, failed: active?.failed, reload: () => setRevision(n => n + 1) }
}
