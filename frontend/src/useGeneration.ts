import { useCallback, useEffect, useState } from 'react'
import { ApiError } from './api/client'

export function useRetryDelay() {
  const [until, setUntil] = useState(0)
  const [now, setNow] = useState(0)
  const remaining = Math.max(0, Math.ceil((until - now) / 1000))
  const pause = useCallback((error: unknown) => {
    if (!(error instanceof ApiError) || error.code !== 'LLM_BUSY' || error.status !== 429) return
    const delay = error.retryAfterSeconds
    const start = Date.now()
    setNow(start)
    setUntil(start + (delay && delay > 0 && delay <= 60 ? delay : 5) * 1000)
  }, [])
  useEffect(() => {
    if (!remaining) return
    const timer = window.setTimeout(() => setNow(Date.now()), Math.max(50, until - Date.now() - (remaining - 1) * 1000))
    return () => window.clearTimeout(timer)
  }, [remaining, until, now])
  return { remaining, pause }
}

export function useElapsed(active: boolean) {
  const [seconds, setSeconds] = useState(0)
  useEffect(() => {
    setSeconds(0)
    if (!active) return
    const start = Date.now()
    const timer = window.setInterval(() => setSeconds(Math.floor((Date.now() - start) / 1000)), 1000)
    return () => window.clearInterval(timer)
  }, [active])
  return seconds >= 3 ? ` · ${seconds} с` : ''
}
