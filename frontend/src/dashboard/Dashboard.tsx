import { useCallback, useState } from 'react'
import { ArrowRight, Boxes, MessageSquare } from 'lucide-react'
import type { AccountMenuProps } from '../AccountMenu'
import { AppShell } from '../platform/AppShell'
import { projectApi } from '../api/projects'
import type { ProjectOut } from '../api/types'
import { navigate } from '../router'
import { toolIds, tools } from '../workspace/tools'
import { Block, Projects, Tasks } from './Blocks'
import { resumeDetails, resumeTarget } from './preview'
import './dashboard.css'

function Resume({ projects, userId, retry }: {
  projects: ProjectOut[]; userId: string; retry: () => void
}) {
  const target = resumeTarget(projects, userId)
  const id = target?.project_id
  const load = useCallback((signal: AbortSignal) => {
    if (!id) throw new Error('Проект для продолжения не выбран.')
    return resumeDetails(id, signal)
  }, [id])
  return <section className="dc-resume">
    <div className="dc-art" aria-hidden="true" />
    {target ? <Block load={load} retry={retry}>{detail => {
      const tool = toolIds.find(key => key === detail.active_tool)
      const last = target.source === 'last_opened'
      return <div>
        <small>{last ? 'Продолжить работу' : 'Недавно обновлено'}</small>
        <h2>{target.project_title}</h2>
        <p><Boxes />{tool ? tools[tool].label : 'Обзор проекта'}</p>
        {detail.has_trainer_draft && <p>Черновик у наставника</p>}
        {detail.has_material_draft && <p>Черновик материала</p>}
        <button className="dc-key" onClick={() => navigate('/projects/' + target.project_id)}>
          {last ? 'Продолжить' : 'Открыть проект'} <ArrowRight />
        </button>
      </div>
    }}</Block> : <div>
      <small>Начало работы</small><h2>{projects.length ? 'Завершите настройку' : 'Ваш первый проект'}</h2>
      <a className="dc-key" href={projects.length ? '/projects/' + projects[0].id + '/onboarding' : '/projects/new'}>
        {projects.length ? 'Продолжить' : 'Создать проект'} <ArrowRight />
      </a>
    </div>}
  </section>
}

export default function Dashboard(props: AccountMenuProps) {
  const [revision, setRevision] = useState(0)
  const retry = () => setRevision(n => n + 1)
  const userId = props.profile.id
  return <AppShell {...props} mainClassName="gm-center">
    <div className="dc">
      <div className="dc-heading dc-title"><h1>Рабочий центр</h1>
        <a href="/chat" className="dc-chat"><MessageSquare /> Новый чат</a>
      </div>
      <Block key={revision} load={projectApi.listProjects} retry={retry}>
        {projects => <div className="dc-grid">
          <Resume projects={projects} userId={userId} retry={retry} />
          <Projects projects={projects} />
          <Tasks projects={projects} userId={userId} retry={retry} />
        </div>}
      </Block>
      <footer>Демо · Сводка собрана на устройстве. Последний открытый проект запоминается до перезагрузки.</footer>
    </div>
  </AppShell>
}
