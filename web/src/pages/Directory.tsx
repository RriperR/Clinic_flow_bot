import { Avatar } from '../components/Avatar'
import { useEffect, useState } from 'react'
import { request, api, ApiError, positions, type StaffRecord, type Position } from '../api'

import { matchesEmployee, missingPhone, phoneKey } from '../directory'

const blank: StaffRecord = {
  jobs: [],
  id: null,
  name: '',
  phone: '',
  speciality: '',
  active: true,
  roles: [],
  self: false,
}

export function Directory({ admin }: { admin: boolean }) {
  const [issues, setIssues] = useState<string[]>([])
  useEffect(() => {
    if (admin)
      void request<string[]>('staff/schedule-issues')
        .then(setIssues)
        .catch(() => setIssues(['Не удалось проверить импорт']))
  }, [admin])
  const [rows, setRows] = useState<StaffRecord[]>()
  const [person, setPerson] = useState<StaffRecord>()
  const [query, setQuery] = useState('')
  const [onlyMissing, setOnlyMissing] = useState(false)
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState('')

  async function load(change?: () => Promise<unknown>) {
    setBusy(true)
    setMessage('')
    try {
      if (change) {
        await change()
        setPerson(undefined)
        setRows(undefined)
      }
      setRows(await api.directory())
      if (change) setMessage('Изменения сохранены')
    } catch (e) {
      setMessage(
        e instanceof ApiError && e.status === 403
          ? 'Изменение этой записи запрещено'
          : e instanceof ApiError && e.status === 409
            ? 'Проверьте уникальность номера и имён графика, затем обновите список'
            : e instanceof ApiError && e.status === 422
              ? 'Проверьте имя, телефон и повторы специализаций'
              : 'Не удалось выполнить запрос. Обновите список.',
      )
    } finally {
      setBusy(false)
    }
  }

  useEffect(() => {
    void load()
  }, [])

  const missing = rows?.filter(missingPhone) ?? []
  const visible = (onlyMissing ? missing : (rows ?? [])).filter(row => matchesEmployee(row, query))
  const original = rows?.find(row => row.id === person?.id)

  return (
    <div className="reports">
      <h1>Сотрудники</h1>
      {admin && issues.length > 0 && (
        <section className="summary" role="alert">
          <strong>Проверьте импорт расписания</strong>
          <p>Некоторые смены пропущены. Проверьте имена и дождитесь повторного импорта.</p>
          {issues.map((s, i) => (
            <p key={i}>{s}</p>
          ))}
        </section>
      )}
      {person ? (
        <>
          <button
            className="link"
            disabled={busy}
            onClick={() => {
              setPerson(undefined)
              setMessage('')
            }}
          >
            ← Назад
          </button>
          {person.active && (
            <form
              className="editor"
              onSubmit={event => {
                event.preventDefault()
                if (
                  original &&
                  phoneKey(original.phone) !== phoneKey(person.phone) &&
                  !confirm(
                    'При добавлении или смене номера завершатся все сеансы сотрудника, сбросятся ключи доступа и привязка Telegram. Продолжить?',
                  )
                )
                  return
                const roles = person.roles.filter(
                  r => r !== 'assistant' || !person.roles.includes('head_nurse'),
                )
                void load(() =>
                  api.save({ ...person, roles, jobs: person.jobs.filter(j => roles.includes(j.role)) }),
                )
              }}
            >
              <h2>{person.id ? 'Карточка сотрудника' : 'Новый сотрудник'}</h2>
              <label>
                Фамилия, имя, отчество
                <input
                  required
                  value={person.name ?? ''}
                  onChange={e => setPerson({ ...person, name: e.target.value })}
                />
              </label>
              <label>
                Телефон
                <input
                  required={!original || !missingPhone(original)}
                  placeholder="+7 (___) ___-__-__"
                  type="tel"
                  value={person.phone ?? ''}
                  onChange={e => setPerson({ ...person, phone: e.target.value })}
                />
              </label>
              {original && missingPhone(original) && (
                <small>Можно сохранить ФИО и добавить телефон позже.</small>
              )}
              <label>
                Описание в профиле
                <input
                  maxLength={255}
                  value={person.speciality ?? ''}
                  onChange={e => setPerson({ ...person, speciality: e.target.value })}
                />
              </label>
              <fieldset>
                <legend>Должности</legend>
                {(Object.keys(positions) as Position[])
                  .filter(key => admin || key !== 'head_nurse')
                  .map(role => (
                    <label key={role}>
                      <input
                        type="checkbox"
                        disabled={role === 'assistant' && person.roles.includes('head_nurse')}
                        checked={
                          person.roles.includes(role) ||
                          (role === 'assistant' && person.roles.includes('head_nurse'))
                        }
                        onChange={e => {
                          const roles = e.target.checked
                            ? [...person.roles, role]
                            : person.roles.filter(r => r !== role)
                          setPerson({
                            ...person,
                            roles,
                            jobs: roles.reduce(
                              (all, r) =>
                                all.some(j => j.role === r)
                                  ? all
                                  : [...all, { role: r, speciality: '', alias: '' }],
                              person.jobs,
                            ),
                          })
                        }}
                      />
                      {positions[role]}
                      {role === 'head_nurse' && ' (включает права ассистента)'}
                    </label>
                  ))}
              </fieldset>
              {person.roles
                .filter(r => r !== 'assistant' || !person.roles.includes('head_nurse'))
                .map(role => {
                  const jobs = person.jobs.filter(j => j.role === role)
                  const add = () =>
                    setPerson({ ...person, jobs: [...person.jobs, { role, speciality: '', alias: '' }] })
                  return (
                    <fieldset key={role}>
                      <legend>{positions[role]}</legend>
                      {jobs.map((j, i) => {
                        const update = (patch: Partial<typeof j>) =>
                          setPerson({
                            ...person,
                            jobs: person.jobs.map(x => (x === j ? { ...x, ...patch } : x)),
                          })
                        const short = person.name?.trim().split(/\s+/)
                        const suggestion = (short?.[1] || short?.[0] || '') + (i ? ' (' + (i + 1) + ')' : '')
                        return (
                          <div key={j.id ?? 'new' + i}>
                            <label>
                              Специализация
                              <input
                                maxLength={255}
                                value={j.speciality}
                                onChange={e => update({ speciality: e.target.value })}
                              />
                            </label>
                            <label>
                              Имя в графике Google
                              <input
                                maxLength={80}
                                placeholder={suggestion}
                                value={j.alias}
                                onChange={e => update({ alias: e.target.value })}
                              />
                            </label>
                            {!j.alias && suggestion && (
                              <button
                                className="link"
                                type="button"
                                onClick={() => update({ alias: suggestion })}
                              >
                                Подставить «{suggestion}»
                              </button>
                            )}
                            {jobs.length > 1 && (
                              <button
                                type="button"
                                className="link"
                                onClick={() =>
                                  setPerson({ ...person, jobs: person.jobs.filter(x => x !== j) })
                                }
                              >
                                Убрать специализацию
                              </button>
                            )}
                          </div>
                        )
                      })}
                      {!jobs.length && <small>Добавьте запись для этой должности</small>}
                      <button type="button" className="link" onClick={add}>
                        + Специализация
                      </button>
                    </fieldset>
                  )
                })}
              {!original && !person.roles.length && <small>Выберите хотя бы одну должность.</small>}
              <button className="primary" disabled={busy || (!original && !person.roles.length)}>
                Сохранить
              </button>
            </form>
          )}
          {original?.active && (
            <button
              className="logout"
              disabled={busy}
              onClick={() => {
                if (
                  confirm(
                    'Сбросить доступ для «' +
                      original.name +
                      '»? Все сеансы приложения завершатся, ключи доступа и текущий код будут отозваны. Войти заново можно по номеру телефона. Сеансы самого Telegram сохранятся.',
                  )
                )
                  void load(() => request('staff/directory/' + original.id + '/reset-access', {}))
              }}
            >
              Сбросить доступ при потере телефона
            </button>
          )}
          {original && (
            <button
              className="logout"
              disabled={busy}
              onClick={() => {
                if (
                  confirm(
                    (original.active ? 'Закрыть доступ' : 'Восстановить доступ') +
                      ' — ' +
                      original.name +
                      '?',
                  )
                )
                  void load(() => api.toggle(original))
              }}
            >
              {original.active ? 'Деактивировать' : 'Восстановить'}
            </button>
          )}
        </>
      ) : (
        <>
          <button
            className="primary"
            disabled={busy}
            onClick={() => {
              setPerson(blank)
              setMessage('')
            }}
          >
            Добавить сотрудника
          </button>
          <button className="link" disabled={busy} onClick={() => load()}>
            Обновить список
          </button>
          {rows && (
            <>
              <input
                type="search"
                className="phone"
                placeholder="Поиск по ФИО или телефону"
                aria-label="Поиск по ФИО или телефону"
                value={query}
                onChange={e => setQuery(e.target.value)}
              />
              <label className="missing-phone">
                <input
                  type="checkbox"
                  checked={onlyMissing}
                  onChange={e => setOnlyMissing(e.target.checked)}
                />
                Без телефона ({missing.length}) · только активные
              </label>
              {!visible.length && <p>Нет сотрудников по этим условиям</p>}
              <ul className="list">
                {visible.map(row => (
                  <li key={row.id}>
                    <Avatar photo={row.avatar} name={row.name || '?'} />
                    <button
                      disabled={row.self || (!admin && row.roles.includes('head_nurse'))}
                      onClick={() => {
                        setPerson({
                          ...row,
                          jobs: row.roles.reduce(
                            (all, r) =>
                              all.some(j => j.role === r)
                                ? all
                                : [
                                    ...all,
                                    {
                                      role: r,
                                      speciality: r === 'doctor' ? (row.speciality ?? '') : '',
                                      alias: '',
                                    },
                                  ],
                            row.jobs,
                          ),
                        })
                        setMessage('')
                      }}
                    >
                      {row.name || 'Без ФИО'}
                      <small>{row.phone?.trim() || 'Без телефона'}</small>
                      <small>
                        {row.active
                          ? row.jobs
                              .map(j =>
                                [positions[j.role], j.speciality, j.alias].filter(Boolean).join(' · '),
                              )
                              .join(', ') ||
                            row.roles.map(role => positions[role]).join(' · ') ||
                            row.speciality
                          : 'Неактивен'}
                      </small>
                    </button>
                  </li>
                ))}
              </ul>
            </>
          )}
        </>
      )}
      <p role="status">{busy ? 'Загрузка…' : message}</p>
    </div>
  )
}
