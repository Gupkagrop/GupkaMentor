import { useSyncExternalStore } from 'react'
import { apiRequest } from './client'

/** Публичная сводка возможностей LLM и режима BYOK, возвращаемая сервером без секретов. */
export interface LlmConfig {
  byok_enabled: boolean
  byok_allowed_hosts: string[]
  byok_allow_public_hosts: boolean
  default_provider: string
  default_model: string
  site_models: { id: string; provider: string; provider_name: string; model: string }[]
}

/** Личное подключение к API модели. */
export interface ByokSessionConfig {
  apiKey: string
  model: string
  baseUrl: string
}

/** Снимок состояния сессии LLM для реактивных подписчиков React. */
export interface LlmSessionSnapshot {
  byok: ByokSessionConfig
  hasActiveByok: boolean
  serverConfig: LlmConfig | null
  siteModel: string
  profiles: readonly ByokSessionConfig[]
}

const EMPTY_BYOK: ByokSessionConfig = Object.freeze({
  apiKey: '',
  model: '',
  baseUrl: '',
})

const INITIAL_SNAPSHOT: LlmSessionSnapshot = Object.freeze({
  byok: EMPTY_BYOK,
  hasActiveByok: false,
  serverConfig: null,
  siteModel: '',
  profiles: Object.freeze([]),
})

let snapshot: LlmSessionSnapshot = INITIAL_SNAPSHOT
let inFlightConfigPromise: Promise<LlmConfig> | null = null
let sessionEpoch = 0
let preferencesKey: string | null = null
const listeners = new Set<() => void>()

function isByokProfile(value: unknown): value is ByokSessionConfig {
  if (!value || typeof value !== 'object') return false
  const { apiKey, model, baseUrl } = value as Partial<ByokSessionConfig>
  return typeof apiKey === 'string' && /^[!-~]{1,512}$/.test(apiKey) &&
    typeof model === 'string' && /^[A-Za-z0-9._:/-]{1,128}$/.test(model) &&
    typeof baseUrl === 'string' && /^https:\/\/[!-~]{1,504}$/.test(baseUrl)
}

function restoreLlmPreferences(key: string): void {
  let saved: { profiles?: unknown; activeUrl?: unknown; siteModel?: unknown } | null = null
  try {
    saved = JSON.parse(localStorage.getItem(key) ?? 'null')
  } catch {
    // Недоступное или повреждённое хранилище не мешает входу.
  }
  const profiles = Array.isArray(saved?.profiles)
    ? saved.profiles.filter(isByokProfile).map(profile => Object.freeze(profile))
    : []
  const byok = profiles.find(profile => profile.baseUrl === saved?.activeUrl) ?? EMPTY_BYOK
  const siteModel = byok === EMPTY_BYOK && typeof saved?.siteModel === 'string' ? saved.siteModel : ''
  updateSnapshot(byok, snapshot.serverConfig, siteModel, Object.freeze(profiles))
}

/** Восстанавливает настройки после подтверждения личности пользователя. */
export function bindLlmSession(userId: string): void {
  const key = `gupkamentor.llm.preferences.v1.${userId}`
  if (preferencesKey === key) return
  resetLlmSession()
  preferencesKey = key
  restoreLlmPreferences(key)
}

if (typeof window !== 'undefined') {
  window.addEventListener('storage', event => {
    if (preferencesKey && (event.key === preferencesKey || event.key === null)) {
      restoreLlmPreferences(preferencesKey)
    }
  })
}

function emitChange(): void {
  for (const listener of listeners) {
    listener()
  }
}

function updateSnapshot(
  nextByok: ByokSessionConfig,
  nextConfig: LlmConfig | null,
  siteModel = snapshot.siteModel,
  profiles = snapshot.profiles,
): void {
  const hasActiveByok = Boolean(nextByok.apiKey)
  snapshot = Object.freeze({
    byok: Object.freeze(nextByok),
    hasActiveByok,
    serverConfig: nextConfig,
    siteModel,
    profiles,
  })
  emitChange()
}

function saveLlmPreferences(byok: ByokSessionConfig, siteModel: string, profiles: readonly ByokSessionConfig[]): void {
  if (preferencesKey) {
    try {
      if (profiles.length || siteModel) {
        localStorage.setItem(preferencesKey, JSON.stringify({
          profiles, activeUrl: byok.apiKey ? byok.baseUrl : '', siteModel,
        }))
      } else {
        localStorage.removeItem(preferencesKey)
      }
    } catch {
      throw new Error('Не удалось изменить настройки модели в хранилище браузера.')
    }
  }
  updateSnapshot(byok, snapshot.serverConfig, siteModel, profiles)
}

/** Возвращает текущий мемоизированный снимок сессии LLM. */
export function getLlmSessionSnapshot(): LlmSessionSnapshot {
  return snapshot
}

/** Подписывает слушателя на изменения сессионной конфигурации LLM. */
export function subscribeLlmSession(listener: () => void): () => void {
  listeners.add(listener)
  return () => {
    listeners.delete(listener)
  }
}

