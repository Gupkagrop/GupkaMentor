import type { ErrorCode, ErrorResponse, JsonObject } from './types'

export const API_BASE = '/api/v1'
export const API_TIMEOUT_MS = 90_000
export const TOKEN_STORAGE_KEY = 'gupkamentor.auth.token.v1'
export const PENDING_INVITE_ROUTE_KEY = 'gm_pending_invite_route'

let cachedToken: string | null | undefined
let unauthorizedHandler: ((failedToken: string | null) => void) | null = null

export function readLocalDraft(key: string): string | null {
  try { return localStorage.getItem(key) } catch { return null }
}

export function storeLocalDraft(key: string, value: string): boolean {
  try {
    if (value) localStorage.setItem(key, value)
    else localStorage.removeItem(key)
    return true
  } catch { return false }
}

function readTokenFromStorage(): string | null {
  try {
    if (typeof localStorage === 'undefined' || typeof localStorage.getItem !== 'function') {
      return null
    }
    const raw = localStorage.getItem(TOKEN_STORAGE_KEY)
    return raw && raw.trim() ? raw : null
  } catch {
    return null
  }
}

function writeTokenToStorage(token: string | null): void {
  try {
    if (typeof localStorage === 'undefined') return
    if (token === null) {
      if (typeof localStorage.removeItem === 'function') {
        localStorage.removeItem(TOKEN_STORAGE_KEY)
      }
      return
    }
    if (typeof localStorage.setItem === 'function') {
      localStorage.setItem(TOKEN_STORAGE_KEY, token)
    }
  } catch {
    // Игнорируем ограничения доступа к localStorage в приватных/SSR-средах.
  }
}

if (typeof window !== 'undefined' && typeof window.addEventListener === 'function') {
  window.addEventListener('storage', (event: StorageEvent) => {
    if (event.key === TOKEN_STORAGE_KEY || event.key === null) {
      cachedToken = readTokenFromStorage()
    }
  })
}

/** Читает актуальный JWT-токен из localStorage, обновляет кэш памяти и не модифицирует хранилище. */
export function readStoredAccessToken(): string | null {
  cachedToken = readTokenFromStorage()
  return cachedToken
}

function isPendingInviteRoute(path: string): boolean {
  const hashIndex = path.indexOf('#')
  if (hashIndex <= 0) return false
  const pathname = path.slice(0, hashIndex).replace(/\/+$/, '') || '/'
  const fragment = path.slice(hashIndex + 1)
  return pathname === '/invite' && fragment.length > 0 && fragment !== 'login' && fragment !== 'register'
}

/** Сохраняет маршрут приглашения с fragment в sessionStorage на время входа/регистрации. */
export function savePendingInviteRoute(path: string): void {
  if (!isPendingInviteRoute(path)) return
  try {
    if (typeof sessionStorage !== 'undefined' && typeof sessionStorage.setItem === 'function') {
      sessionStorage.setItem(PENDING_INVITE_ROUTE_KEY, path)
    }
  } catch {
    // Игнорируем ограничения доступа к sessionStorage в приватных/SSR-средах.
  }
}

/** Читает сохранённый маршрут приглашения из sessionStorage без его удаления. */
export function readPendingInviteRoute(): string | null {
  try {
    if (typeof sessionStorage === 'undefined' || typeof sessionStorage.getItem !== 'function') {
      return null
    }
    const value = sessionStorage.getItem(PENDING_INVITE_ROUTE_KEY)
    return value && isPendingInviteRoute(value) ? value : null
  } catch {
    return null
  }
}

/** Возвращает сохранённый маршрут приглашения и сразу очищает ключ в sessionStorage. */
export function consumePendingInviteRoute(): string | null {
  const value = readPendingInviteRoute()
  try {
    if (typeof sessionStorage !== 'undefined' && typeof sessionStorage.removeItem === 'function') {
      sessionStorage.removeItem(PENDING_INVITE_ROUTE_KEY)
    }
  } catch {
    // Игнорируем ограничения доступа к sessionStorage в приватных/SSR-средах.
  }
  return value
}

/** Возвращает текущий JWT-токен из кэша памяти или localStorage. */
export function getAccessToken(): string | null {
  if (cachedToken === undefined) {
    cachedToken = readTokenFromStorage()
  }
  return cachedToken
}

