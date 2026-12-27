import { EditorBar } from '../components/EditorBar'
import { Link, useParams, useNavigate, Navigate } from 'react-router-dom'
import { Back, State, useOpen } from '../components/Navigation'
import { useDialog, useDraft } from '../components/Dialog'
import { ChevronRight } from 'lucide-react'
import { EmployeeTests } from '../quizzes/Results'
import { EmployeeShifts } from '../reports/ShiftReport'
import { ReviewSummary } from '../reports/ReviewSummary'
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
  const { personId, mode } = useParams()
  const navigate = useNavigate()
  const open = useOpen()
  const { confirm } = useDialog()
  const draft = useDraft()
  const [changes, setChanges] = useState<StaffRecord>()
  function setPerson(value: StaffRecord) {
    draft.mark()
    setChanges(value)
  }
  useEffect(() => {
    setChanges(undefined)
  }, [personId, mode])
  const [query, setQuery] = useState('')
  const [filter, setFilter] = useState<'active' | 'missing' | 'head_nurse' | 'archive'>('active')
  const editing = personId === 'new' || mode === 'edit'
  const scroll = () => window.scrollTo(0, 0)
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState('')

  async function load(change?: () => Promise<unknown>) {
    setBusy(true)
    setMessage('')
    try {
      if (change) {
        await change()
        draft.clear()
        setChanges(undefined)
        if (personId) void navigate('/directory', { replace: true })
        setRows(undefined)
      }
      setRows(await api.directory())
      if (change) {
        setMessage('Изменения сохранены')
        scroll()
      }
    } catch (e) {
      scroll()
      setMessage(
        e instanceof ApiError && e.status === 403
          ? 'Изменение этой записи запрещено'
          : e instanceof ApiError && e.status === 409
            ? 'Изменения не сохранены. Обновите карточку и проверьте номер и имя в графике.'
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
  const active = rows?.filter(row => row.active) ?? []
  const groups = {
    active,
    archive: rows?.filter(row => !row.active) ?? [],
    missing,
    head_nurse: active.filter(row => row.roles.includes('head_nurse')),
  }
  const visible = groups[filter]
    .filter(row => matchesEmployee(row, query))
    .sort((a, b) => (a.name ?? '').localeCompare(b.name ?? '', 'ru'))

  const original = rows?.find(row => String(row.id) === personId)
  const person = editing ? (changes ?? (personId === 'new' ? blank : original)) : original

  const senior = !!original?.roles.includes('head_nurse')
  const canEdit = original && !original.self && (admin || !senior)
  async function changeSeniority() {
    if (!original?.id || !admin) return
    const action = senior
      ? 'Снять права старшей медсестры и оставить права ассистента'
      : 'Назначить старшей медсестрой и открыть доступ к данным сотрудников'
    if (!(await confirm(action + ' — ' + original.name + '?', senior ? 'Снять права' : 'Назначить'))) return
    const roles: Position[] = original.roles.filter(r => r === 'doctor')
    roles.push(senior ? 'assistant' : 'head_nurse')
    const id = original.id
    setFilter('active')
    void load(() => api.assign(id, roles, original.roles))
  }
  if (personId && personId !== 'new' && !original)
    return (
      <>
        <Back to="/directory">К списку сотрудников</Back>
        {rows ? (
          <State empty>Сотрудник не найден</State>
        ) : message ? (
          <State retry={() => void load()}>{message}</State>
        ) : (
          <State>Загружаю карточку…</State>
        )}
      </>
    )
  const access = mode === 'access'
  if (
    mode &&
    (!['edit', 'access', 'ratings', 'tests'].includes(mode) ||
      ((editing || access) && !canEdit) ||
      !original?.active)
  )
    return <Navigate to="/directory" replace />
  return (
    <div className="reports">
      {draft.guard}
      <h1>Сотрудники</h1>
      {(busy || message) && <p role="status">{busy ? 'Загрузка…' : message}</p>}
      {!person && admin && issues.length > 0 && (
        <details className="summary">
          <summary>Замечания к графику · {issues.length} ▾</summary>
          <strong>Проверьте импорт расписания</strong>
          <p>Проверьте исходную таблицу перед следующим импортом.</p>
          {issues.map((s, i) => (
            <p key={i}>{s}</p>
          ))}
        </details>
      )}
      {person ? (
        <>
          {(editing || access) && original ? (
            <Back to={'/directory/' + original.id}>К карточке</Back>
          ) : (
            <Back to="/directory">К списку сотрудников</Back>
          )}
          {message && original && (
            <button
              className="choice"
              disabled={busy}
              onClick={async () => {
                if (
                  editing &&
                  !(await confirm('Сбросить изменения и загрузить актуальные данные?', 'Обновить'))
                )
                  return
                draft.clear()
                setChanges(undefined)
                void load()
              }}
            >
              Обновить карточку
            </button>
          )}
          {original && !editing && !access && (
            <>
              <section className="summary staff-card">
                <Avatar photo={original.avatar} name={original.name || '?'} />
                <div>
                  <strong>{original.name}</strong>
                  <small>{original.roles.map(r => positions[r]).join(' · ') || original.speciality}</small>
                  {original.phone && (
                    <a className="link" href={'tel:' + original.phone}>
                      {original.phone}
                    </a>
                  )}
                </div>
                {original.active && canEdit && (
                  <button
                    className="choice"
                    disabled={busy}
                    onClick={() => open('/directory/' + original.id + '/edit')}
                  >
                    Изменить данные и должности
                  </button>
                )}
                {original.active && canEdit && (
                  <Link className="link" to={'/directory/' + original.id + '/access'}>
                    {admin ? 'Роли и права доступа' : 'Управление доступом'}
                  </Link>
                )}
              </section>
              {original.active && original.id !== null && (
                <>
                  <div className="card-tabs">
                    {(
                      [
                        ['', 'Смены'],
                        ['ratings', 'Оценки'],
                        ['tests', 'Тесты'],
                      ] as const
                    ).map(([key, title]) => (
                      <Link
                        aria-current={(mode ?? '') === key ? 'page' : undefined}
                        key={key}
                        to={'/directory/' + original.id + (key ? '/' + key : '')}
                      >
                        {title}
                      </Link>
                    ))}
                  </div>
                  {mode === 'ratings' ? (
                    <>
                      <h2>Оценки коллег</h2>
                      <ReviewSummary worker={original.id} />
                      {admin && (
                        <Link className="choice" to={'/reports/journal?recipient=' + original.id}>
                          Журнал оценок сотрудника
                        </Link>
                      )}
                    </>
                  ) : mode === 'tests' ? (
                    <EmployeeTests worker={original.id} />
                  ) : !mode ? (
                    <>
                      <h2>Статистика смен</h2>
                      <EmployeeShifts key={original.id} worker={original.id} roles={original.roles} />
                    </>
                  ) : null}
                </>
              )}
            </>
          )}
          {person.active && editing && (
            <form
              className="editor"
              onSubmit={async event => {
                event.preventDefault()
                if (
                  original &&
                  phoneKey(original.phone) !== phoneKey(person.phone) &&
                  !(await confirm(
                    'При добавлении или смене номера завершатся все сеансы сотрудника, сбросятся ключи доступа и привязка Telegram. Продолжить?',
                  ))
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
              <h2>{person.id ? 'Изменить данные' : 'Новый сотрудник'}</h2>
              <EditorBar busy={busy} disabled={!original && !person.roles.length} />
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
              {original && admin && (
                <small>
                  Права старшей медсестры и администратора меняются в карточке сотрудника → «Роли и права
                  доступа».
                </small>
              )}
              <fieldset>
                <legend>Должности</legend>
                {(Object.keys(positions) as Position[])
                  .filter(key => (admin && !original) || key !== 'head_nurse')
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
            </form>
          )}
          {access && original?.active && (
            <>
              <h2>{admin ? 'Роли и права доступа' : 'Управление доступом'}</h2>
              <section className="summary access-panel">
                <strong>{original.name}</strong>
                <p>{original.roles.map(r => positions[r]).join(' · ') || 'Нет должности'}</p>
                {admin && (
                  <Link
                    className="choice"
                    to="/admin"
                    state={{ parent: '/directory/' + original.id + '/access', worker: original.id }}
                  >
                    Права администратора →
                  </Link>
                )}
                {original.active && admin && (
                  <button className="link" disabled={busy} onClick={changeSeniority}>
                    {senior ? 'Снять права старшей медсестры' : 'Назначить старшей медсестрой'}
                  </button>
                )}
              </section>
              <h3>Сброс и отключение доступа</h3>
            </>
          )}
          {access && original?.active && (
            <button
              className="logout"
              disabled={busy || !!changes}
              onClick={async () => {
                if (
                  await confirm(
                    'Сбросить доступ для «' +
                      original.name +
                      '»? Все сеансы приложения завершатся, ключи доступа и текущий код будут отозваны. Войти заново можно по номеру телефона. Сеансы самого Telegram сохранятся.',
                    'Сбросить доступ',
                    true,
                  )
                )
                  void load(() => request('staff/directory/' + original.id + '/reset-access', {}))
              }}
            >
              Сбросить доступ при потере телефона
            </button>
          )}
          {canEdit && (access || !original.active) && (
            <button
              className="logout"
              disabled={busy || !!changes}
              onClick={async () => {
                if (
                  await confirm(
                    (original.active ? 'Закрыть доступ' : 'Восстановить доступ') +
                      ' — ' +
                      original.name +
                      '?',
                    original.active ? 'Закрыть доступ' : 'Восстановить',
                    original.active,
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
              setFilter('active')
              void open('/directory/new')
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
              <div className="staff-tabs">
                {(
                  [
                    ['active', 'Работают'],
                    ['head_nurse', 'Старшие медсёстры'],
                    ['missing', 'Без телефона'],
                    ['archive', 'Архив'],
                  ] as const
                ).map(([key, title]) => (
                  <button key={key} aria-pressed={filter === key} onClick={() => setFilter(key)}>
                    {title} · {groups[key].length}
                  </button>
                ))}
              </div>
              {!visible.length && <State empty>Нет сотрудников по этим условиям</State>}
              <ul className="list">
                {visible.map(row => (
                  <li key={row.id}>
                    <button
                      className="staff-row"
                      onClick={() => {
                        void open('/directory/' + row.id)
                        setMessage('')
                      }}
                    >
                      <Avatar photo={row.avatar} name={row.name || '?'} />
                      <span>
                        {row.name || 'Без ФИО'}
                        <small>{row.phone?.trim() || 'Без телефона'}</small>
                        <small>
                          {row.active
                            ? row.roles.map(role => positions[role]).join(' · ') || row.speciality
                            : 'Неактивен'}
                        </small>
                      </span>
                      <ChevronRight size={18} />
                    </button>
                  </li>
                ))}
              </ul>
            </>
          )}
        </>
      )}
    </div>
  )
}
