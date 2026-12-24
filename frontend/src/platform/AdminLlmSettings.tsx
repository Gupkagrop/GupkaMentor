import { useState, type FormEvent } from 'react'
import { apiRequest, errorMessage } from '../api/client'
import { useResource } from './useResource'
import './byokModal.css'

interface Provider {
  id: string
  name: string
  base_url: string
  models: string[]
  managed: boolean
  can_edit_models: boolean
}

interface Configuration {
  providers: Provider[]
  chain: string[]
  published: string[]
  can_add_providers: boolean
  model_limits: Record<string, ModelLimits>
  output_hard_cap: number
}

type ModelLimits = { max_input_tokens: number | null; max_output_tokens: number | null }
type ModelCheck = { model: string; duration_ms: number; prompt_tokens: number | null; completion_tokens: number | null }
type UpdateConfig = (path: string, method: 'PUT' | 'DELETE', body?: object) => Promise<boolean>
type ModelOption = { id: string; label: string }

function providerOptions(providers: Provider[]): ModelOption[] {
  return providers.flatMap(provider => provider.models.map(model => ({
    id: provider.id + '|' + model,
    label: provider.name + ' · ' + model,
  })))
}

function RoutingForm({ data, busy, update }: { data: Configuration; busy: boolean; update: UpdateConfig }) {
  const [chain, setChain] = useState(data.chain)
  const [published, setPublished] = useState(data.published)
  const options = providerOptions(data.providers)

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    void update('/policy', 'PUT', { chain: chain.filter(Boolean), published })
  }

  return (
    <form className="memory-form" onSubmit={submit}>
      <h3>Порядок моделей в режиме «Авто»</h3>
      <p className="byok-note">Сначала используется основная модель. При сбое до начала ответа система пробует доступный резерв.</p>
      {(chain.length ? chain : ['']).map((id, index) => {
        const otherProviders = chain.filter((_, position) => position !== index).map(ref => ref.split('|')[0])
        return (
          <label className="byok-field" key={index}>
            {index === 0 ? 'Основная модель' : 'Резервная модель ' + index}
            <select value={id} disabled={busy} required={index === 0}
              onChange={event => {
                const next = [...chain]
                next[index] = event.target.value
                setChain(next)
              }}>
              <option value="">{index === 0 ? 'Выберите модель' : 'Без резерва'}</option>
              {id && !options.some(option => option.id === id) && <option value={id} disabled>Недоступна · {id}</option>}
              {options.filter(option => !otherProviders.includes(option.id.split('|')[0])).map(option =>
                <option key={option.id} value={option.id}>{option.label}</option>)}
            </select>
          </label>
        )
      })}
      {chain.length > 0 && chain.length < Math.min(8, data.providers.length) && !chain.includes('') && (
        <div className="byok-actions">
          <button type="button" className="byok-btn" disabled={busy} onClick={() => setChain([...chain, ''])}>Добавить резерв</button>
        </div>
      )}
      <fieldset className="llm-admin-models">
        <legend>Доступны пользователям для ручного выбора</legend>
        <p className="byok-note">Явно выбранная модель работает сама. Переключение между провайдерами действует в режиме «Авто».</p>
        {options.map(option => (
          <label key={option.id}>
            <input type="checkbox" checked={published.includes(option.id)} disabled={busy}
              onChange={event => setPublished(event.target.checked
                ? [...published, option.id] : published.filter(id => id !== option.id))} />
            <span>{option.label}</span>
          </label>
        ))}
        {published.some(id => !options.some(option => option.id === id)) && (
          <button type="button" className="byok-btn" disabled={busy} onClick={() =>
            setPublished(published.filter(id => options.some(option => option.id === id)))}>
            Убрать недоступные модели
          </button>
        )}
      </fieldset>
      <div className="byok-actions">
        <button type="submit" className="byok-btn byok-btn--primary" disabled={busy}>Сохранить порядок и доступ</button>
      </div>
    </form>
  )
}