/** Объединяет параллельные чтения одного ресурса в пределах текущей сессии. */
export function createSharedRead<T>() {
  const pending = new Map<string, { token: string | null; promise: Promise<T> }>()
  const read = async (path: string, signal?: AbortSignal): Promise<T> => {
    signal?.throwIfAborted()
    const token = getAccessToken()
    let active = pending.get(path)
    if (!active || active.token !== token) {
      const request = apiRequest<T>(path).finally(() => {
        if (pending.get(path)?.promise === request) pending.delete(path)
      })
      active = { token, promise: request }
      pending.set(path, active)
    }
    const data = await active.promise
    signal?.throwIfAborted()
    if (getAccessToken() !== token) throw new DOMException('Сессия изменилась', 'AbortError')
    return data
  }
  return Object.assign(read, { invalidate: (path: string) => pending.delete(path) })
}

/** Сохраняет JWT-токен в кэш памяти и localStorage. */
export function setAccessToken(token: string | null): void {
  const normalized = token && token.trim() ? token : null
  cachedToken = normalized
  writeTokenToStorage(normalized)
}

/** Очищает JWT-токен в кэше памяти и localStorage. */
export function clearAccessToken(): void {
  setAccessToken(null)
}

/** Регистрирует обработчик истечения или невалидности авторизованной сессии. */
export function setUnauthorizedHandler(handler: ((failedToken: string | null) => void) | null): void {
  unauthorizedHandler = handler
}

/** Типизированная ошибка REST API с кодом контракта, деталями и Retry-After. */
export class ApiError extends Error {
  readonly status: number
  readonly code: ErrorCode | (string & {})
  readonly details?: JsonObject | null
  readonly retryAfterSeconds: number | null

  constructor(
    status: number,
    code: ErrorCode | (string & {}),
    message: string,
    details?: JsonObject | null,
    retryAfterSeconds: number | null = null,
  ) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.code = code
    this.details = details
    this.retryAfterSeconds = retryAfterSeconds
  }
}

/** Разбирает заголовок Retry-After (секунды или HTTP-дата) и ограничивает диапазон 1..120 с. */
export function parseRetryAfter(header: string | null): number | null {
  if (!header) return null
  const trimmed = header.trim()
  if (!trimmed) return null

  if (/^\d+$/.test(trimmed)) {
    const seconds = Number.parseInt(trimmed, 10)
    if (!Number.isFinite(seconds) || seconds <= 0) return null
    return Math.min(120, Math.max(1, seconds))
  }

  const parsedMs = Date.parse(trimmed)
  if (!Number.isFinite(parsedMs)) return null
  const deltaSeconds = Math.ceil((parsedMs - Date.now()) / 1000)
  if (deltaSeconds <= 0) return null
  return Math.min(120, Math.max(1, deltaSeconds))
}

/** Извлекает человекочитаемое сообщение из ApiError или возвращает fallback. */
export function errorMessage(error: unknown, fallback: string): string {
  return error instanceof ApiError ? error.message : fallback
}

function stringifyLikePython(value: unknown): string {
  if (value === null || typeof value !== 'object') return JSON.stringify(value) ?? 'null'
  if (Array.isArray(value)) return `[${value.map(stringifyLikePython).join(', ')}]`
  const entries = Object.entries(value as Record<string, unknown>).filter(([, v]) => v !== undefined)
  return `{${entries.map(([k, v]) => `${JSON.stringify(k)}: ${stringifyLikePython(v)}`).join(', ')}}`
}

/** Возвращает размер UTF-8 JSON с пробелами ", " и ": " как у Python json.dumps(..., ensure_ascii=False). */
export function pythonJsonByteLength(value: unknown): number {
  return new TextEncoder().encode(stringifyLikePython(value)).length
}

export interface ApiRequestOptions {
  method?: string
  body?: unknown
  signal?: AbortSignal
  timeoutMs?: number
  auth?: boolean
  extraHeaders?: Record<string, string>
}

export interface SseEventFrame {
  event: string
  data: unknown
  rawData: string
}

