import { undoPair } from '../api/hub'
import { ProjectDocument } from './ProjectDocument'
import { use, useState } from 'react'
import type { ArtifactVersionDetail, DraftOut } from '../api/types'
import { useAction } from '../platform/Actions'
import { useResource } from '../platform/useResource'
import { WorkspaceContext } from './WorkspaceContext'
import { documents } from './projectMap'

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
  const undo = undoPair(draft)
  return <>
    <details className="ev-diff" onToggle={e=>toggle(e.currentTarget.open)}>
      <summary>Было → Станет</summary>
      {expanded && <><strong>Было</strong>{loading?<p>Загрузка…</p>:error?<p role="alert">{error}</p>:source?<ProjectDocument value={before}/>:<p>Нет данных</p>}
        <strong>Станет</strong><ProjectDocument value={draft.patch}/></>}
    </details>
    {module && undo && !undone &&
      <button type="button" className="ev-button" disabled={action.busy} onClick={()=>action.run(async()=>{
        await ctx.actions.restoreArtifactVersion(module,undo.previous,undo.expected)
        set(true)
      })}>Отменить применение</button>}
    {undone && <p role="status">{version===0?'Восстановлен пустой документ':'Восстановлена версия '+version}</p>}
    {action.notice}
  </>
}
