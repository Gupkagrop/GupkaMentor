import { useEffect, useRef, useState } from 'react'
import { apiDownload, apiRequest } from '../api/client'
import { triggerBlobDownload } from '../api/projects'
import type { ProjectOut } from '../api/types'
import { ShareSettings } from './ShareSettings'
import { Modal, useAction } from './Actions'
import { useResource } from './useResource'

type Hub = {activity_weeks:{week_start:string;events_count:number}[]}
type Pulse = { is_solo:boolean; agent_ready_tasks_count:number; total_open_tasks_count:number; cited_versions_count:number; total_versions_count:number; open_retro_commitments:number }

export function ProjectTabs({archive,toggle}:{archive:boolean;toggle:(v:boolean)=>void}) {
  const { data } = useResource<Hub>('/projects/hub')
  const weeks = data?.activity_weeks.slice(-8) ?? []
  const peak = Math.max(1,...weeks.map(w=>w.events_count))
  return <div className="ev-row ev-summary">
    <button aria-pressed={!archive} onClick={()=>toggle(false)}>Активные</button>
    <button aria-pressed={archive} onClick={()=>toggle(true)}>Архив</button>
    {weeks.length>0 && <><div className="ev-weeks" role="img" aria-label={weeks.map(w=>w.week_start+' · '+w.events_count).join(', ')}>
      {weeks.map(w=><span key={w.week_start} title={w.week_start+' · '+w.events_count}
        style={{height:Math.max(3,38*w.events_count/peak),opacity:w.events_count?1:.2}}/>)}
    </div><small>За 8 недель · {weeks.reduce((n,w)=>n+w.events_count,0)} событий</small></>}
  </div>
}

export function ProjectActions({project,refresh}:{project:ProjectOut;refresh:()=>void}) {
  const [open,set] = useState(false)
  const [confirm,ask] = useState<string|null>(null)
  const action = useAction()
  const path = '/projects/'+encodeURIComponent(project.id)
  function change(kind:string) {
    void action.run(async () => {
      if (kind==='delete') await apiRequest(path,{method:'DELETE',body:{confirm_title:confirm}})
      else await apiRequest(path+'/'+kind,{method:'POST',body:{}})
      set(false)
      refresh()
    })
  }
  return <>
    <button className="ev-button" aria-label={'Действия · '+project.title} onClick={()=>{ask(null);set(true)}}>•••</button>
    {open && <Modal title={project.title} close={()=>set(false)} busy={action.busy}>
      {confirm===null ? <div className="ev-row">
        <button disabled={action.busy} onClick={()=>change('duplicate')}>Создать копию</button>
        {project.role==='owner' && <>
          <button disabled={action.busy} onClick={()=>change(project.archived_at?'unarchive':'archive')}>{project.archived_at?'Восстановить':'В архив'}</button>
          {project.archived_at
            ? <button className="ev-danger" disabled={action.busy} onClick={()=>ask('')}>Удалить проект</button>
            : <p>Проект можно восстановить из архива. Окончательное удаление доступно только там.</p>}
        </>}
      </div> : <>
        <label>Для удаления без возможности восстановления введите «{project.title}»
          <input value={confirm} onChange={e=>ask(e.target.value)}/></label>
        <footer><button onClick={()=>ask(null)}>Отмена</button>
          <button className="ev-danger" disabled={action.busy||confirm!==project.title} onClick={()=>change('delete')}>Удалить навсегда</button></footer>
      </>}
      {action.notice}
    </Modal>}
  </>
}

export function ProjectPulse({project}:{project:ProjectOut}) {
  const path = '/projects/'+encodeURIComponent(project.id)
  const section = useRef<HTMLElement>(null)
  const [nearViewport, setNearViewport] = useState(false)
  const {data,error,reload} = useResource<Pulse>(nearViewport ? path+'/pulse' : null)
  const action = useAction()
  useEffect(() => {
    if (!section.current || nearViewport) return
    if (typeof IntersectionObserver === 'undefined') {
      setNearViewport(true)
      return
    }
    const observer = new IntersectionObserver(entries => {
      if (entries.some(entry => entry.isIntersecting)) {
        setNearViewport(true)
        observer.disconnect()
      }
    }, { rootMargin: '160px' })
    observer.observe(section.current)
    return () => observer.disconnect()
  }, [nearViewport])
  return <section ref={section} className="ev-row ev-summary" aria-label="Готовность проекта">
    {data && <>
      <strong>{data.is_solo?'Соло':'Команда'}</strong>
      <span>Версии с источниками · {data.cited_versions_count}/{data.total_versions_count}</span>
      <span>Задачи для агента · {data.agent_ready_tasks_count}/{data.total_open_tasks_count}</span>
      <span>Открыто после ретро · {data.open_retro_commitments}</span>
    </>}
    {error && <button onClick={reload}>Повторить загрузку показателей</button>}
    {project.role==='owner' && <ShareSettings path={path}/>}
    <button disabled={action.busy} onClick={()=>action.run(async()=>{
      const file = await apiDownload(path+'/export?format=agent_spec')
      triggerBlobDownload(file.blob,'SPEC.md')
    })}>Скачать SPEC.md</button>{action.notice}
  </section>
}
