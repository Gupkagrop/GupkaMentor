import { ApiError, apiRequest, apiStreamSse, type SseEventFrame } from './client'
import { ALLOWED_IMPORT_EXTENSIONS, MAX_IMPORT_FILE_BYTES } from './artifacts'
import { getLlmRequestHeaders } from './llmSession'
import type { ImportSourceFormat } from './types'

const CHAT_LLM_TIMEOUT_MS = 95_000

export type ChatMessageRole = 'user' | 'assistant'

export interface ChatAttachmentMeta {
  filename: string
  source_format: ImportSourceFormat
  extracted_chars: number
  truncated: boolean
  pii_redacted: boolean
}

export interface ChatAttachmentInput {
  filename: string
  source_format: ImportSourceFormat
  content: string
  truncated: boolean
  pii_redacted: boolean
}

export interface ChatExtractOut {
  filename: string
  source_format: ImportSourceFormat
  content: string
  extracted_chars: number
  truncated: boolean
  pii_detected: boolean
  pii_redacted: boolean
}

export interface ChatMessageOut {
  my_rating?: 'up'|'down'|null
  id: string
  thread_id: string
  role: ChatMessageRole
  content: string
  attachments_meta: ChatAttachmentMeta[]
  model_id: string | null
  client_message_id: string | null
  created_at: string
}

export interface ChatThreadOut {
  id: string
  title: string
  linked_project_id: string | null
  linked_project_title: string | null
  project_access_lost: boolean
  system_prompt: string
  message_count: number
  last_activity_at: string
  created_at: string
  updated_at: string
}

export interface ChatThreadDetailOut {
  thread: ChatThreadOut
  messages: ChatMessageOut[]
}

export interface ChatThreadCreate {
  title?: string | null
  linked_project_id?: string | null
  system_prompt?: string
}

export interface ChatThreadUpdate {
  title?: string
  linked_project_id?: string | null
  system_prompt?: string
}

export interface ChatSendRequest {
  content: string
  client_message_id?: string
  attachments?: ChatAttachmentInput[]
}

export interface ChatFirstMessageRequest extends ChatSendRequest {
  title?: string | null
  linked_project_id?: string | null
  system_prompt?: string
}

export interface ChatSendResponse {
  thread: ChatThreadOut
  user_message: ChatMessageOut
  assistant_message: ChatMessageOut
  project_access_lost: boolean
}

export const CHAT_STATUS_LABELS: Record<string, string> = {
  thinking: 'Думаю над ответом…',
  synthesizing: 'Формирую ответ…',
}

export const MAX_CHAT_ATTACHMENTS = 3

function getExtension(filename: string): string {
  const dot = filename.lastIndexOf('.')
  if (dot <= 0) return ''
  return filename.slice(dot).toLowerCase()
}

function isAllowedExtension(ext: string): boolean {
  return (ALLOWED_IMPORT_EXTENSIONS as readonly string[]).includes(ext)
}

function handleStreamFrame(frame: SseEventFrame, options?: ChatTurnOptions): void {
  if (frame.event === 'delta' && frame.data && typeof frame.data === 'object' && 'text' in frame.data) {
    if (typeof frame.data.text === 'string') options?.onDelta?.(frame.data.text)
  }
  if (frame.event === 'status' && frame.data && typeof frame.data === 'object' && 'status' in frame.data) {
    const value = (frame.data as { status?: unknown }).status
    if (typeof value === 'string') options?.onStatus?.(value)
  }
}

function shouldFallbackToJson(error: unknown): boolean {
  if (!(error instanceof ApiError)) return false
  return error.status === 0 || error.status === 404 || error.status === 405 || error.status === 501
}

export interface ChatTurnOptions {
  onDelta?: (text: string) => void
  signal?: AbortSignal
  onStatus?: (status: string) => void
}

