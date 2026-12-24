import { reconcileDrafts, type DraftKey } from '../draftMerge'
import {
  useCallback,
  useEffect,
  useLayoutEffect,
  useReducer,
  useRef,
  useState,
  type DragEvent,
  type PointerEvent,
} from 'react'
import { ApiError, errorMessage } from '../../api/client'
import type { TrainerMode, TrainerStyle, WorkspaceOut, WorkspaceState } from '../../api/types'
import {
  isTheoryTab,
  isTabLimitReached,
  stageIds,
  theorySection,
  theoryTab,
  trainerScope,
  updateLayout,
  type Layout,
  type Panel,
  type PanelId,
  type StageId,
  type ToolId,
} from '../panels'
import type { ResearchSubtab } from '../Research'
import type { SprintsSubtab } from '../Sprints'
import { resolvePrimaryModuleKeyForStage, resolveTrainerModeForScope } from '../toolRegistry'
import { toolIds, tools } from '../tools'
import {
  loadWorkspace,
  mergeMonotonicTools,
  restoreWorkspace,
  saveUserPreferences,
  saveWorkspace,
  workspaceDocument,
  type DialogSelection,
} from '../workspaceStorage'

type RestoredWorkspace = ReturnType<typeof restoreWorkspace>

const tabTransferType = 'application/x-gupkamentor-tab'
const MOBILE_VIEWPORT = '(max-width: 767px)'
const COMPACT_VIEWPORT = '(max-width: 1023px)'

type EnqueueFn = <T>(key: string, save: () => Promise<T>) => Promise<T>

function clampSplit(value: number) {
  return Math.max(25, Math.min(75, value))
}

/** Распределяет видимые панели на планшете (768–1023 px): инструмент на 100% высоты, ИИ-тренер в правом drawer. */
export function resolveTabletPanels(visiblePanels: Panel[]): {
  mainPanels: Panel[]
  trainerInDrawer: boolean
} {
  const hasNonTrainerPanel = visiblePanels.some(panel => panel.active !== 'trainer')
  if (!hasNonTrainerPanel) {
    return { mainPanels: visiblePanels, trainerInDrawer: false }
  }
  // Вкладки остаются в раскладке. Активный тренер на планшете существует только в выдвижной панели.
  const mainPanels = visiblePanels.filter(panel => panel.active !== 'trainer')
  return {
    mainPanels: mainPanels.length > 0 ? mainPanels : visiblePanels,
    trainerInDrawer: true,
  }
}

