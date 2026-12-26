import { checkProject } from './projectChecks'
import { useEffect, useState } from 'react'
import { apiRequest, errorMessage } from '../api/client'
import type { ArtifactVersionDetail, TrainerMode } from '../api/types'
import { useResource } from '../platform/useResource'
import { useWorkspaceContext } from './WorkspaceContext'
import type { StageId } from './panels'
import './projectLab.css'

type Item = {id:string; text:string; target:string; author_id:string; mention:string|null; created_at:string}
type Feed = { items:Item[]; online:string[] }
const targets:Record<string,string> = {overview:'Общее',ikr:'ИКР',research:'Исследование',smarter:'SMARTER',canvas:'Lean Canvas',story_map:'Истории',backlog:'Бэклог',sprints:'Спринты'}

export function Discussion(){
 const {state:s}=useWorkspaceContext()
 const path='/projects/'+s.project.id+'/discussion'
 const {data,reload,error}=useResource<Feed>(path)
 const [target,choose]=useState('overview')
 const [text,edit]=useState('')
 const [mention,set]=useState('')
 const [issue,fail]=useState('')
 const [busy,lock]=useState(false)
 useEffect(()=>{
   const refresh=()=>{if(!document.hidden && navigator.onLine) reload()}
   const timer=setInterval(refresh,30000)
   document.addEventListener('visibilitychange',refresh)
   return ()=>{clearInterval(timer);document.removeEventListener('visibilitychange',refresh)}
 },[reload])
 const names=new Map(s.members.map(m=>[m.user_id,m.name]))
 const labels={...targets,...Object.fromEntries(s.backlog.map(t=>['task:'+t.id,t.title]))}
 async function submit(){
   if(busy||!text.trim())return
   lock(true);fail('')
   try{
     await apiRequest(path,{method:'POST',body:{target,text,mention:mention||null}})
     edit('');set('');reload()
   }catch(e){fail(errorMessage(e,'Не удалось опубликовать комментарий.'))}
   finally{lock(false)}
 }
 return <details className="project-lab">
  <summary>Обсуждение · {data?.online.length??'—'} в обзоре</summary>
  <p>{data?.online.map(id=>names.get(id)).filter(Boolean).join(', ')}</p>
  <form onSubmit={e=>{e.preventDefault();void submit()}}>
   <fieldset disabled={busy}>
    <label>Раздел или задача<select value={target} onChange={e=>choose(e.target.value)}>{Object.entries(labels).map(([k,v])=><option key={k} value={k}>{v}</option>)}</select></label>
    <label>Упомянуть<select value={mention} onChange={e=>set(e.target.value)}><option value="">Без упоминания</option>{s.members.filter(m=>m.user_id!==s.profile.id).map(m=><option key={m.user_id} value={m.user_id}>@{m.name}</option>)}</select></label>
    <textarea aria-label="Комментарий" placeholder="Напишите команде…" maxLength={1200} required value={text} onChange={e=>edit(e.target.value)}/>
    <button disabled={!text.trim()}>Опубликовать</button>
   </fieldset>
  </form>
  {(issue||error)&&<p role="alert">{issue||error} <button onClick={reload}>Обновить</button></p>}
  {data?.items.map(i=><article key={i.id}><small>{names.get(i.author_id)??'Бывший участник'} · {labels[i.target]??'Удалённая задача'} · {new Date(i.created_at).toLocaleString('ru-RU')}</small>
   <p>{i.mention && names.has(i.mention)?'@'+names.get(i.mention)+' ':''}{i.text}</p></article>)}
 </details>
}

export function ProjectLab(){
 const {state:s,actions:a}=useWorkspaceContext()
 const [idea,setIdea]=useState(s.project.description||s.project.title)
 const [audience,setAudience]=useState('')
 const [result,setResult]=useState('')
 const version=s.researchEditor.version??0
 const prev=useResource<ArtifactVersionDetail>(version>1?'/projects/'+s.project.id+'/artifacts/research_plan/versions/'+(version-1):null)
 const checks=checkProject(s,prev.data?.data.target_audience)
 if(s.project.archived_at)return null
 function propose(stage:StageId,text:string){
   const mode:TrainerMode=stage==='stories'?'story_map':stage==='research'?'research_plan':stage==='sprints'?'sprint':stage
   a.dispatchLayout({type:'open-trainer-beside',stage})
   if(s.isTablet)a.setTabletTrainerOpen(true)
   void a.send(text,undefined,[],false,{mode,activeField:null,style:'autonomous',preserveComposer:true})
 }
 return <>
  <details className="project-lab">
   <summary>Старт с идеи · подготовить черновик</summary>
   <label>Какую проблему решаете?<textarea maxLength={2500} value={idea} onChange={e=>setIdea(e.target.value)}/></label>
   <label>Для кого?<input maxLength={400} value={audience} onChange={e=>setAudience(e.target.value)}/></label>
   <label>Как поймёте, что получилось?<input maxLength={400} value={result} onChange={e=>setResult(e.target.value)}/></label>
   <p>Выберите шаг. Наставник предложит изменения в чате. Проверьте их перед применением.</p>
   {([['ikr','ИКР'],['research','План исследования'],['smarter','SMARTER']] as const).map(([stage,title])=><button key={stage} disabled={!!s.pendingDialog||![idea,audience,result].every(t=>t.trim())} onClick={()=>propose(stage,'Подготовь черновик «'+title+'». Идея: '+idea+'. Аудитория: '+audience+'. Результат: '+result+'. Сохрани существующие данные, не придумывай факты. Если не хватает данных, задай уточняющие вопросы.')}>{title} ↗</button>)}
  </details>
  <details className="project-lab"><summary>Проверка проекта · найдено {checks.length}</summary>
   {prev.error&&<p role="status">Прошлую аудиторию сравнить не удалось. <button onClick={prev.reload}>Повторить</button></p>}
   {!checks.length&&<p>По заполненным полям замечаний нет. Проверьте также готовность этапов ниже.</p>}
   {checks.map((c,i)=><article key={i}><p>{c.message}</p><button onClick={()=>a.openTool(c.stage)}>Открыть раздел</button>
    <button disabled={!!s.pendingDialog} onClick={()=>propose(c.stage,'Подготовь точечный черновик. '+c.message.slice(0,2000)+' Сохрани остальные данные. Если нужны факты, уточни их у меня.')}>Предложить правку</button></article>)}
  </details>
  {s.project.role && <Discussion/>}
 </>
}
