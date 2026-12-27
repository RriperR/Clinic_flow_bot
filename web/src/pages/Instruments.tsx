import { useParams, useNavigate } from 'react-router-dom'
import { useDraft } from '../components/Dialog'
import { Back, State, useOpen } from '../components/Navigation'
import { compress } from '../image'
import { useQuery } from '../hooks/useQuery'
import { useEffect, useState } from 'react'
import { ChevronDown } from 'lucide-react'
import { ApiError, request } from '../api'

type Route = { id: number; name: string; room: string; destination: string | null }
type Item = Route & { source: number; target: number | null; destinations: { id: number; name: string }[] }
type Inventory = { items: Item[]; history: (Route & { photos: boolean; date: string })[] }

function Photo({ name, label, busy }: { name: string; label: string; busy: boolean }) {
  const [url, setUrl] = useState('')
  useEffect(
    () => () => {
      if (url) URL.revokeObjectURL(url)
    },
    [url],
  )
  return (
    <label className="move-photo">
      <strong>{label}</strong>
      {url && <img src={url} alt={'Снимок · ' + label} />}
      <span>{url ? 'Заменить' : 'Добавить фото'}</span>
      <input
        aria-label={label}
        name={name}
        disabled={busy}
        type="file"
        accept="image/*"
        required
        onChange={event => {
          const file = event.target.files?.[0]
          setUrl(file ? URL.createObjectURL(file) : '')
        }}
      />
    </label>
  )
}

function Move({ item, done }: { item: Item; done: (sent: boolean) => void }) {
  const draft = useDraft()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  async function submit(form: FormData) {
    setBusy(true)
    try {
      const before = await compress(form.get('before') as File)
      const after = await compress(form.get('after') as File)
      await request(
        'instruments',
        {
          instrument: item.id,
          source: item.source,
          target: item.target ?? Number(form.get('target')),
          before,
          after,
        },
        60000,
      )
      draft.clear()
      done(true)
    } catch (e) {
      setError(
        e instanceof ApiError && e.status === 409
          ? 'Маршрут изменился. Вернитесь к списку.'
          : 'Проверьте фотографии и соединение. Перед повтором сверьтесь с журналом.',
      )
    } finally {
      setBusy(false)
    }
  }
  return (
    <form
      className="summary editor"
      onChange={draft.mark}
      onSubmit={e => {
        e.preventDefault()
        void submit(new FormData(e.currentTarget))
      }}
    >
      {draft.guard}
      <h2>{item.name}</h2>
      <p>
        {item.room} → {item.destination ?? 'Стерилизационная'}
      </p>
      {item.destinations.length > 1 && (
        <label>
          Стерилизационная
          <select name="target" required defaultValue="" disabled={busy}>
            <option value="">Выберите кабинет</option>
            {item.destinations.map(d => (
              <option key={d.id} value={d.id}>
                {d.name}
              </option>
            ))}
          </select>
        </label>
      )}
      <small>Снимайте только инструмент, без людей и документов.</small>
      <div className="move-photos">
        <Photo name="before" label="До перемещения" busy={busy} />
        <Photo name="after" label="После перемещения" busy={busy} />
      </div>
      {error && <p role="alert">{error}</p>}
      <button className="primary" disabled={busy}>
        {busy ? 'Сохраняю…' : 'Подтвердить перемещение'}
      </button>
      <button className="link" type="button" disabled={busy} onClick={() => done(false)}>
        Вернуться к списку
      </button>
    </form>
  )
}

export function Instruments() {
  const { data, failed, reload: load } = useQuery<Inventory>('instruments')
  const { itemId } = useParams()
  const open = useOpen()
  const navigate = useNavigate()
  const selected = data?.items.find(i => String(i.id) === itemId)
  const [sent, setSent] = useState(false)
  const [query, setQuery] = useState('')
  const items = data?.items.filter(i =>
    (i.room + ' ' + i.name).toLowerCase().includes(query.trim().toLowerCase()),
  )
  return (
    <div className="workflow">
      {itemId ? <Back to="/instruments">К инструментам</Back> : <Back to="/home">Главная</Back>}
      <h1>Инструменты</h1>
      {sent && <p role="status">Перемещение зарегистрировано.</p>}
      {failed ? (
        <State retry={load}>Не удалось загрузить инструменты</State>
      ) : !data ? (
        <State>Загружаю список…</State>
      ) : itemId && !selected ? (
        <State empty>Инструмент не найден</State>
      ) : selected ? (
        <Move
          item={selected}
          key={selected.id}
          done={ok => {
            setSent(ok)
            void navigate('/instruments', { replace: true })
            if (ok) load()
          }}
        />
      ) : (
        <>
          <input
            type="search"
            className="phone"
            placeholder="Кабинет или инструмент"
            aria-label="Поиск"
            value={query}
            onChange={e => setQuery(e.target.value)}
          />
          {!items?.length && <p>{query ? 'Ничего не найдено' : 'Список инструментов пока пуст.'}</p>}
          {items?.map(i => (
            <button
              className="choice"
              key={i.id}
              disabled={!i.destinations.length}
              onClick={() => {
                setSent(false)
                void open('/instruments/' + i.id)
              }}
            >
              {i.name}
              <small>
                {i.room} →{' '}
                {i.destination ||
                  (i.destinations.length ? 'Выбрать стерилизационную' : 'Маршрут не определён')}
              </small>
            </button>
          ))}
        </>
      )}
      {data && (
        <>
          <div className="heading">
            <h2>Последние перемещения</h2>
            {!selected && (
              <button className="link" onClick={load}>
                Обновить
              </button>
            )}
          </div>
          {!data.history.length && <p>Записей пока нет.</p>}
          {data.history.map(m => (
            <details key={m.id}>
              <summary>
                <span>
                  {m.name}
                  <small>
                    {m.date} · {m.room} → {m.destination}
                  </small>
                </span>
                <ChevronDown />
              </summary>
              {m.photos ? (
                <div className="photos">
                  {['before', 'after'].map((side, i) => (
                    <a
                      key={side}
                      href={'/api/instruments/' + m.id + '/' + side}
                      target="_blank"
                      rel="noreferrer"
                    >
                      {i ? 'После' : 'До'}
                      <img
                        loading="lazy"
                        alt={i ? 'После' : 'До'}
                        src={'/api/instruments/' + m.id + '/' + side}
                      />
                    </a>
                  ))}
                </div>
              ) : (
                <p>Фотографии недоступны. Снимки из приложения хранятся один год.</p>
              )}
            </details>
          ))}
        </>
      )}
    </div>
  )
}
