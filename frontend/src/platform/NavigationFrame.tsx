import { type ReactNode } from 'react'
import { Bell, ChevronDown, Folder, House, Menu, MessageSquare, PanelLeft, PanelsTopLeft, Search, Settings2, Shield } from 'lucide-react'
import { AccountMenu, type AccountMenuProps } from '../AccountMenu'
import { PublicFooter } from '../PublicFooter'
import { SkipLink, ThemeToggleButton } from '../ui'
import { APP_MODULES } from './appModules'
import type { Destination } from './navigation'
import type { NavigationState } from './NavigationContext'

const icons = { projects: Folder, home: House, chat: MessageSquare, search: Search, bell: Bell, shield: Shield, tool: PanelsTopLeft }

function NavLink({ row, nav, mobile = false }: { row: Destination; nav: NavigationState; mobile?: boolean }) {
  const Icon = icons[row.icon]
  const mod = APP_MODULES.find(m => 'module:' + m.id === row.key)
  const active = mod ? mod.isActive(nav.route) : row.key === 'module:dashboard' && nav.route.name === 'dashboard'
  const short = row.key === 'module:dashboard' ? 'Главная' : mod?.shortLabel
  return <a className={mobile ? 'app-shell-mobile-link' : 'gm-link'} href={row.href}
    aria-label={row.label+(row.icon==='bell' && nav.inbox.unread?' · Непрочитанных '+nav.inbox.unread:'')} title={row.label} aria-current={active ? 'page' : undefined}
    onClick={e => {
      if (e.ctrlKey || e.metaKey || e.shiftKey || e.altKey || e.button !== 0) return
      e.preventDefault()
      nav.go(row.href)
    }}>
    <Icon size={18} /><span>{mobile && short ? short : row.label}</span>
    {row.icon==='bell' && nav.inbox.unread>0 && <b className="ev-badge">{nav.inbox.unread>99?'99+':nav.inbox.unread}</b>}
  </a>
}

function Group({ nav, id, label, rows }: {
  nav: NavigationState; id: string; label: string; rows: Destination[]
}) {
  if (!rows.length) return null
  const collapsed = nav.layout.collapsed.includes(id)
  return <div className="gm-group">
    <button className="gm-group-label" aria-expanded={!collapsed} aria-label={label}
      onClick={() => nav.update({ list: 'collapsed', key: id })}>
      <span>{label}</span><ChevronDown size={14} />
    </button>
    {!collapsed && rows.map(row => <NavLink key={row.key} row={row} nav={nav} />)}
  </div>
}

export function CommandsButton({ nav }: { nav: NavigationState }) {
  return <button type="button" className="gm-command-key" aria-label="Быстрые команды" onClick={nav.open}>
    <Search size={16} /><span>Команды</span><kbd>Ctrl K</kbd>
  </button>
}

export function NavigationFrame({ nav, account, children, mainClassName, mobileBar, footer }: {
  nav: NavigationState; account: AccountMenuProps; children: ReactNode
  mainClassName?: string; mobileBar: boolean; footer: boolean
}) {
  const compact = nav.layout.collapsed.includes('rail')
  const more = nav.sections.filter(row => !nav.quick.some(item => item.key === row.key))
  return <div className={'gm-frame project-page' + (mobileBar ? ' project-page--has-mobile-bar' : '')} data-compact={compact}>
    <SkipLink />
    <header className="project-header">
      <button className="gm-fold" aria-expanded={!compact} aria-label={compact ? 'Развернуть меню' : 'Свернуть меню'}
        onClick={() => nav.update({ list: 'collapsed', key: 'rail' })}><PanelLeft size={18} /></button>
      <a className="gm-wordmark" href="/">GupkaMentor</a>
      <CommandsButton nav={nav} />
      <ThemeToggleButton /><AccountMenu {...account} />
    </header>
    <nav className="app-shell-nav" aria-label="Разделы приложения">
      <Group nav={nav} id="quick" label="Быстрый доступ" rows={nav.quick} />
      <Group nav={nav} id="favorites" label="Избранное" rows={nav.favorites} />
      <Group nav={nav} id="sections" label="Разделы" rows={more.filter(item => !nav.favorites.includes(item))} />
      <button className="gm-link" title="Настроить меню" aria-label="Настроить меню" onClick={() => nav.setView('settings')}>
        <Settings2 size={18} /><span>Настроить меню</span>
      </button>
    </nav>
    <main id="main-content" tabIndex={-1} className={'project-main ' + (mainClassName ?? '')}>
      {children}
    </main>
    {footer && <PublicFooter isAuthenticated />}
    {mobileBar && <nav className="app-shell-mobile-bar" aria-label="Навигация разделов">
      {nav.quick.slice(0, 3).map(row => <NavLink key={row.key} row={row} nav={nav} mobile />)}
      <button className="app-shell-mobile-link" onClick={nav.open}><Menu size={18} /><span>Ещё</span>{nav.inbox.unread>0 && !nav.quick.some(r=>r.icon==='bell') && <b className="ev-badge">{nav.inbox.unread}</b>}</button>
    </nav>}
  </div>
}
