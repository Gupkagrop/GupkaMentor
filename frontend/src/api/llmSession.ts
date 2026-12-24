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

/** Сессионная конфигурация пользовательского ключа, хранится строго в оперативной памяти вкладки. */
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
const listeners = new Set<() => void>()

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

/** Обновляет сессионные параметры BYOK в оперативной памяти вкладки. */
export function setByokSession(patch: Partial<ByokSessionConfig>): void {
  const nextByok: ByokSessionConfig = {
    apiKey: patch.apiKey !== undefined ? patch.apiKey.trim() : snapshot.byok.apiKey,
    model: patch.model !== undefined ? patch.model.trim() : snapshot.byok.model,
    baseUrl: patch.baseUrl !== undefined ? patch.baseUrl.trim() : snapshot.byok.baseUrl,
  }
  if (
    nextByok.apiKey === snapshot.byok.apiKey &&
    nextByok.model === snapshot.byok.model &&
    nextByok.baseUrl === snapshot.byok.baseUrl
  ) {
    return
  }
  let profiles = snapshot.profiles
  if (nextByok.apiKey) {
    profiles = Object.freeze([
      ...profiles.filter(provider => provider.baseUrl !== nextByok.baseUrl),
      Object.freeze(nextByok),
    ])
  }
  updateSnapshot(nextByok, snapshot.serverConfig, '', profiles)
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
  updateSnapshot(EMPTY_BYOK, snapshot.serverConfig, snapshot.siteModel, Object.freeze([]))
}

/** Выбирает режим сайта и оставляет личные подключения в памяти вкладки. */
export function selectSiteModel(id: string): void {
  updateSnapshot(EMPTY_BYOK, snapshot.serverConfig, id)
}

export function removeByokProfile(baseUrl: string): void {
  const active = snapshot.hasActiveByok && snapshot.byok.baseUrl === baseUrl
  const profiles = snapshot.profiles.filter(provider => provider.baseUrl !== baseUrl)
  updateSnapshot(active ? EMPTY_BYOK : snapshot.byok, snapshot.serverConfig, snapshot.siteModel, Object.freeze(profiles))
}

/** Полностью сбрасывает состояние сессии LLM (ключ и кэш серверного конфига) при выходе. */
export function resetLlmSession(): void {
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
