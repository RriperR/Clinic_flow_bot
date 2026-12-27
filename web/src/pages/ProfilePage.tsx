import { useDialog } from '../components/Dialog'
import { Link, useLocation } from 'react-router-dom'
import { Sessions } from '../components/Sessions'
import { Avatar } from '../components/Avatar'
import { compress } from '../image'
import { Passkeys } from '../components/Passkeys'
import { useEffect, useState, useRef } from 'react'
import { ChevronDown, Download, LogOut, Smartphone } from 'lucide-react'
import { request, type Profile } from '../api'
import type { useInstall } from '../hooks/useInstall'

type Props = {
  refresh: () => Promise<unknown>
  preview?: boolean
  user: Profile
  installation: ReturnType<typeof useInstall>
  logout: (all?: boolean) => Promise<void>
}

export function ProfilePage({ refresh, user, installation, logout, preview }: Props) {
  const showInstall = useLocation().state?.installation
  const installBlock = useRef<HTMLDivElement>(null)
  useEffect(() => {
    if (showInstall) installBlock.current?.scrollIntoView({ block: 'center' })
  }, [showInstall])
  const { confirm } = useDialog()
  const [pending, setPending] = useState(false)
  const [error, setError] = useState(false)

  const picker = useRef<HTMLInputElement>(null)
  const [photoError, setPhotoError] = useState(false)
  const [uploading, setUploading] = useState(false)
  async function changePhoto(file: File | null) {
    setUploading(true)
    setPhotoError(false)
    try {
      await request('avatars', { image: file ? await compress(file, 384) : null })
      await refresh()
    } catch {
      setPhotoError(true)
    } finally {
      setUploading(false)
    }
  }

  async function signOut(all = false) {
    setPending(true)
    setError(false)
    try {
      await logout(all)
    } catch {
      setPending(false)
      setError(true)
    }
  }

  return (
    <>
      <h1>Профиль</h1>
      <article className="person">
        <Avatar photo={user.avatar} name={user.name || 'Я'} />
        <div>
          <h2>{user.name || 'Сотрудник'}</h2>
          <p>{user.role}</p>
          <input
            ref={picker}
            type="file"
            accept="image/*"
            hidden
            onChange={e => {
              const file = e.target.files?.[0]
              e.target.value = ''
              if (file) void changePhoto(file)
            }}
          />
          <div className="photo-actions">
            <button className="link" disabled={uploading} onClick={() => picker.current?.click()}>
              {uploading ? 'Сохраняю…' : user.avatar ? 'Заменить фото' : 'Добавить фото'}
            </button>
            {user.avatar && (
              <button
                className="link"
                disabled={uploading}
                onClick={async () => {
                  if (await confirm('Удалить фото профиля?')) void changePhoto(null)
                }}
              >
                Удалить фото
              </button>
            )}
          </div>
          <small>Фото увидят коллеги в сменах и справочнике.</small>
          {photoError && <p role="alert">Не удалось обновить фото. Проверьте файл и соединение.</p>}
        </div>
      </article>
      {user.can_view_team && (
        <Link className="primary" to="/directory">
          Управление сотрудниками
        </Link>
      )}
      {user.can_manage_roles && (
        <Link className="choice admin-link" to="/admin">
          Управление и состояние системы →
        </Link>
      )}
      {!preview && <Passkeys />}
      {!preview && <Sessions pending={pending} logoutAll={() => void signOut(true)} />}
      <div ref={installBlock}>
        {installation.installed ? (
          <p>Приложение установлено</p>
        ) : installation.install ? (
          <button className="primary" onClick={installation.install}>
            <Download />
            Установить Clinic Flow
          </button>
        ) : (
          <details open={!!showInstall}>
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
      </div>
      <button className="logout" disabled={pending} onClick={() => void signOut()}>
        <LogOut size={20} />
        Выйти из аккаунта
      </button>
      {error && <p role="alert">Не удалось выйти. Проверьте подключение и повторите.</p>}
    </>
  )
}