function ModelLimitsFields({
  model, limits, hardCap, busy, update,
}: {
  model: string; limits?: ModelLimits; hardCap: number; busy: boolean; update: UpdateConfig
}) {
  const [input, setInput] = useState(limits?.max_input_tokens?.toString() ?? '')
  const [output, setOutput] = useState(limits?.max_output_tokens?.toString() ?? '')
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    void update('/limits', 'PUT', {
      model,
      limits: {
        max_input_tokens: input === '' ? null : Number(input),
        max_output_tokens: output === '' ? null : Number(output),
      },
    })
  }
  return (
    <form className="byok-form" onSubmit={submit}>
      <label className="byok-field">Лимит входных токенов
        <input type="number" min={128} max={262144} step={1} value={input} placeholder="Оставить лимиты сайта"
          onChange={event => setInput(event.target.value)} />
      </label>
      <label className="byok-field">Лимит выходных токенов
        <input type="number" min={1} max={hardCap} step={1} value={output} placeholder={String(hardCap)}
          onChange={event => setOutput(event.target.value)} />
      </label>
      <p className="byok-note">Вход оценивается по всему запросу, включая историю и инструменты. Точный подсчёт зависит от модели. Пустое поле возвращает настройки сайта.</p>
      <div className="byok-actions">
        <button type="submit" className="byok-btn byok-btn--primary" disabled={busy}>Сохранить лимиты</button>
      </div>
    </form>
  )
}

function ModelControls({ data, busy, update }: { data: Configuration; busy: boolean; update: UpdateConfig }) {
  const options = providerOptions(data.providers)
  const [chosen, setChosen] = useState(data.chain[0] ?? '')
  const selected = options.some(item => item.id === chosen) ? chosen : options[0]?.id ?? ''
  const [checking, setChecking] = useState(false)
  const [result, setResult] = useState<{ text: string; error: boolean }>()
  if (!selected) return null

  async function check() {
    setChecking(true)
    setResult(undefined)
    try {
      const response = await apiRequest<ModelCheck>('/admin/llm/check', {
        method: 'POST', body: { model: selected }, timeoutMs: 55_000,
      })
      const usage = response.prompt_tokens !== null && response.completion_tokens !== null
        ? ' Вход ' + response.prompt_tokens + ', выход ' + response.completion_tokens + ' токенов.'
        : ''
      setResult({ text: 'Модель ответила за ' + (response.duration_ms / 1000).toFixed(2) + ' с.' + usage, error: false })
    } catch (error) {
      setResult({ text: errorMessage(error, 'Модель не прошла проверку.'), error: true })
    } finally {
      setChecking(false)
    }
  }

  const limits = data.model_limits[selected]
  return (
    <section className="memory-form" aria-label="Проверка и лимиты модели">
      <h3>Проверка и лимиты модели</h3>
      <label className="byok-field">Модель для проверки и настройки
        <select value={selected} disabled={busy || checking} onChange={event => {
          setChosen(event.target.value)
          setResult(undefined)
        }}>
          {options.map(option => <option key={option.id} value={option.id}>{option.label}</option>)}
        </select>
      </label>
      <div className="byok-actions">
        <button type="button" className="byok-btn" disabled={busy || checking} onClick={() => void check()}>
          {checking ? 'Проверяем…' : 'Проверить модель'}
        </button>
      </div>
      <p className="byok-note">Проверка отправляет один короткий запрос с сохранёнными лимитами и без резерва. Провайдер может тарифицировать его.</p>
      {result && <p className={result.error ? 'byok-error' : 'byok-notice'}
        role={result.error ? 'alert' : 'status'}>{result.text}</p>}
      <ModelLimitsFields key={JSON.stringify([selected, limits])} model={selected} limits={limits}
        hardCap={data.output_hard_cap} busy={busy || checking} update={update} />
    </section>
  )
}

