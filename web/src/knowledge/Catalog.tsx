import { KnowledgeGaps } from './KnowledgeGaps'
import { Archive, ChevronRight, FilePlus2, Pencil, Plus, RotateCcw } from 'lucide-react'
import { useState } from 'react'
import { knowledge, request, type Section } from '../api'
import { useQuery } from '../hooks/useQuery'
import { useDialog } from '../components/Dialog'
import { Back, State, useOpen } from '../components/Navigation'
import { ArticleSearch } from './ArticleSearch'
import { KnowledgeTabs } from './KnowledgeTabs'

export function Catalog({
  edit,
  query,
  change,
}: {
  edit: boolean
  query: string
  change: (v: string) => void
}) {
  const { data, failed, reload } = useQuery<Section[]>('knowledge')
  const { prompt } = useDialog()
  const open = useOpen()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [created, highlight] = useState('')
  const keyword = query.trim().toLowerCase()
  async function rename(section?: Section) {
    const title = (
      await prompt(section ? 'Переименовать раздел' : 'Название нового раздела', section?.title ?? '')
    )?.trim()
    if (!title || title === section?.title) return
    setBusy(true)
    setError('')
    try {
      if (section) await request('knowledge/sections/' + section.id, { title, previous: section.title })
      else await knowledge.createSection(title)
      change('')
      highlight(title)
      window.scrollTo(0, 0)
      reload()
    } catch {
      setError('Не удалось сохранить раздел. Обновите список и проверьте название.')
    } finally {
      setBusy(false)
    }
  }
  const sections = data
    ?.map(s => ({
      ...s,
      articles: s.title.toLowerCase().includes(keyword)
        ? s.articles
        : s.articles.filter(a => a.title.toLowerCase().includes(keyword)),
    }))
    .filter(s => !keyword || s.articles.length || s.title.toLowerCase().includes(keyword))
    .sort((a, b) => Number(b.title === created) - Number(a.title === created))
  return (
    <>
      <div className="kb-heading">
        <h1>База знаний</h1>
        {edit && (
          <button className="kb-button" onClick={() => open('/knowledge/archive')}>
            <Archive size={17} />
            Архив
          </button>
        )}
      </div>
      <KnowledgeTabs />
      {edit && <KnowledgeGaps />}
      <ArticleSearch query={query} change={change} />
      <div className="kb-heading">
        <h2>{keyword ? 'По названию' : 'Разделы'}</h2>
        {edit && (
          <button className="kb-button solid" disabled={busy} onClick={() => rename()}>
            <Plus size={19} />
            Добавить раздел
          </button>
        )}
      </div>
      {error && (
        <State
          retry={() => {
            setError('')
            reload()
          }}
        >
          {error}
        </State>
      )}
      {failed ? (
        <State retry={reload}>Не удалось загрузить разделы</State>
      ) : !sections ? (
        <State>Загружаю разделы…</State>
      ) : !sections.length ? (
        <State empty>{keyword ? 'Совпадений по названию нет' : 'Пока нет разделов'}</State>
      ) : (
        sections.map(section => (
          <article className="kb-section" key={section.id}>
            <div className="kb-heading">
              <h2>{section.title}</h2>
              {edit && (
                <div className="kb-buttons">
                  <button
                    className="kb-icon"
                    title="Переименовать раздел"
                    aria-label={'Переименовать раздел «' + section.title + '»'}
                    disabled={busy}
                    onClick={() => rename(section)}
                  >
                    <Pencil size={18} />
                  </button>
                  <button
                    className="kb-button"
                    aria-label={'Добавить статью в раздел «' + section.title + '»'}
                    onClick={() => open('/knowledge/new/' + section.id)}
                  >
                    <FilePlus2 size={17} />
                    Статья
                  </button>
                </div>
              )}
            </div>
            {section.articles.map(a => (
              <button key={a.id} className="kb-row" onClick={() => open('/knowledge/' + a.id)}>
                <span>{a.title}</span>
                <ChevronRight size={18} />
              </button>
            ))}
            {!section.articles.length && <p>Пока нет статей</p>}
          </article>
        ))
      )}
    </>
  )
}

export function ArticleArchive() {
  const { data, failed, reload } = useQuery<{ id: number; title: string }[]>('knowledge/archive')
  const { confirm } = useDialog()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  async function restore(id: number, title: string) {
    if (!(await confirm('Вернуть статью «' + title + '» в базу знаний?', 'Восстановить'))) return
    setBusy(true)
    try {
      await request('knowledge/articles/' + id + '/visibility', { active: true })
      setError('')
      reload()
    } catch {
      setError('Не удалось восстановить статью')
    } finally {
      setBusy(false)
    }
  }
  return (
    <>
      <Back to="/knowledge">К разделам</Back>
      <h1>Архив статей</h1>
      {error && <p role="alert">{error}</p>}
      {failed ? (
        <State retry={reload}>Не удалось открыть архив</State>
      ) : !data ? (
        <State>Загружаю архив…</State>
      ) : !data.length ? (
        <State empty>В архиве пока нет статей</State>
      ) : (
        data.map(a => (
          <article key={a.id}>
            <h2>{a.title}</h2>
            <button className="link" disabled={busy} onClick={() => restore(a.id, a.title)}>
              <RotateCcw size={17} />
              Восстановить
            </button>
          </article>
        ))
      )}
    </>
  )
}
