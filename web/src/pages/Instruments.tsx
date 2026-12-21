import { useQuery } from '../hooks/useQuery'
import { useState } from 'react'
import { ChevronDown } from 'lucide-react'
import { ApiError, request } from '../api'

type Route = { id: number; name: string; room: string; destination: string | null }
type Item = Route & { source: number; target: number | null; destinations: { id: number; name: string }[] }
type Inventory = { items: Item[]; history: (Route & { photos: boolean; date: string })[] }

async function compress(file: File) {
  const image = new Image()
  image.src = URL.createObjectURL(file)
  try {
    await image.decode()
    const scale = Math.min(1, 1600 / Math.max(image.naturalWidth, image.naturalHeight))
    const canvas = document.createElement('canvas')
    canvas.width = Math.max(1, Math.round(image.naturalWidth * scale))
    canvas.height = Math.max(1, Math.round(image.naturalHeight * scale))
    const ctx = canvas.getContext('2d')
    if (!ctx) throw Error()
    ctx.drawImage(image, 0, 0, canvas.width, canvas.height)
    return canvas.toDataURL('image/jpeg', 0.82).split(',')[1]
  } finally {
    URL.revokeObjectURL(image.src)
  }
}

function Move({ item, done }: { item: Item; done: (sent: boolean) => void }) {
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
      onSubmit={e => {
        e.preventDefault()
        void submit(new FormData(e.currentTarget))
      }}
    >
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
      <label>
        До перемещения
        <input name="before" disabled={busy} type="file" accept="image/*" required />
      </label>
      <label>
        После перемещения
        <input name="after" disabled={busy} type="file" accept="image/*" required />
      </label>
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
  const [selected, setSelected] = useState<Item>()
  const [sent, setSent] = useState(false)
  const [query, setQuery] = useState('')
  const items = data?.items.filter(i =>
    (i.room + ' ' + i.name).toLowerCase().includes(query.trim().toLowerCase()),
  )
  return (
    <div className="workflow">
      <a className="link" href="#home">
        ← Главная
      </a>
      <h1>Инструменты</h1>
      {sent && <p role="status">Перемещение зарегистрировано.</p>}
      {failed ? (
        <button onClick={load}>Ошибка загрузки · Повторить</button>
      ) : !data ? (
        <p>Загружаю список…</p>
      ) : selected ? (
        <Move
          item={selected}
          done={ok => {
            setSent(ok)
            setSelected(undefined)
            setQuery('')
            load()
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
                setSelected(i)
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
                <p>Фото из Telegram в приложении недоступны.</p>
              )}
            </details>
          ))}
        </>
      )}
    </div>
  )
}
