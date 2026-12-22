import type { Profile } from '../api/account'
import type { ProjectOut } from '../api/types'
import type { ChatThreadOut } from '../api/chat'
import { dashboardModule, getVisibleAppModules, type AppModuleIcon } from './appModules'
import { WORKSPACE_TOOLS } from '../workspace/toolRegistry'

export type Surface = 'desktop' | 'mobile'
export type Destination = {
  key: string
  label: string
  href: string
  icon: AppModuleIcon | 'home' | 'tool'
}
type Layout = { quick: string[]; collapsed: string[] }
export type Navigation = Record<Surface, Layout> & { favorites: string[] }
export type Change = { list: keyof Layout | 'favorites'; key: string; move?: -1 | 1; neighbor?: string }

export function initialNavigation(): Navigation {
  const first = import.meta.env.DEV ? ['module:dashboard'] : []
  const quick = [...first, 'module:projects', 'module:chat']
  return {
    favorites: [],
    desktop: { quick: [...quick, 'module:search', 'module:notifications'], collapsed: [] },
    mobile: { quick: first.length ? quick : [...quick, 'module:search'], collapsed: [] },
  }
}

function keys(value: unknown, fallback: string[]) {
  if (!Array.isArray(value)) return fallback
  const valid = /^(?:(?:module|project|chat):[\w-]+|tool:[\w-]+:[\w-]+|favorites|sections|quick|research|design|delivery|integrations|rail)$/
  return [...new Set(value.filter((x): x is string => typeof x === 'string' && valid.test(x)))]
}

export function normalizeNavigation(value: unknown): Navigation {
  const defaults = initialNavigation()
  if (!value || typeof value !== 'object') return defaults
  const data = value as Partial<Navigation>
  const layout = (device: Surface) => ({
    quick: keys(data[device]?.quick, defaults[device].quick).filter(k => k.startsWith('module:')),
    collapsed: keys(data[device]?.collapsed, []),
  })
  return { favorites: keys(data.favorites, []), mobile: layout('mobile'), desktop: layout('desktop') }
}

export function changeNavigation(state: Navigation, device: Surface, { list, key, move, neighbor }: Change) {
  const values = [...(list === 'favorites' ? state.favorites : state[device][list])]
  const index = values.indexOf(key)
  if (move) {
    const target = neighbor ? values.indexOf(neighbor) : index + move
    if (index < 0 || !values[target]) return state
    values[index] = values[target]
    values[target] = key
  } else if (index === -1) values.push(key)
  else values.splice(index, 1)
  if (list === 'favorites') return { ...state, favorites: values }
  return { ...state, [device]: { ...state[device], [list]: values } }
}

export function destinations(
  profile: Pick<Profile, 'is_admin'>,
  projects: Pick<ProjectOut, 'id' | 'title' | 'onboarding_completed'>[],
  chats: Pick<ChatThreadOut, 'id' | 'title' | 'project_access_lost'>[],
): Destination[] {
  const modules = [...new Set([...getVisibleAppModules(profile, 'desktop'), ...getVisibleAppModules(profile, 'mobile')])]
  const sections = import.meta.env.DEV ? [dashboardModule, ...modules] : modules
  const result: Destination[] = sections.map(({ id, label, icon, href }) => ({
    key: 'module:' + id, label: id === 'dashboard' ? 'Рабочий центр' : label, icon, href,
  }))
  for (const project of projects) {
    const path = '/projects/' + encodeURIComponent(project.id)
    result.push({ key: 'project:' + project.id, label: project.title, icon: 'projects',
      href: project.onboarding_completed ? path : path + '/onboarding' })
    if (!project.onboarding_completed) continue
    for (const tool of WORKSPACE_TOOLS) {
      result.push({ key: 'tool:' + project.id + ':' + tool.id, icon: 'tool',
        label: tool.label + ' · ' + project.title, href: path + '?tool=' + tool.id })
    }
  }
  for (const chat of chats) {
    if (!chat.project_access_lost) result.push({ key: 'chat:' + chat.id,
      label: chat.title || 'Новый чат', icon: 'chat', href: '/chat/' + encodeURIComponent(chat.id) })
  }
  return result
}

export function resolvePins(pins: string[], rows: Destination[]) {
  const byKey = new Map(rows.map(row => [row.key, row]))
  return pins.flatMap(key => byKey.get(key) ?? [])
}
