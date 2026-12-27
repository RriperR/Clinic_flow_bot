import { NavLink } from 'react-router-dom'
export function QuizTabs() {
  return (
    <div className="module-tabs">
      <NavLink end to="/tests">
        Мои тесты
      </NavLink>
      <NavLink to="/test-library">Библиотека</NavLink>
      <NavLink to="/assign-test">Назначения</NavLink>
      <NavLink to="/results">Результаты</NavLink>
    </div>
  )
}
