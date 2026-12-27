import { checkProject } from './projectChecks'
import { readIdeaDraft, writeIdeaDraft } from './ideaDraft'
import { useState } from 'react'
import type { ArtifactVersionDetail, TrainerMode } from '../api/types'
import { useResource } from '../platform/useResource'
import { useWorkspaceContext } from './WorkspaceContext'
import { Discussion } from './Discussion'
import { ProjectActivity } from './ProjectActivity'
import type { StageId } from './panels'
import './projectLab.css'

export function ProjectLab(){
 const {state:s,actions:a}=useWorkspaceContext()
 const draftKey=`gm.idea.${s.profile.id}.${s.project.id}`
 const [draft,setDraft]=useState(()=>readIdeaDraft(draftKey,s.project.description||s.project.title))
 const [stored,setStored]=useState(true)
 const {idea,audience,result}=draft
 function updateDraft(patch:Partial<typeof draft>){
   const next={...draft,...patch};setDraft(next);setStored(writeIdeaDraft(draftKey,next))
 }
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
   <label>Какую проблему решаете?<textarea maxLength={2500} value={idea} onChange={e=>updateDraft({idea:e.target.value})}/></label>
   <label>Для кого?<input maxLength={400} value={audience} onChange={e=>updateDraft({audience:e.target.value})}/></label>
   <label>Как поймёте, что получилось?<input maxLength={400} value={result} onChange={e=>updateDraft({result:e.target.value})}/></label>
   <details className="project-lab-help"><summary>Что означают эти шаги?</summary><p>ИКР описывает желаемый идеальный результат. План исследования помогает проверить предположения. SMARTER превращает цель в измеримый план с проверкой результата.</p></details>
   <p>Ответы сохраняются в этом браузере. Выберите шаг и проверьте предложенный наставником черновик перед применением.</p>
   {!stored&&<p role="alert">Браузер не смог сохранить черновик. Не закрывайте страницу до отправки.</p>}
   {([['ikr','ИКР'],['research','План исследования'],['smarter','SMARTER']] as const).map(([stage,title])=><button key={stage} disabled={!!s.pendingDialog||![idea,audience,result].every(t=>t.trim())} onClick={()=>propose(stage,'Подготовь черновик «'+title+'». Идея: '+idea+'. Аудитория: '+audience+'. Результат: '+result+'. Сохрани существующие данные, не придумывай факты. Если не хватает данных, задай уточняющие вопросы.')}>{title} ↗</button>)}
  </details>
  <details className="project-lab"><summary>Проверка проекта · найдено {checks.length}</summary>
   {prev.error&&<p role="status">Прошлую аудиторию сравнить не удалось. <button onClick={prev.reload}>Повторить</button></p>}
   {!checks.length&&<p>По заполненным полям замечаний нет. Проверьте также готовность этапов ниже.</p>}
   {checks.map((c,i)=><article key={i}><p>{c.message}</p><button onClick={()=>a.openTool(c.stage)}>Открыть раздел</button>
    <button disabled={!!s.pendingDialog} onClick={()=>propose(c.stage,'Подготовь точечный черновик. '+c.message.slice(0,2000)+' Сохрани остальные данные. Если нужны факты, уточни их у меня.')}>Предложить правку</button></article>)}
  </details>
  {s.project.role && <><Discussion/><ProjectActivity/></>}
 </>
}