export const chatApi = {
  listThreads(options?: { limit?: number; offset?: number; signal?: AbortSignal }): Promise<ChatThreadOut[]> {
    const params = new URLSearchParams()
    if (options?.limit !== undefined) params.set('limit', String(options.limit))
    if (options?.offset !== undefined) params.set('offset', String(options.offset))
    const query = params.toString()
    return apiRequest<ChatThreadOut[]>(`/chat/threads${query ? `?${query}` : ''}`, {
      signal: options?.signal,
    })
  },

  listBranches(threadId: string, signal?: AbortSignal): Promise<Array<{ id: string; title: string }>> {
    return apiRequest(`/chat/threads/${encodeURIComponent(threadId)}/branches`, { signal })
  },

  createBranch(threadId: string, messageId: string): Promise<ChatThreadOut> {
    return apiRequest(`/chat/threads/${encodeURIComponent(threadId)}/branches/${encodeURIComponent(messageId)}`, { method: 'POST' })
  },

  createThread(payload: ChatThreadCreate, signal?: AbortSignal): Promise<ChatThreadOut> {
    return apiRequest<ChatThreadOut>('/chat/threads', {
      method: 'POST',
      body: payload,
      signal,
    })
  },

  getThread(threadId: string, signal?: AbortSignal, page?: { limit?: number; before?: string; q?: string; ids?: string[] }): Promise<ChatThreadDetailOut> {
    const params = new URLSearchParams()
    if (page?.limit) params.set('limit', String(page.limit))
    if (page?.before) params.set('before', page.before)
    if (page?.q) params.set('q', page.q)
    for (const id of page?.ids ?? []) params.append('ids', id)
    const query = params.toString()
    return apiRequest<ChatThreadDetailOut>(`/chat/threads/${encodeURIComponent(threadId)}${query ? `?${query}` : ''}`, {
      signal,
    })
  },

  updateThread(threadId: string, payload: ChatThreadUpdate, signal?: AbortSignal): Promise<ChatThreadOut> {
    return apiRequest<ChatThreadOut>(`/chat/threads/${encodeURIComponent(threadId)}`, {
      method: 'PATCH',
      body: payload,
      signal,
    })
  },

  deleteThread(threadId: string, signal?: AbortSignal): Promise<void> {
    return apiRequest<void>(`/chat/threads/${encodeURIComponent(threadId)}`, {
      method: 'DELETE',
      signal,
    })
  },

  extractFile(file: File, signal?: AbortSignal): Promise<ChatExtractOut> {
    const ext = getExtension(file.name)
    if (!isAllowedExtension(ext)) {
      return Promise.reject(
        new ApiError(
          415,
          'UNSUPPORTED_FILE_FORMAT',
          'Поддерживаются только файлы .md, .txt, .pdf и .docx.',
        ),
      )
    }
    if (file.size > MAX_IMPORT_FILE_BYTES) {
      return Promise.reject(
        new ApiError(413, 'PAYLOAD_TOO_LARGE', 'Размер файла превышает 1,5 МБ.'),
      )
    }
    const formData = new FormData()
    formData.append('file', file)
    return apiRequest<ChatExtractOut>('/chat/extract', {
      method: 'POST',
      body: formData,
      signal,
      timeoutMs: 30_000,
    })
  },

  sendMessage(threadId: string, payload: ChatSendRequest, signal?: AbortSignal): Promise<ChatSendResponse> {
    return apiRequest<ChatSendResponse>(
      `/chat/threads/${encodeURIComponent(threadId)}/messages`,
      {
        method: 'POST',
        body: payload,
        signal,
        timeoutMs: CHAT_LLM_TIMEOUT_MS,
        extraHeaders: getLlmRequestHeaders(),
      },
    )
  },

  streamMessage(
    threadId: string,
    payload: ChatSendRequest,
    options?: ChatTurnOptions,
  ): Promise<ChatSendResponse> {
    return apiStreamSse<ChatSendResponse>(
      `/chat/threads/${encodeURIComponent(threadId)}/messages/stream`,
      {
        method: 'POST',
        body: payload,
        signal: options?.signal,
        timeoutMs: CHAT_LLM_TIMEOUT_MS,
        extraHeaders: getLlmRequestHeaders(),
        onEvent: frame => handleStreamFrame(frame, options),
      },
    )
  },

  sendFirstMessage(payload: ChatFirstMessageRequest, signal?: AbortSignal): Promise<ChatSendResponse> {
    return apiRequest<ChatSendResponse>('/chat/threads/first-message', {
      method: 'POST',
      body: payload,
      signal,
      timeoutMs: CHAT_LLM_TIMEOUT_MS,
      extraHeaders: getLlmRequestHeaders(),
    })
  },

  streamFirstMessage(
    payload: ChatFirstMessageRequest,
    options?: ChatTurnOptions,
  ): Promise<ChatSendResponse> {
    return apiStreamSse<ChatSendResponse>('/chat/threads/first-message/stream', {
      method: 'POST',
      body: payload,
      signal: options?.signal,
      timeoutMs: CHAT_LLM_TIMEOUT_MS,
      extraHeaders: getLlmRequestHeaders(),
      onEvent: frame => handleStreamFrame(frame, options),
    })
  },

  /** Отправляет ход через SSE с автоматическим откатом на JSON POST при недоступном стриме. */
  async sendTurnWithFallback(
    params:
      | { threadId: string; payload: ChatSendRequest; options?: ChatTurnOptions }
      | { threadId: null; payload: ChatFirstMessageRequest; options?: ChatTurnOptions },
  ): Promise<ChatSendResponse> {
    let sawEvent = false
    const wrappedOptions: ChatTurnOptions = {
      signal: params.options?.signal,
      onDelta: text => {
        sawEvent = true
        params.options?.onDelta?.(text)
      },
      onStatus: status => {
        sawEvent = true
        params.options?.onStatus?.(status)
      },
    }
    try {
      return params.threadId === null
        ? await this.streamFirstMessage(params.payload, wrappedOptions)
        : await this.streamMessage(params.threadId, params.payload, wrappedOptions)
    } catch (error) {
      if (params.options?.signal?.aborted || sawEvent || !shouldFallbackToJson(error)) {
        throw error
      }
      return params.threadId === null
        ? this.sendFirstMessage(params.payload, params.options?.signal)
        : this.sendMessage(params.threadId, params.payload, params.options?.signal)
    }
  },
}
