import { backlogApi } from '../api/backlog'
import { sprintsApi } from '../api/sprints'
import { loadWorkspace } from '../workspace/workspaceStorage'
import type { BacklogItemOut, ProjectOut, SprintDetailOut } from '../api/types'

// Адаптер Vite до передачи сводок B1. В памяти только факт открытия, отдельно для каждого пользователя.
const visits = new Map<string, { project_id: string; last_opened_at: string }>()

export function rememberVisit(userId: string, projectId: string) {
  visits.set(userId, { project_id: projectId, last_opened_at: new Date().toISOString() })
}

export function recent(projects: ProjectOut[]) {
  return [...projects].sort((a, b) => b.updated_at.localeCompare(a.updated_at))
}

export function resumeTarget(projects: ProjectOut[], userId: string) {
  const visit = visits.get(userId)
  const ready = projects.filter(p => p.onboarding_completed)
  const last = ready.find(p => p.id === visit?.project_id)
  const project = last ?? recent(ready)[0]
  if (!project) return null
  return {
    project_id: project.id, project_title: project.title,
    source: last ? 'last_opened' as const : 'recent_fallback' as const,
    last_opened_at: last && visit ? visit.last_opened_at : null,
  }
}

export async function resumeDetails(projectId: string, signal: AbortSignal) {
  const { state } = await loadWorkspace(projectId, signal)
  return {
    active_tool: state.panels.find(p => p.id === state.active_panel_id)?.active_tab_id ?? null,
    active_dialog_id: state.active_dialog_id,
    has_trainer_draft: Boolean(state.trainer_draft),
    has_material_draft: Boolean(state.material_draft),
  }
}

const rank = { active: 0, draft: 1, completed: 2 }

export function taskSprint(sprints: SprintDetailOut[], id: string) {
  return sprints.filter(s => s.items.some(item => item.id === id))
    .sort((a, b) => rank[a.status] - rank[b.status] || b.number - a.number)[0]
}

export type Assignment = Pick<BacklogItemOut,
  'id' | 'project_id' | 'title' | 'item_type' | 'priority' | 'status' | 'assignee_user_id' | 'version'
> & {
  project_title: string
  sprint_id: string | null
  sprint_title: string | null
  sprint_status: SprintDetailOut['status'] | null
  sprint_end_date: string | null
}

async function assigned(project: ProjectOut, userId: string, signal: AbortSignal): Promise<Assignment[]> {
  const { items } = await backlogApi.list(project.id, { assignee_user_id: userId, signal })
  const mine = items.filter(item => item.assignee_user_id === userId)
  if (!mine.length) return []
  const sprints = await sprintsApi.listDetails(project.id, signal)
  return mine.map(item => {
    const sprint = taskSprint(sprints, item.id)
    return {
      ...item, project_title: project.title, sprint_id: sprint?.id ?? null,
      sprint_title: sprint?.title ?? null, sprint_status: sprint?.status ?? null,
      sprint_end_date: sprint?.end_date ?? null,
    }
  })
}

export async function assignments(projects: ProjectOut[], userId: string, signal: AbortSignal) {
  const ready = projects.filter(p => p.onboarding_completed)
  const rows: Assignment[] = []
  for (let i = 0; i < ready.length; i += 4) {
    signal.throwIfAborted()
    const batch = await Promise.all(ready.slice(i, i + 4).map(p => assigned(p, userId, signal)))
    rows.push(...batch.flat())
  }
  return rows
}
