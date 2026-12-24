import { Assistant, KnowledgeGaps } from '../components/Assistant'
import { useEffect, useState } from 'react'
import { ApiError, knowledge, request, type Article, type Section } from '../api'

function Reading({ article }: { article: Article }) {
  return (
    <>
      <h2>{article.title}</h2>
      {article.items.map(item => (
        <article key={item.id}>
          <strong>
            {item.item_number} {item.title}
          </strong>
          <p>{item.text}</p>
          {item.extra &&
            (/^https?:\/\/\S+$/i.test(item.extra) ? (
              <a href={item.extra} target="_blank" rel="noreferrer">
                Открыть ссылку ↗
              </a>
            ) : (
              <p>{item.extra}</p>
            ))}
        </article>
      ))}
      {article.files.map(file => {
        const url = '/api/knowledge/files/' + file.id
        if (file.mime.startsWith('video/'))
          return <video key={file.id} src={url} controls playsInline preload="metadata" />
        if (file.mime.startsWith('image/')) return <img key={file.id} src={url} alt={file.name} />
        return (
          <a key={file.id} href={url}>
            {file.name} ↓
            {file.mime === 'application/pdf' && (
              <small>{file.indexed ? ' · Текст доступен помощнику' : ' · Без поиска по тексту'}</small>
            )}
          </a>
        )
      })}
    </>
  )
}

