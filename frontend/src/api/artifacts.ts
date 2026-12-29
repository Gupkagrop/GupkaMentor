import { ApiError, apiRequest, pythonJsonByteLength } from './client'
import { normalizeArtifact, normalizeSmarter } from './normalizers'
import type {
  ActionPlanItem,
  ArtifactDataMap,
  ArtifactModule,
  ArtifactOut,
  ArtifactPutRequest,
  ArtifactVersionInfo,
  CanvasBlockKey,
  CanvasData,
  HypothesisItem,
  HypothesisVerdict,
  IkrData,
  MaterialCreate,
  MaterialImportOut,
  MaterialKind,
  MaterialOut,
  MaterialStatus,
  MaterialUpdate,
  ResearchPlanData,
  SmarterData,
  StoryMapData,
} from './types'

export const MAX_ARTIFACT_JSON_BYTES = 65_536

// --- Lean Canvas ---

export const MAX_CANVAS_ITEMS_PER_BLOCK = 50
export const MAX_CANVAS_ITEM_TEXT = 2000

export const CANVAS_BLOCK_KEYS: readonly CanvasBlockKey[] = [
  'problem',
  'solution',
  'key_metrics',
  'uvp',
  'unfair_advantage',
  'channels',
  'customer_segments',
  'cost_structure',
  'revenue_streams',
] as const

export interface CanvasBlockMeta {
  key: CanvasBlockKey
  title: string
  hint: string
}

export const CANVAS_BLOCK_META: readonly CanvasBlockMeta[] = [
  {
    key: 'problem',
    title: 'Проблема',
    hint: 'Какие 1–3 главные проблемы решает продукт? Какие альтернативы существуют?',
  },
  {
    key: 'solution',
    title: 'Решение',
    hint: 'Какие ключевые функции отвечают на проблемы?',
  },
  {
    key: 'key_metrics',
    title: 'Ключевые метрики',
    hint: 'Какие показатели покажут успех продукта?',
  },
  {
    key: 'uvp',
    title: 'Уникальное ценностное предложение',
    hint: 'Почему продукт отличается и почему на него стоит обратить внимание?',
  },
  {
    key: 'unfair_advantage',
    title: 'Труднокопируемое преимущество',
    hint: 'Что нельзя легко скопировать или купить?',
  },
  {
    key: 'channels',
    title: 'Каналы',
    hint: 'Как вы будете достигать клиентов?',
  },
  {
    key: 'customer_segments',
    title: 'Сегменты клиентов',
    hint: 'Кто целевые пользователи? Кто станет первыми пользователями?',
  },
  {
    key: 'cost_structure',
    title: 'Структура затрат',
    hint: 'Какие основные расходы потребуются для запуска и развития?',
  },
  {
    key: 'revenue_streams',
    title: 'Источники доходов',
    hint: 'За что и как клиенты будут платить?',
  },
] as const

/** Создаёт пустую структуру Lean Canvas из 9 блоков. */
export function createEmptyCanvas(): CanvasData {
  return {
    problem: [],
    solution: [],
    key_metrics: [],
    uvp: [],
    unfair_advantage: [],
    channels: [],
    customer_segments: [],
    cost_structure: [],
    revenue_streams: [],
  }
}

// --- Базовые HTTP-функции артефактов ---

export type NormalizedArtifactOut<M extends ArtifactModule = ArtifactModule> =
  Omit<ArtifactOut<M>, 'data'> & { data: ArtifactDataMap[M] }

/** Загружает артефакт модуля и нормализует пустой ответ version: 0 без побочных PUT. */
export async function getArtifact<M extends ArtifactModule>(
  projectId: string,
  module: M,
  signal?: AbortSignal,
): Promise<NormalizedArtifactOut<M>> {
  const raw = await apiRequest<ArtifactOut<M>>(`/projects/${projectId}/artifacts/${module}`, {
    signal,
  })
  return normalizeArtifact(raw)
}

