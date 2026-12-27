import { Archive, ChevronDown, Paperclip, Pencil, Trash2 } from 'lucide-react'
import { useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { knowledge, request, type Article } from '../api'
import { useDialog } from '../components/Dialog'
import { useOpen } from '../components/Navigation'

export function ArticleActions({ article, refresh }: { article: Article; refresh: () => void }) {
  const { confirm } = useDialog()
  const navigate = useNavigate()
  const open = useOpen()
  const input = useRef<HTMLInputElement>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const id = article.id!
  const path = 'knowledge/articles/' + id
  async function run(action: () => Promise<unknown>) {
    setBusy(true)
    setError('')
    try {
      await action()
    } catch {
      setError('Не удалось выполнить действие. Проверьте соединение и обновите статью.')
    } finally {
      setBusy(false)
    }
  }
  async function upload(file: File) {
    if (file.size > 100 * 1024 * 1024) {
      setError('Файл больше 100 МБ. Выберите файл меньшего размера.')
      return
    }
    await run(async () => {
      await knowledge.upload(id, file)
      refresh()
    })
  }
  return (
    <>
      <div className="kb-heading article-title">
        <h1>{article.title}</h1>
        <button
          className="kb-icon solid"
          aria-label="Редактировать статью"
          title="Редактировать статью"
          disabled={busy}
          onClick={() => open('/knowledge/' + id + '/edit')}
        >
          <Pencil size={21} />
        </button>
      </div>
      <div className="kb-buttons article-actions">
        <button className="kb-button" disabled={busy} onClick={() => input.current?.click()}>
          <Paperclip size={18} />
          Добавить файл
        </button>
        <input
          hidden
          ref={input}
          type="file"
          aria-label="Фото, видео или PDF"
          accept="image/png,image/jpeg,video/mp4,video/quicktime,video/webm,application/pdf"
          onChange={e => {
            const file = e.target.files?.[0]
            e.target.value = ''
            if (file) void upload(file)
          }}
        />
        <button
          className="kb-button secondary"
          disabled={busy}
          onClick={async () => {
            if (
              await confirm(
                'Убрать статью «' + article.title + '» и вложения из доступа сотрудников и поиска ИИ?',
                'В архив',
              )
            )
              void run(async () => {
                await request(path + '/visibility', { active: false, version: article.version })
                void navigate('/knowledge', { replace: true })
              })
          }}
        >
          <Archive size={17} />В архив
        </button>
      </div>
      <small>Фото, видео или PDF до 100 МБ</small>
      {busy && <p role="status">Сохраняю…</p>}
      {error && <p role="alert">{error}</p>}
      {!!article.files.length && (
        <details className="file-list">
          <summary>
            <Paperclip size={17} />
            Вложения · {article.files.length}
            <ChevronDown size={18} />
          </summary>
          {article.files.map(file => (
            <div key={file.id} className="kb-heading">
              <a target="_blank" rel="noreferrer" href={'/api/knowledge/files/' + file.id}>
                {file.name}
              </a>
              <button
                aria-label={'Удалить файл ' + file.name}
                className="kb-icon"
                disabled={busy}
                onClick={async () => {
                  if (
                    await confirm(
                      'Удалить файл «' + file.name + '» без возможности восстановления?',
                      'Удалить',
                      true,
                    )
                  )
                    void run(async () => {
                      await request(path + '/files/' + file.id + '/remove', {})
                      refresh()
                    })
                }}
              >
                <Trash2 size={18} />
              </button>
            </div>
          ))}
        </details>
      )}
    </>
  )
}