export interface ApiStreamSseOptions extends ApiRequestOptions {
  onEvent?: (frame: SseEventFrame) => void
}

function isErrorResponseShape(value: unknown): value is ErrorResponse {
  if (!value || typeof value !== 'object') return false
  const errorObj = (value as Record<string, unknown>).error
  if (!errorObj || typeof errorObj !== 'object') return false
  const rec = errorObj as Record<string, unknown>
  return typeof rec.code === 'string' && typeof rec.message === 'string'
}

function isFormDataBody(body: unknown): body is FormData {
  return typeof FormData !== 'undefined' && body instanceof FormData
}

function buildAbortError(signal?: AbortSignal): Error {
  return signal?.reason instanceof Error
    ? signal.reason
    : new DOMException('Запрос отменён', 'AbortError')
}

interface RequestContext {
  url: string
  method: string
  useAuth: boolean
  sentToken: string | null
  headers: Record<string, string>
  body: BodyInit | undefined
  controller: AbortController
  isTimedOut: () => boolean
  isCallerAborted: () => boolean
  cleanup: () => void
}

function prepareRequestContext(
  path: string,
  accept: string,
  options?: ApiRequestOptions,
): RequestContext {
  const url = `${API_BASE}${path.startsWith('/') ? path : `/${path}`}`
  const method = options?.method ?? 'GET'
  const useAuth = options?.auth !== false
  const timeoutMs = options?.timeoutMs ?? API_TIMEOUT_MS
  const callerSignal = options?.signal

  if (callerSignal?.aborted) {
    throw buildAbortError(callerSignal)
  }

  const controller = new AbortController()
  let timedOut = false
  let callerAborted = false

  const onCallerAbort = () => {
    callerAborted = true
    controller.abort(callerSignal?.reason)
  }
  callerSignal?.addEventListener('abort', onCallerAbort, { once: true })

  const timeoutId = setTimeout(() => {
    if (!callerAborted) {
      timedOut = true
      controller.abort()
    }
  }, timeoutMs)

  // Применяем extraHeaders с защитой служебных заголовков независимо от регистра.
  const headers: Record<string, string> = {}
  if (options?.extraHeaders) {
    for (const [key, value] of Object.entries(options.extraHeaders)) {
      if (value === undefined) continue
      const lower = key.toLowerCase()
      if (lower === 'accept') continue
      if (lower === 'authorization' && useAuth) continue
      if (lower === 'content-type' && options.body !== undefined) continue
      headers[key] = value
    }
  }
  headers.Accept = accept

  const sentToken = useAuth ? getAccessToken() : null
  if (sentToken) {
    headers.Authorization = `Bearer ${sentToken}`
  }

  let body: BodyInit | undefined
  if (options?.body !== undefined) {
    if (isFormDataBody(options.body)) {
      body = options.body
    } else {
      headers['Content-Type'] = 'application/json'
      body = JSON.stringify(options.body)
    }
  }

  return {
    url,
    method,
    useAuth,
    sentToken,
    headers,
    body,
    controller,
    isTimedOut: () => timedOut,
    isCallerAborted: () => callerAborted,
    cleanup: () => {
      clearTimeout(timeoutId)
      callerSignal?.removeEventListener('abort', onCallerAbort)
    },
  }
}

function handleFetchError(error: unknown, ctx: RequestContext): never {
  if (ctx.isTimedOut()) {
    throw new ApiError(0, 'LLM_TIMEOUT', 'Превышено время ожидания ответа от сервера.')
  }
  if (ctx.isCallerAborted() || (error instanceof DOMException && error.name === 'AbortError')) {
    throw error
  }
  throw new ApiError(0, 'NETWORK_ERROR', 'Не удалось подключиться к серверу. Проверьте соединение.')
}

