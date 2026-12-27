import { useDialog } from '../components/Dialog'
import { Avatar } from './Avatar'
import { activeShiftTitle } from '../shifts'
import { useEffect, useState } from 'react'
import { api, ApiError, type ActiveSlot } from '../api'

export function ActiveShift({ refresh }: { refresh: () => Promise<unknown> }) {
  const { confirm } = useDialog()
  const [data, setData] = useState<ActiveSlot>()
  const [message, setMessage] = useState('')
  const [busy, setBusy] = useState(false)
  const [branch, setBranch] = useState('')
  const [choice, setChoice] = useState('')
  const cabinetId = choice.startsWith('room:') ? Number(choice.slice(5)) : undefined
  const target = cabinetId !== undefined ? 'sterilization' : Number(choice)

  const needsBranch = !!choice && cabinetId === undefined && (data?.branches?.length ?? 0) > 1

  async function reload() {
    try {
      setData(await api.slot())
      setChoice('')
      setBranch('')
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
    const label = {
      manual: 'Записаться',
      take: 'Записаться',
      cancel: 'Отменить запись',
      create: 'Создать',
      delete: 'Удалить',
    }[action]
    if (!data || busy || !(await confirm(question, label, action === 'delete' || action === 'cancel'))) return
    setBusy(true)
    try {
      const selection = {
        day: data.day,
        slot: data.slot,
        action,
        target,
        branch_id: needsBranch && (action === 'manual' || action === 'create') ? Number(branch) : undefined,
        cabinet_id: target === 'sterilization' ? cabinetId : undefined,
        position_id:
          typeof target === 'number' && (action === 'manual' || action === 'create') ? target : undefined,
      }
      try {
        await api.changeSlot(selection)
      } catch (e) {
        if (!(e instanceof ApiError) || e.status !== 412 || (action !== 'manual' && action !== 'take'))
          throw e
        const warning = 'На эту смену уже записался другой ассистент. Записаться вместе?'
        if (!(await confirm(warning, 'Записаться вместе'))) return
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
                <p>
                  <Avatar photo={data.current.avatar} />
                  Ваша смена · {data.current.name}
                </p>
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
                    <Avatar photo={item.avatar} />
                    {item.label}
                    {item.assistant_required === false && <small>Ассистент не требуется</small>}
                  </button>
                ))}
                {!data.free.length && <p>Свободных мест нет.</p>}
              </>
            ))}
          {(data.manager || (data.assistant && !data.current)) && (
            <>
              <Avatar photo={data.doctors.find(d => d.id === target)?.avatar} />
              <select
                className="phone"
                aria-label="Выбрать смену вручную"
                value={choice}
                onChange={e => {
                  setChoice(e.target.value)
                  setBranch('')
                }}
              >
                <option value="">Выбрать смену вручную</option>
                {data.rooms.map(room => (
                  <option key={'room:' + room.id} value={'room:' + room.id}>
                    {room.name}
                  </option>
                ))}
                {data.doctors.map(d => (
                  <option key={d.id} value={d.id}>
                    {d.name}
                  </option>
                ))}
              </select>
              {needsBranch && (
                <select
                  className="phone"
                  aria-label="Филиал смены"
                  value={branch}
                  onChange={e => setBranch(e.target.value)}
                >
                  <option value="">Выберите филиал</option>
                  {data.branches.map(b => (
                    <option key={b.id} value={b.id}>
                      {b.name}
                    </option>
                  ))}
                </select>
              )}
              {data.assistant && !data.current && (
                <button
                  className="primary"
                  disabled={!choice || busy || (needsBranch && !branch)}
                  onClick={() =>
                    change(
                      'manual',
                      target,
                      target === 'sterilization'
                        ? 'Записаться на смену — ' + data.rooms.find(r => r.id === cabinetId)?.name + '?'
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
                  disabled={!choice || busy || (needsBranch && !branch)}
                  onClick={() =>
                    change(
                      'create',
                      target,
                      target === 'sterilization'
                        ? 'Создать смену — ' + data.rooms.find(r => r.id === cabinetId)?.name + '?'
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
