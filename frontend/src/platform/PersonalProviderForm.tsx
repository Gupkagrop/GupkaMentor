import { useEffect, useRef, useState, type FormEvent } from 'react'
import { apiRequest, errorMessage } from '../api/client'
import { setByokSession, type ByokSessionConfig, type LlmConfig } from '../api/llmSession'

const presets = [
  { name: 'Cloud.ru', url: 'https://foundation-models.api.cloud.ru/v1', model: 'GigaChat/GigaChat-4-708B-A41' },
  { name: 'OpenRouter', url: 'https://openrouter.ai/api/v1', model: 'openrouter/free' },
]

function providerUrl(value: string, config: LlmConfig) {
  const parsed = new URL(value.trim())
  if (parsed.protocol !== 'https:' || parsed.username || parsed.password || parsed.search || parsed.hash) {
    throw new Error('Укажите HTTPS-адрес API без логина, пароля и параметров запроса.')
  }
  if (!config.byok_allow_public_hosts && !config.byok_allowed_hosts.includes(parsed.hostname)) {
    throw new Error('Этот домен не разрешён настройками сайта.')
  }
  const normalized = parsed.href.replace(/\/+$/, '')
  if (normalized.length > 512) throw new Error('Адрес API должен быть не длиннее 512 символов.')
  return normalized
}

export function PersonalProviderForm({
  config, initial, onSaved, onCancel,
}: {
  config: LlmConfig
  initial?: ByokSessionConfig
  onSaved: () => void
  onCancel: () => void
}) {
  const [baseUrl, setBaseUrl] = useState(initial?.baseUrl ?? '')
  const [apiKey, setApiKey] = useState(initial?.apiKey ?? '')
  const [model, setModel] = useState(initial?.model ?? '')
  const [models, setModels] = useState<string[]>([])
  const [catalogMode, setCatalogMode] = useState(false)
  const [message, setMessage] = useState('')
  const [loading, setLoading] = useState(false)
  const request = useRef<AbortController | null>(null)

  useEffect(() => () => request.current?.abort(), [])

  function invalidateCatalog() {
    request.current?.abort()
    setLoading(false)
    setModels([])
    setCatalogMode(false)
    setMessage('')
  }

  function connection() {
    if (!/^[!-~]{1,512}$/.test(apiKey.trim())) throw new Error('Введите корректный API-ключ.')
    return { baseUrl: providerUrl(baseUrl, config), apiKey: apiKey.trim() }
  }

  async function loadModels() {
    setMessage('')
    const controller = new AbortController()
    request.current = controller
    try {
      const current = connection()
      setLoading(true)
      const ids = await apiRequest<string[]>('/llm/byok/models', {
        method: 'POST',
        extraHeaders: { 'X-LLM-Api-Key': current.apiKey, 'X-LLM-Base-Url': current.baseUrl },
        signal: controller.signal,
      })
      if (controller.signal.aborted) return
      setModels(ids)
      setCatalogMode(ids.length > 0)
      if (!ids.length) setMessage('Список пуст. Введите ID модели вручную.')
    } catch (error) {
      if (!controller.signal.aborted) setMessage(errorMessage(error, error instanceof Error ? error.message : 'Не удалось загрузить список моделей.'))
    } finally {
      if (!controller.signal.aborted) setLoading(false)
    }
  }

  function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setMessage('')
    try {
      if (!/^[A-Za-z0-9._:/-]{1,128}$/.test(model.trim())) throw new Error('Введите корректный ID модели.')
      setByokSession({ ...connection(), model: model.trim() }, initial?.baseUrl)
      onSaved()
    } catch (error) {
      setMessage(error instanceof Error ? error.message : 'Проверьте параметры провайдера.')
    }
  }

  return (
    <form className="byok-form memory-form" onSubmit={save}>
      {!initial && (
        <label className="byok-field">
          Провайдер
          <select defaultValue="" onChange={event => {
            const preset = presets.find(item => item.url === event.target.value)
            invalidateCatalog()
            setBaseUrl(preset?.url ?? '')
            setModel(preset?.model ?? '')
            setApiKey('')
          }}>
            <option value="">Другой OpenAI-совместимый API</option>
            {presets.filter(item => config.byok_allow_public_hosts ||
              config.byok_allowed_hosts.includes(new URL(item.url).hostname)).map(item =>
              <option key={item.url} value={item.url}>{item.name}</option>)}
          </select>
        </label>
      )}
      <label className="byok-field">
        Адрес API (HTTPS)
        <input type="url" required maxLength={512} placeholder="https://api.example.com/v1"
          value={baseUrl} onChange={event => {
            invalidateCatalog()
            if (initial) setApiKey('')
            setBaseUrl(event.target.value)
          }} />
      </label>
      <label className="byok-field">
        API-ключ
        <input type="password" required maxLength={512} autoComplete="new-password" spellCheck={false}
          value={apiKey} onChange={event => { invalidateCatalog(); setApiKey(event.target.value) }} />
      </label>
      <label className="byok-field">
        Модель
        {catalogMode ? (
          <select value={models.includes(model) ? model : ''} onChange={event => setModel(event.target.value)} required>
            <option value="">Выберите модель</option>
            {models.map(id => <option key={id} value={id}>{id}</option>)}
          </select>
        ) : (
          <input required maxLength={128} autoComplete="off" spellCheck={false} placeholder="ID модели из документации"
            value={model} onChange={event => setModel(event.target.value)} />
        )}
      </label>
      <div className="byok-actions">
        <button className="byok-btn" type="button" disabled={loading || !baseUrl || !apiKey} onClick={() => void loadModels()}>
          {loading ? 'Загрузка…' : 'Загрузить модели'}
        </button>
        {catalogMode && <button className="byok-btn" type="button" onClick={() => setCatalogMode(false)}>Ввести ID вручную</button>}
      </div>
      <p className="byok-note">В режиме своего ключа чат и наставник отправляют запросы в этот API. Расходы учитывает ваш провайдер.</p>
      {message && <p className="byok-error" role="alert">{message}</p>}
      <div className="byok-actions">
        <button className="byok-btn byok-btn--primary" type="submit">Сохранить и выбрать</button>
        <button className="byok-btn" type="button" onClick={onCancel}>Отмена</button>
      </div>
    </form>
  )
}
