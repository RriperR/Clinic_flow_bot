import { useEffect, useState, type FormEvent, type ReactNode } from 'react'
import { ArrowLeft, ArrowRight, CircleHelp, ChevronDown, Phone, Send } from 'lucide-react'
import { api, ApiError, type Profile } from '../api'
import { Brand } from '../components/Brand'

type Props = { picker: ReactNode; refresh: () => Promise<Profile | null | undefined> }

export function Login({ refresh, picker }: Props) {
  const [phone, setPhone] = useState('')
  const [code, setCode] = useState('')
  const [challenge, setChallenge] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [deadline, setDeadline] = useState(0)
  const [wait, setWait] = useState(0)

  useEffect(() => {
    if (!deadline) return
    const update = () => {
      const remaining = Math.max(0, Math.ceil((deadline - Date.now()) / 1000))
      setWait(remaining)
      if (!remaining) setDeadline(0)
    }
    update()
    const timer = window.setInterval(update, 1000)
    return () => window.clearInterval(timer)
  }, [deadline])

  function submit(event: FormEvent) {
    event.preventDefault()
    void authenticate(Boolean(challenge))
  }

  async function authenticate(verify: boolean) {
    if (busy) return
    setError('')
    setBusy(true)
    try {
      if (!verify) {
        if (wait) return
        const value = phone.replace(/[\s()-]/g, '')
        if (!/^(?:\+?7|8)?\d{10}$/.test(value)) {
          setError('Проверьте номер. После +7 должно быть 10 цифр.')
          return
        }
        const result = await api.send(value)
        setChallenge(result.challenge)
        setCode('')
        setDeadline(Date.now() + 60000)
      } else {
        await api.verify(challenge, code)
        if (!(await refresh())) setError('Не удалось открыть кабинет. Обновите страницу.')
      }
    } catch (e) {
      if (e instanceof ApiError && e.status === 429) {
        setError('Слишком много попыток. Повторите через минуту.')
        return
      }
      setError(
        e instanceof ApiError && e.status === 401
          ? 'Код неверный или истёк. Проверьте код или запросите новый.'
          : 'Не удалось связаться с сервером. Попробуйте ещё раз.',
      )
    } finally {
      setBusy(false)
    }
  }

  function back() {
    setChallenge('')
    setError('')
    setCode('')
  }

  return (
    <main className="login">
      <div className="welcome">
        <Brand />
        <h1>
          Кабинет
          <br />
          сотрудника
        </h1>
      </div>
      <div className="login-panel">
        {picker}
        <form onSubmit={submit}>
          {challenge && (
            <button type="button" className="link" onClick={back} disabled={busy}>
              <ArrowLeft size={17} />
              Изменить номер
            </button>
          )}
          <h2>{challenge ? 'Код из Telegram' : 'Вход по телефону'}</h2>
          <p>
            {challenge
              ? `Если номер •••• ${phone.replace(/\D/g, '').slice(-4)} привязан к боту, код придёт в Telegram. Он действует 5 минут.`
              : 'Введите номер из списка сотрудников. Бот клиники пришлёт код в Telegram.'}
          </p>
          {challenge ? (
            <input
              key="code"
              className="code"
              aria-label="Шестизначный код"
              inputMode="numeric"
              autoComplete="one-time-code"
              value={code}
              onChange={e => setCode(e.target.value.replace(/\D/g, '').slice(0, 6))}
              required
              pattern="[0-9]{6}"
              placeholder="000000"
              autoFocus
            />
          ) : (
            <label className="phone">
              <Phone size={20} />
              <input
                key="phone"
                aria-label="Номер телефона"
                type="tel"
                autoComplete="tel"
                maxLength={32}
                placeholder="+7 (900) 000-00-00"
                value={phone}
                required
                onChange={e => setPhone(e.target.value)}
              />
            </label>
          )}
          {error && <p role="alert">{error}</p>}
          <button className="primary" disabled={busy || (!challenge && wait > 0)}>
            {busy ? 'Подождите…' : challenge ? 'Войти' : wait ? `Повтор через ${wait} с` : 'Получить код'}
            {challenge ? <ArrowRight /> : <Send size={19} />}
          </button>
          {challenge && (
            <button
              type="button"
              className="link resend"
              disabled={busy || wait > 0}
              onClick={() => authenticate(false)}
            >
              {wait ? `Повтор через ${wait} с` : 'Отправить ещё раз'}
            </button>
          )}
        </form>
        <details>
          <summary>
            <CircleHelp size={20} />
            {challenge ? 'Код не пришёл?' : 'Как войти впервые?'}
            <ChevronDown />
          </summary>
          <p>
            Откройте личный чат с ботом клиники, отправьте <b>/start</b> и нажмите «Поделиться номером».
            Вернитесь сюда и запросите код на тот же номер.
          </p>
        </details>
      </div>
    </main>
  )
}