/** Управляет раскладкой 320:3, перетаскиванием вкладок, меню инструментов и ресайзом панелей. */
export function useWorkspaceLayout(params: {
  initialWorkspace: RestoredWorkspace
  researchTab: ResearchSubtab
  sprintsTab: SprintsSubtab
}) {
  const { initialWorkspace, researchTab, sprintsTab } = params

  const [layout, rawDispatch] = useReducer(updateLayout, initialWorkspace.layout)
  const [isMobile, setIsMobile] = useState(() => matchMedia(MOBILE_VIEWPORT).matches)
  const [isCompactViewport, setIsCompactViewport] = useState(() => matchMedia(COMPACT_VIEWPORT).matches)
  const [mobileNavOpen, setMobileNavOpen] = useState(false)
  const [tabletTrainerOpen, setTabletTrainerOpen] = useState(false)
  const [collapsed, setCollapsed] = useState(() => Boolean(initialWorkspace.collapsed))
  const [split, setSplit] = useState(initialWorkspace.split)
  const [menu, setMenu] = useState<PanelId | null>(null)
  const [menuPos, setMenuPos] = useState({ left: 8, originX: 18 })
  const [historyOpen, setHistoryOpen] = useState(initialWorkspace.historyOpen)
  const [tabLimitNotice, setTabLimitNotice] = useState(false)
  const [draggedTab, setDraggedTab] = useState<ToolId | null>(null)

  const panelArea = useRef<HTMLDivElement>(null)
  const slotRefs = useRef<[HTMLDivElement | null, HTMLDivElement | null]>([null, null])
  const dragSplitRef = useRef<number | null>(null)
  const trainerChat = useRef<HTMLDivElement>(null)
  const historyHandle = useRef<HTMLButtonElement>(null)
  const historyClose = useRef<HTMLButtonElement>(null)
  const mobileNavTriggerRef = useRef<HTMLButtonElement>(null)
  const mobileNavCloseRef = useRef<HTMLButtonElement>(null)
  const tabletTrainerTriggerRef = useRef<HTMLButtonElement>(null)
  const tabletTrainerCloseRef = useRef<HTMLButtonElement>(null)
  const menuRef = useRef<HTMLDivElement>(null)
  const menuTriggerRef = useRef<HTMLButtonElement | null>(null)

  const isTablet = isCompactViewport && !isMobile
  const visiblePanels = layout.panels.filter(panel => !layout.maximized || panel.id === layout.maximized)
  const tabletResolution = isTablet
    ? resolveTabletPanels(visiblePanels)
    : { mainPanels: visiblePanels, trainerInDrawer: false }
  const renderedPanels = isMobile && visiblePanels.length === 2
    ? [visiblePanels.find(panel => panel.id === layout.focused) ?? visiblePanels[0]]
    : isTablet
      ? tabletResolution.mainPanels
      : visiblePanels
  const dialogScope = trainerScope(layout)
  const scope = dialogScope === 'general' ? undefined : dialogScope
  const trainerMode = resolveTrainerModeForScope(scope, researchTab, sprintsTab)
  const selectedTool = layout.panels.find(panel => panel.id === layout.focused)?.active
  const tabsAtLimit = isTabLimitReached(layout)
  const overviewVisible = renderedPanels.some(panel => panel.active === 'overview')
  const mobileFocusedPanel = isMobile ? layout.focused : null
  const previousMobile = useRef(isMobile)

  useLayoutEffect(() => {
    if (previousMobile.current && isTablet && selectedTool === 'trainer' && tabletResolution.trainerInDrawer) {
      setTabletTrainerOpen(true)
    }
    previousMobile.current = isMobile
  }, [isMobile, isTablet, selectedTool, tabletResolution.trainerInDrawer])

  const dispatch = useCallback(
    (action: Parameters<typeof rawDispatch>[0]) => {
      rawDispatch(action)
      if (isTablet && action.type === 'open-trainer-beside') {
        setTabletTrainerOpen(true)
      }
    },
    [isTablet],
  )

  useEffect(() => {
    const raf = window.requestAnimationFrame(() => {
      for (const panel of layout.panels) {
        if (!panel.active) continue
        const tabButton = document.getElementById(`tab-${panel.id}-${panel.active}`)
        tabButton?.closest('.workspace-tab')?.scrollIntoView({ inline: 'nearest', block: 'nearest' })
      }
    })
    return () => window.cancelAnimationFrame(raf)
  }, [layout.panels, mobileFocusedPanel])

  useEffect(() => {
    const mobile = matchMedia(MOBILE_VIEWPORT)
    const compact = matchMedia(COMPACT_VIEWPORT)
    const syncTabletDrawer = () => {
      if (!compact.matches || mobile.matches) setTabletTrainerOpen(false)
    }
    const updateMobile = () => {
      setIsMobile(mobile.matches)
      syncTabletDrawer()
    }
    const updateCompact = () => {
      setIsCompactViewport(compact.matches)
      if (!compact.matches) setMobileNavOpen(false)
      syncTabletDrawer()
    }
    mobile.addEventListener('change', updateMobile)
    compact.addEventListener('change', updateCompact)
    updateMobile()
    updateCompact()
    return () => {
      mobile.removeEventListener('change', updateMobile)
      compact.removeEventListener('change', updateCompact)
    }
  }, [])

  useEffect(() => {
    if (!menu) return
    function onKeyDown(event: KeyboardEvent) {
      if (event.key !== 'Escape') return
      event.preventDefault()
      setMenu(null)
      menuTriggerRef.current?.focus()
    }
    function onPointerDown(event: globalThis.PointerEvent) {
      const target = event.target as Node | null
      if (!target) return
      if (menuRef.current?.contains(target) || menuTriggerRef.current?.contains(target)) return
      setMenu(null)
    }
    document.addEventListener('keydown', onKeyDown)
    document.addEventListener('pointerdown', onPointerDown)
    return () => {
      document.removeEventListener('keydown', onKeyDown)
      document.removeEventListener('pointerdown', onPointerDown)
    }
  }, [menu])

  const openTool = useCallback(
    (tool: ToolId, panel?: PanelId, section?: StageId) => {
      if (isTablet && tool === 'trainer' && layout.panels.some(item => item.tabs.some(tab => tab !== 'trainer'))) {
        setTabletTrainerOpen(true)
        setMenu(null)
        return
      }
      if (isTablet && tool !== 'trainer') {
        setTabletTrainerOpen(false)
      }
      const alreadyOpen = layout.panels.some(item =>
        item.tabs.some(
          tab => tab === tool || (section && isTheoryTab(tab) && theorySection(layout, tab) === section),
        ),
      )
      setTabLimitNotice(tabsAtLimit && !alreadyOpen)
      rawDispatch({ type: 'open', tool, panel, section })
      setMenu(null)
    },
    [isTablet, layout, tabsAtLimit],
  )

  const openTheory = useCallback(
    (panel?: PanelId) => {
      const active = layout.panels.find(item => item.id === (panel ?? layout.focused))?.active
      const open =
        active && isTheoryTab(active)
          ? active
          : layout.panels.flatMap(item => item.tabs).find(isTheoryTab)
      const section = stageIds.find(stage => stage === active)
      openTool(section ? theoryTab(section) : open ?? 'theory-ikr', panel, section)
    },
    [layout.focused, layout.panels, openTool],
  )

  const tabLabel = useCallback(
    (tool: ToolId) => {
      return isTheoryTab(tool) ? tools[theoryTab(theorySection(layout, tool))].label : tools[tool].label
    },
    [layout],
  )

  const toggleMenu = useCallback((panel: PanelId, anchor?: HTMLButtonElement) => {
    dispatch({ type: 'focus', panel })
    menuTriggerRef.current = anchor ?? null
    const bounds = anchor?.closest('.workspace-panel')?.getBoundingClientRect()
    if (bounds && anchor) {
      const anchorRect = anchor.getBoundingClientRect()
      const menuWidth = Math.min(256, bounds.width)
      const rawLeft = anchorRect.left - bounds.left
      const left = Math.max(0, Math.min(rawLeft, Math.max(0, bounds.width - menuWidth)))
      const triggerCenter = rawLeft + anchorRect.width / 2
      const originX = Math.max(12, Math.min(menuWidth - 12, Math.round(triggerCenter - left)))
      setMenuPos({ left: Math.round(left), originX })
    } else {
      setMenuPos({ left: 8, originX: 18 })
    }
    setMenu(current => (current === panel ? null : panel))
  }, [])

  const closeHistory = useCallback((restoreFocus: boolean) => {
    setHistoryOpen(false)
    if (restoreFocus) requestAnimationFrame(() => historyHandle.current?.focus())
  }, [])

  const closeMobileNav = useCallback((restoreFocus = false) => {
    setMobileNavOpen(false)
    if (restoreFocus) requestAnimationFrame(() => mobileNavTriggerRef.current?.focus())
  }, [])

  const closeTabletTrainer = useCallback((restoreFocus = false) => {
    setTabletTrainerOpen(false)
    if (restoreFocus) requestAnimationFrame(() => tabletTrainerTriggerRef.current?.focus())
  }, [])

  const resizePanels = useCallback(
    (event: PointerEvent<HTMLDivElement>) => {
      if (!event.currentTarget.hasPointerCapture(event.pointerId)) return
      const bounds = panelArea.current?.getBoundingClientRect()
      if (!bounds) return

      const position = event.clientX - bounds.left
      const extent = bounds.width
      const nextSplit = clampSplit((position / extent) * 100)
      dragSplitRef.current = nextSplit
      if (slotRefs.current[0]) slotRefs.current[0].style.flex = String(nextSplit)
      if (slotRefs.current[1]) slotRefs.current[1].style.flex = String(100 - nextSplit)
      event.currentTarget.setAttribute('aria-valuenow', String(Math.round(nextSplit)))
    },
    [],
  )

  const finishResize = useCallback(() => {
    panelArea.current?.removeAttribute('data-resizing')
    if (dragSplitRef.current === null) return
    const finalSplit = dragSplitRef.current
    dragSplitRef.current = null
    setSplit(finalSplit)
  }, [])

  const allowDrop = useCallback((event: DragEvent) => {
    if (!event.dataTransfer.types.includes(tabTransferType)) return
    event.preventDefault()
    event.dataTransfer.dropEffect = 'move'
  }, [])

  const dropTab = useCallback((event: DragEvent, panel: PanelId, before?: ToolId) => {
    const tool = toolIds.find(id => id === event.dataTransfer.getData(tabTransferType))
    if (!tool) return

    event.preventDefault()
    event.stopPropagation()
    dispatch({ type: 'move', panel, tool, before })
    setDraggedTab(null)
  }, [])

  return {
    layout,
    dispatch,
    isTablet,
    trainerInDrawer: tabletResolution.trainerInDrawer,
    tabletTrainerOpen,
    setTabletTrainerOpen,
    closeTabletTrainer,
    isMobile,
    isCompactViewport,
    mobileNavOpen,
    setMobileNavOpen,
    closeMobileNav,
    collapsed,
    setCollapsed,
    split,
    setSplit,
    clampSplit,
    menu,
    setMenu,
    menuPos,
    historyOpen,
    setHistoryOpen,
    tabLimitNotice,
    draggedTab,
    setDraggedTab,
    tabTransferType,
    visiblePanels,
    renderedPanels,
    scope,
    dialogScope,
    trainerMode,
    selectedTool,
    tabsAtLimit,
    overviewVisible,
    openTool,
    openTheory,
    tabLabel,
    toggleMenu,
    closeHistory,
    resizePanels,
    finishResize,
    allowDrop,
    dropTab,
    panelArea,
    slotRefs,
    trainerChat,
    historyHandle,
    historyClose,
    mobileNavTriggerRef,
    mobileNavCloseRef,
    tabletTrainerTriggerRef,
    tabletTrainerCloseRef,
    menuRef,
  }
}

