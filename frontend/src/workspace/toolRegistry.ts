import type { TrainerMode } from '../api/types'
import { isTheoryTab, type StageId, type ToolId } from './panels'
import type { ResearchSubtab } from './Research'
import type { SprintsSubtab } from './Sprints'

/** Группы инструментов внутри рабочего пространства проекта. */
export type WorkspaceToolGroup =
  | 'overview'
  | 'research'
  | 'design'
  | 'delivery'
  | 'integrations'
  | 'support'

/** Контекст разрешения режима ИИ-тренера для инструментов с подвкладками. */
export interface TrainerModeContext {
  researchTab: ResearchSubtab
  sprintsTab: SprintsSubtab
}

/** Декларативный дескриптор инструмента рабочего пространства проекта. */
export interface WorkspaceToolDescriptor {
  id: ToolId
  label: string
  icon: string
  navIcon?: string
  group: WorkspaceToolGroup
  showInPicker: boolean
  artifactModules: readonly string[]
  resolveTrainerMode?: (ctx: TrainerModeContext) => TrainerMode
}

/** Порядок секций в боковой панели проекта (слот integrations скрыт, пока в нём нет инструментов). */
export const WORKSPACE_SIDEBAR_GROUPS: readonly { id: WorkspaceToolGroup; label: string }[] = [
  { id: 'research', label: 'Исследование' },
  { id: 'design', label: 'Проектирование' },
  { id: 'delivery', label: 'Разработка' },
  { id: 'integrations', label: 'Интеграции' },
]

/** Единый реестр всех инструментов проекта (16 базовых вкладок). */
export const WORKSPACE_TOOLS: readonly WorkspaceToolDescriptor[] = [
  {
    id: 'overview',
    label: 'Обзор проекта',
    icon: 'overview',
    group: 'overview',
    showInPicker: true,
    artifactModules: [],
  },
  {
    id: 'ikr',
    label: 'ИКР',
    icon: 'idea',
    group: 'research',
    showInPicker: true,
    artifactModules: ['ikr'],
    resolveTrainerMode: () => 'ikr',
  },
  {
    id: 'research',
    label: 'План исследования',
    icon: 'search',
    group: 'research',
    showInPicker: true,
    artifactModules: ['research_plan', 'research_analysis'],
    resolveTrainerMode: ({ researchTab }) =>
      researchTab === 'analysis' ? 'research_analysis' : 'research_plan',
  },
  {
    id: 'smarter',
    label: 'SMARTER',
    icon: 'target',
    group: 'design',
    showInPicker: true,
    artifactModules: ['smarter'],
    resolveTrainerMode: () => 'smarter',
  },
  {
    id: 'canvas',
    label: 'Canvas',
    icon: 'canvas',
    group: 'design',
    showInPicker: true,
    artifactModules: ['canvas'],
    resolveTrainerMode: () => 'canvas',
  },
  {
    id: 'stories',
    label: 'User Story Map',
    icon: 'layers',
    group: 'design',
    showInPicker: true,
    artifactModules: ['story_map'],
    resolveTrainerMode: () => 'story_map',
  },
  {
    id: 'backlog',
    label: 'Бэклог',
    icon: 'backlog',
    group: 'delivery',
    showInPicker: true,
    artifactModules: ['backlog'],
    resolveTrainerMode: () => 'backlog',
  },
  {
    id: 'sprints',
    label: 'Спринты',
    icon: 'calendar',
    group: 'delivery',
    showInPicker: true,
    artifactModules: ['sprint'],
    resolveTrainerMode: ({ sprintsTab }) => (sprintsTab === 'reviews' ? 'team_review' : 'sprint'),
  },
  {
    id: 'theory-ikr',
    label: 'Теория: ИКР',
    icon: 'theory-tab',
    group: 'support',
    showInPicker: true,
    artifactModules: [],
  },
  {
    id: 'trainer',
    label: 'ИИ-тренер',
    icon: 'trainer',
    navIcon: 'trainer-nav',
    group: 'support',
    showInPicker: true,
    artifactModules: ['general'],
  },
  {
    id: 'theory-smarter',
    label: 'Теория: SMARTER',
    icon: 'theory-tab',
    group: 'support',
    showInPicker: false,
    artifactModules: [],
  },
  {
    id: 'theory-research',
    label: 'Теория: План исследования',
    icon: 'theory-tab',
    group: 'support',
    showInPicker: false,
    artifactModules: [],
  },
  {
    id: 'theory-canvas',
    label: 'Теория: Canvas',
    icon: 'theory-tab',
    group: 'support',
    showInPicker: false,
    artifactModules: [],
  },
  {
    id: 'theory-stories',
    label: 'Теория: User Story Map',
    icon: 'theory-tab',
    group: 'support',
    showInPicker: false,
    artifactModules: [],
  },
  {
    id: 'theory-backlog',
    label: 'Теория: Бэклог',
    icon: 'theory-tab',
    group: 'support',
    showInPicker: false,
    artifactModules: [],
  },
  {
    id: 'theory-sprints',
    label: 'Теория: Спринты',
    icon: 'theory-tab',
    group: 'support',
    showInPicker: false,
    artifactModules: [],
  },
]

/** Быстрая таблица дескрипторов по ToolId. */
export const WORKSPACE_TOOLS_BY_ID: Record<ToolId, WorkspaceToolDescriptor> =
  WORKSPACE_TOOLS.reduce(
    (acc, descriptor) => {
      acc[descriptor.id] = descriptor
      return acc
    },
    {} as Record<ToolId, WorkspaceToolDescriptor>,
  )

const MODULE_KEY_INDEX: Record<string, ToolId> = WORKSPACE_TOOLS.reduce(
  (acc, descriptor) => {
    for (const moduleKey of descriptor.artifactModules) {
      acc[moduleKey] = descriptor.id
    }
    return acc
  },
  {} as Record<string, ToolId>,
)

/** Возвращает дескриптор инструмента по его идентификатору. */
export function getWorkspaceTool(id: ToolId): WorkspaceToolDescriptor {
  return WORKSPACE_TOOLS_BY_ID[id]
}

/** Возвращает непустые группы инструментов для боковой панели проекта. */
export function getSidebarGroups(): { id: WorkspaceToolGroup; label: string; items: ToolId[] }[] {
  return WORKSPACE_SIDEBAR_GROUPS.map(group => ({
    id: group.id,
    label: group.label,
    items: WORKSPACE_TOOLS.filter(tool => tool.group === group.id && !isTheoryTab(tool.id)).map(
      tool => tool.id,
    ),
  })).filter(group => group.items.length > 0)
}

/** Разрешает режим ИИ-тренера по активному этапу и подвкладкам инструментов. */
export function resolveTrainerModeForScope(
  scope: StageId | undefined,
  researchTab: ResearchSubtab,
  sprintsTab: SprintsSubtab,
): TrainerMode {
  if (!scope) return 'general'
  const resolver = WORKSPACE_TOOLS_BY_ID[scope]?.resolveTrainerMode
  return resolver ? resolver({ researchTab, sprintsTab }) : 'general'
}

/** Преобразует ключ модуля обзора/артефакта в ToolId через единый реестр. */
export function resolveToolIdForModuleKey(key: string | null | undefined): ToolId | null {
  if (!key) return null
  return Object.hasOwn(MODULE_KEY_INDEX, key) ? MODULE_KEY_INDEX[key] : null
}

/** Возвращает основной ключ артефакта/модуля для этапа PDLC. */
export function resolvePrimaryModuleKeyForStage(stage: StageId): string {
  return WORKSPACE_TOOLS_BY_ID[stage]?.artifactModules[0] ?? stage
}
