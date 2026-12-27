import { useState } from 'react'
import { positions, type Employee } from '../api'
import { pickGroup, toggle } from './model'

export function Recipients({ staff, busy, label }: { staff: Employee[]; busy: boolean; label: string }) {
  const [selected, setSelected] = useState<number[]>([])
  const [query, search] = useState('')
  const visible = staff.filter(s => (s.name ?? '').toLowerCase().includes(query.trim().toLowerCase()))
  const visibleIds = new Set(visible.map(s => s.id))
  const count = staff.filter(s => selected.includes(s.id)).length
  return (
    <>
      <fieldset>
        <legend>
          Кому назначить · {count} из {staff.length}
        </legend>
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
            onClick={() => setSelected(prev => [...new Set([...prev, ...pickGroup(visible, 'assistant')])])}
          >
            Все ассистенты
          </button>
          <button type="button" className="link" onClick={() => setSelected([])}>
            Снять выбор
          </button>
        </div>
        {!visible.length && <p>Никого не нашли</p>}
        {staff.map(s => (
          <label key={s.id} style={visibleIds.has(s.id) ? undefined : { display: 'none' }}>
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
      <button className="primary" disabled={busy || !count}>
        {label} · {count}
      </button>
    </>
  )
}
