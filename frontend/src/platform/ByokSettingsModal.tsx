import { useEffect, useRef, useState, type FormEvent } from 'react'
import { errorMessage } from '../api/client'
import {
  clearByokSession,
  fetchLlmConfig,
  getLlmSessionSnapshot,
  setByokSession,
  useLlmSession,
} from '../api/llmSession'
import { captureOpener, focusInsideDialog, restoreOpenerFocus } from '../dialogFocus'
import './byokModal.css'

const CUSTOM_HOST_OPTION = '__custom__'

function extractHostname(rawUrl: string): string | null {
  try {
    const parsed = new URL(rawUrl.trim())
    if (parsed.protocol !== 'https:') return null
    return parsed.hostname.toLowerCase()
  } catch {
    return null
  }
}

function isAllowedByokHost(hostname: string, allowedHosts: string[]): boolean {
  if (!allowedHosts.length) return false
  const normalized = hostname.toLowerCase()
  return allowedHosts.some(entry => {
    const target = entry.trim().toLowerCase()
    return Boolean(target) && normalized === target
  })
}

function buildDefaultBaseUrl(allowedHosts: string[]): string {
  const first = allowedHosts[0]?.trim()
  if (!first) return 'https://openrouter.ai/api/v1'
  return `https://${first}/api/v1`
}

export interface ByokSettingsPanelProps {
  onSaved?: () => void
}

/** Переиспользуемая панель настройки серверной модели и сессионного ключа BYOK (строго в RAM). */
export function ByokSettingsPanel({ onSaved }: ByokSettingsPanelProps) {
  const session = useLlmSession()
  const [loading, setLoading] = useState(!session.serverConfig)
  const [loadError, setLoadError] = useState('')
  const [apiKey, setApiKey] = useState(session.byok.apiKey)
  const [showKey, setShowKey] = useState(false)
  const [model, setModel] = useState(session.byok.model)
  const [baseUrl, setBaseUrl] = useState(session.byok.baseUrl)
  const [selectedHost, setSelectedHost] = useState<string>('')
  const [formError, setFormError] = useState('')
  const [notice, setNotice] = useState('')

  useEffect(() => {
    const controller = new AbortController()
    let active = true
    setLoadError('')
    if (!session.serverConfig) setLoading(true)
    void fetchLlmConfig({ signal: controller.signal })
      .then(cfg => {
        if (!active) return
        setLoading(false)
        if (!session.byok.baseUrl && cfg.byok_allowed_hosts.length > 0) {
          const initialHost = cfg.byok_allowed_hosts[0]
          setSelectedHost(initialHost)
          setBaseUrl(buildDefaultBaseUrl(cfg.byok_allowed_hosts))
        }
      })
      .catch(error => {
        if (!active || controller.signal.aborted) return
        setLoading(false)
        setLoadError(errorMessage(error, 'Не удалось загрузить конфигурацию модели ИИ.'))
      })
    return () => {
      active = false
      controller.abort()
    }
  }, [session.byok.baseUrl, session.serverConfig])

  useEffect(() => {
    const allowedHosts = getLlmSessionSnapshot().serverConfig?.byok_allowed_hosts ?? []
    setApiKey(session.byok.apiKey)
    setModel(session.byok.model)
    if (session.byok.baseUrl) {
      setBaseUrl(session.byok.baseUrl)
    } else if (allowedHosts.length > 0) {
      setBaseUrl(buildDefaultBaseUrl(allowedHosts))
    } else {
      setBaseUrl('')
    }
  }, [session.byok])

  useEffect(() => {
    const cfg = session.serverConfig
    if (!cfg || !session.byok.baseUrl) return
    const host = extractHostname(session.byok.baseUrl)
    if (host && cfg.byok_allowed_hosts.some(entry => entry.toLowerCase() === host)) {
      setSelectedHost(host)
    } else {
      setSelectedHost(CUSTOM_HOST_OPTION)
    }
  }, [session.byok.baseUrl, session.serverConfig])

  const cfg = session.serverConfig
  const allowedHosts = cfg?.byok_allowed_hosts ?? []

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setFormError('')
    setNotice('')
    const trimmedKey = apiKey.trim()
    const trimmedModel = model.trim()
    const trimmedBaseUrl = baseUrl.trim()

    if (!trimmedKey) {
      setFormError('Введите API-ключ провайдера или нажмите «Сбросить на серверную».')
      return
    }
    if (trimmedBaseUrl) {
      const host = extractHostname(trimmedBaseUrl)
      if (!host) {
        setFormError('Адрес API должен начинаться с https:// и содержать корректный хост.')
        return
      }
      if (allowedHosts.length > 0 && !isAllowedByokHost(host, allowedHosts)) {
        setFormError(`Хост «${host}» не входит в разрешённый список: ${allowedHosts.join(', ')}.`)
        return
      }
    }

    setByokSession({
      apiKey: trimmedKey,
      model: trimmedModel,
      baseUrl: trimmedBaseUrl,
    })
    setNotice('Свой ключ активирован для этой вкладки.')
    onSaved?.()
  }

  function handleReset() {
    clearByokSession()
    setApiKey('')
    setModel('')
    setBaseUrl(allowedHosts.length > 0 ? buildDefaultBaseUrl(allowedHosts) : '')
    setFormError('')
    setNotice('Используется серверная модель по умолчанию.')
  }

  return (
    <div className="byok-panel">
      <div className="byok-server-card">
        <div className="byok-server-row">
          <strong>Активный режим</strong>
          <span
            className={
              session.hasActiveByok
                ? 'byok-status-badge byok-status-badge--active'
                : 'byok-status-badge byok-status-badge--server'
            }
          >
            {session.hasActiveByok ? 'Свой ключ (BYOK)' : 'Серверная модель'}
          </span>
        </div>
        {loading && <p className="byok-note" role="status">Загрузка конфигурации LLM…</p>}
        {loadError && <p className="byok-error" role="alert">{loadError}</p>}
        {cfg && (
          <>
            <div className="byok-server-row">
              <span>Провайдер сервера</span>
              <code className="byok-server-model">{cfg.default_provider}</code>
            </div>
            <div className="byok-server-row">
              <span>Модель сервера</span>
              <code className="byok-server-model">{cfg.default_model}</code>
            </div>
          </>
        )}
      </div>

      <p className="byok-ram-notice">
        Ключ хранится строго в оперативной памяти текущей вкладки браузера: он не записывается в
        дисковое хранилище, cookie или адресную строку и автоматически очищается при выходе или
        перезагрузке страницы.
      </p>

      {cfg && !cfg.byok_enabled && (
        <p className="byok-note" role="status">
          Подключение собственного ключа (BYOK) отключено администратором сервера. Запросы выполняются
          через серверную модель.
        </p>
      )}

      {cfg?.byok_enabled && (
        <form className="byok-form" onSubmit={handleSubmit} noValidate>
          <label className="byok-field">
            <span>API-ключ провайдера</span>
            <span className="byok-key-row">
              <input
                type={showKey ? 'text' : 'password'}
                autoComplete="off"
                spellCheck={false}
                placeholder="sk-..."
                value={apiKey}
                onChange={event => {
                  setApiKey(event.target.value)
                  setFormError('')
                }}
              />
              <button
                type="button"
                className="byok-btn"
                onClick={() => setShowKey(current => !current)}
              >
                {showKey ? 'Скрыть' : 'Показать'}
              </button>
            </span>
          </label>

          <label className="byok-field">
            <span>Модель (необязательно)</span>
            <input
              type="text"
              autoComplete="off"
              placeholder={cfg.default_model || 'Например: openai/gpt-4o-mini'}
              value={model}
              onChange={event => setModel(event.target.value)}
            />
          </label>

          {allowedHosts.length > 0 && (
            <label className="byok-field">
              <span>Разрешённый хост API</span>
              <select
                value={selectedHost || allowedHosts[0]}
                onChange={event => {
                  const next = event.target.value
                  setSelectedHost(next)
                  setFormError('')
                  if (next !== CUSTOM_HOST_OPTION) {
                    setBaseUrl(`https://${next}/api/v1`)
                  }
                }}
              >
                {allowedHosts.map(host => (
                  <option key={host} value={host}>{host}</option>
                ))}
                <option value={CUSTOM_HOST_OPTION}>Указать URL вручную</option>
              </select>
            </label>
          )}

          <label className="byok-field">
            <span>Base URL (HTTPS)</span>
            <input
              type="url"
              autoComplete="off"
              placeholder="https://openrouter.ai/api/v1"
              value={baseUrl}
              onChange={event => {
                setBaseUrl(event.target.value)
                setFormError('')
              }}
            />
            {allowedHosts.length > 0 && (
              <small className="byok-note">
                Допустимые хосты: {allowedHosts.join(', ')}
              </small>
            )}
          </label>

          {formError && <p className="byok-error" role="alert">{formError}</p>}
          {notice && <p className="byok-notice" role="status">{notice}</p>}

          <div className="byok-actions">
            <button type="submit" className="byok-btn byok-btn--primary">
              Сохранить в сессии
            </button>
            <button
              type="button"
              className="byok-btn"
              disabled={!session.hasActiveByok && !apiKey && !model}
              onClick={handleReset}
            >
              Сбросить на серверную
            </button>
          </div>
        </form>
      )}
    </div>
  )
}

