import type { Profile } from '../api/account'
import type { Route } from '../router'

/** Идентификаторы верхнеуровневых разделов платформы. */
export type AppModuleId = 'projects' | 'chat' | 'search' | 'notifications' | 'admin'

/** Иконки разделов, поддерживаемые оболочкой AppShell. */
export type AppModuleIcon = 'projects' | 'chat' | 'search' | 'bell' | 'shield'

/** Декларативное описание глобального раздела платформы. */
export interface AppModuleDescriptor {
  id: AppModuleId
  label: string
  shortLabel?: string
  href: string
  icon: AppModuleIcon
  isActive: (route: Route) => boolean
  showInDesktopNav: boolean
  showInMobileBar: boolean
  adminOnly?: boolean
}

export const dashboardModule = {
  id: 'dashboard', label: 'Главная', href: '/dashboard', icon: 'home',
} as const

const PROJECT_ROUTES = new Set<Route['name']>([
  'projects',
  'project-new',
  'onboarding',
  'workspace',
  'export',
])

/** Реестр активных разделов платформы (без заглушек для будущих интеграций). */
export const APP_MODULES: readonly AppModuleDescriptor[] = [
  {
    id: 'projects',
    label: 'Проекты',
    href: '/projects',
    icon: 'projects',
    isActive: route => PROJECT_ROUTES.has(route.name),
    showInDesktopNav: true,
    showInMobileBar: true,
  },
  {
    id: 'chat',
    label: 'Чат',
    href: '/chat',
    icon: 'chat',
    isActive: route => route.name === 'chat',
    showInDesktopNav: true,
    showInMobileBar: true,
  },
  {
    id: 'search',
    label: 'Поиск',
    href: '/search',
    icon: 'search',
    isActive: route => route.name === 'search',
    showInDesktopNav: true,
    showInMobileBar: true,
  },
  {
    id: 'notifications',
    label: 'Уведомления',
    shortLabel: 'События',
    href: '/notifications',
    icon: 'bell',
    isActive: route => route.name === 'notifications',
    showInDesktopNav: true,
    showInMobileBar: true,
  },
  {
    id: 'admin',
    label: 'Админ',
    href: '/admin',
    icon: 'shield',
    isActive: route => route.name === 'admin',
    showInDesktopNav: true,
    showInMobileBar: false,
    adminOnly: true,
  },
]

/** Возвращает видимые разделы платформы для заданного пользователя и поверхности навигации. */
export function getVisibleAppModules(
  profile: Pick<Profile, 'is_admin'> | null | undefined,
  surface: 'desktop' | 'mobile',
): AppModuleDescriptor[] {
  if (!profile) return []
  return APP_MODULES.filter(mod => {
    if (mod.adminOnly && !profile.is_admin) return false
    return surface === 'desktop' ? mod.showInDesktopNav : mod.showInMobileBar
  })
}
