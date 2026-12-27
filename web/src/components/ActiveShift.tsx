import { useDialog } from '../components/Dialog'
import { Avatar } from './Avatar'
import { activeShiftTitle } from '../shifts'
import { useEffect, useRef, useState } from 'react'
import { api, ApiError, type ActiveSlot } from '../api'

export function ActiveShift({ refresh }: { refresh: () => Promise<unknown> }) {
  const { confirm } = useDialog()
  const [data, setData] = useState<ActiveSlot>()
  const [mode, pick] = useState<'plan' | 'doctor' | 'room'>('plan')
  const [manage, setManage] = useState(false)
  const panel = useRef<HTMLElement>(null)
  const [message, setMessage] = useState('')
  const [busy, setBusy] = useState(false)
  const [branch, setBranch] = useState('')
  const [choice, setChoice] = useState('')
  const cabinetId = choice.startsWith('room:') ? Number(choice.slice(5)) : undefined
  const target = cabinetId !== undefined ? 'sterilization' : Number(choice)

  const needsBranch = !!choice && cabinetId === undefined && (data?.branches?.length ?? 0) > 1

  function reset() {
    setChoice('')
    setBranch('')
    pick('plan')
  }
  useEffect(() => {
    let active = true
    api.slot().then(
      value => {
        if (active) setData(value)
      },
      () => {
        if (active) setMessage('Не удалось получить текущую смену.')
      },
    )
    return () => {
      active = false
    }
  }, [])
  async function sync(result: 'changed' | 'uncertain' | 'refresh') {
    setBusy(true)
    try {
      const [next] = await Promise.all([api.slot(), refresh()])
      setData(next)
      const same = next.slot && next.day === data?.day && next.slot === data.slot
      if (!same || result === 'changed' || (!manage && next.current)) reset()
      else if (choice) {
        const valid =
          cabinetId !== undefined
            ? next.rooms.some(r => r.id === cabinetId)
            : next.doctors.some(d => d.id === target)
        if (!valid) reset()
        else if (!next.branches.some(b => String(b.id) === branch)) setBranch('')
      }
      if (result === 'changed') setMessage('Изменения сохранены')
      else if (result === 'refresh') setMessage('Расписание обновлено')
      else if (!same || manage || !data?.assistant)
        setMessage('Не удалось подтвердить изменение. Проверьте обновлённое расписание.')
      else
        setMessage(
          next.current
            ? 'Текущая запись · ' + next.current.name
            : 'Сейчас записи нет. Проверьте выбор перед повтором.',
        )
    } catch {
      setData(undefined)
      setMessage(
        result === 'refresh'
          ? 'Не удалось получить текущую смену.'
          : 'Не удалось проверить результат. Обновите расписание перед повтором.',
      )
    } finally {
      setBusy(false)
      requestAnimationFrame(() => panel.current?.scrollIntoView({ block: 'start' }))
    }
  }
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
    if (
      !data ||
      busy ||
      !(await confirm(
        activeShiftTitle(data.slot) + ' · ' + data.day.split('-').reverse().join('.') + '\n' + question,
        label,
        action === 'delete' || action === 'cancel',
      ))
    )
      return
    setBusy(true)
    let result: 'changed' | 'uncertain' | 'refresh' = 'refresh'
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
        const warning = question + ' На эту смену уже записался другой ассистент. Записаться вместе?'
        if (!(await confirm(warning, 'Записаться вместе'))) return
        await api.changeSlot({ ...selection, extra_confirmed: true })
      }

      result = 'changed'
    } catch {
      result = 'uncertain'
    } finally {
      await sync(result)
    }
  }
  const adminOnly = data?.manager && !data?.assistant
  const editing = adminOnly || (manage && data?.manager)
  const name =
    cabinetId !== undefined
      ? data?.rooms?.find(r => r.id === cabinetId)?.name
      : data?.doctors?.find(d => d.id === target)?.name
  const branchName = data?.branches?.find(b => String(b.id) === branch)?.name
  return (
    <section ref={panel} className="active-shift">
      <div className="shift-heading">
        <h2>{activeShiftTitle(data?.slot)}</h2>
        <button className="link" disabled={busy || (!data && !message)} onClick={() => sync('refresh')}>
          Обновить
        </button>
      </div>
      <p role="status">{busy ? 'Проверяем расписание…' : message || (!data ? 'Загружаю…' : '')}</p>
      {data && !data.slot && <p>Сейчас нет активной смены.</p>}
      {data?.slot && (
        <>
          {data.manager && data.assistant && (
            <div className="staff-tabs">
              {[false, true].map(value => (
                <button
                  key={String(value)}
                  disabled={busy}
                  aria-pressed={manage === value}
                  onClick={() => {
                    reset()
                    setManage(value)
                    setMessage('')
                  }}
                >
                  {value ? 'Управление' : 'Моя запись'}
                </button>
              ))}
            </div>
          )}
          {editing && <h3>Создать смену для команды</h3>}
          {!editing && data.current ? (
            <>
              <p>
                <Avatar photo={data.current.avatar} />
                Ваша смена · {data.current.name}
              </p>
              <button
                className="logout"
                disabled={busy}
                onClick={() =>
                  change('cancel', data.current!.id, 'Отменить запись · ' + data.current!.name + '?')
                }
              >
                Отменить запись
              </button>
            </>
          ) : (
            <>
              <div className="shift-modes">
                {(['plan', 'doctor', 'room'] as const).map(key =>
                  editing && key === 'plan' ? null : (
                    <button
                      key={key}
                      aria-pressed={(editing && mode === 'plan' ? 'doctor' : mode) === key}
                      disabled={busy}
                      onClick={() => {
                        reset()
                        pick(key)
                        setMessage('')
                      }}
                    >
                      {key === 'plan'
                        ? 'По графику'
                        : key === 'room'
                          ? 'Стерилизационная'
                          : editing
                            ? 'Врач'
                            : 'К врачу вручную'}
                    </button>
                  ),
                )}
              </div>
              {!editing && mode === 'plan' ? (
                <>
                  {!data.free.length && <p>Свободных мест нет.</p>}
                  {data.free.map(item => (
                    <button
                      key={item.shift_id}
                      className="choice"
                      disabled={busy}
                      onClick={() =>
                        change(
                          'take',
                          item.shift_id,
                          'Записаться · ' +
                            item.label +
                            '?' +
                            (item.assistant_required === false ? ' По графику ассистент не требуется.' : ''),
                        )
                      }
                    >
                      <Avatar photo={item.avatar} />
                      {item.label}
                      {item.assistant_required === false && <small>Ассистент не требуется</small>}
                    </button>
                  ))}
                </>
              ) : (
                <>
                  {mode === 'room' ? (
                    <select
                      className="phone"
                      aria-label="Стерилизационная"
                      disabled={busy}
                      value={choice}
                      onChange={e => setChoice(e.target.value)}
                    >
                      <option value="">
                        {data.rooms.length ? 'Выберите стерилизационную' : 'Нет доступных кабинетов'}
                      </option>
                      {data.rooms.map(r => (
                        <option key={r.id} value={'room:' + r.id}>
                          {r.name}
                        </option>
                      ))}
                    </select>
                  ) : (
                    <select
                      className="phone"
                      aria-label="Выбрать врача"
                      disabled={busy}
                      value={choice}
                      onChange={e => {
                        setChoice(e.target.value)
                        setBranch('')
                      }}
                    >
                      <option value="">Выберите врача</option>
                      {data.doctors.map(d => (
                        <option key={d.id} value={d.id}>
                          {d.name}
                        </option>
                      ))}
                    </select>
                  )}
                  {needsBranch && (
                    <select
                      className="phone"
                      aria-label="Филиал смены"
                      disabled={busy}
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
                  <button
                    className="primary"
                    disabled={!name || busy || (needsBranch && !branchName)}
                    onClick={() =>
                      change(
                        editing ? 'create' : 'manual',
                        target,
                        (editing ? 'Создать смену' : 'Записаться') +
                          ' · ' +
                          name +
                          (branchName ? ' · ' + branchName : '') +
                          '?',
                      )
                    }
                  >
                    {editing ? 'Создать смену' : 'Записаться'}
                  </button>
                </>
              )}
            </>
          )}
          {editing && (
            <details>
              <summary>Удаление смен · {data.slots.length}</summary>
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
    </section>
  )
}
