import { lazy, Suspense, useEffect, useLayoutEffect, useRef, useState } from 'react'
import { apiRequest, errorMessage } from '../api/client'
import { readLocalDraft, storeLocalDraft } from "../api/client"
import { Maximize,Minimize,Scan,Ellipsis } from 'lucide-react'
import { AppHeader, SkipLink } from '../ui'
import { WorkspaceSearch } from './WorkspaceSearch'
import { WorkspaceProvider, useWorkspaceContext, type WorkspaceProps } from './WorkspaceContext'
import { WorkspacePanel } from './WorkspacePanel'
import { WorkspaceSidebar } from './WorkspaceSidebar'
import { useWorkspaceInitialData } from './hooks/useWorkspaceData'
import { toolIds } from './tools'
import { useNavigation } from '../platform/NavigationContext'
import './workspace.css'
import './workspaceNarrowPanels.css'
import './projectView.css'

const ArtifactHistory = lazy(() => import('./ArtifactHistory').then(module => ({ default: module.ArtifactHistory })))
const TeamMembersModal = lazy(() => import('./TeamMembersModal').then(module => ({ default: module.TeamMembersModal })))
const TrainerPanel = lazy(() => import('./TrainerPanel').then(module => ({ default: module.TrainerPanel })))

export type { WorkspaceProps }

function WorkspaceLoadingView({
  profile,
  onProjects,
  onLogout,
  onProfileChange,
  onAccountDeleted,
}: Pick<WorkspaceProps, 'profile' | 'onProjects' | 'onLogout' | 'onProfileChange' | 'onAccountDeleted'>) {
  return (
    <div className="project-page">
      <SkipLink />
      <AppHeader
        profile={profile}
        onProjects={onProjects}
        onLogout={onLogout}
        onProfileChange={onProfileChange}
        onAccountDeleted={onAccountDeleted}
      />
      <main className="project-main" id="main-content" tabIndex={-1}>
        <section className="project-card" aria-label="Загрузка проекта">
          <p role="status">Загрузка рабочего пространства…</p>
        </section>
      </main>
    </div>
  )
}

function WorkspaceErrorView({
  profile,
  error,
  onRetry,
  onProjects,
  onLogout,
  onProfileChange,
  onAccountDeleted,
}: Pick<WorkspaceProps, 'profile' | 'onProjects' | 'onLogout' | 'onProfileChange' | 'onAccountDeleted'> & {
  error: string
  onRetry: () => void
}) {
  return (
    <div className="project-page">
      <SkipLink />
      <AppHeader
        profile={profile}
        onProjects={onProjects}
        onLogout={onLogout}
        onProfileChange={onProfileChange}
        onAccountDeleted={onAccountDeleted}
      />
      <main className="project-main" id="main-content" tabIndex={-1}>
        <section className="project-card" aria-labelledby="workspace-error-title">
          <h1 id="workspace-error-title">Не удалось открыть проект</h1>
          <p className="field-error" role="alert">{error}</p>
          <div className="projects-actions">
            <button type="button" className="primary-button" onClick={onRetry}>
              Повторить
            </button>
            {onProjects && (
              <button type="button" className="text-button" onClick={onProjects}>
                К проектам
              </button>
            )}
          </div>
        </section>
      </main>
    </div>
  )
}

export const MIN_SPLIT_PANE_PX = 340
export const WORKSPACE_SEARCH_HIGHLIGHT_MS = 2600

export type TrainerEventIndicator = 'draft' | 'reply' | null

/** Определяет индикатор события на кнопке «ИИ-тренер», когда панель или drawer скрыты. */
export function resolveTrainerEventIndicator(params: {
  isTrainerHidden: boolean
  hasPendingDraft: boolean
  hasUnreadReply: boolean
}): TrainerEventIndicator {
  if (!params.isTrainerHidden) return null
  if (params.hasPendingDraft) return 'draft'
  if (params.hasUnreadReply) return 'reply'
  return null
}

