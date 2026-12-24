import { useState } from 'react'

type Props = { photo?: string | null; name?: string | null }

export function Avatar({ photo, name }: Props) {
  const [failed, setFailed] = useState<string>()
  if (photo && failed !== photo)
    return (
      <img
        className="avatar"
        alt=""
        loading="lazy"
        src={'/api/avatars/' + photo}
        onError={() => setFailed(photo)}
      />
    )
  if (!name) return null
  const initials = name
    .trim()
    .split(/\s+/)
    .slice(0, 2)
    .map(part => part[0])
    .join('')
    .toUpperCase()
  return (
    <span className="avatar" aria-hidden="true">
      {initials || 'Я'}
    </span>
  )
}
