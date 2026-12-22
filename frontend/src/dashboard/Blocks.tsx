import { useCallback, useEffect, useState, type ReactNode } from 'react'
import { ArrowUpRight, ChevronRight, Folder, Plus, SlidersHorizontal } from 'lucide-react'
import { ApiError } from '../api/client'
import { backlogApi, BACKLOG_PRIORITY_LABELS, BACKLOG_STATUS_LABELS } from '../api/backlog'
import type { BacklogStatus, ProjectOut } from '../api/types'
import { navigate } from '../router'
import { assignments, recent, type Assignment } from './preview'

function problem(error: unknown) {
  if (error instanceof ApiError) {
    if (error.status === 404) return 'Доступ к проекту изменился.'
    if (error.status === 403) return 'Недостаточно прав для этого действия.'
    if (error.code === 'PROJECT_ARCHIVED') return 'Проект перенесён в архив.'
    if (error.status === 409) return 'Задача уже изменена. Обновите список перед правкой.'
  }
  return 'Не удалось получить ответ сервера. Проверьте соединение.'
}

export function Block<T>({ load, children, retry }: {
  load: (signal: AbortSignal) => Promise<T>
  children: (value: T) => ReactNode
  retry: () => void
}) {
  const [result, set] = useState<{ value: T } | { error: string }>()
  useEffect(() => {
    const controller = new AbortController()
    const { signal } = controller
    load(signal).then(value => {
      if (!signal.aborted) set({ value })
    }, reason => {
      if (!signal.aborted) set({ error: problem(reason) })
    })
    return () => controller.abort()
  }, [load])
  if (!result) return <p className="dc-state" role="status">Загрузка…</p>
  if ('error' in result) return <Notice message={result.error} retry={retry} />
  return children(result.value)
}

function Notice({ message, retry }: { message: string; retry: () => void }) {
  return <p className="dc-state" role="alert">{message} <button onClick={retry}>Обновить</button></p>
}

export function Projects({ projects }: { projects: ProjectOut[] }) {
  const ready = recent(projects.filter(p => p.onboarding_completed)).slice(0, 4)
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
        <small>{task.project_title}{task.sprint_title && ' · ' + task.sprint_title}</small>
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

export function Tasks({ projects, userId, retry }: {
  projects: ProjectOut[]; userId: string; retry: () => void
}) {
  const [filter, setFilter] = useState('open')
  const [project, setProject] = useState('')
  const [revision, refresh] = useState(0)
  const load = useAssignments(projects, userId)
  return <section className="dc-tasks">
    <div className="dc-heading">
      <h2>Мои задачи</h2>
      <label className="dc-filter"><SlidersHorizontal />
        <select aria-label="Проект" value={project} onChange={e => setProject(e.target.value)}>
          <option value="">Все проекты</option>
          {projects.filter(p => p.onboarding_completed).map(p => <option value={p.id} key={p.id}>{p.title}</option>)}
        </select>
      </label>
    </div>
    <div className="dc-tabs">
      {Object.entries({ open: 'Открытые', in_progress: 'В работе', done: 'Готовые', all: 'Все' }).map(([id, title]) =>
        <button key={id} aria-pressed={filter === id} onClick={() => setFilter(id)}>{title}</button>)}
    </div>
    <Block key={revision} load={load} retry={retry}>
      {rows => {
        const visible = rows.filter(t => (!project || project === t.project_id) &&
          (filter === 'open' ? t.status !== 'done' : filter === 'all' || t.status === filter))
        if (!visible.length) return <p className="dc-state">Задач в этом списке пока нет.</p>
        return <ul>{visible.map(task => <TaskRow key={task.id} task={task} retry={() => refresh(n => n + 1)} />)}</ul>
      }}
    </Block>
  </section>
}

function useAssignments(projects: ProjectOut[], userId: string) {
  return useCallback((signal: AbortSignal) => assignments(projects, userId, signal), [projects, userId])
}