function buildHttpApiError(response: Response, rawText: string, ctx: RequestContext): ApiError {
  let code: ErrorCode | (string & {}) = response.status === 401 ? 'AUTH_TOKEN_EXPIRED' : 'INTERNAL_ERROR'
  let message = `Ошибка сервера (${response.status}).`
  let details: JsonObject | null | undefined

  if (rawText.trim()) {
    try {
      const parsed: unknown = JSON.parse(rawText)
      if (isErrorResponseShape(parsed)) {
        code = parsed.error.code
        message = parsed.error.message
        details = parsed.error.details ?? null
      }
    } catch {
      // Игнорируем не-JSON тело ошибки и используем сообщение по умолчанию.
    }
  }

  const retryAfterSeconds = parseRetryAfter(response.headers.get('Retry-After'))

  if (response.status === 401 && ctx.useAuth) {
    if (getAccessToken() === ctx.sentToken) {
      clearAccessToken()
    }
    unauthorizedHandler?.(ctx.sentToken)
  }

  if (ctx.useAuth && typeof window!=='undefined' && code==='MAINTENANCE_MODE') {
    window.dispatchEvent(new CustomEvent('gm-service-warning',{detail:{code,message}}))
  }
  return new ApiError(response.status, code, message, details, retryAfterSeconds)
}

/** Извлекает имя файла из заголовка Content-Disposition (UTF-8 filename* или обычный filename). */
export function parseContentDispositionFilename(header: string | null): string | null {
  if (!header) return null
  const utf8Match = /filename\*\s*=\s*UTF-8''([^;]+)/i.exec(header)
  if (utf8Match?.[1]) {
    try {
      const decoded = decodeURIComponent(utf8Match[1].trim().replace(/^"(.*)"$/, '$1'))
      if (decoded) return decoded
    } catch {
      // Если percent-encoding повреждён, переходим к обычному параметру filename.
    }
  }
  const plainMatch = /filename\s*=\s*(?:"([^"]*)"|([^;\s]+))/i.exec(header)
  const raw = (plainMatch?.[1] ?? plainMatch?.[2] ?? '').trim()
  return raw || null
}

function parseSingleSseBlock(block: string): SseEventFrame | null {
  if (!block.trim()) return null
  let event = 'message'
  const dataLines: string[] = []
  for (const line of block.split(/\r?\n/)) {
    if (!line || line.startsWith(':')) continue
    const colonIdx = line.indexOf(':')
    const field = colonIdx === -1 ? line : line.slice(0, colonIdx)
    let value = colonIdx === -1 ? '' : line.slice(colonIdx + 1)
    if (value.startsWith(' ')) value = value.slice(1)
    if (field === 'event') {
      event = value.trim() || 'message'
    } else if (field === 'data') {
      dataLines.push(value)
    }
  }
  if (dataLines.length === 0) return null
  const rawData = dataLines.join('\n')
  let data: unknown = rawData
  try {
    data = JSON.parse(rawData)
  } catch {
    // Оставляем исходную строку, если полезная нагрузка не является JSON.
  }
  return { event, data, rawData }
}

/** Разбирает накопленный буфер SSE-потока на полные фреймы и неполный хвост. */
export function parseSseChunk(buffer: string): { frames: SseEventFrame[]; remainder: string } {
  const parts = buffer.split(/\r?\n\r?\n/)
  const remainder = parts.pop() ?? ''
  const frames: SseEventFrame[] = []
  for (const part of parts) {
    const frame = parseSingleSseBlock(part)
    if (frame) frames.push(frame)
  }
  return { frames, remainder }
}

function sseFrameToApiError(frame: SseEventFrame): ApiError {
  if (frame.data && typeof frame.data === 'object') {
    const rec = frame.data as Record<string, unknown>
    const statusCode = typeof rec.status_code === 'number' ? rec.status_code : 500
    const code = typeof rec.code === 'string' && rec.code ? rec.code : 'INTERNAL_ERROR'
    const message =
      typeof rec.message === 'string' && rec.message
        ? rec.message
        : 'Ошибка при получении потокового ответа.'
    const details =
      rec.details && typeof rec.details === 'object' ? (rec.details as JsonObject) : null
    const seconds = rec.retry_after_seconds
    const delay = code === 'LLM_BUSY' && typeof seconds === 'number' && Number.isInteger(seconds)
      && seconds >= 1 && seconds <= 60 ? seconds : null
    return new ApiError(statusCode, code, message, details, delay)
  }
  const fallbackMessage =
    typeof frame.data === 'string' && frame.data.trim()
      ? frame.data.trim()
      : 'Ошибка при получении потокового ответа.'
  return new ApiError(500, 'INTERNAL_ERROR', fallbackMessage)
}