export async function getProjectArtifacts(projectId: string, signal?: AbortSignal) {
  const raw = await apiRequest<{ [M in ArtifactModule]: ArtifactOut<M> }>(
    `/projects/${encodeURIComponent(projectId)}/artifacts`, { signal },
  )
  return {
    ikr: normalizeArtifact(raw.ikr),
    researchPlan: normalizeArtifact(raw.research_plan),
    researchAnalysis: normalizeArtifact(raw.research_analysis),
    smarter: normalizeArtifact(raw.smarter),
    canvas: normalizeArtifact(raw.canvas),
    storyMap: normalizeArtifact(raw.story_map),
  }
}

/** Сохраняет артефакт модуля с оптимистичной блокировкой по версии и контролем размера 64 КБ. */
export async function putArtifact<M extends ArtifactModule>(
  projectId: string,
  module: M,
  payload: ArtifactPutRequest<M>,
): Promise<NormalizedArtifactOut<M>> {
  if (pythonJsonByteLength(payload.data) > MAX_ARTIFACT_JSON_BYTES) {
    throw new ApiError(422, 'VALIDATION_ERROR', 'Размер данных артефакта превышает допустимый лимит 64 КБ.')
  }
  const raw = await apiRequest<ArtifactOut<M>>(`/projects/${projectId}/artifacts/${module}`, {
    method: 'PUT',
    body: payload,
  })
  return normalizeArtifact(raw)
}

/** Загружает историю версий и подтверждённого вклада для модуля артефакта. */
export function listArtifactVersions(
  projectId: string,
  module: ArtifactModule,
  options?: { before?: number; signal?: AbortSignal },
): Promise<ArtifactVersionInfo[]> {
  const basePath = `/projects/${encodeURIComponent(projectId)}/artifacts/${module}/versions`
  const query = options?.before ? `?before=${options.before}` : ''
  return apiRequest<ArtifactVersionInfo[]>(`${basePath}${query}`, { signal: options?.signal })
}

export function listProjectVersions(projectId: string, signal: AbortSignal, before?: string) {
  const query = before ? `?before=${encodeURIComponent(before)}` : ''
  return apiRequest<{
    items: (Pick<ArtifactVersionInfo, 'version' | 'created_at' | 'author_name' | 'summary'> & { module: ArtifactModule })[]
    next_cursor: string | null
  }>(`/projects/${encodeURIComponent(projectId)}/artifact-history${query}`, { signal })
}

// --- ИКР ---

export type FunnelLevel = { id: string; text: string; order?: number }

export type Ikr = {
  levels: [string, string, string]
  funnel: FunnelLevel[]
}

/** Преобразует серверный IkrData во view-модель редактора ИКР. */
export function ikrView(data: IkrData): Ikr {
  return {
    levels: [data.level_1_self_service, data.level_2_no_system, data.level_3_no_need],
    funnel: data.funnel_levels.map((row, index) => ({
      id: `level-${index}`,
      text: row.text,
      order: row.order,
    })),
  }
}

/** Преобразует view-модель ИКР в серверный DTO IkrData. */
export function ikrDocument(value: Ikr): IkrData {
  return {
    level_1_self_service: value.levels[0],
    level_2_no_system: value.levels[1],
    level_3_no_need: value.levels[2],
    funnel_levels: value.funnel.map((row, index) => ({
      order: row.order ?? index + 1,
      text: row.text,
    })),
  }
}

export const ikrApi = {
  get(projectId: string, signal?: AbortSignal) {
    return getArtifact(projectId, 'ikr', signal)
  },
  save(projectId: string, payload: ArtifactPutRequest<'ikr'>) {
    return putArtifact(projectId, 'ikr', payload)
  },
}

// --- План исследования ---

export type ResearchItem = { id: string; text: string }
export type Hypothesis = ResearchItem & {
  method: string
  criterion: string
  status?: HypothesisItem['status']
}
export type ResearchTask = ResearchItem & {
  deadline: string
  owner: string
  method?: ActionPlanItem['method']
  status?: ActionPlanItem['status']
}
export type ResearchPlan = {
  goals: ResearchItem[]
  questions: ResearchItem[]
  hypotheses: Hypothesis[]
  audience: ResearchPlanData['target_audience']
  methods?: ResearchPlanData['methods']
  tasks: ResearchTask[]
  outcomes: string
  expanded: string | null
}

export const researchMethods = ['Опрос', 'Интервью', 'Наблюдение', 'Анализ данных', 'Эксперимент']

