import { clearDraft } from '../quizzes/draft'
import { useNavigate } from 'react-router-dom'
import { useCallback, useEffect, useRef, useState } from 'react'
import { api, type Profile } from '../api'

export function useSession() {
  const navigate = useNavigate()
  const [profile, setProfile] = useState<Profile | null>()
  const [failed, setFailed] = useState(false)
  const [online, setOnline] = useState(navigator.onLine)
  const version = useRef(0)

  const refresh = useCallback(async () => {
    const current = ++version.current
    setFailed(false)
    try {
      const result = await api.profile()
      if (current === version.current) setProfile(result)
      return result
    } catch {
      if (current === version.current) setFailed(true)
      return undefined
    }
  }, [])

  useEffect(() => {
    void refresh()
    const resume = () => {
      if (document.visibilityState === 'visible') void refresh()
    }
    const sessionEvents = 'BroadcastChannel' in window ? new BroadcastChannel('clinic-session') : null
    if (sessionEvents) sessionEvents.onmessage = resume
    const reconnect = () => {
      setOnline(true)
      resume()
    }
    const disconnect = () => setOnline(false)
    document.addEventListener('visibilitychange', resume)
    window.addEventListener('online', reconnect)
    window.addEventListener('offline', disconnect)
    return () => {
      sessionEvents?.close()
      document.removeEventListener('visibilitychange', resume)
      window.removeEventListener('online', reconnect)
      window.removeEventListener('offline', disconnect)
    }
  }, [refresh])

  async function logout(all = false) {
    await api.logout(all)
    clearDraft()
    version.current++
    setProfile(null)
    setFailed(false)
    if ('BroadcastChannel' in window) {
      const channel = new BroadcastChannel('clinic-session')
      channel.postMessage('logout')
      channel.close()
    }
    void navigate('/home', { replace: true })
  }

  return { profile, online, failed, refresh, logout }
}
