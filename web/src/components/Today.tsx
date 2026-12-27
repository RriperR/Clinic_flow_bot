import { useQuery } from '../hooks/useQuery'
import { State } from './Navigation'
import { shiftLabel, roomLabel } from '../shifts'
import { displayDate } from '../dates'
import { useState } from 'react'
import { ChevronDown, ChevronUp } from 'lucide-react'

type Coverage = {
  day: string
  required: number
  filled: number
  gaps: {
    id: number
    target: string | null
    branch: string | null
    planned: string | null
    type: string | null
    room: string | null
  }[]
}

export function Today() {
  const { data, failed, reload } = useQuery<Coverage>('staff/today')
  const [expanded, setExpanded] = useState(false)
  if (failed) return <State retry={reload}>Не удалось загрузить сводку</State>
  if (!data) return <State>Загружаю сводку…</State>
  const Icon = expanded ? ChevronUp : ChevronDown
  return (
    <section className="coverage">
      <div className="heading">
        <h2>Сегодня · {displayDate(data.day)}</h2>
        <button className="link" onClick={reload}>
          Обновить
        </button>
      </div>
      {data.required === 0 ? (
        <p>В графике нет мест, где нужен ассистент.</p>
      ) : (
        <>
          <div className="coverage-line">
            <span>
              Ассистенты ·{' '}
              <b>
                {data.filled} из {data.required}
              </b>
            </span>
            {data.gaps.length === 0 ? (
              <span>Все места заняты</span>
            ) : (
              <button className="link" aria-expanded={expanded} onClick={() => setExpanded(!expanded)}>
                Без записи · {data.gaps.length}
                <Icon size={18} />
              </button>
            )}
          </div>
          {expanded &&
            data.gaps.map(g => (
              <article key={g.id}>
                <small>
                  {shiftLabel(g.type)} · {g.branch || 'Филиал не указан'} · {roomLabel(g.room)}
                </small>
                <b>{g.target || 'Врач не указан'}</b>
                <p>По графику · {g.planned || 'Ассистент не назначен'}</p>
              </article>
            ))}
        </>
      )}
    </section>
  )
}