/** Преобразует серверный ResearchPlanData во view-модель редактора. */
export function researchView(data: ResearchPlanData): ResearchPlan {
  return {
    goals: data.goals.map((itemText, index) => ({ id: `goal-${index}`, text: itemText })),
    questions: data.research_questions.map((itemText, index) => ({ id: `question-${index}`, text: itemText })),
    hypotheses: data.hypotheses.map((row, index) => ({
      id: `hypothesis-${index + 1}`,
      text: row.statement,
      method: row.verification_method,
      criterion: row.success_criterion,
      status: row.status,
    })),
    audience: data.target_audience,
    tasks: data.action_plan.map((row, index) => ({
      ...row,
      id: `task-${index}`,
      text: row.action,
    })),
    outcomes: data.expected_results,
    methods: data.methods,
    expanded: null,
  }
}

/** Преобразует view-модель плана исследования в серверный DTO ResearchPlanData. */
export function researchDocument(plan: ResearchPlan): ResearchPlanData {
  return {
    goals: plan.goals.map(row => row.text),
    research_questions: plan.questions.map(row => row.text),
    hypotheses: plan.hypotheses.map(row => ({
      statement: row.text,
      verification_method: row.method,
      success_criterion: row.criterion,
      status: row.status,
    })),
    target_audience: plan.audience,
    action_plan: plan.tasks.map(row => ({
      action: row.text,
      deadline: row.deadline,
      owner: row.owner,
      method: row.method,
      status: row.status,
    })),
    expected_results: plan.outcomes,
    methods: plan.methods,
  }
}

function validateResearchPlan(data: ResearchPlanData): void {
  if (data.goals.length > 50 || data.goals.some(item => item.length > 500)) {
    throw new ApiError(422, 'VALIDATION_ERROR', 'Допустимо до 50 целей длиной не более 500 символов.')
  }
  if (data.research_questions.length > 50 || data.research_questions.some(item => item.length > 500)) {
    throw new ApiError(422, 'VALIDATION_ERROR', 'Допустимо до 50 вопросов длиной не более 500 символов.')
  }
  if (
    data.hypotheses.length > 50 ||
    data.hypotheses.some(
      item =>
        item.statement.length > 1000 ||
        item.verification_method.length > 1000 ||
        item.success_criterion.length > 1000,
    )
  ) {
    throw new ApiError(422, 'VALIDATION_ERROR', 'Допустимо до 50 гипотез, поля не длиннее 1000 символов.')
  }
  if (typeof data.target_audience === 'string' && data.target_audience.length > 4000) {
    throw new ApiError(422, 'VALIDATION_ERROR', 'Описание целевой аудитории не должно превышать 4000 символов.')
  }
  if (
    data.action_plan.length > 50 ||
    data.action_plan.some(
      item =>
        item.action.length > 1000 ||
        item.deadline.length > 200 ||
        item.owner.length > 200 ||
        (typeof item.method === 'string' && item.method.length > 200),
    )
  ) {
    throw new ApiError(
      422,
      'VALIDATION_ERROR',
      'Допустимо до 50 шагов плана, действие до 1000 символов, срок/ответственный/метод до 200.',
    )
  }
  if (Array.isArray(data.methods) && (data.methods.length > 50 || data.methods.some(item => item.length > 500))) {
    throw new ApiError(422, 'VALIDATION_ERROR', 'Допустимо до 50 методов исследования длиной не более 500 символов.')
  }
  if (data.expected_results.length > 4000) {
    throw new ApiError(422, 'VALIDATION_ERROR', 'Ожидаемые результаты не должны превышать 4000 символов.')
  }
}

export const researchApi = {
  get(projectId: string, signal?: AbortSignal) {
    return getArtifact(projectId, 'research_plan', signal)
  },
  save(projectId: string, payload: ArtifactPutRequest<'research_plan'>) {
    validateResearchPlan(payload.data)
    return putArtifact(projectId, 'research_plan', payload)
  },
}

// --- SMARTER ---

