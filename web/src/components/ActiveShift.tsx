import { activeShiftTitle } from '../shifts'
import { useEffect, useState } from 'react'
import { api, ApiError, type ActiveSlot } from '../api'

export function ActiveShift({ refresh }: { refresh: () => Promise<unknown> }) {
  const [data, setData] = useState<ActiveSlot>()
  const [message, setMessage] = useState('')
  const [busy, setBusy] = useState(false)
  const [choice, setChoice] = useState('')
  const target = choice === 'sterilization' ? choice : Number(choice)

  async function reload() {
    try {
      setData(await api.slot())
      setChoice('')
    } catch {
      setData(undefined)
      setMessage('Не удалось получить текущую смену.')
    }
  }

  useEffect(() => {
    void reload()
  }, [])

  async function change(
    action: 'take' | 'manual' | 'cancel' | 'create' | 'delete',
    target: number | 'sterilization',
    question: string,
  ) {
    if (!data || busy || !confirm(question)) return
    setBusy(true)
    try {
      const selection = {
        day: data.day,
        slot: data.slot,
        action,
        target,
        position_id:
          typeof target === 'number' && (action === 'manual' || action === 'create') ? target : undefined,
      }
      try {
        await api.changeSlot(selection)
      } catch (e) {
        if (!(e instanceof ApiError) || e.status !== 412 || action !== 'manual') throw e
        if (!confirm('На эту смену уже записались. Создать дополнительную смену?')) return
        await api.changeSlot({ ...selection, extra_confirmed: true })
      }
      setMessage('Изменения сохранены')
    } catch {
      setMessage('Не удалось изменить смену. Проверьте актуальное расписание.')
    } finally {
      await Promise.all([reload(), refresh()])
      setBusy(false)
    }
  }

  return (
    <section className="active-shift">
      <h2>{activeShiftTitle(data?.slot)}</h2>
      <p role="status">{busy ? 'Сохраняем…' : message}</p>
      {data && !data.slot && <p>Сейчас нет активной смены.</p>}
      {data?.slot && (
        <>
          {data.assistant &&
            (data.current ? (
              <>
                <p>Ваша смена · {data.current.name}</p>
                <button
                  className="logout"
                  disabled={busy}
                  onClick={() => change('cancel', data.current!.id, 'Отменить вашу запись на текущую смену?')}
                >
                  Отменить запись
                </button>
              </>
            ) : (
              <>
                <p>Выберите смену по расписанию</p>
                {data.free.map(item => (
                  <button
                    key={item.shift_id}
                    className="choice"
                    disabled={busy}
                    onClick={() => change('take', item.shift_id, 'Выбрать смену — ' + item.label + '?')}
                  >
                    {item.label}
                  </button>
                ))}
                {!data.free.length && <p>Свободных мест нет.</p>}
              </>
            ))}
          {(data.manager || (data.assistant && !data.current)) && (
            <>
              <select
                className="phone"
                aria-label="Выбрать смену вручную"
                value={choice}
                onChange={e => setChoice(e.target.value)}
              >
                <option value="">Выбрать смену вручную</option>
                <option value="sterilization">Стерилизационная</option>
                {data.doctors.map(d => (
                  <option key={d.id} value={d.id}>
                    {d.name}
                  </option>
                ))}
              </select>
              {data.assistant && !data.current && (
                <button
                  className="primary"
                  disabled={!choice || busy}
                  onClick={() =>
                    change(
                      'manual',
                      target,
                      choice === 'sterilization'
                        ? 'Записаться в стерилизационную?'
                        : 'Записаться к выбранному врачу?',
                    )
                  }
                >
                  Записаться
                </button>
              )}
              {data.manager && (
                <button
                  className="link"
                  disabled={!choice || busy}
                  onClick={() =>
                    change(
                      'create',
                      target,
                      choice === 'sterilization'
                        ? 'Создать смену в стерилизационной?'
                        : 'Создать смену для выбранного врача?',
                    )
                  }
                >
                  Создать смену
                </button>
              )}
            </>
          )}
          {data.manager && (
            <details>
              <summary>Управление сменами</summary>
              {data.slots.map(row => (
                <button
                  key={row.id}
                  className="choice"
                  disabled={busy}
                  onClick={() =>
                    change(
                      'delete',
                      row.id,
                      'Удалить смену ' + row.name + (row.occupied ? ' вместе с записью ассистента?' : '?'),
                    )
                  }
                >
                  Удалить · {row.name} {row.occupied && '(занято)'}
                </button>
              ))}
            </details>
          )}
        </>
      )}
      <button
        className="link"
        disabled={busy}
        onClick={() => {
          setMessage('')
          void reload()
        }}
      >
        Обновить
      </button>
    </section>
  )
}
