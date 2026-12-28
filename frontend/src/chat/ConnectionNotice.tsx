import { useEffect, useState } from 'react'

/** Показывает известное браузеру состояние сети, не удаляя черновик. */
export function ConnectionNotice() {
  const [online, setOnline] = useState(() => navigator.onLine)
  const [restored, setRestored] = useState(false)
  useEffect(() => {
    function offline() { setOnline(false); setRestored(false) }
    function onlineAgain() { setOnline(true); setRestored(true) }
    window.addEventListener('offline', offline)
    window.addEventListener('online', onlineAgain)
    return () => { window.removeEventListener('offline', offline); window.removeEventListener('online', onlineAgain) }
  }, [])
  useEffect(() => {
    if (!restored) return
    const timer = window.setTimeout(() => setRestored(false), 6000)
    return () => window.clearTimeout(timer)
  }, [restored])
  if (online && !restored) return null
  return <p className="conversation-connection" role="status">{online ? 'Подключение восстановлено. При необходимости повторите отправку.' : 'Нет подключения к сети. Текст останется в поле ввода.'}</p>
}
