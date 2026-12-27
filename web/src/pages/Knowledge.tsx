import { Link, Navigate, useLocation, useParams, useNavigate } from 'react-router-dom'
import { useDraft, useDialog } from '../components/Dialog'
import { Back, State, useOpen } from '../components/Navigation'
import { Reading, ArticleEditor } from '../knowledge/Article'
import { KnowledgeTabs } from '../knowledge/KnowledgeTabs'
import { ArticleSearch } from '../knowledge/ArticleSearch'
import { Assistant, KnowledgeGaps } from '../components/Assistant'
import { useEffect, useState } from 'react'
import { ApiError, knowledge, request, type Article, type Section } from '../api'

export function Knowledge({ edit }: { edit: boolean }) {
  const [sections, setSections] = useState<Section[]>([])
  const [archive, setArchive] = useState<{ id: number; title: string }[]>([])
  const [query, setQuery] = useState('')
  const [article, setArticle] = useState<Article>()
  const { articleId: route, mode } = useParams()
  const managing = route === 'manage'
  const chat = route === 'chat'
  const articleId = managing || chat ? undefined : route
  const editing = mode === 'edit' || articleId === 'new'
  const parent = useLocation().state?.parent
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
          ? 'Данные уже изменились. Скопируйте свои правки и обновите страницу.'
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
    if (edit && managing) setArchive(await request<{ id: number; title: string }[]>('knowledge/archive'))
  }
  useEffect(() => {
    let current = true
    setError('')
    setArticle(undefined)
    if (chat || (managing && !edit)) return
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
  }, [articleId, mode, revision, edit, managing, chat])
  if (chat)
    return (
      <div className="library">
        <h1>База знаний</h1>
        <KnowledgeTabs edit={edit} />
        <Assistant open={id => void open('/knowledge/' + id)} />
      </div>
    )
  if ((editing || managing) && !edit) return <Navigate to="/knowledge" replace />
  if (
    articleId === 'new'
      ? !/^\d+$/.test(mode ?? '')
      : articleId && (!/^\d+$/.test(articleId) || (mode && mode !== 'edit'))
  )
    return <Navigate to="/knowledge" replace />
  const matches = (a: { title: string }) => a.title.toLowerCase().includes(query.trim().toLowerCase())
  const back =
    editing && articleId !== 'new' ? (
      <Back to={'/knowledge/' + articleId}>К статье</Back>
    ) : parent === '/knowledge/chat' ? (
      <Back to="/knowledge/chat">К диалогу</Back>
    ) : parent === '/knowledge/manage' ? (
      <Back to="/knowledge/manage">К управлению</Back>
    ) : (
      <Back to="/knowledge">К разделам</Back>
    )
  return (
    <div className="library">
      <h1>База знаний</h1>
      {draft.guard}
      {articleId && back}
      {!articleId && <KnowledgeTabs edit={edit} />}
      {managing && <KnowledgeGaps />}
      {articleId && !article ? (
        error ? (
          <State retry={() => reload(n => n + 1)}>{error}</State>
        ) : (
          <State>Открываю статью…</State>
        )
      ) : !articleId || !article ? (
        <>
          {!managing && <ArticleSearch query={query} change={setQuery} />}
          {!managing && query.trim() && <h2>По названию</h2>}
          {!managing && query.trim() && !sections.some(s => s.articles.some(matches)) && (
            <p>Нет совпадений по названию</p>
          )}
          {sections
            .filter(s => managing || !query.trim() || s.articles.some(matches))
            .map(section => (
              <article key={section.id}>
                <h2>{section.title}</h2>
                {section.articles
                  .filter(a => managing || matches(a))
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
                {managing && (
                  <button
                    className="link"
                    disabled={busy}
                    onClick={async () => {
                      const title = (await prompt('Название раздела', section.title))?.trim()
                      if (title && title !== section.title)
                        void run(async () => {
                          await request('knowledge/sections/' + section.id, {
                            title,
                            previous: section.title,
                          })
                          await list()
                        })
                    }}
                  >
                    Переименовать раздел
                  </button>
                )}
                {managing && (
                  <button
                    className="link"
                    disabled={busy}
                    onClick={() => open('/knowledge/new/' + section.id)}
                  >
                    + Статья
                  </button>
                )}
              </article>
            ))}
          {!managing && (
            <Link className="choice" to="/tests">
              Тестирование →
            </Link>
          )}
          {!sections.length && !busy && <p>Пока нет разделов</p>}
          {managing && (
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
          {managing && archive.length > 0 && (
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
            <ArticleEditor
              article={article}
              setArticle={setArticle}
              dirty={draft.mark}
              busy={busy}
              save={() =>
                void run(async () => {
                  const result = await knowledge.save(article)
                  draft.clear()
                  void navigate('/knowledge/' + result.id, { replace: true })
                })
              }
            />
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