/** Выполняет HTTP-запрос к /api/v1 с таймаутом, Bearer-токеном и обработкой ErrorResponse. */
export async function apiRequest<T>(path: string, options?: ApiRequestOptions): Promise<T> {
  const ctx = prepareRequestContext(path, 'application/json', options)

  let response: Response
  let rawText = ''
  try {
    response = await fetch(ctx.url, {
      method: ctx.method,
      headers: ctx.headers,
      body: ctx.body,
      signal: ctx.controller.signal,
    })
    rawText = await response.text()
  } catch (error) {
    handleFetchError(error, ctx)
  } finally {
    ctx.cleanup()
  }

  if (response.ok) {
    if (response.status === 204) {
      return undefined as T
    }
    try {
      const payload: unknown = JSON.parse(rawText)
      if (payload !== null && typeof payload === 'object') return payload as T
    } catch {
      // Тело успешного ответа обязано быть JSON-объектом или массивом.
    }
    throw new ApiError(response.status, 'INTERNAL_ERROR', 'Некорректный формат ответа от сервера.')
  }

  throw buildHttpApiError(response, rawText, ctx)
}

/** Загружает бинарный файл с /api/v1 и извлекает имя из Content-Disposition. */
export async function apiDownload(
  path: string,
  options?: ApiRequestOptions,
): Promise<{ blob: Blob; filename: string | null }> {
  const ctx = prepareRequestContext(path, '*/*', options)

  let response: Response
  try {
    response = await fetch(ctx.url, {
      method: ctx.method,
      headers: ctx.headers,
      body: ctx.body,
      signal: ctx.controller.signal,
    })
    if (!response.ok) {
      const rawText = await response.text()
      throw buildHttpApiError(response, rawText, ctx)
    }
    const blob = await response.blob()
    const filename = parseContentDispositionFilename(response.headers.get('Content-Disposition'))
    return { blob, filename }
  } catch (error) {
    if (error instanceof ApiError) throw error
    handleFetchError(error, ctx)
  } finally {
    ctx.cleanup()
  }
}

/** Читает SSE-поток (status/step/delta/done/error) поверх fetch + ReadableStream и возвращает полезную нагрузку done. */
export async function apiStreamSse<TDone>(
  path: string,
  options?: ApiStreamSseOptions,
): Promise<TDone> {
  const ctx = prepareRequestContext(path, 'text/event-stream', options)

  let hasDone = false
  let donePayload: TDone | undefined

  const processFrame = (frame: SseEventFrame): void => {
    if (frame.event === 'error') {
      throw sseFrameToApiError(frame)
    }
    if (frame.event === 'done') {
      hasDone = true
      donePayload = frame.data as TDone
    }
    options?.onEvent?.(frame)
  }

  try {
    const response = await fetch(ctx.url, {
      method: ctx.method,
      headers: ctx.headers,
      body: ctx.body,
      signal: ctx.controller.signal,
    })
    if (!response.ok) {
      const rawText = await response.text()
      throw buildHttpApiError(response, rawText, ctx)
    }
    if (!response.body) {
      throw new ApiError(0, 'STREAM_INCOMPLETE', 'Сервер не вернул поток данных.')
    }

    const reader = response.body.getReader()
    const decoder = new TextDecoder('utf-8')
    let buffer = ''

    try {
      while (true) {
        const { value, done } = await reader.read()
        if (done) break
        buffer += decoder.decode(value, { stream: true })
        const parsed = parseSseChunk(buffer)
        buffer = parsed.remainder
        for (const frame of parsed.frames) {
          processFrame(frame)
        }
      }
      buffer += decoder.decode()
      if (buffer.trim()) {
        const tail = parseSingleSseBlock(buffer)
        if (tail) processFrame(tail)
      }
    } finally {
      reader.releaseLock()
    }
  } catch (error) {
    if (error instanceof ApiError) throw error
    handleFetchError(error, ctx)
  } finally {
    ctx.cleanup()
  }

  if (hasDone) {
    return donePayload as TDone
  }
  throw new ApiError(0, 'STREAM_INCOMPLETE', 'Поток ответа завершился без итогового результата.')
}
