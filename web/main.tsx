import { Auth } from './Auth'
import { useEffect, useState } from 'react'
import { createRoot } from 'react-dom/client'
import { Check, ChevronDown, Download, Smartphone, WifiOff } from 'lucide-react'
import './style.css'

type InstallEvent = Event & { prompt(): Promise<unknown> }

function App() {
  const [online, setOnline] = useState(navigator.onLine)
  const [install, setInstall] = useState<InstallEvent>()
  const [installed, setInstalled] = useState(
    matchMedia('(display-mode: standalone)').matches ||
    Boolean((navigator as Navigator & { standalone?: boolean }).standalone)
  )

  useEffect(() => {
    const sync = () => setOnline(navigator.onLine)
    const offer = (event: Event) => {
      event.preventDefault()
      setInstall(event as InstallEvent)
    }
    const done = () => setInstalled(true)
    window.addEventListener('online', sync)
    window.addEventListener('offline', sync)
    window.addEventListener('beforeinstallprompt', offer)
    window.addEventListener('appinstalled', done)
    return () => {
      window.removeEventListener('online', sync)
      window.removeEventListener('offline', sync)
      window.removeEventListener('beforeinstallprompt', offer)
      window.removeEventListener('appinstalled', done)
    }
  }, [])

  return <main>
    <header><img src="/icon-192.png" alt="" width="38" />Clinic Flow
      {!online && <small role="status"><WifiOff size={16}/>Без сети</small>}
    </header>
    <section>
      <span>Для сотрудников</span>
      <h1>Clinic Flow</h1>
      <p>Рабочее пространство<br/>команды клиники</p>
      <svg viewBox="0 0 400 140" preserveAspectRatio="none" aria-hidden="true">
        {Array.from({length: 28}, (_, i) =>
          <path key={i} d={`M-10 ${42+i*4} C145 ${210-i*4} 235 ${-90+i*8} 420 ${34+i*3}`}/>)}
      </svg>
    </section>
    <Auth>
    {installed ? <h2><Check/>Приложение установлено</h2> : <>
      <h2><Smartphone/>Установка на телефон</h2>
      {install && <button onClick={() => {
        void install.prompt()
        setInstall(undefined)
      }}><Download size={19}/>Установить Clinic Flow</button>}
      <article>
        <details><summary>iPhone · Safari<ChevronDown/></summary>
          Нажмите «Поделиться», выберите «На экран Домой» и подтвердите добавление.
        </details>
        <details><summary>Android · Chrome<ChevronDown/></summary>
          Откройте меню ⋮, выберите «Добавить на главный экран», затем «Установить».
        </details>
      </article>
    </>}
    </Auth>
  </main>
}

createRoot(document.getElementById('root')!).render(<App />)
if (import.meta.env.PROD && 'serviceWorker' in navigator) {
  navigator.serviceWorker.register('/sw.js').catch(console.error)
}