export function shouldCollapseSplitPanels(panelWidth: number, split: number): boolean {
  if (panelWidth <= 0) return false
  const narrowRatio = Math.min(split, 100 - split)
  return (Math.max(0, panelWidth - 8) * narrowRatio) / 100 < MIN_SPLIT_PANE_PX
}

function WorkspaceShell() {
  const { state, actions, meta } = useWorkspaceContext()
  const { closeMobileNav, openTool, setResearchTab } = actions
  const nav = useNavigation()
  const guard = nav?.guard
  useLayoutEffect(() => {
    if (!guard) return
    guard.current = path => {
      const [base, query] = path.split('?')
      if (base === '/projects/' + state.project.id) {
        const tool = toolIds.find(id => id === new URLSearchParams(query).get('tool'))
        if (tool) openTool(tool)
        return
      }
      actions.onNavigate?.(path)
    }
    return () => { guard.current = null }
  }, [guard, state.project.id, actions.onNavigate, openTool])
  const widthKey='gm.workspace.width.'+state.profile.id
  const [sidebarWidth,setSidebarWidth]=useState(()=>Math.max(190,Math.min(340,Number(readLocalDraft(widthKey))||220)))
  const [quiet,setQuiet]=useState(false)
  const [full,setFull]=useState(false)
  const [screenError,setScreenError]=useState(false)
  useEffect(()=>{
    const sync=()=>setFull(document.fullscreenElement===document.documentElement)
    const escape=(event:KeyboardEvent)=>{
      if(event.key==='Escape'&&!event.defaultPrevented&&!document.querySelector('dialog[open]')) setQuiet(false)
    }
    document.addEventListener('keydown',escape)
    document.addEventListener('fullscreenchange',sync)
    return ()=>{document.removeEventListener('keydown',escape);document.removeEventListener('fullscreenchange',sync)}
  },[])
  function resize(value:number){
    const clamped=Math.round(Math.max(190,Math.min(340,value)))
    setSidebarWidth(clamped)
    storeLocalDraft(widthKey,String(clamped))
  }
  const desktopCollapsed = !state.isCompactViewport && state.collapsed
  const root = useRef<HTMLDivElement>(null)
  useLayoutEffect(() => {
    const viewport = window.visualViewport
    const node = root.current
    if (!viewport || !node) return
    const sync = () => {
      if (viewport.scale === 1 && viewport.height < window.innerHeight - 80) {
        node.style.setProperty('--editor-height', viewport.height + 'px')
      } else {
        node.style.removeProperty('--editor-height')
      }
    }
    sync()
    viewport.addEventListener('resize', sync)
    return () => viewport.removeEventListener('resize', sync)
  }, [])

  const [visitError,setVisitError] = useState('')
  const [visitAttempt,retryVisit] = useState(0)
  useEffect(() => {
    const controller = new AbortController()
    const {signal} = controller
    const timer = window.setTimeout(()=>{
      void apiRequest('/projects/'+encodeURIComponent(state.project.id)+'/open',{method:'POST',signal})
        .then(()=>{ if (!signal.aborted) setVisitError('') })
        .catch(error=>{ if (!signal.aborted) setVisitError(errorMessage(error,'Не удалось запомнить открытие проекта.')) })
    },0)
    return ()=>{ window.clearTimeout(timer); controller.abort() }
  },[state.profile.id,state.project.id,visitAttempt])

  const searchTarget = useRef<string | null>(null)
  const openedSearchResult = useRef(false)
  const [showTools, setShowTools] = useState(false)
  const [narrowPanels, setNarrowPanels] = useState(false)
  const [panelWidth, setPanelWidth] = useState(0)
  const [unreadReplies, setUnreadReplies] = useState(0)
  const hasUnreadReply = unreadReplies > 0
  const seenTrainerTurnRef = useRef<{ dialogId: string | null; msgId: string | null; initialized: boolean }>({
    dialogId: null,
    msgId: null,
    initialized: false,
  })
  const narrowActiveButton = useRef<HTMLButtonElement>(null)
  const dividerRef = useRef<HTMLDivElement>(null)
  const pendingNarrowFocus = useRef<'collapse' | 'expand' | null>(null)
  const highlightedElRef = useRef<HTMLElement | null>(null)
  const highlightTimerRef = useRef<number | null>(null)

  const isTrainerVisible =
    state.isTablet && state.trainerInDrawer
      ? state.tabletTrainerOpen
      : state.renderedPanels.some(
          panel => panel.active === 'trainer' && (!narrowPanels || panel.id === state.layout.focused),
        )
  const isTrainerHidden = !isTrainerVisible
  const hasPendingDraft = Boolean(
    state.trainerDialog?.messages.some(
      msg => msg.role === 'trainer' && msg.draft?.status === 'pending' && !state.draftOperations.has(msg.draft.id),
    ),
  )
  const currentDialogId = state.trainerDialog?.id ?? null
  const lastTrainerMsgId = state.trainerDialog?.messages.filter(msg => msg.role === 'trainer').at(-1)?.id ?? null

  useEffect(() => {
    const prev = seenTrainerTurnRef.current
    if (!prev.initialized || prev.dialogId !== currentDialogId) {
      seenTrainerTurnRef.current = { dialogId: currentDialogId, msgId: lastTrainerMsgId, initialized: true }
      setUnreadReplies(0)
      return
    }
    if (lastTrainerMsgId && lastTrainerMsgId !== prev.msgId) {
      seenTrainerTurnRef.current = { dialogId: currentDialogId, msgId: lastTrainerMsgId, initialized: true }
      if (isTrainerHidden) {
        setUnreadReplies(count => count + 1)
      }
    }
  }, [currentDialogId, isTrainerHidden, lastTrainerMsgId])

  useEffect(() => {
    if (!isTrainerHidden && hasUnreadReply) {
      setUnreadReplies(0)
    }
  }, [hasUnreadReply, isTrainerHidden])

  const trainerIndicator = resolveTrainerEventIndicator({
    isTrainerHidden,
    hasPendingDraft,
    hasUnreadReply,
  })

  function renderTrainerBadge() {
    if (trainerIndicator === 'draft') {
      return <span className="workspace-trainer-event-badge">Черновик готов</span>
    }
    if (trainerIndicator === 'reply') {
      return <span className="workspace-trainer-event-badge" role="status" aria-label={`Новых ответов: ${unreadReplies}`}>{unreadReplies}</span>
    }
    if (state.pendingDialog && isTrainerHidden) {
      return <span className="workspace-trainer-unread-dot workspace-trainer-unread-dot--busy" aria-label="ИИ-тренер формирует ответ" />
    }
    return null
  }

  useEffect(() => {
    const area = meta.panelArea.current
    if (!area) return
    const observer = new ResizeObserver(entries => setPanelWidth(entries[0]?.contentRect.width ?? 0))
    observer.observe(area)
    return () => observer.disconnect()
  }, [meta.panelArea])

  useEffect(() => {
    if (state.isMobile || (state.isTablet && state.trainerInDrawer) || state.visiblePanels.length < 2) {
      setNarrowPanels(false)
      return
    }
    if (!narrowPanels && shouldCollapseSplitPanels(panelWidth, state.split)) {
      const activeEl = document.activeElement
      const hiddenSlotIndex = state.renderedPanels.findIndex(panel => panel.id !== state.layout.focused)
      const hiddenSlot = hiddenSlotIndex >= 0 ? meta.slotRefs.current[hiddenSlotIndex] : null
      const restoreFocus = Boolean(
        (activeEl?.getAttribute('role') === 'separator' && meta.panelArea.current?.contains(activeEl)) ||
          (activeEl && hiddenSlot?.contains(activeEl)),
      )
      if (restoreFocus) pendingNarrowFocus.current = 'collapse'
      setNarrowPanels(true)
      actions.setSplit(50)
    }
  }, [state.isMobile, state.isTablet, state.trainerInDrawer, state.visiblePanels.length, state.renderedPanels, state.layout.focused, state.split, panelWidth, narrowPanels, actions.setSplit, meta.panelArea, meta.slotRefs])

  useLayoutEffect(() => {
    const target = pendingNarrowFocus.current
    if (!target) return
    if (target === 'collapse' && narrowPanels) {
      pendingNarrowFocus.current = null
      narrowActiveButton.current?.focus()
      return
    }
    if (target === 'expand' && !narrowPanels) {
      pendingNarrowFocus.current = null
      if (dividerRef.current) {
        dividerRef.current.focus()
        return
      }
      const focusedPanel = state.visiblePanels.find(p => p.id === state.layout.focused)
      const fallback = focusedPanel?.active
        ? document.getElementById(`tab-${focusedPanel.id}-${focusedPanel.active}`)
        : null
      fallback?.focus()
    }
  }, [narrowPanels, state.visiblePanels, state.layout.focused])

  useEffect(() => {
    if (openedSearchResult.current) return
    openedSearchResult.current = true
    const params = new URLSearchParams(window.location.search)
    const tool = toolIds.find(stage => stage === params.get('tool'))
    if (!tool) return
    const reviewId = params.get('review')
    if (tool==='sprints' && reviewId) {
      actions.navigateToSearchTarget({kind:'review',reviewId})
      return
    }
    if (tool === 'backlog' && params.has('item')) {
      actions.dispatchLayout({ type: 'open-trainer-beside', stage: tool })
    }
    openTool(tool)
    const section = params.get('section')
    if (tool === 'research' && (section === 'plan' || section === 'analysis' || section === 'materials')) {
      setResearchTab(section)
    }
    searchTarget.current = params.get('item')
  }, [openTool, setResearchTab, actions.dispatchLayout])

  useEffect(() => {
    const item = searchTarget.current && document.getElementById(`search-item-${searchTarget.current}`)
    if (!item || item.closest('[hidden]')) return
    searchTarget.current = null
    item.focus({ preventScroll: true })
    item.scrollIntoView({ block: 'center' })
  }, [state.layout, state.researchTab])

  useEffect(() => {
    if (!state.focusedMaterialId) return
    const item = document.getElementById(`search-item-${state.focusedMaterialId}`)
    if (!item) return
    actions.clearFocusedMaterial()
    item.focus({ preventScroll: true })
    item.scrollIntoView({ block: 'center' })
  }, [state.focusedMaterialId, state.layout, state.researchTab, state.materials, actions.clearFocusedMaterial])

  useEffect(() => {
    const anchor = state.searchAnchor
    if (!anchor) return
    const { elementId, fieldSelector } = anchor
    let cancelled = false
    let rafId = 0
    let attempts = 0

    function revealAndFocus(target: HTMLElement) {
      let parent = target.parentElement
      while (parent) {
        if (parent.tagName === 'DETAILS') {
          ;(parent as HTMLDetailsElement).open = true
        }
        parent = parent.parentElement
      }
      if (target.matches('[data-search-field^="smarter:"]')) {
        const closedToggle = target.querySelector<HTMLButtonElement>(
          '.smarter-criterion-toggle[aria-expanded="false"]',
        )
        closedToggle?.click()
      }
      const reducedMotion =
        typeof window !== 'undefined' &&
        Boolean(window.matchMedia?.('(prefers-reduced-motion: reduce)').matches)
      target.scrollIntoView({
        behavior: reducedMotion ? 'auto' : 'smooth',
        block: 'center',
      })
      target.focus({ preventScroll: true })
      if (highlightedElRef.current && highlightedElRef.current !== target) {
        highlightedElRef.current.classList.remove('workspace-search-highlight')
      }
      if (highlightTimerRef.current !== null) {
        window.clearTimeout(highlightTimerRef.current)
      }
      target.classList.add('workspace-search-highlight')
      highlightedElRef.current = target
      highlightTimerRef.current = window.setTimeout(() => {
        target.classList.remove('workspace-search-highlight')
        if (highlightedElRef.current === target) {
          highlightedElRef.current = null
        }
        highlightTimerRef.current = null
      }, WORKSPACE_SEARCH_HIGHLIGHT_MS)
      actions.clearSearchAnchor()
    }

    function locate() {
      if (cancelled) return
      const target = elementId
        ? document.getElementById(elementId)
        : fieldSelector
          ? document.querySelector<HTMLElement>(fieldSelector)
          : null
      if (target) {
        revealAndFocus(target)
        return
      }
      if (attempts < 12) {
        attempts += 1
        rafId = requestAnimationFrame(locate)
      } else {
        actions.clearSearchAnchor()
      }
    }

    rafId = requestAnimationFrame(locate)
    return () => {
      cancelled = true
      cancelAnimationFrame(rafId)
    }
  }, [
    state.searchAnchor,
    state.layout,
    state.researchTab,
    state.sprintsTab,
    state.activeSprintId,
    state.focusedReviewId,
    actions.clearSearchAnchor,
  ])

  useEffect(
    () => () => {
      if (highlightTimerRef.current !== null) {
        window.clearTimeout(highlightTimerRef.current)
        highlightTimerRef.current = null
      }
      highlightedElRef.current?.classList.remove('workspace-search-highlight')
      highlightedElRef.current = null
    },
    [],
  )

  useEffect(() => {
    if (!state.mobileNavOpen) return

    function onKeyDown(event: KeyboardEvent) {
      if (event.key !== 'Escape' || event.defaultPrevented) return
      if (document.querySelector('#workspace-project-switcher, dialog[open]')) return
      event.preventDefault()
      closeMobileNav(true)
    }

    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [state.mobileNavOpen, closeMobileNav])

  useEffect(() => {
    if (!state.isTablet || !state.trainerInDrawer || !state.tabletTrainerOpen) return

    function onKeyDown(event: KeyboardEvent) {
      if (event.key !== 'Escape' || event.defaultPrevented) return
      if (state.historyOpen || document.querySelector('dialog[open]')) return
      event.preventDefault()
      actions.closeTabletTrainer(true)
    }

    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [actions.closeTabletTrainer, state.historyOpen, state.isTablet, state.tabletTrainerOpen, state.trainerInDrawer])

  return (
    <div ref={root} data-concentrate={quiet&&!state.isCompactViewport} style={!state.isCompactViewport&&!desktopCollapsed&&!quiet?{gridTemplateColumns:sidebarWidth+'px minmax(0,1fr)'}:undefined} className={['workspace', desktopCollapsed ? 'workspace--collapsed' : '', state.mobileNavOpen ? 'workspace--mobile-nav-open' : ''].filter(Boolean).join(' ')}>
      <SkipLink />
      <WorkspaceSidebar />
      {!desktopCollapsed&&!state.isCompactViewport&&!quiet&&<div className="gm-side-resize" role="separator" aria-label="Ширина навигации" aria-orientation="vertical" aria-valuemin={190} aria-valuemax={340} aria-valuenow={sidebarWidth} tabIndex={0} style={{left:sidebarWidth-4}}
        onPointerDown={e=>e.currentTarget.setPointerCapture(e.pointerId)}
        onPointerMove={e=>{if(e.currentTarget.hasPointerCapture(e.pointerId))setSidebarWidth(Math.max(190,Math.min(340,Math.round(e.clientX))))}}
        onPointerUp={e=>resize(e.clientX)}
        onDoubleClick={()=>resize(220)}
        onKeyDown={e=>{if(e.key==='ArrowLeft'||e.key==='ArrowRight'){e.preventDefault();resize(sidebarWidth+(e.key==='ArrowRight'?10:-10))}}}/>}
      <div className="workspace-sidebar-backdrop" aria-hidden="true" onClick={() => closeMobileNav(true)} />
      <main className="workspace-main" id="main-content" tabIndex={-1} inert={state.mobileNavOpen}>
        <AppHeader
          profile={state.profile}
          searchSlot={<>
            {!state.isCompactViewport&&<button type="button" className="gm-screen-mode" aria-label="Режим концентрации" title="Режим концентрации · Esc для выхода" aria-pressed={quiet} onClick={()=>setQuiet(!quiet)}><Scan size={18}/></button>}
            {!state.isCompactViewport&&document.fullscreenEnabled&&<button type="button" className="gm-screen-mode" aria-label={full?'Выйти из полноэкранного режима':'На весь экран'} title={full?'Свернуть':'На весь экран'}
              onClick={()=>{setScreenError(false);void (full?document.exitFullscreen():document.documentElement.requestFullscreen()).catch(()=>setScreenError(true))}}>{full?<Minimize size={17}/>:<Maximize size={17}/>}</button>}
            {screenError&&<span role="alert">Полный экран недоступен</span>}
            <WorkspaceSearch /></>}
          workspace={!state.isCompactViewport ? true : (
            <div className="workspace-mobile-header">
              <button
                ref={meta.mobileNavTriggerRef}
                type="button"
                className="workspace-mobile-nav-trigger"
                aria-label="Открыть меню навигации"
                aria-expanded={state.mobileNavOpen}
                aria-controls="workspace-sidebar-drawer"
                onClick={() => {
                  actions.setMobileNavOpen(true)
                  requestAnimationFrame(() => meta.mobileNavCloseRef.current?.focus())
                }}
              >
                <svg width="18" height="18" viewBox="0 0 18 18" fill="none" aria-hidden="true">
                  <path d="M2.5 4.5H15.5M2.5 9H15.5M2.5 13.5H15.5" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" />
                </svg>
              </button>
              <button type="button" className="workspace-mobile-project-title"
                title={state.project.title} aria-label={'Открыть обзор проекта «' + state.project.title + '»'}
                onClick={() => actions.openTool('overview')}>
                {state.project.title}
              </button>
              {state.isTablet && state.trainerInDrawer && (
                <button
                  ref={meta.tabletTrainerTriggerRef}
                  type="button"
                  className={
                    state.tabletTrainerOpen
                      ? 'workspace-tablet-trainer-trigger workspace-tablet-trainer-trigger--active'
                      : 'workspace-tablet-trainer-trigger'
                  }
                  aria-expanded={state.tabletTrainerOpen}
                  aria-controls="workspace-trainer-drawer"
                  onClick={() => {
                    if (state.tabletTrainerOpen) {
                      actions.closeTabletTrainer(true)
                    } else {
                      actions.setTabletTrainerOpen(true)
                      requestAnimationFrame(() => meta.tabletTrainerCloseRef.current?.focus())
                    }
                  }}
                >
                  <span>ИИ-тренер</span>
                  {renderTrainerBadge()}
                </button>
              )}
            </div>
          )}
          onProjects={actions.onProjects}
          onLogout={actions.onLogout}
          onProfileChange={actions.onProfileChange}
          onAccountDeleted={actions.onAccountDeleted}
        />
        {visitError && <p className="workspace-error-banner" role="alert">{visitError} <button onClick={()=>retryVisit(n=>n+1)}>Повторить</button></p>}
        {state.workspaceError && <p className="workspace-error-banner" role="alert">{state.workspaceError}</p>}
        {state.isMobile && state.visiblePanels.length === 1 && state.visiblePanels[0].active !== 'trainer' && (
          <div className="workspace-mobile-panels workspace-narrow-panels" role="group" aria-label="Переключение панелей">
            <button
              type="button"
              className="workspace-mobile-panel-btn workspace-mobile-panel-btn--active"
              aria-pressed="true"
              onClick={() => actions.dispatchLayout({ type: 'focus', panel: state.visiblePanels[0].id })}
            >
              {state.visiblePanels[0].active ? meta.tabLabel(state.visiblePanels[0].active) : 'Инструмент'}
            </button>
            <button
              type="button"
              className="workspace-mobile-panel-btn"
              aria-pressed="false"
              onClick={() => actions.openTool('trainer')}
            >
              <span>ИИ-тренер</span>
              {renderTrainerBadge()}
            </button>
          </div>
        )}
        {(state.isMobile || narrowPanels) && state.visiblePanels.length === 2 && (
          <div className="workspace-mobile-panels workspace-narrow-panels" role="group" aria-label="Переключение панелей">
            {state.visiblePanels.map((panel, index) => {
              const active = panel.id === state.layout.focused
              const isTrainerTab = panel.active === 'trainer'
              return (
                <button
                  key={panel.id}
                  ref={active ? narrowActiveButton : undefined}
                  type="button"
                  title={panel.active ? meta.tabLabel(panel.active) : undefined}
                  className={active ? 'workspace-mobile-panel-btn workspace-mobile-panel-btn--active' : 'workspace-mobile-panel-btn'}
                  aria-pressed={active}
                  onClick={() => actions.dispatchLayout({ type: 'focus', panel: panel.id })}
                >
                  <span>{panel.active ? meta.tabLabel(panel.active) : index === 0 ? 'Панель 1' : 'Панель 2'}</span>
                  {isTrainerTab && renderTrainerBadge()}
                </button>
              )
            })}
            {state.isMobile && (
              <button type="button" className="workspace-mobile-panel-btn tools-toggle"
                aria-label="Управление вкладками" aria-expanded={showTools}
                onClick={() => setShowTools(value => !value)}>
                <Ellipsis size={18} />
              </button>
            )}
            {narrowPanels && panelWidth >= MIN_SPLIT_PANE_PX * 2 + 8 && (
              <button
                type="button"
                className="workspace-mobile-panel-btn"
                onClick={() => {
                  pendingNarrowFocus.current = 'expand'
                  setNarrowPanels(false)
                }}
              >
                Показать обе панели
              </button>
            )}
          </div>
        )}
        <div className="workspace-body">
          <div
            className="workspace-panels"
            ref={meta.panelArea}
            inert={state.isTablet && state.trainerInDrawer && state.tabletTrainerOpen ? true : undefined}
          >
            {(state.isMobile ? state.visiblePanels : state.renderedPanels).map((panel, index) => {
              const other = state.renderedPanels.length === 2
                ? state.renderedPanels.find(candidate => candidate.id !== panel.id)
                : state.isTablet && state.trainerInDrawer
                  ? undefined
                  : state.layout.panels.find(candidate => candidate.id !== panel.id)
              return (
                <div
                  className="workspace-panel-slot"
                  hidden={(narrowPanels || state.isMobile || (quiet&&!state.isCompactViewport)) && panel.id !== state.layout.focused && state.visiblePanels.length > 1}
                  key={panel.id}
                  ref={node => {
                    meta.slotRefs.current[index] = node
                  }}
                  style={
                    state.renderedPanels.length === 2
                      ? { flex: index === 0 ? state.split : 100 - state.split }
                      : undefined
                  }
                >
                  {index === 1 && !state.isMobile && !narrowPanels && !quiet && (
                    <div
                      ref={dividerRef}
                      className="workspace-divider"
                      role="separator"
                      tabIndex={0}
                      aria-label="Размер панелей"
                      aria-orientation="vertical"
                      aria-valuemin={25}
                      aria-valuemax={75}
                      aria-valuenow={Math.round(state.split)}
                      onPointerDown={event => {
                        if (event.button !== 0) return
                        event.preventDefault()
                        meta.panelArea.current?.setAttribute('data-resizing', 'true')
                        event.currentTarget.setPointerCapture(event.pointerId)
                      }}
                      onPointerMove={actions.resizePanels}
                      onPointerUp={actions.finishResize}
                      onPointerCancel={actions.finishResize}
                      onLostPointerCapture={actions.finishResize}
                      onKeyDown={event => {
                        if (event.key !== 'ArrowLeft' && event.key !== 'ArrowRight') return
                        event.preventDefault()
                        actions.setSplit(value => actions.clampSplit(value + (event.key === 'ArrowLeft' ? -5 : 5)))
                      }}
                    />
                  )}
                  <WorkspacePanel panel={panel} other={other} />
                </div>
              )
            })}
          </div>
          {state.isTablet && state.trainerInDrawer && (
            <>
              <div
                className={
                  state.tabletTrainerOpen
                    ? 'workspace-trainer-drawer-backdrop workspace-trainer-drawer-backdrop--open'
                    : 'workspace-trainer-drawer-backdrop'
                }
                aria-hidden="true"
                onClick={() => actions.closeTabletTrainer(true)}
              />
              <aside
                id="workspace-trainer-drawer"
                className={
                  state.tabletTrainerOpen
                    ? 'workspace-trainer-drawer workspace-trainer-drawer--open'
                    : 'workspace-trainer-drawer'
                }
                role="dialog"
                aria-modal={state.tabletTrainerOpen || undefined}
                aria-label="ИИ-тренер"
                inert={!state.tabletTrainerOpen}
              >
                <div className="workspace-trainer-drawer-header">
                  <strong>ИИ-тренер</strong>
                  <button
                    ref={meta.tabletTrainerCloseRef}
                    type="button"
                    className="workspace-trainer-drawer-close"
                    aria-label="Закрыть ИИ-тренер"
                    onClick={() => actions.closeTabletTrainer(true)}
                  >
                    ✕
                  </button>
                </div>
                <Suspense fallback={<p role="status">Загружаем наставника…</p>}>
                  <TrainerPanel />
                </Suspense>
              </aside>
            </>
          )}
        </div>
        {state.tabLimitNotice && state.tabsAtLimit && (
          <p className="workspace-tab-limit" role="status">
            Открыто 10 вкладок. Закройте одну, чтобы открыть новую.
          </p>
        )}
      </main>
      <Suspense fallback={<p role="status">Загружаем окно…</p>}>
        {state.teamModalOpen && (
          <TeamMembersModal
            open={state.teamModalOpen}
            projectId={state.project.id}
            projectName={state.project.title}
            members={state.members}
            currentUserId={state.profile.id}
            onAddMember={actions.addMember}
            onRemoveMember={actions.removeMember}
            onClose={() => actions.setTeamModalOpen(false)}
          />
        )}
        {state.artifactHistoryModule && (
          <ArtifactHistory
            key={state.artifactHistoryModule}
            projectId={state.project.id}
            projectTitle={state.project.title}
            overview={state.overview}
            currentUserId={state.profile.id}
            initialModule={state.artifactHistoryModule}
            onRestore={actions.restoreArtifactVersion}
            onClose={actions.closeArtifactHistory}
          />
        )}
      </Suspense>
    </div>
  )
}

/** Главная рабочая область проекта GupkaMentor (экран 320:3 и модули PDLC). */
export function Workspace(props: WorkspaceProps) {
  const loadState = useWorkspaceInitialData(props.project.id, props.onUnauthorized)

  switch (loadState.status) {
    case 'error':
      return (
        <WorkspaceErrorView
          profile={props.profile}
          error={loadState.error}
          onRetry={loadState.retry}
          onProjects={props.onProjects}
          onLogout={props.onLogout}
          onProfileChange={props.onProfileChange}
          onAccountDeleted={props.onAccountDeleted}
        />
      )
    case 'loading':
      return (
        <WorkspaceLoadingView
          profile={props.profile}
          onProjects={props.onProjects}
          onLogout={props.onLogout}
          onProfileChange={props.onProfileChange}
          onAccountDeleted={props.onAccountDeleted}
        />
      )
    case 'ready':
      return (
        <WorkspaceProvider
          key={`${props.profile.id}:${props.project.id}:${loadState.reloadNonce}`}
          props={props}
          initialData={loadState.data}
        >
          <WorkspaceShell />
        </WorkspaceProvider>
      )
  }
}
