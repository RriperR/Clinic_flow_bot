import { Check, Eye } from 'lucide-react'

export function EditorBar({
  disabled,
  busy,
  preview,
  saveLabel = 'Сохранить',
  error,
}: {
  disabled: boolean
  busy: boolean
  preview?: () => void
  saveLabel?: string
  error?: string
}) {
  return (
    <div className="editor-bar">
      {preview && (
        <button
          type="button"
          className="kb-button"
          disabled={disabled || busy}
          onClick={() => {
            preview()
            window.scrollTo(0, 0)
          }}
        >
          <Eye size={17} />
          Предпросмотр
        </button>
      )}
      <button type="submit" className="kb-button solid" disabled={disabled || busy}>
        <Check size={18} />
        {busy ? 'Сохраняю…' : saveLabel}
      </button>
      {error && <p role="alert">{error}</p>}
    </div>
  )
}
