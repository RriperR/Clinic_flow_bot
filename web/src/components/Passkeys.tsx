import { useDialog } from '../components/Dialog'
import { useEffect, useState } from 'react'
import { ChevronDown, Fingerprint } from 'lucide-react'
import { auth, supportsKeys } from '../auth'
import { ApiError } from '../api'

export function Passkeys({ offer = false }: { offer?: boolean }) {
  const { confirm } = useDialog()
  const [info, setInfo] = useState<Awaited<ReturnType<typeof auth.info>>>()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [label, setLabel] = useState('')
  useEffect(() => {
    if (offer && !supportsKeys) return
    auth
      .methods()
      .then(async ({ methods }) => {
        if (methods.includes('passkey')) setInfo(await auth.info())
      })
      .catch(() => {
        if (!offer) setError('Не удалось загрузить ключи доступа.')
      })
  }, [offer])
  if (!info) return error ? <p role="alert">{error}</p> : null
  async function change(action: 'register' | 'dismiss' | 'reset' | 'revoke', id?: string) {
    setBusy(true)
    setError('')
    setNotice('')
    try {
      if (action === 'dismiss') await auth.dismiss()
      else if (action === 'register') await auth.register(label.trim())
      else if (action === 'reset') await auth.reset()
      else if (id) await auth.revoke(id)
      setInfo(await auth.info())
      setLabel('')
      if (action !== 'dismiss')
        setNotice(
          action === 'register'
            ? 'Ключ добавлен. Теперь можно входить без кода.'
            : 'Доступ отозван. Удалите отозванные ключи из менеджера паролей.',
        )
    } catch (e) {
      setError(
        e instanceof ApiError && e.status === 403
          ? 'Войдите заново по номеру телефона.'
          : action === 'register'
            ? 'Ключ не добавлен. Проверьте настройки устройства или попробуйте позже.'
            : 'Не удалось обновить ключи. Попробуйте ещё раз.',
      )
    } finally {
      setBusy(false)
    }
  }
  const add = supportsKeys && info.recent && info.count < 10 && (
    <>
      <input
        className="phone"
        aria-label="Название ключа"
        maxLength={100}
        placeholder="Название ключа (необязательно)"
        value={label}
        onChange={e => setLabel(e.target.value)}
      />
      <button className="link" disabled={busy} onClick={() => void change('register')}>
        Добавить ключ доступа
      </button>
    </>
  )
  const feedback = (
    <>
      {notice && <p role="status">{notice}</p>}
      {error && <p role="alert">{error}</p>}
    </>
  )
  if (offer)
    return info.offer ? (
      <article className="summary key-settings">
        <strong>Вход без кода из Telegram</strong>
        <p>
          Настройте вход с помощью Face ID, отпечатка пальца или PIN устройства. Позже это можно сделать в
          профиле.
        </p>
        {add}
        <button className="link" disabled={busy} onClick={() => void change('dismiss')}>
          Пропустить
        </button>
        {feedback}
      </article>
    ) : (
      feedback
    )
  return (
    <details className="key-settings">
      <summary>
        <Fingerprint />
        Ключи доступа · {info.count}
        <ChevronDown />
      </summary>
      <p>
        Подтверждайте вход через Face ID, отпечаток пальца или PIN устройства. Биометрические данные остаются
        на устройстве.
      </p>
      {info.keys.map(key => (
        <div className="access-row" key={key.id}>
          <strong>
            {key.label} · {key.suffix}
          </strong>
          {info.recent && (
            <button
              className="link"
              disabled={busy}
              onClick={async () => {
                if (
                  await confirm(
                    'Отозвать ключ «' +
                      key.label +
                      '»? Связанные с ним сеансы и старые сеансы без привязки к ключу завершатся.',
                  )
                )
                  void change('revoke', key.id)
              }}
            >
              Отозвать ключ
            </button>
          )}
        </div>
      ))}
      {!info.recent ? (
        <p>
          Чтобы изменить ключи, выйдите и войдите по номеру телефона. Откройте этот раздел в течение 10 минут.
        </p>
      ) : (
        <>
          {add}
          {!supportsKeys && (
            <p>Для добавления ключа откройте приложение в браузере с поддержкой Passkey по HTTPS.</p>
          )}
          {info.count > 0 && (
            <button
              className="link"
              disabled={busy}
              onClick={async () => {
                if (await confirm('Отозвать все ключи доступа? Сеансы, открытые с их помощью, завершатся.'))
                  void change('reset')
              }}
            >
              Отозвать все ключи
            </button>
          )}
        </>
      )}
      {feedback}
    </details>
  )
}
