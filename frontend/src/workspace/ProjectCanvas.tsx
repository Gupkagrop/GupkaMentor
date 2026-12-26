import { useEffect, useState, type ReactNode } from 'react'
import { listArtifactVersions } from '../api/artifacts'
import { BACKLOG_STATUS_LABELS } from '../api/backlog'
import { ProjectDocument } from './ProjectDocument'
import { Modal } from '../platform/Actions'
import type { ArtifactVersionDetail, BacklogStatus } from '../api/types'
import { useResource } from '../platform/useResource'
import { useWorkspaceContext } from './WorkspaceContext'
import { resolveToolIdForModuleKey } from './toolRegistry'
import { activity, documents, type RecordEntry } from './projectMap'
import { MapBoard } from './MapBoard'
import './projectMap.css'

type Event = { id:string; created_at:string; actor_name?:string; event_type:string; meta:{title?:string;from_status?:BacklogStatus;to_status?:BacklogStatus} }
type Timeline = { items:Event[]; next_cursor:string|null }
function Changes({ id }: { id:string }) {
  const [cursor, setCursor] = useState('')
  const [old, setOld] = useState<Event[]>([])
  const {data,error,reload} = useResource<Timeline>('/projects/'+id+'/timeline?event_type=backlog_status_changed'+(cursor?'&cursor='+encodeURIComponent(cursor):''))
  const entries = [...old,...(data?.items ?? [])]
  return <>
    {entries.map(e => <li key={e.id}>
      <time>{new Date(e.created_at).toLocaleString('ru-RU')}</time>
      {e.meta.title} · {e.meta.from_status && BACKLOG_STATUS_LABELS[e.meta.from_status]} → {e.meta.to_status && BACKLOG_STATUS_LABELS[e.meta.to_status]}
      {e.actor_name && ' · '+e.actor_name}
    </li>)}
    {error && <li><button onClick={reload}>Повторить загрузку изменений</button></li>}
    {data?.next_cursor && <li><button onClick={() => { setOld(entries); setCursor(data.next_cursor!) }}>Ещё изменения</button></li>}
  </>
}

function VersionChange({id,entry,close}:{id:string;entry:RecordEntry;close:()=>void}) {
  const path = '/projects/'+id+'/artifacts/'+entry.artifact+'/versions/'
  const version = entry.version ?? 1
  const current = useResource<ArtifactVersionDetail>(path+version)
  const previous = useResource<ArtifactVersionDetail>(version>1 ? path+(version-1) : null)
  const before = previous.data?.data ?? {}
  const after = current.data?.data ?? {}
  const keys = [...new Set([...Object.keys(before),...Object.keys(after)])].filter(k=>JSON.stringify(before[k])!==JSON.stringify(after[k]))
  const changed = (source:typeof before) => Object.fromEntries(keys.map(k=>[k,source[k]??'—']))
  return <Modal title={version>1?'Версии '+(version-1)+' → '+version:'Первая версия'} close={close}>
    {current.loading || previous.loading ? <p role="status">Загружаем изменения…</p>
      : current.error || previous.error ? <p role="alert">Сравнение недоступно. <button onClick={()=>{current.reload();previous.reload()}}>Повторить</button></p>
      : !keys.length ? <p>Поля не изменились.</p> : <>
        {version>1 && <><h3>Было</h3><ProjectDocument value={changed(before)}/></>}
        <h3>{version>1?'Стало':'Содержимое'}</h3><ProjectDocument value={changed(after)}/>
      </>}
  </Modal>
}

function useHistory(id:string, revision:string) {
  const [history,set] = useState<RecordEntry[]>([])
  const [partial,fail] = useState(false)
  useEffect(() => {
    const controller = new AbortController()
    const { signal } = controller
    void Promise.allSettled(documents.map(async artifact => {
      const versions = await listArtifactVersions(id,artifact,{signal})
      return versions.map(v => ({
        module: artifact === 'research_analysis' ? 'research_plan' : artifact, artifact,
        date:v.created_at, author:v.author_name, version:v.version,
        title: (artifact === 'research_analysis' ? 'Анализ · ' : '') + 'Версия '+v.version + (v.summary ? ' · '+v.summary : ''),
      }))
    })).then(results => {
      if (signal.aborted) return
      fail(results.some(r => r.status === 'rejected'))
      set(results.flatMap(r => r.status === 'fulfilled' ? r.value : []))
    })
    return () => controller.abort()
  },[id,revision])
  return { history, partial }
}

export function ProjectMap({ children }: { children:ReactNode }) {
  const { state,actions } = useWorkspaceContext()
  const { project,overview,backlog,sprints,teamReviews } = state
  const steps = overview.phases.flatMap(p => p.modules)
  const [selected,select] = useState('')
  const [preview,open] = useState<RecordEntry|null>(null)
  const [limit,extend] = useState(12)
  const [lean,show] = useState(() => {
    if (typeof window==='undefined') return false
    const params = new URLSearchParams(window.location.search)
    return params.get('section')==='lean' || (params.get('tool')==='canvas' && params.has('item'))
  })
  const {history,partial} = useHistory(project.id,JSON.stringify(overview.phases)+state.canvasEditor.version)
  const events = activity(backlog,sprints,teamReviews,history)
  const stage = steps.find(s => s.key === selected)
  const tool = resolveToolIdForModuleKey(selected)
  const module = documents.find(m => m === selected)
  const entries = events.filter(e => !stage || e.module === selected)
  if (lean) return <><button className="map-back" onClick={() => show(false)}>← Карта проекта</button>{children}</>
  return <section className="project-map" aria-label="Canvas проекта">
    <header><h1>Карта проекта</h1><span>{steps.filter(s => s.status === 'done').length} из {steps.length} шагов</span>
      <button onClick={() => show(true)}>Lean Canvas ↗</button></header>
    <small>Расположение карточек сохраняется до перезагрузки страницы.</small>
    <MapBoard key={project.id} id={project.id} steps={steps} records={events} selected={selected} select={select}/>
    <div className="map-info"><h2>{stage?.title ?? 'Последние изменения'}</h2>
      {stage && <button onClick={() => select('')}>Все этапы</button>}
      {stage && <button onClick={() => selected === 'canvas' ? show(true) : actions.openTool(tool ?? (selected === 'sprint' ? 'sprints':'overview'))}>
        {selected === 'canvas' ? 'Открыть Lean Canvas' : 'К источнику'} ↗</button>}
      {module && <button onClick={() => actions.openArtifactHistory(module)}>Сравнить версии</button>}
    </div>
    {partial && <p role="status">Не вся история документов доступна.</p>}
    {!entries.length && <p>Пока нет сохранённых изменений.</p>}
    {preview && <VersionChange entry={preview} id={project.id} close={()=>open(null)}/>}
    <ol>{entries.slice(0,limit).map((e,i) => <li key={e.module+e.date+i}>
      <time dateTime={e.date}>{new Date(e.date).toLocaleString('ru-RU',{ dateStyle:'short',timeStyle:'short' })}</time>
      {e.artifact ? <button onClick={() => open(e)}>{steps.find(s=>s.key===e.module)?.title} · {e.title}</button> : e.title}
      {e.author && <small>{e.author}</small>}
    </li>)}</ol>
    {limit<entries.length && <button onClick={()=>extend(limit+20)}>Показать ещё</button>}
    {project.role && selected === 'backlog' && <><h2>Смена статусов</h2><ol><Changes id={project.id}/></ol></>}
  </section>
}
