import { useEffect, useState, type FormEvent, type ReactNode } from 'react'
import { ArrowLeft, ArrowRight, Fingerprint, Phone } from 'lucide-react'
import { ApiError, type Profile } from '../api'
import { auth, supportsKeys, type PhoneMethod, type Challenge, type Method } from '../auth'
import { Brand } from '../components/Brand'

type Props = { picker: ReactNode; refresh: () => Promise<Profile | null | undefined> }

const labels = {
  telegram: [
    'Код в Telegram',
    'Получить код',
    'Откройте чат с ботом клиники, нажмите /start и поделитесь номером телефона.',
  ],
  flash_call: [
    'Входящий звонок',
    'Заказать звонок',
    'Введите последние четыре цифры номера входящего звонка. Отвечать не нужно.',
  ],
  call_check: [
    'Позвонить самому',
    'Получить номер',
    'Для проверки передадим введённый номер в SMS.RU. Позвоните с него и вернитесь в приложение.',
  ],
}

function message(error: unknown) {
  if (error instanceof ApiError) {
    if (error.status === 429) return 'Лимит попыток исчерпан. Попробуйте позже.'
    if (error.status === 401) return 'Код неверный или время истекло. Проверьте код или повторите вход.'
    if (error.status === 409)
      return 'Проверка недоступна. Сверьте номер с карточкой сотрудника и повторите через минуту.'
    if (error.status === 422) return 'Укажите российский мобильный номер.'
  }
  return 'Не удалось выполнить вход. Попробуйте ещё раз или выберите другой способ.'
}