export function Knowledge({ edit }: { edit: boolean }) {
  const [sections, setSections] = useState<Section[]>([])
  const [archive, setArchive] = useState<{ id: number; title: string }[]>([])
  const [query, setQuery] = useState('')
  const [article, setArticle] = useState<Article>()
  const [editing, setEditing] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  async function run(action: () => Promise<void>) {
    setBusy(true)
    setError('')
    try {
      await action()
    } catch (e) {
      setError(
        e instanceof ApiError && e.status === 409
          ? 'Статью уже изменили. Скопируйте свои правки и откройте статью заново.'
          : e instanceof ApiError && [413, 415].includes(e.status)
            ? 'Проверьте размер и формат файла.'
            : 'Не удалось выполнить запрос. Проверьте соединение и права доступа.',
      )
    } finally {
      setBusy(false)
    }
  }

  async function list() {
    setSections(await knowledge.sections())
    if (edit) setArchive(await request<{ id: number; title: string }[]>('knowledge/archive'))
  }
  useEffect(() => {
    void run(list)
  }, [])

  async function open(id: number) {
    setArticle(await knowledge.read(id))
    setEditing(false)
    window.scrollTo(0, 0)
  }

  return (
    <div className="library">
      <h1>База знаний</h1>
      <a href="#tests">Тестирование →</a>
      <Assistant open={id => void run(() => open(id))} />
      {edit && !article && <KnowledgeGaps />}
      {!article ? (
        <>
          <input
            className="phone"
            type="search"
            aria-label="Поиск по названию"
            placeholder="Поиск по названию"
            value={query}
            onChange={e => setQuery(e.target.value)}
          />
          {sections.map(section => (
            <article key={section.id}>
              <h2>{section.title}</h2>
              {section.articles
                .filter(a => a.title.toLowerCase().includes(query.trim().toLowerCase()))
                .map(a => (
                  <button key={a.id} className="choice" disabled={busy} onClick={() => run(() => open(a.id))}>
                    {a.title}
                  </button>
                ))}
              {edit && (
                <button
                  className="link"
                  disabled={busy}
                  onClick={() => {
                    setEditing(true)
                    setArticle({ title: '', section_id: section.id, items: [{}], files: [] })
                    window.scrollTo(0, 0)
                  }}
                >
                  + Статья
                </button>
              )}
            </article>
          ))}
          {!sections.length && !busy && <p>Пока нет разделов</p>}
          {edit && (
            <button
              className="primary"
              disabled={busy}
              onClick={() => {
                const title = prompt('Название раздела')?.trim()
                if (title)
                  void run(async () => {
                    await knowledge.createSection(title)
                    await list()
                  })
              }}
            >
              Добавить раздел
            </button>
          )}
          {edit && archive.length > 0 && (
            <details>
              <summary>Архив статей · {archive.length} ▾</summary>
              {archive.map(a => (
                <button
                  key={a.id}
                  className="choice"
                  disabled={busy}
                  onClick={() => {
                    if (confirm('Вернуть статью «' + a.title + '» в базу знаний?'))
                      void run(async () => {
                        await request('knowledge/articles/' + a.id + '/visibility', { active: true })
                        await list()
                      })
                  }}
                >
                  Восстановить · {a.title}
                </button>
              ))}
            </details>
          )}
        </>
      ) : (
        <>
          <button
            className="link"
            disabled={busy}
            onClick={() => {
              if (editing && !confirm('Закрыть без сохранения?')) return
              setArticle(undefined)
              setEditing(false)
              void run(list)
            }}
          >
            ← К разделам
          </button>
          {editing && edit ? (
            <form
              className="editor"
              onSubmit={event => {
                event.preventDefault()
                void run(async () => {
                  const result = await knowledge.save(article)
                  await open(result.id)
                })
              }}
            >
              <label>
                Название статьи
                <input
                  required
                  value={article.title}
                  onChange={e => setArticle({ ...article, title: e.target.value })}
                />
              </label>
              {article.items.map((item, i) => {
                const update = (key: string, value: string) =>
                  setArticle({
                    ...article,
                    items: article.items.map((part, n) => (n === i ? { ...part, [key]: value } : part)),
                  })
                return (
                  <div key={i}>
                    <label>
                      Подзаголовок
                      <input value={item.title ?? ''} onChange={e => update('title', e.target.value)} />
                    </label>
                    <label>
                      Текст
                      <textarea
                        rows={6}
                        value={item.text ?? ''}
                        onChange={e => update('text', e.target.value)}
                      />
                    </label>
                    <label>
                      Ссылка или примечание
                      <input value={item.extra ?? ''} onChange={e => update('extra', e.target.value)} />
                    </label>
                  </div>
                )
              })}
              <button
                type="button"
                className="link"
                onClick={() => setArticle({ ...article, items: [...article.items, {}] })}
              >
                + Блок текста
              </button>
              <button className="primary" disabled={busy}>
                Сохранить
              </button>
            </form>
          ) : (
            <>
              <Reading article={article} />
              {edit && (
                <>
                  <button className="link" disabled={busy} onClick={() => setEditing(true)}>
                    Редактировать
                  </button>
                  <label>
                    Фото, видео или PDF до 100 МБ
                    <input
                      type="file"
                      disabled={busy}
                      accept="image/png,image/jpeg,video/mp4,video/quicktime,video/webm,application/pdf"
                      onChange={e => {
                        const file = e.target.files?.[0]
                        e.target.value = ''
                        if (file && article.id)
                          void run(async () => {
                            await knowledge.upload(article.id!, file)
                            await open(article.id!)
                          })
                      }}
                    />
                  </label>
                  {article.files.map(f => (
                    <button
                      key={f.id}
                      className="link"
                      disabled={busy}
                      onClick={() => {
                        if (confirm('Удалить файл «' + f.name + '» без возможности восстановления?'))
                          void run(async () => {
                            await request(
                              'knowledge/articles/' + article.id + '/files/' + f.id + '/remove',
                              {},
                            )
                            await open(article.id!)
                          })
                      }}
                    >
                      Удалить файл · {f.name}
                    </button>
                  ))}
                  <button
                    className="link"
                    disabled={busy}
                    onClick={() => {
                      if (confirm('Убрать статью и вложения из доступа сотрудников и поиска ИИ?'))
                        void run(async () => {
                          await request('knowledge/articles/' + article.id + '/visibility', {
                            active: false,
                            version: article.version,
                          })
                          setArticle(undefined)
                          await list()
                        })
                    }}
                  >
                    В архив
                  </button>
                </>
              )}
            </>
          )}
        </>
      )}
      {busy && <p role="status">Загрузка…</p>}
      {error && <p role="alert">{error}</p>}
    </div>
  )
}