export interface ByokSettingsModalProps {
  open: boolean
  onClose: () => void
}

/** Модальное окно настройки модели ИИ и сессионного ключа BYOK. */
export function ByokSettingsModal({ open, onClose }: ByokSettingsModalProps) {
  const dialogRef = useRef<HTMLDialogElement>(null)
  const openerRef = useRef<HTMLElement | null>(null)

  useEffect(() => {
    const dialog = dialogRef.current
    if (!dialog) return
    if (open && !dialog.open) {
      openerRef.current = captureOpener()
      dialog.showModal()
      const focusClose = () => focusInsideDialog(dialog, dialog.querySelector<HTMLElement>('.platform-modal-close'))
      if (typeof requestAnimationFrame === 'function') {
        const frame = requestAnimationFrame(focusClose)
        return () => cancelAnimationFrame(frame)
      }
      focusClose()
    } else if (!open && dialog.open) {
      dialog.close()
      restoreOpenerFocus(openerRef.current)
      openerRef.current = null
    }
  }, [open])

  return (
    <dialog
      ref={dialogRef}
      className="platform-modal-dialog"
      aria-labelledby="byok-modal-title"
      onCancel={event => {
        event.preventDefault()
        onClose()
      }}
      onClick={event => {
        if (event.target === dialogRef.current) onClose()
      }}
    >
      {open && (
        <div className="platform-modal-shell">
          <header className="platform-modal-header">
            <h2 id="byok-modal-title">Модель и ключ ИИ</h2>
            <button
              type="button"
              className="platform-modal-close"
              aria-label="Закрыть настройки модели ИИ"
              onClick={onClose}
            >
              ✕
            </button>
          </header>
          <div className="platform-modal-body">
            <ByokSettingsPanel />
          </div>
        </div>
      )}
    </dialog>
  )
}
