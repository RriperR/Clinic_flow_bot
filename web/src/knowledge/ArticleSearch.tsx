import { Search } from 'lucide-react'
import { useState } from 'react'
import { request } from '../api'
import { State, useOpen } from '../components/Navigation'

type Hit = { id: number; title: string; excerpt: string }
export function ArticleSearch({ query, change }: { query: string; change: (v: string) => void }) {
  const open = useOpen()
  const [result, set] = useState<{ query: string; hits?: Hit[]; failed?: boolean }>()
  const value = query.trim()
  const active = result?.query === value ? result : undefined
  const busy = active && !active.hits && !active.failed
  async function search() {
    if (!value || busy) return
    set({ query: value })
    try {
      const hits = await request<Hit[]>('knowledge/search', { query: value })
      set(old => (old?.query === value ? { query: value, hits } : old))
    } catch {
      set(old => (old?.query === value ? { query: value, failed: true } : old))
    }
  }
  return (
    <>
      <form
        className="article-search"
        onSubmit={e => {
          e.preventDefault()
          void search()
        }}
      >
        <Search size={19} />
        <input
          type="search"
          className="phone"
          aria-label="Поиск по статьям"
          maxLength={500}
          placeholder="Поиск по статьям"
          value={query}
          onChange={e => change(e.target.value)}
        />
        {value && (
          <button className="link" disabled={!!busy}>
            Искать в тексте и PDF
          </button>
        )}
      </form>
      {busy && <State>Ищу материалы…</State>}
      {active?.failed && <State retry={search}>Не удалось выполнить поиск</State>}
      {active?.hits && (
        <article>
          <h2>По тексту и PDF</h2>
          {!active.hits.length && <p>Совпадений нет.</p>}
          {active.hits.map(hit => (
            <button key={hit.id} className="choice" onClick={() => open('/knowledge/' + hit.id)}>
              {hit.title}
              <small>{hit.excerpt}</small>
            </button>
          ))}
        </article>
      )}
    </>
  )
}
