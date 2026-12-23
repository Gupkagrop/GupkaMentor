import { ArrowRight, Boxes, MessageSquare } from 'lucide-react'
import type { AccountMenuProps } from '../AccountMenu'
import { AppShell } from '../platform/AppShell'
import { useResource } from '../platform/useResource'
import { actionPath, resumePath, type Hub } from '../api/hub'
import type { WorkspaceOut } from '../api/types'
import { navigate } from '../router'
import { resolveToolIdForModuleKey } from '../workspace/toolRegistry'
import { toolIds, tools } from '../workspace/tools'
import { Projects, Tasks } from './Blocks'
import './dashboard.css'

function Resume({ hub }: {hub:Hub}) {
  const target = hub.resume_target
  const path = resumePath(target,hub.projects)
  const setup = path?.endsWith('/onboarding')
  const {data} = useResource<WorkspaceOut>(path && !setup ? path+'/workspace' : null)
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
      <button className="dc-key" onClick={()=>navigate(path)}>{last?'Продолжить':'Открыть проект'} <ArrowRight/></button>
    </div> : <div>
      <small>Начало работы</small><h2>{hub.projects.length?'Выберите проект':'Ваш первый проект'}</h2>
      <a className="dc-key" href={hub.projects.length?'/projects':'/projects/new'}>
        {hub.projects.length?'К проектам':'Создать проект'} <ArrowRight/>
      </a>
    </div>}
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

export default function Dashboard(props:AccountMenuProps) {
  const {data,error,reload} = useResource<Hub>('/projects/hub')
  return <AppShell {...props} mainClassName="gm-center">
    <div className="dc">
      <div className="dc-heading dc-title"><h1>Рабочий центр</h1>
        <a href="/chat" className="dc-chat"><MessageSquare/> Новый чат</a>
      </div>
      <div className="dc-grid">
        {data ? <><Resume hub={data}/><Projects projects={data.projects}/></> :
          error ? <p className="dc-state" role="alert">{error} <button onClick={reload}>Обновить</button> · <a href="/projects">К проектам</a></p> :
          <p role="status">Загружаем проекты…</p>}
        <Tasks projects={data?.projects} refreshHub={reload}/>
        {data && <Actions hub={data}/>}
      </div>
    </div>
  </AppShell>
}
