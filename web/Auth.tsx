import { Dashboard, type Profile } from './Dashboard'
import { useEffect, useState, type FormEvent, type ReactNode } from 'react'

async function api(path: string, body?: object) {
  const result = await fetch('/api/auth/' + path, body ? {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', 'X-Clinic-Flow': '1' },
    body: JSON.stringify(body),
  } : {})
  if (result.status === 401 && path === 'me') return null
  if (!result.ok) throw new Error(String(result.status))
  return result.json()
}

export function Auth({children}: {children: ReactNode}) {
  const [profile, setProfile] = useState<Profile | null>(null)
  const [phone, setPhone] = useState('')
  const [challenge, setChallenge] = useState('')
  const [code, setCode] = useState('')
  const [wait, setWait] = useState(0)
  const [busy, setBusy] = useState(true)
  const [error, setError] = useState('')

  useEffect(() => {
    api('me').then(setProfile)
      .catch(() => setError('Не удалось проверить вход. Проверьте соединение.'))
      .finally(() => setBusy(false))
  }, [])
  useEffect(() => {
    if (!wait) return
    const id = setTimeout(() => setWait(wait - 1), 1000)
    return () => clearTimeout(id)
  }, [wait])

  async function act(action: 'request' | 'verify' | 'logout') {
    setError('')
    setBusy(true)
    try {
      if (action === 'request') {
        const result = await api(action, { phone })
        setChallenge(result.challenge)
        setWait(60)
        setCode('')
      } else {
        await api(action, action === 'verify' ? { code, challenge } : {})
        if (action === 'logout') {
          setProfile(null)
          setWait(0)
        } else {
          const user = await api('me')
          if (!user) throw new Error('session')
          setProfile(user)
        }
        setChallenge('')
        setCode('')
        setPhone('')
      }
    } catch (e) {
      setError(e instanceof Error && e.message === '401'
        ? 'Код неверный или истёк. Проверьте его или запросите новый.'
        : 'Сервис недоступен. Попробуйте позже.')
    } finally {
      setBusy(false)
    }
  }

  function submit(event: FormEvent) {
    event.preventDefault()
    if (!busy) void act(challenge ? 'verify' : 'request')
  }

  if (profile) return <>
    <Dashboard data={profile}/>
    {error && <p role="alert">{error}</p>}
    <button disabled={busy} onClick={() => act('logout')}>Выйти</button>
    {children}
  </>

  return <form onSubmit={submit}>
    {challenge ? <>
      <label htmlFor="code">Код из Telegram</label>
      <p>Если номер {phone} привязан к боту, код придёт в Telegram. Он действует 5 минут.</p>
      <input key="code" id="code" inputMode="numeric" autoComplete="one-time-code"
        value={code} onChange={e => setCode(e.target.value.replace(/\D/g, ''))}
        required pattern="[0-9]{6}" maxLength={6} placeholder="000000" autoFocus/>
    </> : <>
      <label htmlFor="phone">Вход по номеру телефона</label>
      <p>Введите номер из списка сотрудников. Код придёт в Telegram.</p>
      <input key="phone" id="phone" type="tel" autoComplete="tel" maxLength={32}
        placeholder="+7 (900) 000-00-00" value={phone} required
        onChange={e => setPhone(e.target.value)}
        onInput={e => e.currentTarget.setCustomValidity(
          /^(?:\+?7|8)?\d{10}$/.test(e.currentTarget.value.replace(/[\s()-]/g, ''))
          ? '' : 'Проверьте номер телефона')}/>
    </>}
    {!challenge && <p>Ещё не зарегистрированы в боте? Отправьте ему <b>/start</b> и поделитесь своим номером.</p>}
    {error && <p role="alert">{error}</p>}
    <button disabled={busy || (!challenge && wait > 0)}>
      {busy ? 'Подождите…' : challenge ? 'Войти' : wait ? 'Запрос через ' + wait + ' с' : 'Получить код в Telegram'}
    </button>
    {challenge && <div>
      <button type="button" disabled={busy} onClick={() => {
        setChallenge(''); setError(''); setCode('')
      }}>Изменить номер</button>
      <button type="button" disabled={busy || wait > 0} onClick={() => act('request')}>
        {wait ? 'Повтор через ' + wait + ' с' : 'Отправить ещё раз'}
      </button>
    </div>}
  </form>
}
