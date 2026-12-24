import { useEffect, useState } from 'react'

type InstallEvent = Event & { prompt(): Promise<unknown> }

export function useInstall() {
  const [offer, setOffer] = useState<InstallEvent>()
  const [installed, setInstalled] = useState(
    matchMedia('(display-mode: standalone)').matches ||
      Boolean((navigator as Navigator & { standalone?: boolean }).standalone),
  )
  useEffect(() => {
    const onOffer = (event: Event) => {
      event.preventDefault()
      setOffer(event as InstallEvent)
    }
    const done = () => setInstalled(true)
    window.addEventListener('beforeinstallprompt', onOffer)
    window.addEventListener('appinstalled', done)
    return () => {
      window.removeEventListener('beforeinstallprompt', onOffer)
      window.removeEventListener('appinstalled', done)
    }
  }, [])
  return {
    installed,
    install:
      offer &&
      (() => {
        setOffer(undefined)
        return offer.prompt()
      }),
  }
}
