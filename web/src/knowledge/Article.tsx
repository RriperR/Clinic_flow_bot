import { Markdown } from './Markdown'
import { MarkdownField } from './MarkdownField'
import { FileUp } from 'lucide-react'
import { useDialog } from '../components/Dialog'
import { useRef } from 'react'
import { EditorBar } from '../components/EditorBar'
import { useState } from 'react'
import type { Article } from '../api'
export function Reading({ article }: { article: Article }) {
  return (
    <>
      {article.items.map((item, index) => (
        <article key={item.id ?? 'block-' + index}>
          {(item.title || item.item_number) && (
            <strong>
              {item.item_number} {item.title}
            </strong>
          )}
          {item.markdown ? <Markdown text={item.text ?? ''} /> : <p>{item.text}</p>}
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
  error,
  busy,
}: {
  article: Article
  setArticle: (value: Article) => void
  dirty: () => void
  save: () => void
  error: string
  busy: boolean
}) {
  const [preview, show] = useState(false)
  const picker = useRef<HTMLInputElement>(null)
  const { confirm } = useDialog()
  const [importing, wait] = useState(false)
  const [notice, notify] = useState('')
  async function importFile(file: File) {
    notify('')
    if (!/\.(md|markdown)$/i.test(file.name) || file.size > 512 * 1024) {
      notify('Выберите файл .md или .markdown до 512 КБ.')
      return
    }
    wait(true)
    try {
      const source = new TextDecoder('utf-8', { fatal: true })
        .decode(await file.arrayBuffer())
        .replace(/\r\n?/g, '\n')
        .trim()
      if (!source) {
        notify('В файле нет текста.')
        return
      }
      const heading = /^#[ \t]+([^\n]+)(?:\n|$)/.exec(source)
      const title = article.title.trim()
        ? article.title
        : (heading?.[1]?.trim() || file.name.replace(/\.[^.]+$/, '')).slice(0, 500)
      const text =
        heading && heading[1].trim() === title ? source.slice(heading[0].length).trimStart() : source
      const occupied = article.items.some(b => b.text || b.extra || b.title || b.item_number)
      if (occupied && !(await confirm('Добавить текст файла в конец статьи?', 'Добавить'))) return
      const items = article.items.length ? [...article.items] : [{}]
      const last = items[items.length - 1]
      if (occupied && !last.markdown) items.push({ text, markdown: true })
      else
        items[items.length - 1] = {
          ...last,
          markdown: true,
          text: [last.text, text].filter(Boolean).join('\n\n'),
        }
      dirty()
      setArticle({ ...article, title, items })
    } catch {
      notify('Не удалось прочитать файл. Сохраните его в UTF-8.')
    } finally {
      wait(false)
    }
  }
  if (preview)
    return (
      <>
        <button className="link" onClick={() => show(false)}>
          К редактированию
        </button>
        <h2>{article.title}</h2>
        <Reading article={article} />
      </>
    )
  return (
    <form
      className="editor"
      inert={busy || importing}
      onSubmit={event => {
        event.preventDefault()
        save()
      }}
    >
      <EditorBar disabled={!article.title.trim()} busy={busy} preview={() => show(true)} error={error} />
      <div className="md-import">
        <button type="button" className="link" onClick={() => picker.current?.click()}>
          <FileUp size={18} />
          Импорт .md
        </button>
        <input
          hidden
          ref={picker}
          type="file"
          accept=".md,.markdown,text/markdown"
          aria-label="Импорт Markdown"
          onChange={e => {
            const file = e.target.files?.[0]
            e.target.value = ''
            if (file) void importFile(file)
          }}
        />
      </div>
      {notice && <p role="alert">{notice}</p>}
      <label>
        Название статьи
        <input
          required
          maxLength={500}
          value={article.title}
          onChange={e => {
            dirty()
            setArticle({ ...article, title: e.target.value })
          }}
        />
      </label>
      {(article.items.length ? article.items : [{}]).map((item, i) => {
        const update = (patch: Partial<typeof item>) => {
          dirty()
          const items = [...article.items]
          items[i] = { ...item, ...patch }
          setArticle({ ...article, items })
        }
        return (
          <section className="md-section" key={item.id ?? 'new-' + i}>
            {item.id && (item.title != null || item.extra != null || item.item_number != null) ? (
              <details>
                <summary>
                  {[item.item_number, item.title].filter(Boolean).join(' ') || 'Примечание и ссылка'}
                </summary>
                <label>
                  Номер пункта
                  <input
                    value={item.item_number ?? ''}
                    onChange={e => update({ item_number: e.target.value })}
                  />
                </label>
                <label>
                  Подзаголовок
                  <input value={item.title ?? ''} onChange={e => update({ title: e.target.value })} />
                </label>
                <label>
                  Ссылка или примечание
                  <input value={item.extra ?? ''} onChange={e => update({ extra: e.target.value })} />
                </label>
              </details>
            ) : null}
            <MarkdownField
              label={i ? 'Текст ' + (i + 1) : 'Текст статьи'}
              value={item.text ?? ''}
              change={text => update({ text, markdown: true })}
            />
          </section>
        )
      })}
    </form>
  )
}
