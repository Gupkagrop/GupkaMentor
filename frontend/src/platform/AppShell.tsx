import type { MouseEvent, ReactNode } from 'react'
import { Bell, FolderKanban, MessageSquare, Search, Shield } from 'lucide-react'
import { useNavigation } from './NavigationContext'
import { NavigationFrame } from './NavigationFrame'
import { PublicFooter } from '../PublicFooter'
import { AppHeader, SkipLink, type HeaderAccountProps } from '../ui'
import { getVisibleAppModules, type AppModuleIcon } from './appModules'
import './appShell.css'

function ModuleIcon({ name, size = 15 }: { name: AppModuleIcon; size?: number }) {
  switch (name) {
    case 'projects':
      return <FolderKanban size={size} className="app-shell-nav-icon" aria-hidden="true" />
    case 'chat':
      return <MessageSquare size={size} className="app-shell-nav-icon" aria-hidden="true" />
    case 'search':
      return <Search size={size} className="app-shell-nav-icon" aria-hidden="true" />
    case 'bell':
      return <Bell size={size} className="app-shell-nav-icon" aria-hidden="true" />
    case 'shield':
      return <Shield size={size} className="app-shell-nav-icon" aria-hidden="true" />
  }
}

function handleSpaClick(
  event: MouseEvent<HTMLAnchorElement>,
  href: string,
  onNavigate?: (path: string) => void,
) {
  if (!onNavigate) return
  if (event.defaultPrevented || event.button !== 0) return
  if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return
  event.preventDefault()
  onNavigate(href)
}

export type AppShellProps = HeaderAccountProps & {
  publicAction?: ReactNode
  mainClassName?: string
  showPublicFooter?: boolean
  showMobileBar?: boolean
  children: ReactNode
}

/** Единая адаптивная оболочка авторизованных страниц платформы (desktop nav + mobile bar). */
export function AppShell({
  profile,
  activeRoute,
  onNavigate,
  onProjects,
  onLogout,
  onProfileChange,
  onAccountDeleted,
  publicAction,
  mainClassName,
  showPublicFooter = false,
  showMobileBar = true,
  children,
}: AppShellProps) {
  const nav = useNavigation()
  if (profile && nav) {
    return <NavigationFrame nav={nav} mobileBar={showMobileBar} footer={showPublicFooter}
      mainClassName={mainClassName} account={{ profile, onProjects, onLogout, onProfileChange, onAccountDeleted }}>
      {children}
    </NavigationFrame>
  }
  const desktopModules = getVisibleAppModules(profile, 'desktop')
  const mobileModules = showMobileBar ? getVisibleAppModules(profile, 'mobile') : []
  const hasMobileBar = mobileModules.length > 0

  const navSlot = desktopModules.length > 0 ? (
    <nav className="app-shell-nav" aria-label="Разделы приложения">
      {desktopModules.map(mod => {
        const active = activeRoute ? mod.isActive(activeRoute) : false
        return (
          <a
            key={mod.id}
            className="app-shell-nav-link"
            href={mod.href}
            aria-current={active ? 'page' : undefined}
            onClick={event => handleSpaClick(event, mod.href, onNavigate)}
          >
            <ModuleIcon name={mod.icon} size={15} />
            <span>{mod.label}</span>
          </a>
        )
      })}
    </nav>
  ) : undefined

  return (
    <div className={hasMobileBar ? 'project-page project-page--has-mobile-bar' : 'project-page'}>
      <SkipLink />
      <AppHeader
        surface="page"
        profile={profile}
        navSlot={navSlot}
        hideDefaultSearch={Boolean(profile)}
        rightAction={publicAction}
        onProjects={onProjects}
        onLogout={onLogout}
        onProfileChange={onProfileChange}
        onAccountDeleted={onAccountDeleted}
      />
      <main id="main-content" tabIndex={-1} className={mainClassName ? `project-main ${mainClassName}` : 'project-main'}>
        {children}
      </main>
      {showPublicFooter && <PublicFooter isAuthenticated={Boolean(profile)} />}
      {hasMobileBar && (
        <nav className="app-shell-mobile-bar" aria-label="Навигация разделов">
          {mobileModules.map(mod => {
            const active = activeRoute ? mod.isActive(activeRoute) : false
            return (
              <a
                key={mod.id}
                className="app-shell-mobile-link"
                href={mod.href}
                aria-current={active ? 'page' : undefined}
                onClick={event => handleSpaClick(event, mod.href, onNavigate)}
              >
                <ModuleIcon name={mod.icon} size={18} />
                <span>{mod.shortLabel ?? mod.label}</span>
              </a>
            )
          })}
        </nav>
      )}
    </div>
  )
}