/** React-хук для подписки на сессионный BYOK и кэшированный конфиг сервера. */
export function useLlmSession(): LlmSessionSnapshot {
  return useSyncExternalStore(subscribeLlmSession, getLlmSessionSnapshot, getLlmSessionSnapshot)
}

/** Сохраняет и активирует личное подключение. */
export function setByokSession(patch: Partial<ByokSessionConfig>, originalUrl?: string): void {
  const nextByok: ByokSessionConfig = {
    apiKey: patch.apiKey !== undefined ? patch.apiKey.trim() : snapshot.byok.apiKey,
    model: patch.model !== undefined ? patch.model.trim() : snapshot.byok.model,
    baseUrl: patch.baseUrl !== undefined ? patch.baseUrl.trim() : snapshot.byok.baseUrl,
  }
  if (originalUrl && !snapshot.profiles.some(profile => profile.baseUrl === originalUrl)) {
    throw new Error('Это подключение уже удалено. Добавьте его заново.')
  }
  if (originalUrl && originalUrl !== nextByok.baseUrl &&
    snapshot.profiles.some(profile => profile.baseUrl === nextByok.baseUrl)) {
    throw new Error('Подключение с таким адресом уже существует.')
  }
  if (
    (!originalUrl || originalUrl === nextByok.baseUrl) &&
    nextByok.apiKey === snapshot.byok.apiKey &&
    nextByok.model === snapshot.byok.model &&
    nextByok.baseUrl === snapshot.byok.baseUrl
  ) {
    return
  }
  let profiles = snapshot.profiles
  if (nextByok.apiKey) {
    profiles = Object.freeze([
      ...profiles.filter(provider => provider.baseUrl !== nextByok.baseUrl && provider.baseUrl !== originalUrl),
      Object.freeze(nextByok),
    ])
  }
  saveLlmPreferences(nextByok, '', profiles)
}

/** Очищает пользовательский ключ BYOK, сохраняя кэш серверного конфига. */
export function clearByokSession(): void {
  if (
    !snapshot.byok.apiKey &&
    !snapshot.byok.model &&
    !snapshot.byok.baseUrl &&
    !snapshot.hasActiveByok &&
    !snapshot.profiles.length
  ) {
    return
  }
  saveLlmPreferences(EMPTY_BYOK, snapshot.siteModel, Object.freeze([]))
}

/** Выбирает модель сайта, сохраняя личные подключения. */
export function selectSiteModel(id: string): void {
  saveLlmPreferences(EMPTY_BYOK, id, snapshot.profiles)
}

export function removeByokProfile(baseUrl: string): void {
  const active = snapshot.hasActiveByok && snapshot.byok.baseUrl === baseUrl
  const profiles = snapshot.profiles.filter(provider => provider.baseUrl !== baseUrl)
  saveLlmPreferences(active ? EMPTY_BYOK : snapshot.byok, snapshot.siteModel, Object.freeze(profiles))
}

/** Сбрасывает состояние в памяти при выходе или смене аккаунта. */
export function resetLlmSession(): void {
  preferencesKey = null
  sessionEpoch += 1
  inFlightConfigPromise = null
  if (snapshot === INITIAL_SNAPSHOT) return
  snapshot = INITIAL_SNAPSHOT
  emitChange()
}

/** Формирует заголовки запроса X-LLM-* при активном сессионном ключе BYOK. */
export function getLlmRequestHeaders(): Record<string, string> {
  const { apiKey, model, baseUrl } = snapshot.byok
  if (!apiKey) return snapshot.siteModel ? { 'X-LLM-Site-Model': snapshot.siteModel } : {}
  const headers: Record<string, string> = {
    'X-LLM-Api-Key': apiKey,
  }
  if (model) {
    headers['X-LLM-Model'] = model
  }
  if (baseUrl) {
    headers['X-LLM-Base-Url'] = baseUrl
  }
  return headers
}

/** Загружает публичную конфигурацию LLM с кэшированием в оперативной памяти. */
export async function fetchLlmConfig(options?: {
  force?: boolean
  signal?: AbortSignal
}): Promise<LlmConfig> {
  if (!options?.force && snapshot.serverConfig) {
    return snapshot.serverConfig
  }
  if (!options?.force && inFlightConfigPromise && !options?.signal) {
    return inFlightConfigPromise
  }

  const requestEpoch = sessionEpoch
  const request = apiRequest<LlmConfig>('/llm/config', { signal: options?.signal }).then(config => {
    // Не сохраняем устаревший ответ, если за время запроса был вызван resetLlmSession().
    if (requestEpoch === sessionEpoch && !options?.signal?.aborted) {
      updateSnapshot(snapshot.byok, config)
    }
    return config
  })

  if (!options?.signal) {
    inFlightConfigPromise = request
    const clearRequest = () => {
      if (inFlightConfigPromise === request) {
        inFlightConfigPromise = null
      }
    }
    void request.then(clearRequest, clearRequest)
  }

  return request
}
