import { Bold, Italic, Heading2, List, ListOrdered, Link2, Quote, Strikethrough } from 'lucide-react'
import { useLayoutEffect, useRef } from 'react'

const tools = [
  { title: 'Заголовок', icon: Heading2, prefix: '## ' },
  { title: 'Жирный', icon: Bold, mark: '**' },
  { title: 'Курсив', icon: Italic, mark: '*' },
  { title: 'Зачёркнутый', icon: Strikethrough, mark: '~~' },
  { title: 'Список', icon: List, prefix: '- ' },
  { title: 'Нумерация', icon: ListOrdered, prefix: '1. ' },
  { title: 'Цитата', icon: Quote, prefix: '> ' },
  { title: 'Ссылка', icon: Link2, mark: '[' },
]
type Tool = (typeof tools)[number]

export function MarkdownField({
  value,
  change,
  label,
}: {
  value: string
  change: (v: string) => void
  label: string
}) {
  const ref = useRef<HTMLTextAreaElement>(null)
  useLayoutEffect(() => {
    const el = ref.current
    if (!el) return
    el.style.height = 'auto'
    el.style.height = el.scrollHeight + 3 + 'px'
  }, [value])
  function format(tool: Tool) {
    const el = ref.current!
    let start = el.selectionStart,
      end = el.selectionEnd
    let fragment = value.slice(start, end)
    let insert = '',
      left = 0,
      right = 0
    if (tool.prefix) {
      start = value.slice(0, start).lastIndexOf('\n') + 1
      fragment = value.slice(start, end)
      const lines = fragment.split('\n')
      const prefix = (i: number) => (tool.prefix === '1. ' ? String(i + 1) + '. ' : tool.prefix)
      const remove = lines.every((line, i) => line.startsWith(prefix(i)))
      insert = lines.map((line, i) => (remove ? line.slice(prefix(i).length) : prefix(i) + line)).join('\n')
      left = right = insert.length
    } else if (tool.mark === '[') {
      const name = fragment || 'Текст ссылки'
      insert = '[' + name + '](https://)'
      left = name.length + 3
      right = insert.length - 1
    } else if (tool.mark) {
      const m = tool.mark
      const remove =
        start >= m.length &&
        value.slice(start - m.length, start) === m &&
        value.slice(end, end + m.length) === m
      if (remove) {
        start -= m.length
        end += m.length
        insert = fragment
        right = fragment.length
      } else {
        insert = m + (fragment || 'Текст') + m
        left = m.length
        right = insert.length - m.length
      }
    }
    change(value.slice(0, start) + insert + value.slice(end))
    el.focus({ preventScroll: true })
    requestAnimationFrame(() => el.setSelectionRange(start + left, start + right))
  }
  return (
    <div className="md-field">
      <div role="group" aria-label="Форматирование" className="md-tools">
        {tools.map(tool => (
          <button
            type="button"
            key={tool.title}
            aria-label={tool.title}
            title={tool.title}
            onMouseDown={e => e.preventDefault()}
            onClick={() => format(tool)}
          >
            <tool.icon size={18} />
          </button>
        ))}
      </div>
      <textarea
        ref={ref}
        aria-label={label}
        placeholder="Начните писать или вставьте готовый текст…"
        rows={8}
        value={value}
        onChange={e => change(e.target.value)}
        onKeyDown={e => {
          if (e.metaKey || e.ctrlKey) {
            const tool = ({ KeyB: tools[1], KeyI: tools[2], KeyK: tools[7] } as Record<string, Tool>)[e.code]
            if (tool) {
              e.preventDefault()
              format(tool)
            }
          }
        }}
      />
    </div>
  )
}
