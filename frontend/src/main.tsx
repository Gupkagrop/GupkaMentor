import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import '@fontsource/inter/cyrillic-400.css'
import '@fontsource/inter/latin-400.css'
import '@fontsource/inter/cyrillic-500.css'
import '@fontsource/inter/latin-500.css'
import '@fontsource/inter/cyrillic-600.css'
import '@fontsource/inter/latin-600.css'
import '@fontsource/inter/cyrillic-700.css'
import '@fontsource/inter/latin-700.css'
import '@fontsource/eb-garamond/cyrillic-400.css'
import '@fontsource/eb-garamond/latin-400.css'
import '@fontsource/eb-garamond/cyrillic-500.css'
import '@fontsource/eb-garamond/latin-500.css'
import '@fontsource/ibm-plex-mono/cyrillic-400.css'
import '@fontsource/ibm-plex-mono/latin-400.css'
import '@fontsource/ibm-plex-mono/cyrillic-500.css'
import '@fontsource/ibm-plex-mono/latin-500.css'
import { App } from './App'
import { CookieNotice } from './Legal'
import { AppErrorBoundary } from './ErrorPage'
import { applyDocumentTheme, readThemeCookie } from './theme'
import './styles.css'
import './platform/surfaces.css'

import './platform/install'
applyDocumentTheme(readThemeCookie())

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <AppErrorBoundary><App /></AppErrorBoundary>
    <CookieNotice />
  </StrictMode>,
)

if (import.meta.env.PROD && 'serviceWorker' in navigator) {
  window.addEventListener('load', () => {
    void navigator.serviceWorker.register('/sw.js').catch(() => console.warn('Офлайн-экран недоступен'))
  }, { once:true })
}
