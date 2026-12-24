import type { WorkspaceState, TeamReviewOut, SprintDetailOut } from '../api/types'
import { MAX_REVIEW_LINE_LENGTH, MAX_REVIEW_LIST_ITEMS } from '../api/teamReviews'
import { validateResultUrl } from '../api/backlog'

export function prefill(review:TeamReviewOut,sprint:SprintDetailOut) {
  const items = {...review.items}
  for (const task of sprint.items) {
    const done = task.status==='done'
    if (!done && review.kind!=='daily') continue
    const key = !done ? 'planned' : review.kind==='demo' ? 'demonstrated' : 'completed'
    const result = validateResultUrl(task.result_url ?? '')
    const link = result.ok && result.value && /^https?:\/\//i.test(result.value) ? ' · '+result.value : ''
    const line = task.title.length+link.length <= MAX_REVIEW_LINE_LENGTH ? task.title+link : task.title.slice(0,MAX_REVIEW_LINE_LENGTH)
    if (items[key].length>=MAX_REVIEW_LIST_ITEMS || items[key].some(s=>s.trim()===line.trim() || s.trim()===task.title.trim())) continue
    items[key] = [...items[key],line]
  }
  return {...review,items}
}

export type DraftKey = 'trainer_draft'|'material_draft'
function same(a: unknown, b: unknown): boolean {
  if ((a ?? null) === (b ?? null)) return true
  if (Array.isArray(a) || Array.isArray(b)) {
    return Array.isArray(a) && Array.isArray(b) && a.length === b.length &&
      a.every((value, index) => same(value, b[index]))
  }
  if (!a || !b || typeof a !== 'object' || typeof b !== 'object') return false
  const left = a as Record<string, unknown>
  const right = b as Record<string, unknown>
  const keys = new Set([...Object.keys(left), ...Object.keys(right)])
  return [...keys].every(key => same(left[key], right[key]))
}
export function reconcileDrafts(base:WorkspaceState,local:WorkspaceState,remote:WorkspaceState) {
  const fields:Pick<WorkspaceState,DraftKey> = {}
  const conflicts:DraftKey[] = []
  for (const key of ['trainer_draft','material_draft'] as const) {
    const a=base[key], b=local[key], c=remote[key]
    if (same(a,b) || same(a,c) || same(b,c)) continue
    if (key==='material_draft' && typeof a==='object' && a && typeof b==='object' && b && typeof c==='object' && c &&
        a.draft.id===b.draft.id && a.draft.id===c.draft.id) {
      const merged = {...c.draft}
      for (const name of Object.keys(b.draft) as (keyof typeof merged)[]) {
        if (same(a.draft[name],b.draft[name])) continue
        if (!same(c.draft[name],a.draft[name]) && !same(c.draft[name],b.draft[name])) {
          conflicts.push(key)
          break
        }
        Object.assign(merged,{[name]:b.draft[name]})
      }
      fields.material_draft = {...c,draft:merged}
    } else conflicts.push(key)
  }
  return {fields,conflicts}
}
