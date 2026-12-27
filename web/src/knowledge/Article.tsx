import { useState } from 'react'
import type { Article } from '../api'
export function Reading({ article }: { article: Article }) {
  return (
    <>
      <h2>{article.title}</h2>
      {article.items.map((item, index) => (
        <article key={item.id ?? 'block-' + index}>
          <strong>
            {item.item_number} {item.title}
          </strong>
          <p>{item.text}</p>
          {item.extra &&
            (/^https?:\/\/\S+$/i.test(item.extra) ? (
              <a href={item.extra} target="_blank" rel="noreferrer">
                {item.extra} ↗
              </a>
            ) : (
              <p>{item.extra}</p>
            ))}
        </article>
      ))}
      {article.files.map(file => {
        const url = '/api/knowledge/files/' + file.id
        if (file.mime.startsWith('video/'))
          return (
            <figure key={file.id}>
              <video src={url} controls playsInline preload="metadata" />
              <figcaption>
                {file.name} · <a href={url}>Открыть видео</a>
              </figcaption>
            </figure>
          )
        if (file.mime.startsWith('image/'))
          return (
            <a key={file.id} href={url} target="_blank" rel="noreferrer">
              <img loading="lazy" src={url} alt={file.name} />
            </a>
          )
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

export function ArticleEditor({
  article,
  setArticle,
  dirty,
  save,
  busy,
}: {
  article: Article
  setArticle: (value: Article) => void
  dirty: () => void
  save: () => void
  busy: boolean
}) {
  const [preview, show] = useState(false)
  if (preview)
    return (
      <>
        <button className="link" onClick={() => show(false)}>
          К редактированию
        </button>
        <Reading article={article} />
      </>
    )
  return (
    <form
      className="editor"
      inert={busy}
      onChange={dirty}
      onSubmit={event => {
        event.preventDefault()
        save()
      }}
    >
      <label>
        Название статьи
        <input
          required
          maxLength={500}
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
          <article key={i}>
            <strong>Блок {i + 1}</strong>
            <label>
              Номер пункта
              <input value={item.item_number ?? ''} onChange={e => update('item_number', e.target.value)} />
            </label>
            <label>
              Подзаголовок
              <input value={item.title ?? ''} onChange={e => update('title', e.target.value)} />
            </label>
            <label>
              Текст
              <textarea rows={6} value={item.text ?? ''} onChange={e => update('text', e.target.value)} />
            </label>
            <label>
              Ссылка или примечание
              <input value={item.extra ?? ''} onChange={e => update('extra', e.target.value)} />
            </label>
            {!item.id && article.items.length > 1 && (
              <button
                type="button"
                className="link"
                onClick={() => {
                  dirty()
                  setArticle({ ...article, items: article.items.filter((_, index) => index !== i) })
                }}
              >
                Убрать новый блок
              </button>
            )}
          </article>
        )
      })}
      <button
        type="button"
        className="link"
        onClick={() => {
          dirty()
          setArticle({ ...article, items: [...article.items, {}] })
        }}
      >
        + Блок текста
      </button>
      <button type="button" className="choice" onClick={() => show(true)}>
        Предпросмотр статьи
      </button>
      <button className="primary" disabled={busy || !article.title.trim()}>
        Сохранить
      </button>
    </form>
  )
}
