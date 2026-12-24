import { useState } from 'react'
import { positions, type Employee } from '../api'
import { pickGroup, toggle } from './model'

export function Recipients({ staff, busy, label }: { staff: Employee[]; busy: boolean; label: string }) {
  const [selected, setSelected] = useState<number[]>([])
  const count = staff.filter(s => selected.includes(s.id)).length
  return (
    <>
      <fieldset>
        <legend>
          Кому назначить · {count} из {staff.length}
        </legend>
        <div className="quiz-actions">
          <button type="button" className="link" onClick={() => setSelected(pickGroup(staff, 'all'))}>
            Все сотрудники
          </button>
          <button type="button" className="link" onClick={() => setSelected(pickGroup(staff, 'doctor'))}>
            Все врачи
          </button>
          <button type="button" className="link" onClick={() => setSelected(pickGroup(staff, 'assistant'))}>
            Все ассистенты
          </button>
          <button type="button" className="link" onClick={() => setSelected([])}>
            Снять выбор
          </button>
        </div>
        {staff.map(s => (
          <label key={s.id}>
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
