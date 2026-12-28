import {useEffect,useRef} from 'react'
import {readLocalDraft,storeLocalDraft} from '../api/client'
import { Favorite, useNavigation } from '../platform/NavigationContext'
import { House, Menu } from 'lucide-react'
import { MAX_PROJECT_MEMBERS } from '../api/members'
import { projectApi } from '../api/projects'
import { Icon } from './Icon'
import { isTheoryTab, type ToolId } from './panels'
import { ProjectSwitcher } from './ProjectSwitcher'
import { getSidebarGroups, getWorkspaceTool } from './toolRegistry'
import { useWorkspaceContext } from './WorkspaceContext'

/** Левая навигационная панель (320:3) с переключателем проекта, командой и инструментами. */
export function WorkspaceSidebar() {
  const { state, actions, meta } = useWorkspaceContext()
  const { collapsed, isCompactViewport, mobileNavOpen, project, members, selectedTool, scope, visiblePanels } = state

  function closeCompactNav() {
    if (isCompactViewport) actions.closeMobileNav(false)
  }

  const swipe=useRef<{x:number;y:number}|null>(null)
  const nav = useNavigation()
  const sidebarGroups = getSidebarGroups()
  const recentKey='gm.recent.projects.'+state.profile.id
  useEffect(()=>{
    const ids=(readLocalDraft(recentKey)??'').split(',').filter(id=>id&&id!==project.id)
    storeLocalDraft(recentKey,[project.id,...ids].slice(0,8).join(','))
  },[recentKey,project.id])
  async function recentProjects(){
    const projects=await projectApi.listProjects()
    const ids=(readLocalDraft(recentKey)??'').split(',')
    const rank=(id:string)=>ids.includes(id)?ids.indexOf(id):ids.length
    return [...projects].sort((a,b)=>rank(a.id)-rank(b.id))
  }

  function navigationButton(tool: ToolId) {
    const descriptor = getWorkspaceTool(tool)
    const theory = isTheoryTab(tool)
    const label = theory ? 'Теория' : descriptor.label
    const selected = theory ? Boolean(selectedTool && isTheoryTab(selectedTool)) : selectedTool === tool
    return (
      <button
        key={tool}
        type="button"
        className={`workspace-nav-item workspace-nav-item--${tool}`}
        data-companion={
          tool === 'trainer' &&
          Boolean(scope) &&
          selectedTool !== tool &&
          visiblePanels.some(panel => panel.active === tool)
            ? 'true'
            : undefined
        }
        aria-current={selected ? 'page' : undefined}
        title={label}
        onClick={() => {
          theory ? actions.openTheory() : actions.openTool(tool)
          closeCompactNav()
        }}
      >
        <Icon name={descriptor.navIcon ?? descriptor.icon} />
        <span>{label}</span>
      </button>
    )
  }

  return (
    <aside
      className="workspace-sidebar"
      onTouchStart={e=>{
        const t=e.touches[0]
        swipe.current=mobileNavOpen&&e.touches.length===1?{x:t.clientX,y:t.clientY}:null
      }}
      onTouchCancel={()=>{swipe.current=null}}
      onTouchEnd={e=>{
        const start=swipe.current
        swipe.current=null
        const end=e.changedTouches[0]
        if(start&&end&&start.x-end.clientX>72&&Math.abs(start.y-end.clientY)<35) actions.closeMobileNav(true)
      }}
      id="workspace-sidebar-drawer"
      aria-label={isCompactViewport ? 'Навигация проекта' : undefined}
      inert={isCompactViewport && !mobileNavOpen}
    >
      <div className="workspace-brand">
        <strong className="workspace-brand-wordmark">GupkaMentor</strong>
        <span className="workspace-brand-monogram" aria-hidden="true">G</span>
        {isCompactViewport && (
          <button
            ref={meta.mobileNavCloseRef}
            type="button"
            className="workspace-sidebar-close"
            aria-label="Закрыть меню навигации"
            onClick={() => actions.closeMobileNav(true)}
          >
            ✕
          </button>
        )}
      </div>
      {!isCompactViewport && (
        <button
          type="button"
          className="workspace-sidebar-handle"
          aria-label={collapsed ? 'Развернуть меню' : 'Свернуть меню'}
          aria-expanded={!collapsed}
          onClick={() => actions.setCollapsed(current => !current)}
        >
          {collapsed ? '›' : '‹'}
        </button>
      )}
      {actions.onDashboard && (
        <button className="workspace-home" onClick={() => {
          closeCompactNav()
          actions.onDashboard?.()
        }} title="Рабочий центр" aria-label="Рабочий центр">
          <House size={17} /><span>Рабочий центр</span>
        </button>
      )}
      {nav && <button className="workspace-home" aria-label="Все разделы" title="Все разделы"
        onClick={() => { closeCompactNav(); nav.open() }}><Menu size={17} /><span>Все разделы</span></button>}
      <div className="workspace-project-bar">
        <ProjectSwitcher
          currentProject={project}
          collapsed={!isCompactViewport && collapsed}
          onLoadProjects={recentProjects}
          onSelectProject={item => {
            if (item.id !== project.id) actions.onSelectProject?.(item)
            closeCompactNav()
          }}
          onCreateProject={() => {
            actions.onCreateProject?.()
            closeCompactNav()
          }}
          onOpenProjects={() => {
            actions.onProjects?.()
            closeCompactNav()
          }}
        />
        <Favorite id={'project:' + project.id} label={project.title} />
        <button
          type="button"
          className="workspace-team-button"
          title={`Команда проекта (${members.length} / ${MAX_PROJECT_MEMBERS})`}
          aria-label={`Команда проекта (${members.length} из ${MAX_PROJECT_MEMBERS})`}
          onClick={() => actions.setTeamModalOpen(true)}
        >
          <Icon name="team" />
          <span>{members.length}/{MAX_PROJECT_MEMBERS}</span>
        </button>
      </div>
      {isCompactViewport && (
        <nav className="workspace-mobile-quick-links" aria-label="Разделы платформы">
          <a
            href="/projects"
            className="workspace-quick-link"
            onClick={event => {
              if (actions.onProjects && event.button === 0 && !event.metaKey && !event.ctrlKey && !event.shiftKey && !event.altKey) {
                event.preventDefault()
                closeCompactNav()
                actions.onProjects()
              }
            }}
          >
            ← Все проекты
          </a>
          <a
            href="/chat"
            className="workspace-quick-link"
            onClick={event => {
              if (actions.onOpenChat && event.button === 0 && !event.metaKey && !event.ctrlKey && !event.shiftKey && !event.altKey) {
                event.preventDefault()
                closeCompactNav()
                actions.onOpenChat()
              }
            }}
          >
            Свободный чат
          </a>
        </nav>
      )}
      <nav className="workspace-nav" id="workspace-project-navigation" aria-label="Инструменты проекта">
        {navigationButton('overview')}
        {sidebarGroups.map(group => (
          <section key={group.id} aria-label={group.label}>
            <h2>{nav && (!collapsed || isCompactViewport) ?
              <button type="button" className="gm-project-group"
                aria-expanded={!nav.layout.collapsed.includes(group.id)}
                onClick={() => nav.update({ list: 'collapsed', key: group.id })}>
                {group.label}<span aria-hidden="true">{nav.layout.collapsed.includes(group.id) ? '+' : '−'}</span>
              </button> : group.label}</h2>
            {(!nav?.layout.collapsed.includes(group.id) || collapsed && !isCompactViewport) && group.items.map(navigationButton)}
          </section>
        ))}
      </nav>
      <nav className="workspace-nav workspace-nav--footer" aria-label="Помощь">
        {navigationButton('theory-ikr')}
        {navigationButton('trainer')}
      </nav>
    </aside>
  )
}