export function Login({ refresh, picker }: Props) {
  const [methods, setMethods] = useState<Method[]>([])
  const [method, setMethod] = useState<PhoneMethod>()
  const [phone, setPhone] = useState('')
  const [code, setCode] = useState('')
  const [ticket, setTicket] = useState<Challenge>()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [deadline, setDeadline] = useState(0)
  const [wait, setWait] = useState(0)
  const [expired, setExpired] = useState(false)
  const [bot, setBot] = useState('')
  const [retryMethods, reload] = useState(0)
  const [methodsFailed, fail] = useState(false)
  useEffect(() => {
    let current = true
    fail(false)
    auth
      .methods()
      .then(({ methods, bot_username }) => {
        if (!current) return
        const usable = methods.filter(m => m !== 'passkey' || supportsKeys)
        setMethods(usable)
        if (!usable.length) {
          fail(true)
          return
        }
        if (bot_username && /^[a-zA-Z0-9_]{5,32}$/.test(bot_username)) setBot('https://t.me/' + bot_username)
        setMethod(usable.find(m => m !== 'passkey'))
      })
      .catch(() => {
        if (current) fail(true)
      })
    return () => {
      current = false
    }
  }, [retryMethods])
  useEffect(() => {
    if (!methodsFailed) return
    const retry = () => reload(i => i + 1)
    window.addEventListener('online', retry)
    return () => window.removeEventListener('online', retry)
  }, [methodsFailed])
  useEffect(() => {
    if (!deadline) return
    const update = () => {
      const seconds = Math.max(0, Math.ceil((deadline - Date.now()) / 1000))
      setWait(seconds)
      if (!seconds) setDeadline(0)
    }
    update()
    const timer = window.setInterval(update, 1000)
    return () => window.clearInterval(timer)
  }, [deadline])

  useEffect(() => {
    if (!ticket?.number) return
    const challenge = ticket.challenge
    let cancelled = false
    let timer = 0
    const end = Date.now() + 300000
    async function poll() {
      if (cancelled) return
      if (Date.now() >= end) {
        setExpired(true)
        setError('Время звонка истекло. Запросите новый номер.')
        return
      }
      if (!document.hidden) {
        try {
          const result = await auth.status(challenge)
          if (cancelled) return
          setError('')
          if (result.status === 'confirmed') {
            await refresh()
            return
          }
        } catch (e) {
          if (cancelled) return
          if (e instanceof ApiError && [401, 403, 429].includes(e.status)) {
            setExpired(true)
            setError(e.status === 401 ? 'Время звонка истекло. Запросите новый номер.' : message(e))
            return
          }
          setError('Проверка временно недоступна. Повторяем…')
        }
      }
      if (!cancelled) timer = window.setTimeout(poll, 5000)
    }
    timer = window.setTimeout(poll, 4000)
    return () => {
      cancelled = true
      window.clearTimeout(timer)
    }
  }, [ticket, refresh])

  async function run(action: () => Promise<void>) {
    if (busy) return
    setBusy(true)
    setError('')
    try {
      await action()
    } catch (e) {
      setError(
        e instanceof Error && e.name === 'NotAllowedError'
          ? 'Вход отменён. Попробуйте ещё раз или войдите по телефону.'
          : message(e),
      )
    } finally {
      setBusy(false)
    }
  }
  async function send() {
    if (!method || wait) return
    const value = phone.replace(/[\s()-]/g, '')
    if (!/^(?:\+?7|8)?\d{10}$/.test(value)) {
      setError('Проверьте номер. После +7 должно быть 10 цифр.')
      return
    }
    setTicket(await auth.send(value, method))
    setExpired(false)
    setCode('')
    setDeadline(Date.now() + 60000)
  }
  function submit(e: FormEvent) {
    e.preventDefault()
    if (ticket?.number) return
    void run(async () => {
      if (!ticket) return send()
      await auth.verify(ticket.challenge, code)
      await refresh()
    })
  }
  const digits = method === 'flash_call' ? 4 : 6
  const choices = methods.filter(m => m !== 'passkey')
  const retry = wait ? 'Повтор через ' + wait + ' с' : 'Запросить ещё раз'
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
          {!ticket && methods.includes('passkey') && supportsKeys && (
            <button
              type="button"
              className="primary passkey-login"
              disabled={busy}
              onClick={() =>
                run(async () => {
                  await auth.login()
                  await refresh()
                })
              }
            >
              <Fingerprint />
              Войти с ключом доступа
            </button>
          )}
          {method && (
            <>
              {ticket && (
                <button
                  type="button"
                  className="link"
                  disabled={busy}
                  onClick={() => {
                    setTicket(undefined)
                    setError('')
                    setCode('')
                  }}
                >
                  <ArrowLeft size={17} />
                  Изменить способ или номер
                </button>
              )}
              <h2>{ticket ? labels[method][0] : 'Вход по телефону'}</h2>
              {!ticket ? (
                <>
                  {choices.length > 1 && (
                    <div className="auth-options" role="group" aria-label="Способ подтверждения">
                      {choices.map(m => (
                        <button
                          type="button"
                          disabled={busy}
                          key={m}
                          aria-pressed={method === m}
                          onClick={() => {
                            setMethod(m)
                            setError('')
                          }}
                        >
                          {labels[m][0]}
                        </button>
                      ))}
                    </div>
                  )}
                  {method === 'telegram' ? (
                    <p>
                      Если входите впервые,{' '}
                      {bot ? (
                        <a className="bot-link" href={bot} target="_blank" rel="noreferrer">
                          откройте бота клиники
                        </a>
                      ) : (
                        'откройте чат с ботом клиники'
                      )}
                      , нажмите /start и поделитесь номером телефона.
                    </p>
                  ) : (
                    <p>{labels[method][2]}</p>
                  )}
                  <label className="phone">
                    <Phone size={20} />
                    <input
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
                </>
              ) : ticket.number ? (
                <>
                  {!expired && (
                    <>
                      <p>Позвоните с номера •••• {phone.replace(/\D/g, '').slice(-4)} в течение 5 минут.</p>
                      <a className="primary call-number" href={'tel:' + ticket.number}>
                        <Phone size={18} />
                        {ticket.number}
                      </a>
                      {ticket.backup && (
                        <a className="link" href={'tel:' + ticket.backup}>
                          Запасной номер {ticket.backup}
                        </a>
                      )}
                      <p role="status">Вернитесь после звонка. Вход произойдёт автоматически.</p>
                    </>
                  )}
                </>
              ) : (
                <>
                  <p>
                    {method === 'telegram'
                      ? 'Если номер привязан к боту, код придёт в Telegram.'
                      : labels[method][2]}{' '}
                    Номер •••• {phone.replace(/\D/g, '').slice(-4)}. Код действует 5 минут.
                  </p>
                  <input
                    key="code"
                    className="code"
                    aria-label={'Код из ' + digits + ' цифр'}
                    inputMode="numeric"
                    autoComplete="one-time-code"
                    value={code}
                    onChange={e => setCode(e.target.value.replace(/\D/g, '').slice(0, digits))}
                    required
                    pattern={'[0-9]{' + digits + '}'}
                    placeholder={'0'.repeat(digits)}
                    autoFocus
                  />
                </>
              )}
              {ticket && method === 'telegram' && (
                <details>
                  <summary>Код не пришёл?</summary>
                  <p>
                    Проверьте номер и{' '}
                    {bot ? (
                      <a className="bot-link" href={bot} target="_blank" rel="noreferrer">
                        чат с ботом
                      </a>
                    ) : (
                      'чат с ботом'
                    )}
                    . Отправьте свой контакт через /start и запросите код повторно. Если это не помогло,
                    обратитесь к администратору клиники.
                  </p>
                </details>
              )}
              {!ticket?.number && (
                <button className="primary" disabled={busy || (!ticket && wait > 0)}>
                  {busy ? 'Подождите…' : ticket ? 'Войти' : wait ? retry : labels[method][1]}
                  <ArrowRight />
                </button>
              )}
              {ticket && (!ticket.number || expired) && (
                <button
                  type="button"
                  className="link resend"
                  disabled={busy || wait > 0}
                  onClick={() => run(send)}
                >
                  {retry}
                </button>
              )}
            </>
          )}
          {methodsFailed && (
            <div role="alert">
              <p>Способы входа недоступны. Проверьте соединение или обратитесь к администратору клиники.</p>
              <button className="primary" type="button" onClick={() => reload(i => i + 1)}>
                Повторить
              </button>
            </div>
          )}
          {!methodsFailed && !methods.length && !error && <p>Загружаем способы входа…</p>}
          {error && <p role="alert">{error}</p>}
        </form>
      </div>
    </main>
  )
}
