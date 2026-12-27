import { NavLink } from 'react-router-dom'
import { BookOpen, MessageCircleQuestion } from 'lucide-react'

export function KnowledgeTabs() {
  return (
    <div className="module-tabs knowledge-tabs">
      <NavLink end to="/knowledge">
        <BookOpen size={18} />
        Статьи
      </NavLink>
      <NavLink to="/knowledge/chat">
        <MessageCircleQuestion size={18} />
        ИИ-помощник
      </NavLink>
    </div>
  )
}
