import { useEffect, useRef, useState } from 'react'
import { apiRequest, ApiError } from '../api/client'
import { changeNavigation, initialNavigation, normalizeNavigation, type Change, type Navigation, type Surface } from './navigation'
import type { UserPreferencesOut } from '../api/types'
import { readNavigation } from './navigationStorage'

type Intent = { device: Surface; edit: Change; selected: boolean }
const path = '/users/me/preferences'
const values = (state: Navigation, device: Surface, list: Change['list']) =>
  list === 'favorites' ? state.favorites : state[device][list]

// Повторяем намерение пользователя, даже если на другом устройстве уже нажали ту же кнопку.
export function replay(state: Navigation, { device, edit, selected }: Intent) {
  const list = values(state, device, edit.list)
  if (edit.move && edit.neighbor) {
    const delta = list.indexOf(edit.neighbor) - list.indexOf(edit.key)
    if (delta * edit.move <= 0) return state
  } else if (list.includes(edit.key) === selected) return state
  if (selected && !edit.move) {
    if (edit.list === 'favorites' && list.length >= 50) return state
    if (edit.list === 'quick' && list.length >= (device === 'mobile' ? 3 : 6)) return state
  }
  return changeNavigation(state, device, edit)
}

async function synchronize(id: string, queue: Intent[], signal: AbortSignal) {
  const remote = await apiRequest<UserPreferencesOut>(path, { signal })
  let revision = remote.navigation_revision
  const legacy = revision ? null : await readNavigation(id).catch(() => null)
  let current = revision ? normalizeNavigation(remote.navigation) : legacy ?? initialNavigation()
  let migrate = Boolean(legacy)
  let conflicts = 0
  while (queue.length || migrate) {
    signal.throwIfAborted()
    const count = queue.length
    const navigation = queue.reduce(replay, current)
    try {
      if (migrate || navigation !== current) {
        const result = await apiRequest<UserPreferencesOut>(path, {
          method: 'PUT', signal, body: { navigation, expected_navigation_revision: revision },
        })
        revision = result.navigation_revision
        current = normalizeNavigation(result.navigation)
      }
      queue.splice(0, count)
      conflicts = 0
    } catch (error) {
      if (!(error instanceof ApiError) || error.code !== 'PREFERENCES_VERSION_CONFLICT' ||
        typeof error.details?.current_revision !== 'number' || !error.details.current_navigation || ++conflicts > 2) throw error
      revision = error.details.current_revision
      current = normalizeNavigation(error.details.current_navigation)
    }
    migrate = false
  }
  return current
}

function settingsSession(id: string, render: (settings: Navigation) => void, warn: (failed: boolean) => void) {
  const controller = new AbortController()
  const queue: Intent[] = []
  let current = initialNavigation()
  let busy = false
  async function refresh() {
    if (busy || document.hidden) return
    busy = true
    try {
      const result = await synchronize(id, queue, controller.signal)
      if (controller.signal.aborted) return
      current = result
      render(result)
      warn(false)
    } catch {
      if (!controller.signal.aborted) warn(true)
    } finally {
      busy = false
    }
  }
  function update(device: Surface, edit?: Change) {
    if (edit) {
      current = changeNavigation(current, device, edit)
      queue.push({ device, edit, selected: values(current, device, edit.list).includes(edit.key) })
      render(current)
    }
    void refresh()
  }
  return { refresh, update, close: () => controller.abort() }
}

export function useSettings(id: string) {
  const [settings, setSettings] = useState(initialNavigation)
  const [mobile, setMobile] = useState(() => matchMedia('(max-width: 767px)').matches)
  const [temporary, setTemporary] = useState(false)
  const session = useRef<ReturnType<typeof settingsSession> | null>(null)
  const device = mobile ? 'mobile' : 'desktop'
  useEffect(() => {
    const screen = matchMedia('(max-width: 767px)')
    const sync = () => setMobile(screen.matches)
    const client = settingsSession(id, setSettings, setTemporary)
    session.current = client
    const timer = setTimeout(client.refresh, 0)
    screen.addEventListener('change', sync)
    window.addEventListener('focus', client.refresh)
    window.addEventListener('online', client.refresh)
    document.addEventListener('visibilitychange', client.refresh)
    return () => {
      clearTimeout(timer)
      client.close()
      screen.removeEventListener('change', sync)
      window.removeEventListener('focus', client.refresh)
      window.removeEventListener('online', client.refresh)
      document.removeEventListener('visibilitychange', client.refresh)
    }
  }, [id])
  return { settings, layout: settings[device], mobile, update: (edit?: Change) => session.current?.update(device, edit), temporary }
}
