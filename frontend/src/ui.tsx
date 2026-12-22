import type { ButtonHTMLAttributes, InputHTMLAttributes, ReactNode } from 'react'
import { Moon, Sun } from 'lucide-react'
import backIcon from '../project-back.svg'
import { AccountMenu } from './AccountMenu'
import { ExternalLinkIcon } from './ExternalLinkIcon'
import { AppShell } from './platform/AppShell'
import type { Route } from './router'
import { useTheme } from './theme'
import type { Profile } from './api/account'
import type { AuthTokenResponse } from './api/types'

function Brand({ compact = false }: { compact?: boolean }) {
  return (
    <span className={compact ? 'brand brand--compact' : 'brand'}>
      GupkaMentor
    </span>
  )
}

/** Глобальный переключатель светлой и тёмной темы (cookie gm_theme). */
export function ThemeToggleButton({ className = '' }: { className?: string } = {}) {
  const [theme, toggleTheme] = useTheme()
  const label = theme === 'light' ? 'Включить тёмную тему' : 'Включить светлую тему'
  return (
    <button
      type="button"
      className={className ? `gm-theme-btn ${className}` : 'gm-theme-btn'}
      onClick={toggleTheme}
      aria-label={label}
      aria-pressed={theme === 'dark'}
      title={label}
    >
      {theme === 'light' ? <Moon size={16} aria-hidden="true" /> : <Sun size={16} aria-hidden="true" />}
    </button>
  )
}

export function SkipLink() {
  return <a className="skip-link" href="#main-content">Перейти к основному содержимому</a>
}

export function PrimaryButton(props: ButtonHTMLAttributes<HTMLButtonElement>) {
  return <button {...props} className="primary-button" />
}

export type HeaderAccountProps = {
  profile?: Profile
  activeRoute?: Route
  onNavigate?: (path: string, options?: { replace?: boolean }) => void
  onProjects?: () => void
  onLogout?: () => void
  onProfileChange?: (next: AuthTokenResponse) => void
  onAccountDeleted?: () => void
}

export function AppHeader({
  profile,
  workspace = false,
  surface = 'auth',
  rightAction,
  navSlot,
  searchSlot,
  hideDefaultSearch = false,
  onProjects,
  onLogout,
  onProfileChange,
  onAccountDeleted,
}: HeaderAccountProps & {
  workspace?: ReactNode
  surface?: 'auth' | 'page'
  rightAction?: ReactNode
  navSlot?: ReactNode
  searchSlot?: ReactNode
  hideDefaultSearch?: boolean
}) {
  if (!profile) {
    if (surface === 'page') {
      return (
        <header className="project-header">
          <a className="brand-link" href="/" aria-label="GupkaMentor — на главную"><Brand compact /></a>
          <div className="project-header-actions">
            <ThemeToggleButton />
            {rightAction}
          </div>
        </header>
      )
    }
    return (
      <header className="account-header">
        <a className="brand-link" href="/" aria-label="GupkaMentor — на главную"><Brand /></a>
        <ThemeToggleButton />
      </header>
    )
  }

  return (
    <header className={workspace ? 'project-header project-header--workspace' : 'project-header'}>
      {!workspace && <a className="brand-link" href="/projects" aria-label="GupkaMentor — к проектам"><Brand compact /></a>}
      {!workspace && navSlot}
      {typeof workspace !== 'boolean' && workspace}
      <div className="project-header-actions">
        {searchSlot ?? (!hideDefaultSearch ? (
          <a className="header-nav-link" href="/search" target={workspace ? '_blank' : undefined} rel="noopener"
            aria-label={workspace ? 'Поиск в новой вкладке' : undefined}>
            <span>Поиск</span>
            {workspace && <ExternalLinkIcon />}
          </a>
        ) : null)}
        <ThemeToggleButton />
        <AccountMenu
          profile={profile}
          onProjects={onProjects}
          onLogout={onLogout}
          onProfileChange={onProfileChange}
          onAccountDeleted={onAccountDeleted}
        />
      </div>
    </header>
  )
}

export function BackLink({ href, label }: { href: string; label: string }) {
  return (
    <a className="support-back-link" href={href}>
      <img src={backIcon} alt="" width={11} height={12} aria-hidden="true" />
      <span>{label}</span>
    </a>
  )
}

export function SupportPageLayout({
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
  children,
}: HeaderAccountProps & {
  publicAction?: ReactNode
  mainClassName?: string
  showPublicFooter?: boolean
  children: ReactNode
}) {
  return (
    <AppShell
      profile={profile}
      activeRoute={activeRoute}
      onNavigate={onNavigate}
      onProjects={onProjects}
      onLogout={onLogout}
      onProfileChange={onProfileChange}
      onAccountDeleted={onAccountDeleted}
      publicAction={publicAction}
      mainClassName={mainClassName}
      showPublicFooter={showPublicFooter}
    >
      {children}
    </AppShell>
  )
}

export function BackButton({ onClick }: { onClick: () => void }) {
  return (
    <button className="project-back" type="button" onClick={onClick}>
      <img src={backIcon} alt="" width={11} height={12} aria-hidden="true" />
      Назад
    </button>
  )
}

type FieldProps = InputHTMLAttributes<HTMLInputElement> & {
  id: string
  label: string
  error?: string
  action?: ReactNode
}

export function Field({ id, label, error, action, ...input }: FieldProps) {
  return (
    <div className="field">
      <label htmlFor={id}>{label}</label>
      <div className={action ? 'field-control has-action' : 'field-control'}>
        <input
          {...input}
          id={id}
          aria-invalid={Boolean(error)}
          aria-describedby={[input['aria-describedby'], error ? `${id}-error` : undefined].filter(Boolean).join(' ') || undefined}
        />
        {action}
      </div>
      {error && <span className="field-error" id={`${id}-error`} role="alert">{error}</span>}
    </div>
  )
}
