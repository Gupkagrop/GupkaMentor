import { readLocalDraft, storeLocalDraft } from '../api/client'
import { Fragment, lazy, Suspense, useState } from 'react'
import { apiRequest, errorMessage } from '../api/client'
import type { ProjectOut } from '../api/types'
import { ArrowRight, Boxes, MessageSquare } from 'lucide-react'
import type { AccountMenuProps } from '../AccountMenu'
import { AppShell } from '../platform/AppShell'
import { useResource } from '../platform/useResource'
import { actionPath, resumePath, type Hub } from '../api/hub'
import type { ProjectOverviewOut, WorkspaceOut } from '../api/types'
import { getRecommendedStepCopy } from '../api/projects'
import { navigate } from '../router'
import { resolveToolIdForModuleKey } from '../workspace/toolRegistry'
import { toolIds, tools } from '../workspace/tools'
import { Projects, Tasks } from './Blocks'
import {useHomeLayout,type Block} from './Customize'
import './dashboard.css'

const SharedWithMe=lazy(()=>import('../platform/SharedWithMe').then(m=>({default:m.SharedWithMe})))

function Resume({ hub }: {hub:Hub}) {
  const target = hub.resume_target
  const path = resumePath(target,hub.projects)
  const setup = path?.endsWith('/onboarding')
  const {data} = useResource<WorkspaceOut>(path && !setup ? path+'/workspace' : null)
  const {data:overview} = useResource<ProjectOverviewOut>(path && !setup ? path+'/overview' : null)
  const recommended = overview ? getRecommendedStepCopy(overview) : null
  const done = overview?.phases.reduce((count, phase)=>count+phase.done,0) ?? 0
  const total = overview?.phases.reduce((count, phase)=>count+phase.modules.length,0) ?? 0
  const tool = toolIds.find(key=>key===target?.active_tab_id) ?? resolveToolIdForModuleKey(target?.active_module_key)
  const last = target?.source==='last_opened'
  return <section className="dc-resume">
    <div className="dc-art" aria-hidden="true"/>
    {target && path ? <div>
      <small>{last?'Продолжить работу':'Недавно обновлено'}</small>
      <h2>{target.project_title}</h2>
      <p><Boxes/>{setup?'Завершите настройку':tool?tools[tool].label:'Обзор проекта'}</p>
      {data?.state.trainer_draft && <p>Черновик у наставника</p>}
      {data?.state.material_draft && <p>Черновик материала</p>}
      {overview && total>0 && <p>Заполнено разделов {done} из {total}</p>}
      {recommended && <p>Далее: {recommended.title}</p>}
      <ol className="dc-checklist" aria-label="Первые шаги проекта">
        <li>✓ Проект создан</li>
        <li>{setup?'○':'✓'} Настройка проекта</li>
        {overview && <li>{done>0?'✓':'○'} Первый заполненный раздел</li>}
      </ol>
      <button className="dc-key" onClick={()=>navigate(path)}>{last?'Продолжить':'Открыть проект'} <ArrowRight/></button>
    </div> : <div>
      <small>Начало работы</small><h2>{hub.projects.length?'Выберите проект':'Ваш первый проект'}</h2>
      <a className="dc-key" href={hub.projects.length?'/projects':'/projects/new'}>
        {hub.projects.length?'К проектам':'Создать проект'} <ArrowRight/>
      </a>
    </div>}
  </section>
}

const eventLabels:Record<string,string>={artifact_version_saved:'Сохранена версия документа',draft_applied:'Применён черновик',backlog_item_created:'Добавлена задача',backlog_status_changed:'Изменён статус задачи',sprint_started:'Начат спринт',sprint_completed:'Завершён спринт',team_review_created:'Создан обзор',member_joined:'Вступление в команду',project_unarchived:'Проект восстановлен'}
function RecentActions(){
  const {data,error}=useResource<{id:string;project_id:string;title:string;event_type:string;created_at:string}[]>('/projects/recent-actions')
  return <section className="dc-tasks"><h2>Последние действия</h2>
    {data?.length?<ul>{data.map(e=><li key={e.id}><a className="dc-task" href={'/projects/'+e.project_id}>
      <strong>{eventLabels[e.event_type]??'Изменение проекта'}</strong>
      <small>{e.title} · {new Date(e.created_at).toLocaleString('ru-RU',{dateStyle:'short',timeStyle:'short'})}</small></a></li>)}</ul>:
      <p role="status">{error||(data?'Ваши изменения в проектах появятся здесь.':'Загружаем историю…')}</p>}
  </section>
}

function Actions({hub}:{hub:Hub}) {
  const links = hub.action_items.filter(a=>a.kind!=='backlog').flatMap(a=>{
    const path = actionPath(a,hub.projects)
    return path ? [<li key={a.project_id+a.kind+a.id}>
      <button className="dc-task" onClick={()=>navigate(path)}>
        <strong>{a.title}</strong><small>{a.project_title} · {a.kind==='needs_review'?'Пересмотр':'Обязательство ретро'}</small>
      </button>
    </li>] : []
  })
  return links.length ? <section className="dc-tasks dc-actions"><h2>Требуют внимания</h2><ul>{links}</ul></section> : null
}