function mergeWorkspaceEdits(remote: WorkspaceState, base: WorkspaceState, local: WorkspaceState): WorkspaceState {
  const merged = { ...remote }
  function carry<K extends keyof WorkspaceState>(key: K) {
    if (JSON.stringify(base[key]) !== JSON.stringify(local[key])) merged[key] = local[key]
  }
  for (const key of Object.keys(local) as (keyof WorkspaceState)[]) {
    if (key !== 'trainer_seen_tools') carry(key)
  }
  merged.trainer_seen_tools = mergeMonotonicTools(remote.trainer_seen_tools ?? [], local.trainer_seen_tools)
  return merged
}

/** Определяет, нужно ли немедленно сохранить workspace при смене стиля ИИ-тренера. */
export function shouldFlushWorkspaceImmediately(
  previousStyle: TrainerStyle,
  nextStyle: TrainerStyle,
): boolean {
  return previousStyle !== nextStyle
}

/** Сбрасывает таймер и досылает несохранённое состояние workspace при размонтировании без setState. */
export function flushPendingWorkspaceOnUnmount(params: {
  hasChanges: boolean
  hasInFlight: boolean
  clearTimer: () => void
  markUnmounted: () => void
  flush: () => Promise<void>
}): boolean {
  params.markUnmounted()
  params.clearTimer()
  if (params.hasChanges && !params.hasInFlight) {
    void params.flush().catch(() => undefined)
    return true
  }
  return false
}

