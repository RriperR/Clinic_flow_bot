import { Passkeys } from '../components/Passkeys'
import { useState } from 'react'
import { ChevronDown, Download, LogOut, Smartphone } from 'lucide-react'
import type { Profile } from '../api'
import type { useInstall } from '../hooks/useInstall'

type Props = {
  preview?: boolean
  user: Profile
  installation: ReturnType<typeof useInstall>
  logout: () => Promise<void>
}

export function ProfilePage({ user, installation, logout, preview }: Props) {
  const [pending, setPending] = useState(false)
  const [error, setError] = useState(false)

  async function signOut() {
    setPending(true)
    setError(false)
    try {
      await logout()
    } catch {
      setPending(false)
      setError(true)
    }
  }

  return (
    <>
      <h1>Профиль</h1>
      <article className="person">
        <span className="avatar">{initials(user.name)}</span>
        <div>
          <h2>{user.name || 'Сотрудник'}</h2>
          <p>{user.role}</p>
        </div>
      </article>
      {user.can_view_team && (
        <a className="primary" href="#directory">
          Управление сотрудниками
        </a>
      )}
      {user.can_manage_roles && (
        <a className="choice admin-link" href="#admin">
          Администраторы, кабинеты и инструменты →
        </a>
      )}
      {!preview && <Passkeys />}
      {installation.installed ? (
        <p>Приложение установлено</p>
      ) : installation.install ? (
        <button className="primary" onClick={installation.install}>
          <Download />
          Установить Clinic Flow
        </button>
      ) : (
        <details>
          <summary>
            <Smartphone />
            Установка на телефон
            <ChevronDown />
          </summary>
          <p>
            <b>iPhone</b> · В Safari нажмите «Поделиться», затем «На экран Домой».
          </p>
          <p>
            <b>Android</b> · В меню Chrome выберите «Добавить на главный экран» и «Установить».
          </p>
        </details>
      )}
      <button className="logout" disabled={pending} onClick={signOut}>
        <LogOut size={20} />
        Выйти из аккаунта
      </button>
      {error && <p role="alert">Не удалось выйти. Проверьте подключение и повторите.</p>}
    </>
  )
}

export function initials(name: string | null) {
  return (
    name
      ?.trim()
      .split(/\s+/)
      .slice(0, 2)
      .map(part => part[0])
      .join('')
      .toUpperCase() || 'Я'
  )
}
