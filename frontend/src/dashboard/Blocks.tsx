import { useState } from 'react'
import { ArrowUpRight, ChevronRight, Folder, Plus, SlidersHorizontal } from 'lucide-react'
import { ApiError } from '../api/client'
import { backlogApi, BACKLOG_PRIORITY_LABELS, BACKLOG_STATUS_LABELS } from '../api/backlog'
import type { BacklogStatus, ProjectOut, SprintOut } from '../api/types'
import { navigate } from '../router'
import { taskPath, type Assignment, type TaskPage } from '../api/hub'
import { useResource } from '../platform/useResource'

function problem(error: unknown) {
  if (error instanceof ApiError) {
    if (error.status === 404) return 'Доступ к проекту изменился.'
    if (error.status === 403) return 'Недостаточно прав для этого действия.'
    if (error.code === 'PROJECT_ARCHIVED') return 'Проект перенесён в архив.'
    if (error.status === 409) return 'Задача уже изменена. Обновите список перед правкой.'
  }
  return 'Не удалось получить ответ сервера. Проверьте соединение.'
}

function Notice({ message, retry }: { message: string; retry: () => void }) {
  return <p className="dc-state" role="alert">{message} <button onClick={retry}>Обновить</button></p>
}

export function Projects({ projects }: { projects: ProjectOut[] }) {
  const ready = projects.filter(p => p.onboarding_completed).slice(0, 4)
  const drafts = projects.filter(p => !p.onboarding_completed)
  return <section className="dc-recent">
    <div className="dc-heading"><h2>Недавние проекты</h2><a href="/projects">Все <ArrowUpRight /></a></div>
    {!ready.length && <p className="dc-state">Здесь появятся настроенные проекты.</p>}
    {ready.map(p => <button key={p.id} onClick={() => navigate('/projects/' + p.id)}>
      <span className="dc-folder"><Folder /></span><span>{p.title}</span><ChevronRight />
    </button>)}
    {drafts.length > 0 && <h3>Завершить настройку</h3>}
    {drafts.map(p => <a key={p.id} href={'/projects/' + p.id + '/onboarding'}>{p.title} <ChevronRight /></a>)}
    <a className="dc-add" href="/projects/new"><Plus /> Создать проект</a>
  </section>
}

function TaskRow({ task, retry }: { task: Assignment; retry: () => void }) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  async function change(status: BacklogStatus) {
    setBusy(true)
    try {
      await backlogApi.update(task.project_id, task.id, { status, expected_version: task.version })
      retry()
    } catch (reason) {
      setError(problem(reason))
      setBusy(false)
      if (reason instanceof ApiError && [403,404,409].includes(reason.status)) retry()
    }
  }
  const link = '/projects/' + task.project_id + '?tool=backlog&item=' + encodeURIComponent(task.id)
  return <li>
    <div className="dc-row">
      <button className="dc-task" onClick={() => navigate(link)}>
        <strong>{task.title}</strong>
        <small>{task.project_title}{task.sprint_title && ' · ' + task.sprint_title}{task.due_date && ' · Срок ' + task.due_date}</small>
      </button>
      <span className={'dc-priority dc-' + task.priority}>{BACKLOG_PRIORITY_LABELS[task.priority]}</span>
      <select aria-label={'Статус задачи «' + task.title + '»'} value={task.status}
        disabled={busy || Boolean(error)} data-status={task.status}
        onChange={event => void change(event.target.value as BacklogStatus)}>
        {Object.entries(BACKLOG_STATUS_LABELS).map(([id, label]) => <option value={id} key={id}>{label}</option>)}
      </select>
    </div>
    {busy && <span role="status">Сохраняем…</span>}
    {error && <Notice message={error} retry={retry} />}
  </li>
}

export function Tasks({projects,refreshHub}:{projects?:ProjectOut[];refreshHub:()=>void}) {
  const [status,filter] = useState('all')
  const [selected,pick] = useState('')
  const [priority,rank] = useState('')
  const [sprint,choose] = useState('')
  const [due,chooseDue] = useState('')
  const [offset,page] = useState(0)
  const project = !projects || projects.some(p=>p.id===selected) ? selected : ''
  const sprints = useResource<SprintOut[]>(project?'/projects/'+encodeURIComponent(project)+'/sprints':null)
  const {data,error,reload} = useResource<TaskPage>(taskPath({project,priority,sprint,status,due,offset}))
  const retry = () => {
    if (offset && data?.items.length===1) page(offset-20)
    else reload()
    refreshHub()
  }
  return <section className="dc-tasks">
    <div className="dc-heading">
      <h2>Мои задачи</h2>
      <label className="dc-filter"><SlidersHorizontal/>
        <select aria-label="Проект" value={project} onChange={e=>{pick(e.target.value);choose('');page(0)}}>
          <option value="">Все проекты</option>
          {projects?.filter(p=>p.onboarding_completed).map(p=><option value={p.id} key={p.id}>{p.title}</option>)}
        </select>
      </label>
    </div>
    <div className="dc-tabs">
      {Object.entries({all:'Все',todo:'К выполнению',in_progress:'В работе',done:'Готовые'}).map(([id,title])=>
        <button key={id} aria-pressed={status===id} onClick={()=>{filter(id);page(0)}}>{title}</button>)}
    </div>
    <div className="dc-filter">
      <select aria-label="Приоритет" value={priority} onChange={e=>{rank(e.target.value);page(0)}}>
        <option value="">Все приоритеты</option>
        {Object.entries(BACKLOG_PRIORITY_LABELS).map(([id,label])=><option value={id} key={id}>{label}</option>)}
      </select>
      <select aria-label="Срок" value={due} onChange={e=>{chooseDue(e.target.value);page(0)}}>
        <option value="">Любой срок</option><option value="overdue">Просроченные</option><option value="week">В ближайшие 7 дней</option><option value="none">Без срока</option>
      </select>
      {!!sprints.data?.length && <select aria-label="Спринт" value={sprint} onChange={e=>{choose(e.target.value);page(0)}}>
        <option value="">Все спринты</option>{sprints.data.map(s=><option value={s.id} key={s.id}>{s.title}</option>)}
      </select>}
      {sprints.error && <button onClick={sprints.reload}>Повторить загрузку спринтов</button>}
    </div>
    {error ? <Notice message={error} retry={reload}/> : !data ? <p role="status">Загружаем задачи…</p> :
      data.items.length ? <ul>{data.items.map(task=><TaskRow key={task.id} task={task} retry={retry}/>)}</ul> :
        <p className="dc-state">Задач в этом списке пока нет.</p>}
    <div className="dc-filter">
      {offset>0 && <button onClick={()=>page(offset-20)}>Назад</button>}
      {data && offset+data.limit<data.total && <button onClick={()=>page(offset+data.limit)}>Далее</button>}
    </div>
  </section>
}
