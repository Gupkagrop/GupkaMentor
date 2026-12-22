import { use, useState } from 'react'
import type { ArtifactVersionDetail, DraftOut } from '../api/types'
import { useAction } from '../platform/Actions'
import { useResource } from '../platform/useResource'
import { WorkspaceContext } from './WorkspaceContext'
import { documents } from './projectMap'

function lines(value:unknown):string {
  if (Array.isArray(value)) return value.map(lines).join('\n')
  if (value && typeof value==='object') return Object.entries(value).filter(([k])=>!['id','project_id','author_user_id'].includes(k))
    .map(([k,v])=>k+' · '+lines(v)).join('\n')
  return String(value ?? '—')
}

export function ProposalChanges({draft}:{draft:DraftOut}) {
  const ctx = use(WorkspaceContext)
  const module = documents.find(m=>m===draft.artifact_type)
  const version = Number(draft.base_revisions?.artifact)
  const [undone,set] = useState(false)
  const [expanded,toggle] = useState(false)
  const action = useAction()
  const path = expanded && ctx && module && version>0 ? '/projects/'+ctx.state.project.id+'/artifacts/'+module+'/versions/'+version : null
  const {data,error,loading} = useResource<ArtifactVersionDetail>(path)
  if (!ctx) return null
  const {sprints,teamReviews,backlog} = ctx.state
  const source = draft.target_kind==='sprint' ? sprints.find(s=>s.id===draft.target_id)
    : draft.target_kind==='team_review' ? teamReviews.find(r=>r.id===draft.target_id)
    : draft.target_kind==='backlog' ? {items:backlog} : data?.data
  const before = Object.fromEntries(Object.keys(draft.patch).map(k=>[k,source && Reflect.get(source,k)]))
  const applied = draft.appliedVersion
  return <>
    <details className="ev-diff" onToggle={e=>toggle(e.currentTarget.open)}>
      <summary>Было → Станет</summary>
      {expanded && <><strong>Было</strong><pre>{loading?'Загрузка…':error ?? (source?lines(before):'Нет данных')}</pre>
        <strong>Станет</strong><pre>{lines(draft.patch)}</pre></>}
    </details>
    {module && version>0 && applied===version+1 && draft.status==='applied' && !undone &&
      <button type="button" className="ev-button" disabled={action.busy} onClick={()=>action.run(async()=>{
        await ctx.actions.restoreArtifactVersion(module,version,applied)
        set(true)
      })}>Отменить применение</button>}
    {undone && <p role="status">Восстановлена версия {version}</p>}
    {action.notice}
  </>
}
