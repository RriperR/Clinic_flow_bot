import { useId, useState } from 'react'
import { positions, type Employee } from '../api'
import { pickGroup, toggle } from './model'

export function Recipients({
  staff,
  busy,
  title,
  assign,
}: {
  staff: Employee[]
  busy: boolean
  title: string
  assign: (workers: number[]) => void
}) {
  const [selected, setSelected] = useState<number[]>([])
  const [query, search] = useState('')
  const [review, verify] = useState(false)
  const chosen = staff.filter(s => selected.includes(s.id))
  const count = chosen.length
  const send = () => {
    if (!busy && count) assign(chosen.map(s => s.id))
  }
  const visible = staff.filter(s => (s.name ?? '').toLowerCase().includes(query.trim().toLowerCase()))
  const visibleIds = new Set(visible.map(s => s.id))
  const hidden = chosen.filter(s => !visibleIds.has(s.id)).length
  const switchView = (v: boolean) => {
    verify(v)
    requestAnimationFrame(() => document.getElementById(anchor)?.scrollIntoView({ block: 'start' }))
  }
  const anchor = useId()
  return (
    <div id={anchor}>
      <div className="recipients-bar">
        {review ? (
          <>
            <strong>Тест «{title}»</strong>
            <button className="link" onClick={() => switchView(false)}>
              К выбору
            </button>
          </>
        ) : (
          hidden > 0 && <strong>Вне фильтра · {hidden}</strong>
        )}
        <button
          type="button"
          className="primary"
          disabled={busy || !count}
          onClick={() => (review || (count === 1 && !hidden) ? send() : switchView(true))}
        >
          {review ? 'Подтвердить назначение' : count > 1 || hidden ? 'Проверить список' : 'Назначить'} ·{' '}
          {count}
        </button>
      </div>
      {review ? (
        <>
          <p>Проверьте получателей. Снимите отметку, чтобы исключить сотрудника.</p>
        </>
      ) : null}
      <fieldset>
        <legend>
          Кому назначить · {count} из {staff.length}
        </legend>
        {!review && (
          <>
            <input
              type="search"
              className="phone"
              aria-label="Поиск сотрудников"
              placeholder="Поиск по ФИО"
              value={query}
              onKeyDown={e => {
                if (e.key === 'Enter') e.preventDefault()
              }}
              onChange={e => search(e.target.value)}
            />
            {query && <small>Групповой выбор действует на найденных сотрудников.</small>}
            <div className="quiz-actions">
              <button
                type="button"
                className="link"
                onClick={() => setSelected(prev => [...new Set([...prev, ...pickGroup(visible, 'all')])])}
              >
                Все сотрудники
              </button>
              <button
                type="button"
                className="link"
                onClick={() => setSelected(prev => [...new Set([...prev, ...pickGroup(visible, 'doctor')])])}
              >
                Все врачи
              </button>
              <button
                type="button"
                className="link"
                onClick={() =>
                  setSelected(prev => [...new Set([...prev, ...pickGroup(visible, 'assistant')])])
                }
              >
                Все ассистенты
              </button>
              <button type="button" className="link" onClick={() => setSelected([])}>
                Снять выбор
              </button>
            </div>
            {!visible.length && <p>Никого не нашли</p>}
          </>
        )}
        {(review ? staff.filter(s => selected.includes(s.id)) : staff).map(s => (
          <label key={s.id} style={review || visibleIds.has(s.id) ? undefined : { display: 'none' }}>
            <input
              type="checkbox"
              name="worker"
              value={s.id}
              checked={selected.includes(s.id)}
              onChange={() => setSelected(prev => toggle(prev, s.id))}
            />
            <span>
              {s.name || 'Сотрудник №' + s.id}
              <small>{s.roles.map(r => positions[r]).join(' · ')}</small>
            </span>
          </label>
        ))}
      </fieldset>
    </div>
  )
}
