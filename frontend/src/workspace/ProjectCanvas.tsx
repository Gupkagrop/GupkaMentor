import { RussianDateInput } from './RussianDateInput'
import { useEffect, useState, type ReactNode } from 'react'
import { listProjectVersions } from '../api/artifacts'
import { BACKLOG_STATUS_LABELS } from '../api/backlog'
import { ProjectDocument } from './ProjectDocument'
import { Modal } from '../platform/Actions'
import type { ArtifactVersionDetail, BacklogStatus } from '../api/types'
import { useResource } from '../platform/useResource'
import { useWorkspaceContext } from './WorkspaceContext'
import { resolveToolIdForModuleKey } from './toolRegistry'
import { activity, documents, versionsAt, type RecordEntry } from './projectMap'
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

function useHistory(id: string, revision: string) {
  const key = JSON.stringify([id, revision])
  const [page, setPage] = useState<{ key: string; history: RecordEntry[]; next: string | null }>()
  const [request, setRequest] = useState<{ key: string; before?: string; attempt: number }>()
  const before = request?.key === key ? request.before : undefined
  const attempt = request?.key === key ? request.attempt : 0
  const [loading, setLoading] = useState(true)
  const [partial, fail] = useState(false)
  useEffect(() => {
    const controller = new AbortController()
    const { signal } = controller
    setLoading(true)
    fail(false)
    void listProjectVersions(id, signal, before).then(({items, next_cursor}) => {
      if (signal.aborted) return
      const entries = items.map(v => ({
        module: v.module === 'research_analysis' ? 'research_plan' : v.module,
        artifact: v.module, date: v.created_at, author: v.author_name, version: v.version,
        title: (v.module === 'research_analysis' ? 'Анализ · ' : '') + 'Версия '+v.version + (v.summary ? ' · '+v.summary : ''),
      }))
      setPage(current => ({
        key, next: next_cursor,
        history: before && current?.key === key ? [...current.history, ...entries] : entries,
      }))
    }).catch(() => { if (!signal.aborted) fail(true) })
      .finally(() => { if (!signal.aborted) setLoading(false) })
    return () => controller.abort()
  }, [id, key, before, attempt])
  const current = page?.key === key ? page : undefined
  return {
    history: current?.history ?? [],
    partial,
    loading,
    hasOlder: Boolean(current?.next),
    loadOlder: () => setRequest({ key, before: current?.next ?? undefined, attempt: attempt + 1 }),
  }
}

function makeMap(title:string,rows:{key:string;title:string;status:string;needs_review?:boolean}[],events:RecordEntry[]){
 const doc=document.implementation.createDocument('http://www.w3.org/2000/svg','svg')
 const svg=doc.documentElement
 function draw(tag:string,attrs:Record<string,string|number>,label=''){
   const el=doc.createElementNS(svg.namespaceURI,tag)
   for(const [name,value] of Object.entries(attrs))el.setAttribute(name,String(value))
   el.textContent=label
   svg.append(el)
 }
 const height=150+rows.length*92
 svg.setAttribute('viewBox','0 0 820 '+height)
 svg.setAttribute('font-family','Inter, Arial, sans-serif')
 draw('rect',{width:820,height,fill:'#f5f5f2'})
 draw('text',{x:40,y:40,fill:'#69665f','font-size':16},'GupkaMentor   /   Карта проекта')
 draw('text',{x:40,y:84,fill:'#2f2d2c','font-size':26},title.slice(0,44))
 draw('path',{d:'M66 144 V'+(height-94),stroke:'#cbc8bf','stroke-width':3})
 rows.forEach((row,i)=>{
  const y=144+i*92
  const date=events.find(e=>e.module===row.key)?.date
  const status=row.needs_review?'Пересмотр':row.status==='done'?'Готово':row.status==='not_started'?'Нет данных':'В работе'
  draw('circle',{cx:66,cy:y,r:12,fill:row.needs_review?'#c06234':row.status==='done'?'#417765':'#96928b'})
  draw('rect',{x:102,y:y-32,width:680,height:70,rx:14,fill:'#fff'})
  draw('text',{x:126,y:y+8,fill:'#2f2d2c','font-size':20},row.title.slice(0,32))
  draw('text',{x:752,y:y+6,'text-anchor':'end',fill:'#635e58','font-size':16},status+(date?' · '+new Date(date).toLocaleDateString('ru-RU'):''))
 })
 return {svg:new XMLSerializer().serializeToString(doc),height}
}