function ProviderEditor({
  provider, busy, update, close,
}: {
  provider: Provider | null; busy: boolean; update: UpdateConfig; close: () => void
}) {
  const [id, setId] = useState(provider?.id ?? '')
  const [name, setName] = useState(provider?.name ?? '')
  const [url, setUrl] = useState(provider?.base_url ?? '')
  const [key, setKey] = useState('')
  const [models, setModels] = useState(provider?.models.join('\n') ?? '')
  const environment = Boolean(provider && !provider.managed)

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const body = { models: [...new Set(models.split(/\s+/).filter(Boolean))] }
    const path = '/providers/' + encodeURIComponent(id)
    const saved = environment
      ? await update(path + '/models', 'PUT', body)
      : await update(path, 'PUT', { ...body, name, base_url: url, ...(key.trim() ? { api_key: key.trim() } : {}) })
    if (saved) close()
  }

  return (
    <form className="memory-form" onSubmit={event => void submit(event)}>
      <h3>{provider ? provider.name : 'Новый провайдер'}</h3>
      {!provider && <label className="byok-field">
        ID провайдера
        <input required value={id} maxLength={32} pattern="[a-z0-9][a-z0-9_\x2D]{0,31}" placeholder="example-ai"
          onChange={event => setId(event.target.value)} />
      </label>}
      {!environment && <>
        <label className="byok-field">Название
          <input required maxLength={80} value={name} onChange={event => setName(event.target.value)} />
        </label>
        <label className="byok-field">Адрес OpenAI-совместимого API
          <input type="url" required maxLength={512} value={url} placeholder="https://api.example.com/v1"
            onChange={event => { setUrl(event.target.value); setKey('') }} />
        </label>
        <label className="byok-field">API-ключ
          <input type="password" autoComplete="new-password" maxLength={512} value={key}
            required={!provider || provider.base_url !== url.trim().replace(/\/+$/, '')}
            placeholder={provider ? 'Оставьте пустым, чтобы сохранить текущий ключ' : undefined}
            onChange={event => setKey(event.target.value)} />
        </label>
      </>}
      <label className="byok-field">ID моделей, по одному на строку
        <textarea value={models} required={!environment} rows={4} maxLength={6500} spellCheck={false}
          placeholder="Название модели из документации провайдера" onChange={event => setModels(event.target.value)} />
      </label>
      {environment && <p className="byok-note">Модель из окружения всегда остаётся в каталоге.</p>}
      <div className="byok-actions">
        <button type="submit" className="byok-btn byok-btn--primary" disabled={busy}>Сохранить каталог</button>
        <button type="button" className="byok-btn" disabled={busy} onClick={close}>Отмена</button>
      </div>
    </form>
  )
}

export function AdminLlmSettings() {
  const resource = useResource<Configuration>('/admin/llm')
  const [updated, setUpdated] = useState<Configuration>()
  const [editor, setEditor] = useState<Provider | null>()
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState({ text: '', error: false })
  const data = updated ?? resource.data

  const update: UpdateConfig = async (path, method, body) => {
    setBusy(true)
    setMessage({ text: '', error: false })
    try {
      const saved = await apiRequest<Configuration | undefined>('/admin/llm' + path, { method, body })
      setUpdated(saved ?? await apiRequest<Configuration>('/admin/llm'))
      setMessage({ text: 'Изменения сохранены.', error: false })
      return true
    } catch (error) {
      setMessage({ text: errorMessage(error, 'Не удалось сохранить настройки.'), error: true })
      return false
    } finally {
      setBusy(false)
    }
  }

  if (!data) return <p role={resource.error ? 'alert' : 'status'}>{resource.error ?? 'Загрузка провайдеров…'}</p>
  return (
    <section className="byok-panel" aria-label="Провайдеры и модели сайта">
      {message.text && <p className={message.error ? 'byok-error' : 'byok-notice'}
        role={message.error ? 'alert' : 'status'}>{message.text}</p>}
      <RoutingForm key={JSON.stringify([data.chain, data.published])} data={data} busy={busy} update={update} />
      <ModelControls data={data} busy={busy} update={update} />
      <h3>Каталог провайдеров</h3>
      {data.providers.map(provider => (
        <div key={provider.id} className="byok-server-card">
          <strong>{provider.name}</strong>
          <code className="byok-server-model">{provider.models.join(' · ')}</code>
          <div className="byok-actions">
            {provider.can_edit_models && <button type="button" className="byok-btn" disabled={busy}
              onClick={() => setEditor(provider)}>Настроить</button>}
            {provider.managed && <button type="button" className="byok-btn" disabled={busy}
              onClick={() => {
                if (window.confirm('Удалить провайдера «' + provider.name + '»?')) {
                  void update('/providers/' + encodeURIComponent(provider.id), 'DELETE').then(ok => { if (ok) setEditor(undefined) })
                }
              }}>Удалить</button>}
          </div>
        </div>
      ))}
      <div className="byok-actions">
        <button type="button" className="byok-btn" disabled={busy || !data.can_add_providers}
          onClick={() => setEditor(null)}>Добавить провайдера</button>
      </div>
      {!data.can_add_providers && <p className="byok-note">Для добавления провайдеров задайте на сервере ключ шифрования LLM_CREDENTIALS_KEY.</p>}
      {editor !== undefined && <ProviderEditor key={editor?.id ?? 'new'}
        provider={editor} busy={busy} update={update} close={() => setEditor(undefined)} />}
    </section>
  )
}