export const smarterCriteria = [
  { id: 'specific', letter: 'S', name: 'Specific', label: 'Конкретность', prompt: 'Какого конкретного результата нужно достичь?' },
  { id: 'measurable', letter: 'M', name: 'Measurable', label: 'Измеримость', prompt: 'По каким показателям оценивать результат?' },
  { id: 'achievable', letter: 'A', name: 'Achievable', label: 'Достижимость', prompt: 'Какие ресурсы и возможности позволят достичь цели?' },
  { id: 'relevant', letter: 'R', name: 'Relevant', label: 'Значимость', prompt: 'Почему эта цель важна для пользователей?' },
  { id: 'time_bound', letter: 'T', name: 'Time-bound', label: 'Ограниченность во времени', prompt: 'К какому сроку необходимо достичь цели?' },
  { id: 'evaluate', letter: 'E', name: 'Evaluate', label: 'Оценка', prompt: 'Как будет оцениваться достижение цели?' },
  { id: 'reevaluate', letter: 'R', name: 'Re-evaluate', label: 'Пересмотр', prompt: 'Когда и как будет корректироваться цель?' },
] as const

export type CriterionId = (typeof smarterCriteria)[number]['id']
export type SmarterDraft = {
  criteria: SmarterData
  expanded: CriterionId | null
}

export const smarterApi = {
  get(projectId: string, signal?: AbortSignal) {
    return getArtifact(projectId, 'smarter', signal)
  },
  save(projectId: string, payload: ArtifactPutRequest<'smarter'>) {
    // Гарантируем отправку канонического поля time_bound без legacy-ключа timeBound.
    const cleanData = normalizeSmarter(payload.data as unknown as Record<string, unknown>)
    return putArtifact(projectId, 'smarter', {
      expected_version: payload.expected_version,
      data: cleanData,
    })
  },
}

// --- Canvas ---

export const canvasApi = {
  get(projectId: string, signal?: AbortSignal) {
    return getArtifact(projectId, 'canvas', signal)
  },
  save(projectId: string, payload: ArtifactPutRequest<'canvas'>) {
    return putArtifact(projectId, 'canvas', payload)
  },
}

// --- User Story Map ---

export const MAX_STORY_MAP_NODES = 500

/** Подсчитывает общее число узлов дерева USM (роли + цели + задачи). */
export function countStoryMapNodes(data: StoryMapData): number {
  let total = data.roles.length
  for (const role of data.roles) {
    total += role.goals.length
    for (const goal of role.goals) {
      total += goal.tasks.length
    }
  }
  return total
}

/** Проверяет, что добавление delta узлов не превысит лимит в 500 узлов. */
export function canAddStoryMapNodes(data: StoryMapData, delta = 1): boolean {
  return delta >= 0 && countStoryMapNodes(data) + delta <= MAX_STORY_MAP_NODES
}

export const storyMapApi = {
  get(projectId: string, signal?: AbortSignal) {
    return getArtifact(projectId, 'story_map', signal)
  },
  save(projectId: string, payload: ArtifactPutRequest<'story_map'>) {
    return putArtifact(projectId, 'story_map', payload)
  },
}

// --- Синтез исследований и материалы ---

export const MAX_ANALYSIS_ITEMS = 50
export const MAX_MATERIAL_CONTENT = 100_000

export const MATERIAL_KIND_LABELS: Record<MaterialKind, string> = {
  note: 'Заметка',
  interview: 'Интервью',
  survey: 'Опрос',
}

export const MATERIAL_STATUS_LABELS: Record<MaterialStatus, string> = {
  planned: 'Запланировано',
  conducted: 'Проведено',
}

export const HYPOTHESIS_VERDICT_LABELS: Record<HypothesisVerdict, string> = {
  confirmed: 'Подтверждена',
  refuted: 'Опровергнута',
  inconclusive: 'Неоднозначно',
  unverified: 'Не проверена',
}

export const researchAnalysisApi = {
  get(projectId: string, signal?: AbortSignal) {
    return getArtifact(projectId, 'research_analysis', signal)
  },
  save(projectId: string, payload: ArtifactPutRequest<'research_analysis'>) {
    return putArtifact(projectId, 'research_analysis', payload)
  },
}

export interface MaterialsListOptions {
  limit?: number
  offset?: number
  signal?: AbortSignal
}

export const MAX_IMPORT_FILE_BYTES = 1_572_864
export const ALLOWED_IMPORT_EXTENSIONS = ['.md', '.txt', '.pdf', '.docx'] as const

