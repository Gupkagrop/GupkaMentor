import type { ArtifactModule, BacklogItemOut, SprintDetailOut, TeamReviewOut } from '../api/types'

export type Point = { x: number; y: number }
export type View = Point & { scale: number }
export type MapState = { columns?:number; view: View; moved: Record<string, Point> }
export type RecordEntry = {
  module: string; date: string; title: string; author?: string | null; version?: number; artifact?: ArtifactModule
}
export const documents: ArtifactModule[] = ['ikr','research_plan','research_analysis','smarter','canvas','story_map']
const status = { todo: 'К выполнению', in_progress: 'В работе', done: 'Готово' }

export function activity(tasks: BacklogItemOut[], sprints: SprintDetailOut[], meetings: TeamReviewOut[], history: RecordEntry[]) {
  const events: RecordEntry[] = [...history]
  for (const task of tasks) events.push({ module: 'backlog', date: task.updated_at, title: task.title + ' · ' + status[task.status] })
  for (const sprint of sprints) {
    events.push({ module: 'sprint', date: sprint.created_at, title: 'Создан спринт · ' + sprint.title })
    if (sprint.started_at) events.push({ module: 'sprint', date: sprint.started_at, title: 'Начат · ' + sprint.title })
    if (sprint.completed_at) events.push({ module: 'sprint', date: sprint.completed_at, title: 'Завершён · ' + sprint.title })
  }
  for (const meeting of meetings) events.push({ module: 'sprint', date: meeting.updated_at, title: meeting.kind + ' · ' + meeting.summary })
  return events.filter(e => Number.isFinite(Date.parse(e.date))).sort((a,b) => Date.parse(b.date) - Date.parse(a.date))
}

export function position(i: number,columns=3): Point {
  const row = Math.floor(i / columns)
  return { x: (row % 2 ? columns-1 - i % columns : i % columns) * 238, y: row * 154 }
}

export function fit(width: number, height: number, count: number,columns=3): View {
  const w = 238*columns-36, h = Math.max(1, Math.ceil(count / columns)) * 154 - 34
  const scale = Math.max(.1, Math.min(1.3, (width - 30) / w, (height - 30) / h))
  return { scale, x: (width - w * scale) / 2, y: (height - h * scale) / 2 }
}

export function zoom(view: View, factor: number, x: number, y: number): View {
  const scale = Math.min(3, Math.max(.1, view.scale * factor))
  return { x: x + (view.x - x) * scale / view.scale, y: y + (view.y - y) * scale / view.scale, scale }
}

/** Последняя сохранённая версия каждого документа на выбранный момент. */
export function versionsAt(history: RecordEntry[], at: string): RecordEntry[] {
  const cutoff = Date.parse(at)
  if (!Number.isFinite(cutoff)) return []
  const latest = new Map<string, RecordEntry>()
  for (const entry of history) {
    if (!entry.artifact || !entry.version || Date.parse(entry.date) > cutoff) continue
    const old = latest.get(entry.artifact)
    if (!old || Date.parse(entry.date) > Date.parse(old.date) || (Date.parse(entry.date) === Date.parse(old.date) && entry.version > (old.version ?? 0))) latest.set(entry.artifact, entry)
  }
  return [...latest.values()]
}
