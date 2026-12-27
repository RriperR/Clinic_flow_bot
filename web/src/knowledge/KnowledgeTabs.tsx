import { NavLink } from 'react-router-dom'
import { BookOpen, MessageCircleQuestion, Settings2 } from 'lucide-react'
export function KnowledgeTabs({ edit }: { edit: boolean }) {
  return (
    <div className="module-tabs knowledge-tabs">
      <NavLink end to="/knowledge">
        <BookOpen size={19} />
        Статьи
      </NavLink>
      <NavLink to="/knowledge/chat">
        <MessageCircleQuestion size={19} />
        ИИ-помощник
      </NavLink>
      {edit && (
        <NavLink to="/knowledge/manage">
          <Settings2 size={19} />
          Управление
        </NavLink>
      )}
    </div>
  )
}