export interface MaterialImportOptions {
  title?: string
  kind?: MaterialKind
  status?: MaterialStatus
  planActionRef?: string | null
  redactPii?: boolean
  signal?: AbortSignal
}

function hasAllowedImportExtension(filename: string): boolean {
  const lower = filename.trim().toLowerCase()
  return ALLOWED_IMPORT_EXTENSIONS.some(ext => lower.endsWith(ext))
}

/** HTTP-клиент материалов исследования (заметки, интервью, опросы). */
export const materialsApi = {
  /** Возвращает список материалов проекта. */
  list(projectId: string, options?: MaterialsListOptions): Promise<MaterialOut[]> {
    const params = new URLSearchParams()
    if (typeof options?.limit === 'number') params.set('limit', String(options.limit))
    if (typeof options?.offset === 'number') params.set('offset', String(options.offset))
    const qs = params.toString()
    return apiRequest<MaterialOut[]>(
      qs ? `/projects/${projectId}/materials?${qs}` : `/projects/${projectId}/materials`,
      { signal: options?.signal },
    )
  },

  /** Импортирует материал из файла (.md/.txt/.pdf/.docx) с клиентской проверкой размера и опцией PII. */
  importFile(
    projectId: string,
    file: File,
    options?: MaterialImportOptions,
  ): Promise<MaterialImportOut> {
    if (!hasAllowedImportExtension(file.name)) {
      return Promise.reject(
        new ApiError(415, 'UNSUPPORTED_MEDIA_TYPE', 'Поддерживаются только файлы .md, .txt, .pdf и .docx.'),
      )
    }
    if (file.size > MAX_IMPORT_FILE_BYTES) {
      return Promise.reject(
        new ApiError(413, 'PAYLOAD_TOO_LARGE', 'Размер файла превышает допустимый лимит 1,5 МБ.'),
      )
    }
    const form = new FormData()
    form.append('file', file)
    if (options?.title?.trim()) form.append('title', options.title.trim())
    form.append('kind', options?.kind ?? 'note')
    form.append('status', options?.status ?? 'conducted')
    if (options?.planActionRef?.trim()) form.append('plan_action_ref', options.planActionRef.trim())
    form.append('redact_pii', String(options?.redactPii ?? true))
    return apiRequest<MaterialImportOut>(`/projects/${projectId}/materials/import`, {
      method: 'POST',
      body: form,
      signal: options?.signal,
    })
  },

  /** Создаёт новый материал исследования. */
  createMaterial(projectId: string, payload: MaterialCreate): Promise<MaterialOut> {
    const body: MaterialCreate = {
      title: payload.title.trim(),
      ...(payload.kind !== undefined ? { kind: payload.kind } : {}),
      ...(payload.status !== undefined ? { status: payload.status } : {}),
      ...(payload.content !== undefined ? { content: payload.content } : {}),
      ...(payload.conducted_at !== undefined ? { conducted_at: payload.conducted_at } : {}),
      ...(payload.plan_action_ref !== undefined ? { plan_action_ref: payload.plan_action_ref } : {}),
    }
    return apiRequest<MaterialOut>(`/projects/${projectId}/materials`, {
      method: 'POST',
      body,
    })
  },

  /** Частично обновляет существующий материал исследования (без null на обязательных полях). */
  updateMaterial(
    projectId: string,
    materialId: string,
    patch: MaterialUpdate,
  ): Promise<MaterialOut> {
    const body: MaterialUpdate = {}
    if (patch.expected_updated_at !== undefined) body.expected_updated_at = patch.expected_updated_at
    if (patch.title !== undefined && patch.title !== null) body.title = patch.title.trim()
    if (patch.kind !== undefined && patch.kind !== null) body.kind = patch.kind
    if (patch.status !== undefined && patch.status !== null) body.status = patch.status
    if (patch.content !== undefined && patch.content !== null) body.content = patch.content
    if (patch.conducted_at !== undefined) body.conducted_at = patch.conducted_at
    if (patch.plan_action_ref !== undefined) body.plan_action_ref = patch.plan_action_ref
    return apiRequest<MaterialOut>(`/projects/${projectId}/materials/${materialId}`, {
      method: 'PATCH',
      body,
    })
  },
}
