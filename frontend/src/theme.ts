import { useCallback, useSyncExternalStore } from 'react'

export type AppTheme = 'light' | 'dark'

export const THEME_COOKIE_NAME = 'gm_theme'
export const LIGHT_THEME_COLOR = '#f5f5f2'
export const DARK_THEME_COLOR = '#151513'

const THEME_COOKIE_PATTERN = /(?:^|;\s*)gm_theme=(dark|light)(?:;|$)/
const listeners = new Set<() => void>()

let currentTheme: AppTheme = 'light'
let initialized = false

/** Безопасно читает тему интерфейса из строки cookie. */
export function readThemeCookie(cookieSource?: string): AppTheme {
  const source = cookieSource ?? (typeof document !== 'undefined' ? document.cookie : '')
  if (!source) return 'light'
  try {
    const match = source.match(THEME_COOKIE_PATTERN)
    return match?.[1] === 'dark' ? 'dark' : 'light'
  } catch {
    return 'light'
  }
}

/** Записывает функциональный cookie gm_theme (SameSite=Lax). */
export function writeThemeCookie(theme: AppTheme): void {
  if (typeof document === 'undefined') return
  try {
    const secure =
      typeof window !== 'undefined' && window.location?.protocol === 'https:' ? '; Secure' : ''
    document.cookie = `${THEME_COOKIE_NAME}=${theme}; Path=/; Max-Age=31536000; SameSite=Lax${secure}`
  } catch {
    // Cookie могут быть ограничены политикой браузера
  }
}

/** Синхронизирует атрибут html[data-theme] и метатег theme-color. */
export function applyDocumentTheme(theme: AppTheme, doc?: Document): void {
  const targetDoc = doc ?? (typeof document !== 'undefined' ? document : undefined)
  if (!targetDoc) return
  targetDoc.documentElement.setAttribute('data-theme', theme)
  const meta = targetDoc.querySelector('meta[name="theme-color"]')
  if (meta) {
    meta.setAttribute('content', theme === 'dark' ? DARK_THEME_COLOR : LIGHT_THEME_COLOR)
  }
}

function ensureInitialized(): void {
  if (initialized) return
  if (typeof document === 'undefined') return
  const attr = document.documentElement.getAttribute('data-theme')
  currentTheme = attr === 'dark' || attr === 'light' ? attr : readThemeCookie()
  initialized = true
}

function notifyListeners(): void {
  for (const listener of listeners) listener()
}

function subscribe(listener: () => void): () => void {
  listeners.add(listener)
  return () => {
    listeners.delete(listener)
  }
}

function getClientSnapshot(): AppTheme {
  ensureInitialized()
  return currentTheme
}

function getServerSnapshot(): AppTheme {
  return 'light'
}

/** Устанавливает тему для всего приложения, сохраняя её в cookie gm_theme. */
export function setTheme(next: AppTheme): void {
  initialized = true
  currentTheme = next
  writeThemeCookie(next)
  applyDocumentTheme(next)
  notifyListeners()
}

/** Переключает текущую тему между светлой и тёмной. */
export function toggleTheme(): void {
  ensureInitialized()
  setTheme(currentTheme === 'light' ? 'dark' : 'light')
}

/** Реактивный хук глобальной темы GupkaMentor (совместим с SSR). */
export function useTheme(): readonly [AppTheme, () => void, (next: AppTheme) => void] {
  const theme = useSyncExternalStore(subscribe, getClientSnapshot, getServerSnapshot)
  const handleToggle = useCallback(() => {
    toggleTheme()
  }, [])
  const handleSet = useCallback((next: AppTheme) => {
    setTheme(next)
  }, [])
  return [theme, handleToggle, handleSet] as const
}
