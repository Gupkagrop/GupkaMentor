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
  reason?: string
}

export interface DecisionEvent {
  id: string
  memory_id: string
  author_id: string | null
  action: 'created' | 'updated' | 'deleted'
  kind: string
  content: string
  reason: string
  created_at: string
}
export interface MentorMaterial {
  id: string
  code: string
  title: string
  excluded: boolean
}
export interface ChangeImpact {
  module: string
  version: number
  status: string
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
  impact(projectId: string, source: string): Promise<ChangeImpact[]> {
    return apiRequest(`/projects/${encodeURIComponent(projectId)}/memory/impact?source=${encodeURIComponent(source)}`)
  },
  materials(projectId: string): Promise<MentorMaterial[]> {
    return apiRequest(`/projects/${encodeURIComponent(projectId)}/memory/materials`)
  },
  setMaterial(projectId: string, materialId: string, excluded: boolean): Promise<{excluded: boolean}> {
    return apiRequest(`/projects/${encodeURIComponent(projectId)}/memory/materials/${encodeURIComponent(materialId)}`, {
      method: 'PUT', body: { excluded },
    })
  },
  decisions(projectId: string): Promise<DecisionEvent[]> {
    return apiRequest(`/projects/${encodeURIComponent(projectId)}/memory/decisions`)
  },
  context(projectId: string): Promise<Array<{kind: string; content: string; source_mode?: string}>> {
    return apiRequest(`/projects/${encodeURIComponent(projectId)}/memory/context`)
  },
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
        ...(payload.reason ? { reason: payload.reason } : {}),
      },
    })
  },

  update(projectId: string, entry: ProjectMemoryOut, kind: MemoryKind, content: string, reason = '') {
    return apiRequest<ProjectMemoryOut>(`/projects/${encodeURIComponent(projectId)}/memory/${encodeURIComponent(entry.id)}`, {
      method: 'PATCH', body: { kind, content: content.trim(), expected_updated_at: entry.updated_at, reason: reason.trim() },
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
