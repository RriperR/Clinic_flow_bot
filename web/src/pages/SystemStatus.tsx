import { useEffect } from 'react'
import { Back, State } from '../components/Navigation'
import { useQuery } from '../hooks/useQuery'

type Health = {
  version: string | null
  scheduler: boolean
  failed: string[]
  sync: { updated: number; ok: boolean } | null
  host: {
    updated: number
    disk: number
    ram: number
    release: boolean
    bot: boolean
    backup?: number
    backup_failed: boolean
  } | null
  services: { updated: number; telegram?: boolean; llm?: boolean } | null
}

function stamp(timestamp?: number) {
  return timestamp
    ? new Date(timestamp * 1000).toLocaleString('ru-RU', {
        timeZone: 'Europe/Moscow',
        day: '2-digit',
        month: '2-digit',
        hour: '2-digit',
        minute: '2-digit',
      })
    : 'Нет данных'
}
function Indicator({ name, ok, detail }: { name: string; ok?: boolean; detail?: string }) {
  return (
    <div className="indicator">
      <div>
        <b>{name}</b>
        {detail && <small>{detail}</small>}
      </div>
      <span data-state={String(ok)}>{ok === undefined ? 'Нет данных' : ok ? 'В норме' : 'Проверить'}</span>
    </div>
  )
}

export function SystemStatus() {
  const { data, failed, reload } = useQuery<Health>('admin/status')
  useEffect(() => {
    const timer = setInterval(() => {
      if (!document.hidden) reload()
    }, 60000)
    return () => clearInterval(timer)
  }, [])
  const host = data?.host
  return (
    <div className="workflow system">
      <Back to="/admin">Управление</Back>
      <h1>Состояние системы</h1>
      <div className="heading">
        <small>Время московское</small>
        <button className="link" onClick={reload}>
          Обновить
        </button>
      </div>
      {failed ? (
        <State retry={reload}>Не удалось проверить систему</State>
      ) : !data ? (
        <State>Проверяю…</State>
      ) : (
        <>
          <section className="summary">
            <Indicator name="Приложение" ok detail={'Версия · ' + (data.version || 'не указана')} />
            <Indicator name="PostgreSQL" ok />
            <Indicator name="Планировщик" ok={data.scheduler} />
            <Indicator name="Импорт графика" ok={data.sync?.ok} detail={stamp(data.sync?.updated)} />
            <Indicator
              name="Последний бекап"
              ok={
                host?.backup_failed
                  ? false
                  : host?.backup
                    ? Date.now() / 1000 - host.backup < 26 * 3600
                    : undefined
              }
              detail={stamp(host?.backup)}
            />
            <Indicator name="Деплой" ok={host?.release} />
            {data.failed.length > 0 && <p role="alert">Ошибки заданий · {data.failed.join(', ')}</p>}
          </section>
          <h2>Интеграции</h2>
          <section className="summary">
            <Indicator name="Процесс бота" ok={host?.bot} />
            <Indicator name="Telegram API" ok={data.services?.telegram} />
            <Indicator name="ИИ-помощник" detail="Модель в каталоге провайдера" ok={data.services?.llm} />
            <small>Проверка · {stamp(data.services?.updated)}</small>
          </section>
          <h2>Сервер</h2>
          {host ? (
            <section className="summary">
              {(['disk', 'ram'] as const).map(key => (
                <div key={key}>
                  <b>
                    {key === 'disk' ? 'Диск' : 'Оперативная память'} · {host[key]}%
                  </b>
                  <progress value={host[key]} max={100} />
                </div>
              ))}
              <small>Замер · {stamp(host.updated)}</small>
            </section>
          ) : (
            <State empty>Нет свежих показателей</State>
          )}
        </>
      )}
    </div>
  )
}
