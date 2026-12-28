import { trackGoal } from './analytics'
import { useResource } from './platform/useResource'
import { useState, type FormEvent } from 'react'
import routeIcon from '../project-route.svg'
import workspaceIcon from '../project-workspace.svg'
import trainerIcon from '../project-trainer.svg'
import type { Profile } from './api/account'
import { projectApi, projectDescriptionLimit } from './api/projects'
import { ApiError, errorMessage } from './api/client'
import type { AuthTokenResponse, ProjectOut } from './api/types'
import { AppShell } from './platform/AppShell'
import type { Route } from './router'
import { BackButton, Field, PrimaryButton } from './ui'

const benefits = [
  ['Персональный маршрут', 'План работы над проектом с учётом вашего опыта.', routeIcon],
  ['Рабочее пространство', 'Все инструменты продуктовой разработки в одном месте.', workspaceIcon],
  ['ИИ-тренер', 'Помощь на каждом этапе создания продукта.', trainerIcon],
]

type ProjectCreationProps = {
  profile: Profile
  activeRoute?: Route
  onNavigate?: (path: string) => void
  onBack: () => void
  onComplete: (project: ProjectOut) => void
  onProjects?: () => void
  onLogout?: () => void
  onProfileChange?: (next: AuthTokenResponse) => void
  onAccountDeleted?: () => void
  onUnauthorized?: () => void
}

export function ProjectCreation({
  profile,
  activeRoute,
  onNavigate,
  onBack,
  onComplete,
  onProjects,
  onLogout,
  onProfileChange,
  onAccountDeleted,
  onUnauthorized,
}: ProjectCreationProps) {
  const existing = new URLSearchParams(window.location.search).get('start') === 'existing'
  const [project, setProject] = useState({
    name: '',
    description: '',
  })
  const {data:templates} = useResource<{id:string;title:string;description:string}[]>('/projects/templates')
  const [template,pick] = useState('')
  const [submitted, setSubmitted] = useState(false)
  const [saving, setSaving] = useState(false)
  const [notice, setNotice] = useState('')
  const nameError = submitted && !project.name.trim() ? 'Введите название проекта.' : undefined

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (saving) return

    setSubmitted(true)
    setNotice('')
    if (!project.name.trim()) {
      document.getElementById('project-name')?.focus()
      return
    }

    setSaving(true)
    try {
      const created = await projectApi.createProject({ title: project.name, description: project.description, template_id:template || undefined })
      trackGoal('project_created')
      onComplete(created)
    } catch (error) {
      if (error instanceof ApiError && error.status === 401) onUnauthorized?.()
      else setNotice(errorMessage(error, 'Не удалось создать проект. Попробуйте ещё раз.'))
    } finally {
      setSaving(false)
    }
  }

  return (
    <AppShell
      profile={profile}
      activeRoute={activeRoute}
      onNavigate={onNavigate}
      onProjects={onProjects}
      onLogout={onLogout}
      onProfileChange={onProfileChange}
      onAccountDeleted={onAccountDeleted}
    >
      <div className="project-layout">
          <section className="project-card" aria-labelledby="project-title">
            <h1 id="project-title">{existing ? 'Добавьте свой проект' : 'Создайте проект'}</h1>
            <p className="project-intro">{existing ? 'Укажите название и опишите текущую работу. Позже добавьте материалы и задачи в рабочем пространстве.' : 'Укажите название и при желании добавьте краткое описание проекта.'}</p>
            <form className="project-form" noValidate onSubmit={submit}>
              {templates?.length ? <label className="ev-field">Начало работы
                <select value={template} onChange={e=>pick(e.target.value)}>
                  <option value="">С нуля</option>
                  {templates.map(t=><option key={t.id} value={t.id}>{t.title}</option>)}
                </select>
                {templates.find(t=>t.id===template)?.description}
              </label> : null}
              <Field id="project-name" name="projectName" label="Название проекта" required maxLength={200}
                placeholder="Введите название проекта" value={project.name} error={nameError}
                onChange={event => {
                  setProject({ ...project, name: event.target.value })
                  setNotice('')
                }} />
              <div className="project-description">
                <div className="project-description-label">
                  <label htmlFor="project-description">Описание</label>
                  <span id="project-description-optional">необязательно</span>
                </div>
                <textarea id="project-description" name="projectDescription" maxLength={projectDescriptionLimit}
                  aria-describedby="project-description-optional project-description-count"
                  placeholder="Кратко опишите идею вашего проекта" value={project.description}
                  onChange={event => {
                    setProject({ ...project, description: event.target.value })
                    setNotice('')
                  }} />
                <span className="project-counter" id="project-description-count">
                  {project.description.length} / {projectDescriptionLimit}
                </span>
              </div>
              <div className="project-actions">
                <BackButton onClick={onBack} />
                <PrimaryButton type="submit" disabled={saving} aria-busy={saving}>{saving ? 'Создаём…' : 'Создать проект'}</PrimaryButton>
              </div>
              {notice && <p className="project-notice field-error" role="alert">{notice}</p>}
            </form>
          </section>
          <aside className="project-benefits" aria-labelledby="project-benefits-title">
            <h2 id="project-benefits-title">Что вас ждёт</h2>
            <ul>
              {benefits.map(([title, detail, icon]) => (
                <li key={title}>
                  <div className="project-benefit-icon"><img src={icon} alt="" aria-hidden="true" /></div>
                  <div>
                    <p>{title}</p>
                    <p className="project-benefit-detail">{detail}</p>
                  </div>
                </li>
              ))}
            </ul>
          </aside>
        </div>
    </AppShell>
  )
}