/** Синхронизирует раскладку workspace (PUT /workspace) и просмотренную теорию (PUT /users/me/preferences). */
export function useWorkspaceSync(params: {
  projectId: string
  initialWorkspace: WorkspaceOut
  initialTheorySeenTools: string[]
  layout: Layout
  split: number
  collapsed: boolean
  historyOpen: boolean
  dialogScope: StageId | 'general'
  activeDialogs: DialogSelection
  persistedDialogIds: ReadonlySet<string>
  activeSprintId: string | null
  enqueue: EnqueueFn
  trainerStyle: TrainerStyle
  trainerDraft: string
  trainerDraftMode: TrainerMode
  materialDraft: WorkspaceState['material_draft']
  researchTab: NonNullable<WorkspaceState['research_tab']>
}) {
  const {
    projectId,
    initialWorkspace,
    initialTheorySeenTools,
    layout,
    split,
    collapsed,
    historyOpen,
    dialogScope,
    activeDialogs,
    persistedDialogIds,
    activeSprintId,
    enqueue,
    trainerStyle,
  } = params

  const confirmed = useRef<Pick<WorkspaceOut, 'revision' | 'state'>>(initialWorkspace)
  const confirmedTheorySeenRef = useRef(mergeMonotonicTools([], initialTheorySeenTools))
  const inFlight = useRef<Promise<void> | null>(null)
  const workspaceTimerRef = useRef<number | null>(null)
  const mountedRef = useRef(true)
  const enqueueRef = useRef(enqueue)
  enqueueRef.current = enqueue
  const [conflict, setConflict] = useState<{keys:DraftKey[]; remote:WorkspaceState} | null>(null)
  const [syncing,setSyncing] = useState(false)
  const [offline,setOffline] = useState(false)
  const [workspaceError, setWorkspaceError] = useState('')
  const rawActiveDialog = activeDialogs[dialogScope] ?? null
  const persistedActiveDialog =
    rawActiveDialog && persistedDialogIds.has(rawActiveDialog) ? rawActiveDialog : null
  const snapshot = { layout, split, collapsed, projectExpanded: true, historyOpen, activeDialogs, activeSprintId, trainerStyle }
  const state: WorkspaceState = {
    ...workspaceDocument(snapshot, persistedActiveDialog, layout.visited.map(resolvePrimaryModuleKeyForStage)),
    trainer_draft: params.trainerDraft || null,
    trainer_draft_mode: params.trainerDraft ? params.trainerDraftMode : null,
    material_draft: params.materialDraft ?? null,
    research_tab: params.researchTab,
  }
  const fingerprint = JSON.stringify(state)
  const latest = useRef({ state, fingerprint })
  const localBaseline = useRef(latest.current)
  const prevTrainerStyleRef = useRef(trainerStyle)
  const prevResearchTabRef = useRef(params.researchTab)
  const hasChanges = () => latest.current.fingerprint !== localBaseline.current.fingerprint
  function resolveConflict(useRemote:boolean) {
    if (!conflict) return
    const baseline = {...localBaseline.current.state}
    for (const key of conflict.keys) {
      Object.assign(baseline,{[key]:conflict.remote[key]})
      if (key==='trainer_draft') baseline.trainer_draft_mode = conflict.remote.trainer_draft_mode
    }
    localBaseline.current = {state:baseline,fingerprint:JSON.stringify(baseline)}
    setConflict(null)
    setWorkspaceError('')
    if (!useRemote) void flushRef.current().catch(()=>undefined)
  }

  function clearTimer() {
    if (workspaceTimerRef.current !== null) {
      window.clearTimeout(workspaceTimerRef.current)
      workspaceTimerRef.current = null
    }
  }

  function flush(): Promise<void> {
    clearTimer()
    if (inFlight.current) return inFlight.current
    if (mountedRef.current && hasChanges()) setSyncing(true)
    const operation = enqueueRef.current('workspace', async () => {
      while (hasChanges()) {
        clearTimer()
        const local = latest.current
        const base = localBaseline.current.state
        const persist = ({ revision, state: remote }: Pick<WorkspaceOut, 'revision' | 'state'>) =>
          {
            const {fields,conflicts} = reconcileDrafts(base,local.state,remote)
            if (conflicts.length) {
              if (mountedRef.current) setConflict({keys:conflicts,remote})
              throw new Error('Конфликт черновиков')
            }
            return saveWorkspace(projectId, {
              expected_revision: revision,
              state: {...mergeWorkspaceEdits(remote, base, local.state),...fields},
            })
          }
        try {
          try {
            confirmed.current = await persist(confirmed.current)
          } catch (error) {
            if (!(error instanceof ApiError) || error.code !== 'WORKSPACE_VERSION_CONFLICT') throw error
            const revision = error.details?.current_revision
            const current = error.details?.current_state
            const fresh = typeof revision === 'number' && current && typeof current === 'object' && !Array.isArray(current)
              ? { revision, state: current as unknown as WorkspaceState }
              : await loadWorkspace(projectId)
            confirmed.current = fresh
            confirmed.current = await persist(fresh)
          }
          localBaseline.current = local
          if (mountedRef.current) setWorkspaceError('')
        } catch (error) {
          if (mountedRef.current && !(error instanceof ApiError && error.status === 401)) {
            setWorkspaceError(errorMessage(error, 'Не удалось сохранить рабочее пространство и черновики.'))
          }
          throw error
        }
      }
    }).finally(() => {
      if (mountedRef.current) setSyncing(false)
      inFlight.current = null
    })
    inFlight.current = operation
    return operation
  }

  useEffect(() => {
    const hasUnconfirmed = layout.theorySeen.some(
      stage => !confirmedTheorySeenRef.current.includes(resolvePrimaryModuleKeyForStage(stage)),
    )
    if (!hasUnconfirmed) return

    const mergedStages = stageIds.filter(
      stage =>
        layout.theorySeen.includes(stage) ||
        confirmedTheorySeenRef.current.includes(resolvePrimaryModuleKeyForStage(stage)),
    )
    void enqueueRef.current('preferences', async () => {
      try {
        const saved = await saveUserPreferences(mergedStages)
        confirmedTheorySeenRef.current = mergeMonotonicTools(
          confirmedTheorySeenRef.current,
          saved.theory_seen_tools,
        )
      } catch {
        // Не прерываем работу при временной ошибке сохранения предпочтений.
      }
    })
  }, [layout.theorySeen])

  useLayoutEffect(() => {
    latest.current = { state, fingerprint }
    const flushNow = shouldFlushWorkspaceImmediately(prevTrainerStyleRef.current, trainerStyle) ||
      prevResearchTabRef.current !== params.researchTab
    prevTrainerStyleRef.current = trainerStyle
    prevResearchTabRef.current = params.researchTab
    if (!hasChanges()) return
    if (flushNow) {
      void flush().catch(() => undefined)
      return
    }
    workspaceTimerRef.current = window.setTimeout(() => {
      workspaceTimerRef.current = null
      void flush().catch(() => undefined)
    }, 450)
    return clearTimer
  }, [fingerprint, projectId, trainerStyle, params.researchTab])

  const hasChangesRef = useRef(hasChanges)
  hasChangesRef.current = hasChanges
  const flushRef = useRef(flush)
  flushRef.current = flush
  useEffect(() => {
    mountedRef.current = true
    const lost = () => setOffline(true)
    setOffline(!navigator.onLine)
    window.addEventListener('offline',lost)
    const retry = () => { setOffline(false); void flushRef.current().catch(() => undefined) }
    window.addEventListener('online', retry)
    return () => {
      window.removeEventListener('offline',lost)
      window.removeEventListener('online', retry)
      flushPendingWorkspaceOnUnmount({
        hasChanges: hasChangesRef.current(),
        hasInFlight: inFlight.current !== null,
        clearTimer,
        markUnmounted: () => {
          mountedRef.current = false
        },
        flush: () => flushRef.current(),
      })
    }
  }, [])
  return { workspaceError, conflict, postpone:()=>setConflict(null), resolveConflict, offline, syncing:syncing || fingerprint!==localBaseline.current.fingerprint, flush, hasUnsaved: () => hasChanges() || inFlight.current !== null }
}
