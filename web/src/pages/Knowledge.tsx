import { Link, Navigate, useParams, useNavigate } from 'react-router-dom'
import { useDraft, useDialog } from '../components/Dialog'
import { Back, State, useOpen } from '../components/Navigation'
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
  const { articleId, mode } = useParams()
  const editing = mode === 'edit' || articleId === 'new'
  const navigate = useNavigate()
  const open = useOpen()
  const draft = useDraft()
  const { confirm, prompt } = useDialog()
  const [revision, reload] = useState(0)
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
    let current = true
    setError('')
    setArticle(undefined)
    if (!articleId) {
      void run(list)
    } else if (articleId === 'new') {
      setBusy(false)
      if (edit) setArticle({ title: '', section_id: Number(mode), items: [{}], files: [] })
    } else if (/^\d+$/.test(articleId)) {
      setBusy(true)
      knowledge
        .read(Number(articleId))
        .then(value => {
          if (current) setArticle(value)
        })
        .catch(() => {
          if (current) setError('Не удалось открыть статью. Возможно, она в архиве.')
        })
        .finally(() => {
          if (current) setBusy(false)
        })
    }
    return () => {
      current = false
    }
  }, [articleId, mode, revision, edit])
  if (editing && !edit) return <Navigate to="/knowledge" replace />
  if (
    articleId === 'new'
      ? !/^\d+$/.test(mode ?? '')
      : articleId && (!/^\d+$/.test(articleId) || (mode && mode !== 'edit'))
  )
    return <Navigate to="/knowledge" replace />
  const back =
    editing && articleId !== 'new' ? (
      <Back to={'/knowledge/' + articleId}>К статье</Back>
    ) : (
      <Back to="/knowledge">К разделам</Back>
    )
  return (
    <div className="library">
      <h1>База знаний</h1>
      {draft.guard}
      {articleId && back}
      {!articleId && <Link to="/tests">Тестирование →</Link>}
      <Assistant open={id => void open('/knowledge/' + id)} />
      {edit && !articleId && <KnowledgeGaps />}
      {articleId && !article ? (
        error ? (
          <State retry={() => reload(n => n + 1)}>{error}</State>
        ) : (
          <State>Открываю статью…</State>
        )
      ) : !articleId || !article ? (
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
                  <button
                    key={a.id}
                    className="choice"
                    disabled={busy}
                    onClick={() => open('/knowledge/' + a.id)}
                  >
                    {a.title}
                  </button>
                ))}
              {edit && (
                <button className="link" disabled={busy} onClick={() => open('/knowledge/new/' + section.id)}>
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
              onClick={async () => {
                const title = (await prompt('Название раздела'))?.trim()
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
                  onClick={async () => {
                    if (await confirm('Вернуть статью «' + a.title + '» в базу знаний?'))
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
          {editing && edit ? (
            <form
              className="editor"
              onChange={draft.mark}
              onSubmit={event => {
                event.preventDefault()
                void run(async () => {
                  const result = await knowledge.save(article)
                  draft.clear()
                  void navigate('/knowledge/' + result.id, { replace: true })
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
                onClick={() => {
                  draft.mark()
                  setArticle({ ...article, items: [...article.items, {}] })
                }}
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
                  <button
                    className="link"
                    disabled={busy}
                    onClick={() => open('/knowledge/' + article.id + '/edit')}
                  >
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
                            reload(n => n + 1)
                          })
                      }}
                    />
                  </label>
                  {article.files.map(f => (
                    <button
                      key={f.id}
                      className="link"
                      disabled={busy}
                      onClick={async () => {
                        if (await confirm('Удалить файл «' + f.name + '» без возможности восстановления?'))
                          void run(async () => {
                            await request(
                              'knowledge/articles/' + article.id + '/files/' + f.id + '/remove',
                              {},
                            )
                            reload(n => n + 1)
                          })
                      }}
                    >
                      Удалить файл · {f.name}
                    </button>
                  ))}
                  <button
                    className="link"
                    disabled={busy}
                    onClick={async () => {
                      if (await confirm('Убрать статью и вложения из доступа сотрудников и поиска ИИ?'))
                        void run(async () => {
                          await request('knowledge/articles/' + article.id + '/visibility', {
                            active: false,
                            version: article.version,
                          })
                          void navigate('/knowledge', { replace: true })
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
      {busy && (!articleId || article) && <p role="status">Загрузка…</p>}
      {error && (!articleId || article) && <p role="alert">{error}</p>}
    </div>
  )
}
