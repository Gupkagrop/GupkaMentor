import { useCallback, useEffect, useState } from 'react'
import { ApiError, apiRequest, errorMessage } from '../api/client'

export function useResource<T>(path: string | null, auth = true) {
  const [version, bump] = useState(0)
  const reload = useCallback(() => bump(n => n + 1), [])
  const [result, set] = useState<{ path: string; data?: T; error?: string; status?:number }>()
  useEffect(() => {
    set(undefined)
    if (!path) return
    const request = new AbortController()
    void apiRequest<T>(path, { signal: request.signal, auth }).then(data => {
      if (!request.signal.aborted) set({ path, data })
    }).catch(error => {
      if (!request.signal.aborted) set({ path, status:error instanceof ApiError?error.status:0, error: errorMessage(error, 'Не удалось получить данные.') })
    })
    return () => request.abort()
  }, [path, auth, version])
  const active = result?.path === path ? result : undefined
  return { status:active?.status, data: active?.data, error: active?.error, loading: Boolean(path && !active), reload }
}
