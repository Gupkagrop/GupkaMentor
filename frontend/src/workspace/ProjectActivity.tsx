import { useState } from 'react'
import { useResource } from '../platform/useResource'
import { useWorkspaceContext } from './WorkspaceContext'

type Event = {id:string;event_type:string;actor_name:string|null;created_at:string}
type Timeline = {items:Event[];next_cursor:string|null;has_more:boolean}
const labels:Record<string,string> = {artifact_version_saved:'Изменён документ',draft_applied:'Применён черновик',backlog_item_created:'Добавлена задача',backlog_status_changed:'Изменён статус задачи',sprint_started:'Начат спринт',sprint_completed:'Завершён спринт',team_review_created:'Создан разбор',member_joined:'Присоединился участник',project_archived:'Проект в архиве',project_unarchived:'Проект восстановлен'}

export function ProjectActivity(){
 const {state:s}=useWorkspaceContext()
 const [cursor,setCursor]=useState<string|null>(null)
 const [stack,setStack]=useState<(string|null)[]>([])
 const [opened,open]=useState(false)
 const url='/projects/'+s.project.id+'/timeline?limit=20'+(cursor?'&cursor='+encodeURIComponent(cursor):'')
 const {data,error,loading,reload}=useResource<Timeline>(opened?url:null)
 return <details className="project-lab" onToggle={e=>open(e.currentTarget.open)}>
  <summary>История действий команды</summary>
  <p>Подтверждённые изменения участников проекта.</p>
  {loading&&<p role="status">Загрузка…</p>}
  {error&&<p role="alert">{error} <button type="button" onClick={reload}>Повторить</button></p>}
  {data&&!data.items.length&&<p>Пока нет событий.</p>}
  <ol>{data?.items.map(event=><li key={event.id}><strong>{labels[event.event_type]??'Событие проекта'}</strong> · {event.actor_name??'Участник'} · <time dateTime={event.created_at}>{new Date(event.created_at).toLocaleString('ru-RU')}</time></li>)}</ol>
  {stack.length>0&&<button type="button" onClick={()=>{setCursor(stack[stack.length-1]);setStack(stack.slice(0,-1))}}>Назад</button>}
  {data?.has_more&&data.next_cursor&&<button type="button" onClick={()=>{setStack([...stack,cursor]);setCursor(data.next_cursor)}}>Ранее</button>}
 </details>
}
