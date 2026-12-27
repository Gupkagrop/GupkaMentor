import type { BacklogItemOut, DraftOut, ProjectOut, SprintStatus } from './types'
import { resolveToolIdForModuleKey } from '../workspace/toolRegistry'

export type Resume = {
  project_id: string; project_title: string; source: 'last_opened' | 'recent_fallback'
  last_opened_at: string | null; active_tab_id: string | null; active_module_key: string | null
  active_dialog_id: string | null; active_tab_kind: string | null
}
export type HubAction = {
  id: string; kind: 'retro_improvement' | 'backlog' | 'needs_review'; title: string
  target_tool: string; status: string; priority: string | null
  project_id: string; project_title: string; review_id: string | null; module_key: string | null
}
export type Hub = {
  projects: ProjectOut[]; resume_target: Resume | null; action_items: HubAction[]
  activity_weeks: {week_start:string;events_count:number}[]
}
export type Assignment = Pick<BacklogItemOut,'id'|'project_id'|'title'|'priority'|'status'|'version'> & {
  project_title: string; sprint_id: string|null; sprint_title: string|null
  sprint_status: SprintStatus|null; sprint_end_date: string|null; due_date?:string|null
}
export type TaskPage = { items:Assignment[]; total:number; limit:number; offset:number }
type Filters = { project?:string; sprint?:string; status:string; priority?:string; due?:string; offset:number }
export function taskPath({project,sprint,status,priority,due,offset}:Filters) {
  const params = new URLSearchParams({limit:'20',offset:String(offset)})
  if (project) params.set('project_id',project)
  if (priority) params.set('priority',priority)
  if (due) params.set('due',due)
  if (project && sprint) params.set('sprint_id',sprint)
  if (status!=='all') params.set('status',status)
  return '/users/me/tasks?'+params
}

export function resumePath(target:Pick<Resume,'project_id'>|null, projects:ProjectOut[]) {
  const project = projects.find(p=>p.id===target?.project_id && !p.archived_at)
  return project ? '/projects/'+encodeURIComponent(project.id)+(project.onboarding_completed?'':'/onboarding') : null
}

export function actionPath(action:HubAction,projects:ProjectOut[]) {
  const path = resumePath(action,projects)
  if (!path || path.endsWith('/onboarding')) return path
  if (action.kind==='retro_improvement' && action.review_id) return path+'?tool=sprints&review='+encodeURIComponent(action.review_id)
  if (action.kind==='backlog') return path+'?tool=backlog&item='+encodeURIComponent(action.id)
  return path+'?tool='+(resolveToolIdForModuleKey(action.module_key ?? action.target_tool) ?? 'overview')
}

export function undoPair(draft:DraftOut) {
  const previous = draft.base_revisions?.artifact
  const expected = draft.applied_version
  if (draft.status!=='applied' || typeof previous!=='number' || !Number.isSafeInteger(previous) ||
    previous<0 || expected!==previous+1) return null
  return {previous,expected}
}
