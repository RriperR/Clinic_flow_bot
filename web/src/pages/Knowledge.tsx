import { Navigate, useLocation, useNavigate, useParams } from 'react-router-dom'
import { useState } from 'react'
import { Back, State, useOpen } from '../components/Navigation'
import { useDraft } from '../components/Dialog'
import { Assistant, KnowledgeGaps } from '../components/Assistant'
import { KnowledgeTabs } from '../knowledge/KnowledgeTabs'
import { ArticleArchive, Catalog } from '../knowledge/Catalog'
import { Reading, ArticleEditor } from '../knowledge/Article'
import { ArticleActions } from '../knowledge/ArticleActions'
import { ApiError, knowledge, type Article } from '../api'
import { useQuery } from '../hooks/useQuery'

function EditArticle({ initial }: { initial: Article }) {
  const draft = useDraft()
  const navigate = useNavigate()
  const [article, setArticle] = useState(initial)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  async function save() {
    if (busy) return
    setBusy(true)
    setError('')
    try {
      const result = await knowledge.save(article)
      draft.clear()
      void navigate('/knowledge/' + result.id, { replace: true })
    } catch (e) {
      setError(
        e instanceof ApiError && e.status === 409
          ? 'Данные уже изменились. Скопируйте свои правки и обновите страницу.'
          : 'Не удалось сохранить статью. Проверьте соединение и название.',
      )
    } finally {
      setBusy(false)
    }
  }
  return (
    <>
      {draft.guard}
      <h1>{article.id ? 'Редактирование статьи' : 'Новая статья'}</h1>
      <ArticleEditor
        article={article}
        setArticle={setArticle}
        dirty={draft.mark}
        busy={busy}
        save={save}
        error={error}
      />
    </>
  )
}

function ArticlePage({ id, editing, edit }: { id: string; editing: boolean; edit: boolean }) {
  const { data, failed, reload } = useQuery<Article>('knowledge/articles/' + id)
  const fromChat = useLocation().state?.parent === '/knowledge/chat'
  return (
    <>
      {editing ? (
        <Back to={'/knowledge/' + id}>К статье</Back>
      ) : fromChat ? (
        <Back to="/knowledge/chat">К диалогу</Back>
      ) : (
        <Back to="/knowledge">К разделам</Back>
      )}
      {failed ? (
        <State retry={reload}>Не удалось открыть статью. Возможно, она в архиве.</State>
      ) : !data ? (
        <State>Открываю статью…</State>
      ) : editing ? (
        <EditArticle initial={data} />
      ) : (
        <>
          {edit ? <ArticleActions article={data} refresh={reload} /> : <h1>{data.title}</h1>}
          <Reading article={data} />
        </>
      )}
    </>
  )
}

export function Knowledge({ edit }: { edit: boolean }) {
  const { articleId: id, mode } = useParams()
  const [query, change] = useState('')
  const open = useOpen()
  const parent = useLocation().state?.parent
  const reading = !!id && /^\d+$/.test(id) && !mode
  const chat = id === 'chat' && !mode
  function screen() {
    if (!id || chat) return null
    if (edit && id === 'archive' && !mode) return <ArticleArchive />
    if (edit && id === 'new' && /^\d+$/.test(mode ?? ''))
      return (
        <>
          <Back to="/knowledge">К разделам</Back>
          <EditArticle key={mode} initial={{ title: '', section_id: Number(mode), items: [{}], files: [] }} />
        </>
      )
    if (/^\d+$/.test(id) && (!mode || (edit && mode === 'edit')))
      return <ArticlePage key={id + mode} id={id} edit={edit} editing={mode === 'edit'} />
    return <Navigate to="/knowledge" replace />
  }
  return (
    <div className="library">
      {(!id || (reading && parent === '/knowledge')) && (
        <div hidden={!!id}>
          <Catalog edit={edit} query={query} change={change} />
        </div>
      )}
      {(chat || (reading && parent === '/knowledge/chat')) && (
        <div hidden={!chat}>
          <h1>База знаний</h1>
          <KnowledgeTabs />
          {edit && <KnowledgeGaps />}
          <Assistant open={id => void open('/knowledge/' + id)} />
        </div>
      )}
      {screen()}
    </div>
  )
}
