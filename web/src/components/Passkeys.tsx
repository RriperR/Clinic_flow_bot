import { useEffect, useState } from 'react'
import { ChevronDown, Fingerprint } from 'lucide-react'
import { auth, supportsKeys } from '../auth'
import { ApiError } from '../api'

export function Passkeys() {
  const [info, setInfo] = useState<Awaited<ReturnType<typeof auth.info>>>()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  useEffect(() => {
    auth
      .methods()
      .then(async ({ methods }) => {
        if (methods.includes('passkey')) setInfo(await auth.info())
      })
      .catch(() => {})
  }, [])
  if (!info) return null
  async function change(reset: boolean) {
    if (reset && !confirm('Отозвать все ключи доступа? Сеансы, открытые с их помощью, завершатся.')) return
    setBusy(true)
    setError('')
    setNotice('')
    try {
      if (reset) await auth.reset()
      else await auth.register()
      setInfo(await auth.info())
      setNotice(
        reset
          ? 'Все ключи отозваны. Удалите старые ключи из менеджера паролей.'
          : 'Ключ добавлен. Теперь можно входить без звонка и кода.',
      )
    } catch (e) {
      setError(
        e instanceof ApiError && e.status === 403
          ? 'Войдите заново по номеру телефона.'
          : reset
            ? 'Не удалось отозвать ключи.'
            : 'Ключ не добавлен. Проверьте настройки устройства или выберите другой ключ.',
      )
    } finally {
      setBusy(false)
    }
  }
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
      {!info.recent ? (
        <p>
          Чтобы изменить ключи, выйдите и войдите по номеру телефона. Откройте этот раздел в течение 10 минут.
        </p>
      ) : (
        <>
          {supportsKeys ? (
            <button className="link" disabled={busy || info.count >= 10} onClick={() => change(false)}>
              Добавить ключ доступа
            </button>
          ) : (
            <p>Для добавления ключа откройте приложение в браузере с поддержкой Passkey по HTTPS.</p>
          )}
          {info.count > 0 && (
            <button className="link" disabled={busy} onClick={() => change(true)}>
              Отозвать все ключи
            </button>
          )}
        </>
      )}
      {notice && <p role="status">{notice}</p>}
      {error && <p role="alert">{error}</p>}
    </details>
  )
}
