import { apiRequest } from './client'

/** Тип записи долговременной памяти проекта. */
export type MemoryKind = 'decision' | 'constraint' | 'fact' | 'preference' | 'summary'

/** Представление записи долговременной памяти проекта. */
export interface ProjectMemoryOut {
  id: string
  project_id: string
  kind: MemoryKind
  content: string
  source_mode?: string | null
  source_message_id?: string | null
  created_by?: string | null
  created_at: string
  updated_at: string
}

/** Запрос на создание новой записи памяти проекта. */
export interface ProjectMemoryCreate {
  kind: MemoryKind
  content: string
  source_mode?: string | null
  source_message_id?: string | null
}

export const MAX_MEMORY_ENTRIES_PER_PROJECT = 50
export const MAX_MEMORY_CONTENT_CHARS = 1000

export const MEMORY_KIND_LABELS: Record<MemoryKind, string> = {
  decision: 'Решение',
  constraint: 'Ограничение',
  fact: 'Факт',
  preference: 'Предпочтение',
  summary: 'Сводка',
}

/** HTTP-клиент долговременной памяти проекта (project_memory). */
export const memoryApi = {
  /** Загружает записи памяти проекта (сначала свежие). */
  list(projectId: string, signal?: AbortSignal): Promise<ProjectMemoryOut[]> {
    return apiRequest<ProjectMemoryOut[]>(`/projects/${encodeURIComponent(projectId)}/memory`, {
      signal,
    })
  },

  /** Создаёт новую запись памяти проекта. */
  create(projectId: string, payload: ProjectMemoryCreate): Promise<ProjectMemoryOut> {
    return apiRequest<ProjectMemoryOut>(`/projects/${encodeURIComponent(projectId)}/memory`, {
      method: 'POST',
      body: {
        kind: payload.kind,
        content: payload.content.trim(),
        ...(payload.source_mode ? { source_mode: payload.source_mode } : {}),
        ...(payload.source_message_id ? { source_message_id: payload.source_message_id } : {}),
      },
    })
  },

  update(projectId: string, entry: ProjectMemoryOut, kind: MemoryKind, content: string) {
    return apiRequest<ProjectMemoryOut>(`/projects/${encodeURIComponent(projectId)}/memory/${encodeURIComponent(entry.id)}`, {
      method: 'PATCH', body: { kind, content: content.trim(), expected_updated_at: entry.updated_at },
    })
  },

  /** Удаляет запись памяти проекта. */
  remove(projectId: string, memoryId: string): Promise<void> {
    return apiRequest<void>(
      `/projects/${encodeURIComponent(projectId)}/memory/${encodeURIComponent(memoryId)}`,
      { method: 'DELETE' },
    )
  },
}
