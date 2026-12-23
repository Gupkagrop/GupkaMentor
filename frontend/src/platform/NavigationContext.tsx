import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import type { MapState } from '../workspace/projectMap'
import { Star } from 'lucide-react'
import { accountApi, type Profile } from '../api/account'
import { chatApi, type ChatThreadOut } from '../api/chat'
import { projectApi } from '../api/projects'
import type { ProjectOut } from '../api/types'
import { navigate, type Route } from '../router'
import { changeNavigation, destinations, initialNavigation, resolvePins, type Change, type Destination } from './navigation'
import { getVisibleAppModules } from './appModules'
import { useInbox } from './useInbox'
import { readNavigation } from './navigationStorage'
import { NavigationDialog } from './NavigationDialog'
import './navigation.css'

type Catalog = { projects: ProjectOut[]; chats: ChatThreadOut[]; admin: boolean }
type Navigate = (path: string) => void
const empty: Catalog = { projects: [], chats: [], admin: false }

function useSettings(id: string) {
  const [settings, setSettings] = useState(initialNavigation)
  const [mobile, setMobile] = useState(false)
  const [temporary, setTemporary] = useState(false)
  const device = mobile ? 'mobile' : 'desktop'
  const update = useCallback((edit?: Change) => {
    void readNavigation(id, device, edit).then(value => {
      setSettings(value)
      setTemporary(false)
    }).catch(() => {
      if (edit) setSettings(previous => changeNavigation(previous, device, edit))
      setTemporary(true)
    })
  }, [device, id])

  useEffect(() => {
    const screen = matchMedia('(max-width: 767px)')
    const sync = () => setMobile(screen.matches)
    const reload = () => update()
    sync()
    reload()
    screen.addEventListener('change', sync)
    window.addEventListener('focus', reload)
    return () => {
      screen.removeEventListener('change', sync)
      window.removeEventListener('focus', reload)
    }
  }, [update])
  return { settings, layout: settings[device], mobile, update, temporary }
}

async function listChats(signal: AbortSignal) {
  const result: ChatThreadOut[] = []
  for (;;) {
    signal.throwIfAborted()
    const page = await chatApi.listThreads({ limit: 100, offset: result.length, signal })
    if (page.length && result.some(item => item.id === page[0].id)) return result
    result.push(...page)
    if (page.length < 100) return result
  }
}

function useCatalog(profile: Profile, route: Route, includeChats: boolean, enabled: boolean) {
  const [data, setData] = useState(empty)
  const [failed, setFailed] = useState(false)
  const [revision, setRevision] = useState(0)
  const refresh = useCallback(() => setRevision(n => n + 1), [])
  useEffect(() => {
    if (!enabled) {
      setData(empty)
      return
    }
    const controller = new AbortController()
    const { signal } = controller
    setData(empty)
    setFailed(false)
    void Promise.allSettled([
      projectApi.listProjects(signal),
      includeChats ? listChats(signal) : Promise.resolve([]),
      profile.is_admin ? accountApi.me(signal) : Promise.resolve(profile),
    ]).then(([projects, chats, me]) => {
      if (signal.aborted) return
      setFailed([projects, chats, me].some(r => r.status === 'rejected'))
      setData({
        projects: projects.status === 'fulfilled' ? projects.value : [],
        chats: chats.status === 'fulfilled' ? chats.value : [],
        admin: me.status === 'fulfilled' && me.value.id === profile.id && Boolean(me.value.is_admin),
      })
    })
    const recheck = () => { if (!document.hidden) refresh() }
    const timer = window.setInterval(recheck, 60000)
    window.addEventListener('focus', refresh)
    document.addEventListener('visibilitychange', recheck)
    return () => {
      window.clearInterval(timer)
      document.removeEventListener('visibilitychange', recheck)
      window.removeEventListener('focus', refresh)
      controller.abort()
    }
  }, [enabled, includeChats, revision, profile, route, refresh])
  return { data, refresh, failed }
}

function useController(profile: Profile, route: Route) {
  const inbox = useInbox(route)
  const prefs = useSettings(profile.id)
  const maps = useRef(new Map<string, MapState>())
  const [view, setView] = useState<'commands' | 'settings' | null>(null)
  const open = useCallback(() => setView('commands'), [])
  const guard = useRef<Navigate | null>(null)
  const ids = prefs.settings.favorites
  const needObjects = ids.some(k => !k.startsWith('module:'))
  const { data, refresh, failed } = useCatalog(profile, route,
    Boolean(view) || ids.some(k => k.startsWith('chat:')), Boolean(view || needObjects || profile.is_admin))
  const rows = useMemo(() => destinations({ is_admin: profile.is_admin && data.admin },
    data.projects, data.chats), [profile.is_admin, data])
  const sections = rows.filter(row => row.key.startsWith('module:'))
  const allowed = getVisibleAppModules(profile, prefs.mobile ? 'mobile' : 'desktop')
  const choices = sections.filter(row => row.key === 'module:dashboard' || allowed.some(m => row.key === 'module:' + m.id))
  const quick = resolvePins(prefs.layout.quick, choices)
  const favorites = resolvePins(ids, rows)

  useEffect(() => {
    if (route.name === 'workspace') return
    function shortcut(event: KeyboardEvent) {
      if (event.altKey || !(event.ctrlKey || event.metaKey) || event.code !== 'KeyK' && event.key.toLowerCase() !== 'k') return
      if (document.querySelector('dialog[open]')) return
      event.preventDefault()
      open()
    }
    window.addEventListener('keydown', shortcut)
    return () => window.removeEventListener('keydown', shortcut)
  }, [route, open])

  function go(path: string) {
    setView(null)
    if (guard.current) guard.current(path)
    else navigate(path)
  }
  return { ...prefs, inbox, maps, rows, sections, choices, quick, favorites, view, setView, open, go, guard, refresh, failed, route }
}

export type NavigationState = ReturnType<typeof useController>
const Context = createContext<NavigationState | null>(null)
export const useNavigation = () => useContext(Context)

export function NavigationProvider({ profile, route, children }: {
  profile: Profile; route: Route; children: ReactNode
}) {
  const state = useController(profile, route)
  return <Context.Provider value={state}>
    {state.inbox.message && <div className={'ev-banner'+(route.name==='workspace'?' ev-workspace-banner':'')} role="status">{state.inbox.message}
      <button onClick={state.inbox.dismiss} aria-label="Закрыть сообщение">×</button></div>}
    {children}
    {state.view && <NavigationDialog nav={state} />}
  </Context.Provider>
}

export function Favorite({ id, label }: { id: Destination['key']; label: string }) {
  const nav = useNavigation()
  if (!nav) return null
  const selected = nav.settings.favorites.includes(id)
  const title = (selected ? 'Убрать из избранного' : 'В избранное') + ' · ' + label
  return <button type="button" className="gm-pin" aria-label={title} title={title}
    aria-pressed={selected} onClick={() => {
      nav.update({ list: 'favorites', key: id })
      if (!selected) nav.refresh()
    }}>
    <Star size={16} fill={selected ? 'currentColor' : 'none'} aria-hidden="true" />
  </button>
}
