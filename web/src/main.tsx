import { createHashRouter, RouterProvider } from 'react-router-dom'
import { createRoot } from 'react-dom/client'
import { App } from './App'
import './styles.css'

// A legacy #section link opened in the same tab bypasses the router's history.
// Re-enter once so Back from the next form can be blocked safely.
window.addEventListener('popstate', event => {
  if (event.state == null && /^#[a-z-]+$/.test(location.hash)) location.reload()
})
const router = createHashRouter([{ path: '/*', Component: App }])
createRoot(document.getElementById('root')!).render(<RouterProvider router={router} />)
if (import.meta.env.PROD && 'serviceWorker' in navigator) {
  navigator.serviceWorker.register('/sw.js').catch(console.error)
}