const tourSteps = [
  ['Начните с проекта', 'Создайте проект из идеи, перенесите описание существующей работы или откройте учебный пример.'],
  ['Выберите следующий шаг', 'В обзоре проекта показаны этапы и рекомендуемое действие. Начните с того, что уже известно.'],
  ['Проверьте предложение', 'Наставник подготовит черновик. Вы решаете, применять ли его к проекту.'],
]

function GettingStarted({userId,hasProjects}:{userId:string;hasProjects:boolean}) {
  const key=`gm.tour.${userId}`
  const [step,setStep]=useState(()=>{try{return readLocalDraft(key)==='done' ? -1 : 0}catch{return 0}})
  const [busy,setBusy]=useState(false)
  const [error,setError]=useState('')
  function finish(){try{storeLocalDraft(key,'done')}catch { /* Браузер может запретить сохранение. */ } setStep(-1)}
  async function demo(){
    if(busy)return
    setBusy(true);setError('')
    try {const project=await apiRequest<ProjectOut>('/projects/demo?filled=true',{method:'POST'});navigate('/projects/'+project.id+'?tool=overview')}
    catch(e){setError(errorMessage(e,'Не удалось открыть пример. Попробуйте ещё раз.'))}
    finally{setBusy(false)}
  }
  return <section className="dc-start" aria-labelledby="dc-start-title">
    <div className="dc-start-heading"><div><h2 id="dc-start-title">{hasProjects?'Начать ещё один проект':'Как вы хотите начать?'}</h2><p>Выберите удобный способ. Вернуться к другим вариантам можно позже.</p></div>
      {step<0 && <button onClick={()=>setStep(0)}>Показать знакомство</button>}
    </div>
    <details open={!hasProjects}><summary>{hasProjects?'Выбрать способ старта':'Варианты начала работы'}</summary><div className="dc-start-options">
      <a href="/projects/new?start=idea"><strong>У меня есть идея</strong><span>Опишите проблему и создайте первый проект.</span><ArrowRight/></a>
      <a href="/projects/new?start=existing"><strong>Уже работаю над проектом</strong><span>Добавьте описание и продолжите с нужного этапа.</span><ArrowRight/></a>
      <button disabled={busy} onClick={()=>void demo()}><strong>{busy?'Открываем пример…':'Хочу разобраться'}</strong><span>Откройте заполненный учебный проект.</span><ArrowRight/></button>
    </div>
    </details>
    {error && <p role="alert">{error}</p>}
    {step>=0 && <div className="dc-tour" aria-live="polite">
      <div><small>Знакомство · {step+1} из {tourSteps.length}</small><h3>{tourSteps[step][0]}</h3><p>{tourSteps[step][1]}</p></div>
      <div className="dc-tour-actions"><button onClick={finish}>Пропустить</button>{step>0 && <button onClick={()=>setStep(step-1)}>Назад</button>}<button onClick={()=>step===tourSteps.length-1?finish():setStep(step+1)}>{step===tourSteps.length-1?'Понятно':'Далее'}</button></div>
    </div>}
  </section>
}

export default function Dashboard(props:AccountMenuProps) {
  const {data,error,reload} = useResource<Hub>('/projects/hub')
  const [shared,setShared]=useState(()=>typeof window!=='undefined'&&new URLSearchParams(window.location.search).get('shared')==='1')
  const {controls,visible}=useHomeLayout(props.profile.id)
  const blocks:Record<Block,React.ReactNode>={
    start:data&&<GettingStarted userId={props.profile.id} hasProjects={data.projects.length>0}/>,
    resume:data&&<Resume hub={data}/>,
    projects:data&&<Projects projects={data.projects}/>,
    tasks:<Tasks projects={data?.projects} refreshHub={reload}/>,
    actions:data&&<Actions hub={data}/>,
    history:visible.includes('history')&&<RecentActions/>
  }
  return <AppShell {...props} mainClassName="gm-center">
    <div className="dc">
      <div className="dc-heading dc-title"><h1>Рабочий центр</h1>
        <a href="/chat" className="dc-chat"><MessageSquare/> Новый чат</a>
      </div>
      <div className="dc-options">
        {controls}
        <button className="dc-incoming" aria-expanded={shared} onClick={()=>setShared(!shared)}>{shared?'Вернуться к моим проектам':'Доступные мне проекты'}</button>
      </div>
      {shared?<Suspense fallback={<p role="status">Загружаем проекты…</p>}><SharedWithMe/></Suspense>:<>
      <div className="dc-grid">
        {data ? visible.map(id=><Fragment key={id}>{blocks[id]}</Fragment>) :
          error ? <p className="dc-state" role="alert">{error} <button onClick={reload}>Обновить</button> · <a href="/projects">К проектам</a></p> :
          <p role="status">Загружаем проекты…</p>}

      </div>
      </>}
    </div>
  </AppShell>
}
