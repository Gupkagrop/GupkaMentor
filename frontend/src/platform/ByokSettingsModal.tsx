import { useEffect, useRef, useState } from 'react'
import { errorMessage } from '../api/client'
import {
  fetchLlmConfig, removeByokProfile, selectSiteModel, setByokSession, useLlmSession,
  type ByokSessionConfig,
} from '../api/llmSession'
import { captureOpener, focusInsideDialog, restoreOpenerFocus } from '../dialogFocus'
import { PersonalProviderForm } from './PersonalProviderForm'
import './byokModal.css'

const providerNames: Record<string, string> = { cloudru: 'Cloud.ru', openrouter: 'OpenRouter' }

export function ByokSettingsPanel() {
  const session = useLlmSession()
  const [loading, setLoading] = useState(true)
  const [loadError, setLoadError] = useState('')
  const [preferencesError, setPreferencesError] = useState('')
  const [editor, setEditor] = useState<ByokSessionConfig | 'new' | null>(null)
  const siteModelRef = useRef<HTMLSelectElement>(null)

  useEffect(() => {
    const request = new AbortController()
    void fetchLlmConfig({ force: true, signal: request.signal })
      .then(() => { if (!request.signal.aborted) setLoading(false) })
      .catch(error => {
        if (request.signal.aborted) return
        setLoadError(errorMessage(error, 'Не удалось загрузить список моделей.'))
        setLoading(false)
      })
    return () => request.abort()
  }, [])

  const cfg = session.serverConfig
  const options = cfg?.site_models ?? []
  const published = options.some(item => item.id === session.siteModel)
  const missingSiteModel = Boolean(session.siteModel && !published)
  const label = session.hasActiveByok ? 'Свой провайдер' : session.siteModel ? 'Модель сайта' : 'Серверная модель · Авто'

  function changePreferences(change: () => void) {
    setPreferencesError('')
    try {
      change()
    } catch (error) {
      setPreferencesError(error instanceof Error ? error.message : 'Не удалось изменить настройки модели в хранилище браузера.')
    }
  }

  function deleteProfile(profile: ByokSessionConfig) {
    changePreferences(() => {
      removeByokProfile(profile.baseUrl)
      if (editor !== 'new' && editor?.baseUrl === profile.baseUrl) setEditor(null)
      siteModelRef.current?.focus()
    })
  }

  return (
    <div className="byok-panel">
      <div className="byok-server-card">
        <div className="byok-server-row">
          <strong>Активный режим</strong>
          <span className="byok-status-badge byok-status-badge--server">{label}</span>
        </div>
        {loading && <p className="byok-note" role="status">Загрузка моделей…</p>}
        {loadError && <p className="byok-error" role="alert">{loadError}</p>}
        {cfg && <p className="byok-note">В режиме «Авто» первым используется {providerNames[cfg.default_provider] ?? cfg.default_provider} · <code className="byok-server-model">{cfg.default_model}</code>.</p>}
        {session.hasActiveByok && <code className="byok-server-model">{session.byok.model}</code>}
      </div>
      <label className="byok-field">
        Модель сайта
        <select ref={siteModelRef} value={session.hasActiveByok ? 'personal' : session.siteModel}
          onChange={event => { if (event.target.value !== 'personal') changePreferences(() => selectSiteModel(event.target.value)) }}>
          {session.hasActiveByok && <option value="personal" disabled>Сейчас используется свой провайдер</option>}
          <option value="">Авто</option>
          {missingSiteModel && <option value={session.siteModel} disabled>
            {cfg ? 'Ранее выбранная модель недоступна' : 'Ранее выбранная модель'}
          </option>}
          {options.map(item => <option key={item.id} value={item.id}>{item.provider_name} · {item.model}</option>)}
        </select>
      </label>
      {(session.hasActiveByok || session.siteModel) && (
        <div className="byok-actions">
          <button type="button" className="byok-btn" onClick={() => changePreferences(() => selectSiteModel(''))}>Вернуться к «Авто»</button>
        </div>
      )}
      <p className="byok-storage-notice">
        Подключения, ключи и выбор модели сохраняются в этом браузере для вашего аккаунта.
        На общем устройстве удалите личные подключения, когда закончите работу.
        При ошибке личного провайдера можно вручную вернуться к модели сайта.
      </p>
      {preferencesError && <p className="byok-error" role="alert">{preferencesError}</p>}
      {cfg && !cfg.byok_enabled && <p className="byok-note">Подключение личных провайдеров отключено администратором.</p>}
      {(cfg?.byok_enabled || session.profiles.length > 0) && (
        <section className="byok-panel" aria-label="Личные провайдеры">
          {session.profiles.map(profile => (
            <div className="byok-server-card" key={profile.baseUrl}>
              <strong className="byok-server-model">{profile.model}</strong>
              <span className="byok-server-model">{profile.baseUrl}</span>
              <div className="byok-actions">
                {cfg?.byok_enabled && (
                  <>
                    <button type="button" className="byok-btn" onClick={() => changePreferences(() => setByokSession(profile))}
                      disabled={session.byok.baseUrl === profile.baseUrl}>Выбрать</button>
                    <button type="button" className="byok-btn" onClick={() => setEditor(profile)}>Настроить</button>
                  </>
                )}
                <button type="button" className="byok-btn" onClick={() => deleteProfile(profile)}>Удалить подключение</button>
              </div>
            </div>
          ))}
          {cfg?.byok_enabled && (editor === null ? (
            <div className="byok-actions">
              <button type="button" className="byok-btn byok-btn--primary" onClick={() => setEditor('new')}>Подключить свой API</button>
            </div>
          ) : (
            <PersonalProviderForm key={editor === 'new' ? 'new' : editor.baseUrl}
              config={cfg} initial={editor === 'new' ? undefined : editor}
              onSaved={() => setEditor(null)} onCancel={() => setEditor(null)} />
          ))}
        </section>
      )}
    </div>
  )
}

export interface ByokSettingsModalProps {
  open: boolean
  onClose: () => void
}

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
            <h2 id="byok-modal-title">Модель ИИ</h2>
            <button type="button" className="platform-modal-close" aria-label="Закрыть настройки модели ИИ" onClick={onClose}>✕</button>
          </header>
          <div className="platform-modal-body"><ByokSettingsPanel /></div>
        </div>
      )}
    </dialog>
  )
}