function downloadMap(title:string,rows:{key:string;title:string;status:string;needs_review?:boolean}[],events:RecordEntry[],format:'svg'|'png') {
 const {svg,height} = makeMap(title,rows,events)
 const url = URL.createObjectURL(new Blob([svg],{type:'image/svg+xml;charset=utf-8'}))
 const save = (href:string) => {const a=document.createElement('a');a.href=href;a.download='project-map.'+format;a.click()}
 if (format==='svg') { save(url); setTimeout(()=>URL.revokeObjectURL(url),30000); return }
 const image = new Image()
 image.onload = () => {
   const canvas = document.createElement('canvas');canvas.width=1640;canvas.height=height*2
   const context = canvas.getContext('2d')
   if (context) {context.drawImage(image,0,0,canvas.width,canvas.height);canvas.toBlob(blob=>{
     if (!blob) return
     const png=URL.createObjectURL(blob);save(png);setTimeout(()=>URL.revokeObjectURL(png),30000)
   },'image/png')}
   URL.revokeObjectURL(url)
 }
 image.onerror = () => URL.revokeObjectURL(url)
 image.src=url

}

export function ProjectMap({ children }: { children:ReactNode }) {
  const { state,actions } = useWorkspaceContext()
  const { project,overview,backlog,sprints,teamReviews } = state
  const steps = overview.phases.flatMap(p => p.modules)
  const [selected,select] = useState('')
  const [mode,setMode] = useState<'map'|'timeline'|'progress'>('map')
  const [presentation,setPresentation] = useState(false)
  const [historyDate,setHistoryDate] = useState<string|null>(null)
  const [preview,open] = useState<RecordEntry|null>(null)
  const [limit,extend] = useState(12)
  const [fromDate,setFromDate] = useState('')
  const [toDate,setToDate] = useState('')
  const [lean,show] = useState(() => {
    if (typeof window==='undefined') return false
    const params = new URLSearchParams(window.location.search)
    return params.get('section')==='lean' || (params.get('tool')==='canvas' && params.has('item'))
  })
  const {history,partial,hasOlder,loading,loadOlder} = useHistory(project.id,JSON.stringify(overview.phases)+state.canvasEditor.version)
  const events = activity(backlog,sprints,teamReviews,history)
  const chronological = [...history].sort((a,b)=>Date.parse(a.date)-Date.parse(b.date))
  const historyIndex = historyDate === null ? -1 : chronological.findIndex(entry => entry.date === historyDate)
  const snapshotEntry = chronological[historyIndex]
  const snapshot = snapshotEntry ? versionsAt(history,snapshotEntry.date) : []
  const stage = steps.find(s => s.key === selected)
  const tool = resolveToolIdForModuleKey(selected)
  const module = documents.find(m => m === selected)
  const datedEvents = events.filter(e => {
    const instant = new Date(e.date)
    const date = new Date(instant.getTime() - instant.getTimezoneOffset()*60000).toISOString().slice(0,10)
    return (!fromDate || date >= fromDate) && (!toDate || date <= toDate)
  })
  const entries = datedEvents.filter(e => !stage || e.module === selected)
  if (lean) return <><button className="map-back" onClick={() => show(false)}>← Карта проекта</button>{children}</>
  return <section className="project-map" data-presentation={presentation} aria-label="Canvas проекта">
    <header><h1>Карта проекта</h1><span>{steps.filter(s => s.status === 'done').length} из {steps.length} шагов</span>
      <button onClick={()=>downloadMap(project.title,steps,datedEvents,'svg')}>SVG</button>
      <button onClick={()=>downloadMap(project.title,steps,datedEvents,'png')}>PNG</button>
      <button onClick={()=>window.print()}>Печать / PDF</button>
      <button aria-pressed={presentation} onClick={()=>setPresentation(!presentation)}>{presentation?'Завершить показ':'Режим показа'}</button>
      <button onClick={() => show(true)}>Lean Canvas ↗</button></header>
    <nav className="map-modes" aria-label="Режим карты проекта">
      {([['map','Карта'],['timeline','Хронология'],['progress','Прогресс']] as const).map(([key,label])=><button key={key} aria-pressed={mode===key} onClick={()=>setMode(key)}>{label}</button>)}
    </nav>
    {mode==='map' && <><small>Расположение карточек сохраняется до перезагрузки страницы.</small>
    <MapBoard key={project.id} id={project.id} steps={steps} records={datedEvents} selected={selected} select={select}/></>}
    {mode==='progress' && <div className="map-progress" aria-label="Состояние этапов">{steps.map(step=><button key={step.key} aria-pressed={selected===step.key} onClick={()=>select(step.key)}><strong>{step.title}</strong><span>{step.needs_review?'Требует пересмотра':step.status==='done'?'Готово':step.status==='in_progress'?'В работе':'Не начато'}</span><small>{datedEvents.filter(event=>event.module===step.key).length} изменений за период</small></button>)}</div>}
    {mode==='timeline' && <div className="map-history">
      <p>Выберите дату, чтобы сравнить версии документов. Задачи и спринты показаны в текущем состоянии.</p>
      {!!chronological.length && <><label htmlFor="map-history-position">{snapshotEntry ? 'Версии на '+new Date(snapshotEntry.date).toLocaleString('ru-RU') : 'Последние версии документов'}</label>
        <input id="map-history-position" type="range" min="0" max={chronological.length-1} value={historyIndex < 0 ? chronological.length-1 : historyIndex} onChange={event=>setHistoryDate(chronological[Number(event.target.value)].date)}/>
        <div className="map-progress">{(snapshotEntry ? snapshot : versionsAt(history,chronological[chronological.length-1].date)).map(entry=><button key={entry.artifact} onClick={()=>open(entry)}><strong>{entry.artifact==='research_analysis'?'Анализ исследования':steps.find(step=>step.key===entry.module)?.title ?? entry.artifact}</strong><span>Версия {entry.version}</span><small>{new Date(entry.date).toLocaleString('ru-RU')}</small></button>)}</div>
      </>}
    </div>}
    {mode==='map' && <details className="map-connections"><summary>Связи материалов и задач</summary>
      <p>Показаны только сохранённые ссылки на материалы исследования и задачи спринтов.</p>
      {state.analysisEditor.value.findings.flatMap(finding=>finding.cited_source_ids.map(sourceId=>({finding,source:state.materials.find(material=>material.code===sourceId)}))).filter(link=>link.source).map(({finding,source})=><p key={finding.id+source!.id}>{source!.title} → {finding.text}</p>)}
      {sprints.flatMap(sprint=>sprint.items.map(item=><p key={sprint.id+item.id}>{sprint.title} → {item.title}</p>))}
      {!state.analysisEditor.value.findings.some(f=>f.cited_source_ids.some(id=>state.materials.some(material=>material.code===id))) && !sprints.some(s=>s.items.length) && <p>Сохранённых связей пока нет.</p>}
    </details>}
    <div className="map-info"><h2>{stage?.title ?? 'Последние изменения'}</h2>
      {stage && <button onClick={() => select('')}>Все этапы</button>}
      {stage && <button onClick={() => selected === 'canvas' ? show(true) : actions.openTool(tool ?? (selected === 'sprint' ? 'sprints':'overview'))}>
        {selected === 'canvas' ? 'Открыть Lean Canvas' : 'К источнику'} ↗</button>}
      {module && <button onClick={() => actions.openArtifactHistory(module)}>Сравнить версии</button>}
    </div>
    <div className="map-date-filter" role="group" aria-label="Период изменений">
      <span>С <RussianDateInput aria-label="Начало периода" value={fromDate} onChange={v=>{setFromDate(v);extend(12)}}/></span>
      <span>По <RussianDateInput aria-label="Конец периода" value={toDate} onChange={v=>{setToDate(v);extend(12)}}/></span>
      {fromDate && toDate && fromDate>toDate && <p role="alert">Конец периода раньше начала.</p>}
      {(fromDate || toDate) && <button onClick={()=>{setFromDate('');setToDate('');extend(12)}}>Всё время</button>}
    </div>
    {partial && <p role="status">Не удалось загрузить версии документов. <button onClick={loadOlder}>Повторить</button></p>}
    {hasOlder && !partial && <p role="status">Показаны загруженные версии документов. <button disabled={loading} onClick={loadOlder}>{loading ? 'Загружаем историю…' : 'Загрузить более ранние версии'}</button></p>}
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
