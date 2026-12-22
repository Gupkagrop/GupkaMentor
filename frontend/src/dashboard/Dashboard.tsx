import { useCallback, useRef, useState } from 'react'
import { ArrowRight, Bell, Boxes, Folder, House, Menu, MessageSquare, PanelLeft, Search, Shield, X } from 'lucide-react'
import { AccountMenu, type AccountMenuProps } from '../AccountMenu'
import { projectApi } from '../api/projects'
import type { ProjectOut } from '../api/types'
import { dashboardModule, getVisibleAppModules } from '../platform/appModules'
import { navigate } from '../router'
import { SkipLink, ThemeToggleButton } from '../ui'
import { toolIds, tools } from '../workspace/tools'
import { Block, Projects, Tasks } from './Blocks'
import { resumeDetails, resumeTarget } from './preview'
import './dashboard.css'

const icons = { home: House, projects: Folder, chat: MessageSquare, search: Search, bell: Bell, shield: Shield }

function Navigation({ profile }: AccountMenuProps) {
  const menu = useRef<HTMLDialogElement>(null)
  const modules = [dashboardModule, ...getVisibleAppModules(profile, 'desktop')]
  const links = modules.map(mod => {
    const Icon = icons[mod.icon]
    return <a key={mod.id} href={mod.href} title={mod.label} aria-label={mod.label}
      aria-current={mod.id === 'dashboard' ? 'page' : undefined}>
      <Icon /><span>{mod.label}</span>
    </a>
  })
  return <>
    <nav className="dc-rail" aria-label="Разделы">{links}</nav>
    <nav className="dc-bottom" aria-label="Быстрый доступ">
      {links.slice(0, 3)}
      <button onClick={() => menu.current?.showModal()}><Menu />Ещё</button>
    </nav>
    <dialog aria-label="Все разделы" ref={menu} className="dc-more"
      onClick={e => { if (e.target === e.currentTarget) menu.current?.close() }}>
      <div>
        <div className="dc-heading"><h2>Все разделы</h2>
          <button onClick={() => menu.current?.close()} aria-label="Закрыть меню"><X /></button>
        </div>
        {links}
      </div>
    </dialog>
  </>
}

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
  const [collapsed, setCollapsed] = useState(false)
  const [revision, setRevision] = useState(0)
  const retry = () => setRevision(n => n + 1)
  const userId = props.profile.id
  return <div className="dc" data-compact={collapsed}>
    <SkipLink />
    <header>
      <button className="dc-fold" aria-expanded={!collapsed} aria-label={collapsed ? 'Развернуть меню' : 'Свернуть меню'}
        onClick={() => setCollapsed(!collapsed)}><PanelLeft /></button>
      <a className="dc-logo" href="/">GupkaMentor</a>
      <ThemeToggleButton /><AccountMenu {...props} />
    </header>
    <Navigation profile={props.profile} />
    <main id="main-content" tabIndex={-1}>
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
    </main>
  </div>
}
