import { MAX_MESSAGE_CHARS, MESSAGE_LIMIT_NOTICE, messageCounter, messageLength } from '../api/messageLimits'
import { AnswerTools, RolePicker } from '../platform/AnswerTools'
import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  type DragEvent,
  type KeyboardEvent,
} from 'react'
import {
  Check,
  FileText,
  FolderKanban,
  Menu,
  MessageSquare,
  Paperclip,
  Pencil,
  Plus,
  Search,
  Send,
  SlidersHorizontal,
  Square,
  Trash2,
  X,
} from 'lucide-react'
import { useElapsed, useRetryDelay } from '../useGeneration'
import { errorMessage } from '../api/client'
import {
  CHAT_STATUS_LABELS,
  MAX_CHAT_ATTACHMENTS,
  chatApi,
  type ChatAttachmentInput,
  type ChatMessageOut,
  type ChatThreadOut,
} from '../api/chat'
import { useLlmSession } from '../api/llmSession'
import { projectApi } from '../api/projects'
import type { ProjectOut } from '../api/types'
import { Favorite, useNavigation } from '../platform/NavigationContext'
import { AppShell } from '../platform/AppShell'
import { ByokSettingsModal } from '../platform/ByokSettingsModal'
import { routePath } from '../router'
import type { HeaderAccountProps } from '../ui'
import { ChatMarkdown } from './ChatMarkdown'
import './chat.css'
import { latestReply, useConversationScroll } from './useConversationScroll'
import { ConversationRows } from './ConversationRows'
import { draftKey, readDraft, writeDraft } from './draftStorage'
import { useLocalDraft } from './useLocalDraft'
import { ConnectionNotice } from './ConnectionNotice'
import { exportConversation, messageDay, quoteMessage } from './conversationTools'
import { listAllThreads } from './listAllThreads'
import { useMessagePins } from './useMessagePins'

export type StandaloneChatPageProps = HeaderAccountProps & {
  threadId?: string
}

function makeClientMessageId(): string {
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') {
    return crypto.randomUUID()
  }
  return `chat-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`
}

function sortThreads(items: ChatThreadOut[]): ChatThreadOut[] {
  return [...items].sort((a, b) => {
    const timeDiff = Date.parse(b.last_activity_at) - Date.parse(a.last_activity_at)
    if (Number.isFinite(timeDiff) && timeDiff !== 0) return timeDiff
    return b.id.localeCompare(a.id)
  })
}

/** Автономная страница свободного ИИ-чата (/chat и /chat/:threadId). */
export default function StandaloneChatPage({ threadId, ...shellProps }: StandaloneChatPageProps) {
  const { onNavigate } = shellProps
  const llmSession = useLlmSession()

  const nav = useNavigation()
  const [threads, setThreads] = useState<ChatThreadOut[]>([])
  const [threadsLoading, setThreadsLoading] = useState(true)
  const [threadsError, setThreadsError] = useState('')
  const [searchQuery, setSearchQuery] = useState('')

  const [projects, setProjects] = useState<ProjectOut[]>([])
  const [activeThread, setActiveThread] = useState<ChatThreadOut | null>(null)
  const [messages, setMessages] = useState<ChatMessageOut[]>([])
  const [threadLoading, setThreadLoading] = useState(false)
  const [olderLoading, setOlderLoading] = useState(false)
  const olderRequest = useRef<string | null>(null)
  const activeThreadIdRef = useRef(threadId)
  activeThreadIdRef.current = threadId
  const [allLoaded, setAllLoaded] = useState(false)

  // Черновые настройки для ещё не созданного треда
  const [draftProjectId, setDraftProjectId] = useState<string>('')
  const [draftSystemPrompt, setDraftSystemPrompt] = useState('')
  const [showSystemPrompt, setShowSystemPrompt] = useState(false)
  const [systemPromptInput, setSystemPromptInput] = useState('')
  const [systemPromptSaving, setSystemPromptSaving] = useState(false)

  // Композер и вложения
  const localDraftKey = draftKey(shellProps.profile?.id ?? 'anonymous', threadId)
  const [composer, setComposer, draftSaved, draftConflict, resolveDraftConflict] = useLocalDraft(localDraftKey)
  const [messageSearch, setMessageSearch] = useState('')
  const [branches, setBranches] = useState<Array<{ id: string; title: string }>>([])
  const [branchEdit, setBranchEdit] = useState<{ id: string; text: string } | null>(null)
  const [branchBusy, setBranchBusy] = useState(false)
  const [searchMessages, setSearchMessages] = useState<ChatMessageOut[]>([])
  const [searchLoading, setSearchLoading] = useState(false)
  const [searchHasMore, setSearchHasMore] = useState(false)
  const searchRequest = useRef<AbortController | null>(null)
  const pins = useMessagePins(shellProps.profile?.id ?? 'anonymous', threadId)
  const [pinnedMessages, setPinnedMessages] = useState<ChatMessageOut[]>([])
  const { pins: pinnedIds, showPinned } = pins
  useEffect(() => {
    setPinnedMessages([])
    if (!threadId || !showPinned || !pinnedIds.length) return
    const controller = new AbortController()
    void chatApi.getThread(threadId, controller.signal, { ids: pinnedIds }).then(detail => {
      if (!controller.signal.aborted) setPinnedMessages(detail.messages)
    }).catch(error => {
      if (!controller.signal.aborted) setChatError(errorMessage(error, 'Не удалось загрузить закреплённые сообщения.'))
    })
    return () => controller.abort()
  }, [threadId, showPinned, pinnedIds])
  const [attachments, setAttachments] = useState<ChatAttachmentInput[]>([])
  const [filesToRestore, setFilesToRestore] = useState<string[]>([])
  const [extractBusy, setExtractBusy] = useState(false)
  const [dragActive, setDragActive] = useState(false)

  // Выполнение хода
  const [sending, setSending] = useState(false)
  const { remaining, pause } = useRetryDelay()
  const elapsed = useElapsed(sending)
  const [partial, setPartial] = useState('')
  const [question, setQuestion] = useState('')
  const [statusLabel, setStatusLabel] = useState('')
  const [chatError, setChatError] = useState('')
  const [limitExceeded, setLimitExceeded] = useState(false)
  const counter = messageCounter(composer)

  // Переименование и удаление
  const [editingId, setEditingId] = useState<string | null>(null)
  const [editingTitle, setEditingTitle] = useState('')
  const [confirmDeleteId, setConfirmDeleteId] = useState<string | null>(null)

  // Мобильный drawer истории и BYOK-модалка
  const [drawerOpen, setDrawerOpen] = useState(false)
  const [byokOpen, setByokOpen] = useState(false)

  const sendLockRef = useRef(false)
  const abortRef = useRef<AbortController | null>(null)
  const skipNextLoadIdRef = useRef<string | null>(null)
  // После первого ответа меняется URL того же диалога.
  const scroll = useConversationScroll(threadId, skipNextLoadIdRef.current === threadId, messageSearch.trim()||pins.showPinned?undefined:latestReply(messages))
  const retryRef = useRef<{ key: string; id: string } | null>(null)
  const fileInputRef = useRef<HTMLInputElement | null>(null)

  useEffect(() => {
    const controller = new AbortController()
    setThreadsLoading(true)
    setThreadsError('')
    void Promise.all([
      listAllThreads(controller.signal),
      projectApi.listProjects(controller.signal).catch(() => [] as ProjectOut[]),
    ])
      .then(([threadItems, projectItems]) => {
        if (controller.signal.aborted) return
        setThreads(sortThreads(threadItems))
        setProjects(projectItems)
        setThreadsLoading(false)
      })
      .catch(error => {
        if (controller.signal.aborted) return
        setThreadsError(errorMessage(error, 'Не удалось загрузить историю чатов.'))
        setThreadsLoading(false)
      })
    return () => controller.abort()
  }, [])

  useEffect(() => {
    setAttachments([])
    try {
      const saved: unknown = JSON.parse(readDraft(localDraftKey + '.files') || '[]')
      setFilesToRestore(Array.isArray(saved) ? saved.filter((name): name is string => typeof name === 'string').slice(0, MAX_CHAT_ATTACHMENTS) : [])
    } catch { setFilesToRestore([]) }
  }, [localDraftKey])

  useEffect(() => {
    setMessageSearch('')
    setAllLoaded(false)
    olderRequest.current = null
    setOlderLoading(false)
    if (threadId && skipNextLoadIdRef.current === threadId) {
      skipNextLoadIdRef.current = null
      return
    }
    retryRef.current = null
    setLimitExceeded(false)
    if (abortRef.current) {
      abortRef.current.abort()
      abortRef.current = null
      setSending(false)
      setStatusLabel('')
    }
    if (!threadId) {
      setActiveThread(null)
      setMessages([])
      setSystemPromptInput(draftSystemPrompt)
      setThreadLoading(false)
      setChatError('')
      return
    }
    const controller = new AbortController()
    setThreadLoading(true)
    setChatError('')
    void chatApi
      .getThread(threadId, controller.signal, { limit: 50 })
      .then(detail => {
        if (controller.signal.aborted) return
        setActiveThread(detail.thread)
        setMessages(detail.messages)
        setAllLoaded(detail.messages.length >= detail.thread.message_count)
        setSystemPromptInput(detail.thread.system_prompt)
        setThreadLoading(false)
      })
      .catch(error => {
        if (controller.signal.aborted) return
        setActiveThread(null)
        setMessages([])
        setChatError(errorMessage(error, 'Не удалось загрузить выбранный чат.'))
        setThreadLoading(false)
      })
    return () => controller.abort()
  }, [threadId])

  useEffect(() => {
    setBranchEdit(null)
    if (!threadId) { setBranches([]); return }
    const controller = new AbortController()
    void chatApi.listBranches(threadId, controller.signal).then(result => {
      if (!controller.signal.aborted) setBranches(result)
    }).catch(() => { if (!controller.signal.aborted) setBranches([]) })
    return () => controller.abort()
  }, [threadId])

  useEffect(() => {
    const query = messageSearch.trim()
    setSearchMessages([])
    setSearchHasMore(false)
    if (!threadId || !query) { setSearchLoading(false); return }
    const controller = new AbortController()
    searchRequest.current = controller
    setSearchLoading(true)
    const timer = window.setTimeout(() => {
      void chatApi.getThread(threadId, controller.signal, { q: query.slice(0, 200), limit: 50 }).then(detail => {
        if (controller.signal.aborted) return
        setSearchMessages(detail.messages)
        setSearchHasMore(detail.messages.length === 50)
      }).catch(error => {
        if (!controller.signal.aborted) setChatError(errorMessage(error, 'Не удалось выполнить поиск.'))
      }).finally(() => { if (!controller.signal.aborted) setSearchLoading(false) })
    }, 250)
    return () => { controller.abort(); window.clearTimeout(timer) }
  }, [messageSearch, threadId])

  async function loadEarlierMatches() {
    const signal = searchRequest.current?.signal
    const before = searchMessages[0]?.id
    if (searchLoading || !threadId || !before || !signal || signal.aborted) return
    setSearchLoading(true)
    try {
      const { messages: earlier } = await chatApi.getThread(threadId, signal, {
        q: messageSearch.trim().slice(0, 200), before, limit: 50,
      })
      if (signal.aborted) return
      scroll.prepend(() => setSearchMessages(current => [...earlier, ...current]))
      setSearchHasMore(earlier.length === 50)
    } catch (error) {
      if (!signal.aborted) setChatError(errorMessage(error, 'Не удалось загрузить результаты.'))
    } finally {
      if (!signal.aborted) setSearchLoading(false)
    }
  }

  useEffect(() => {
    if (!drawerOpen) return
    const onKeyDown = (event: globalThis.KeyboardEvent) => {
      if (event.key === 'Escape') setDrawerOpen(false)
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [drawerOpen])

  useEffect(() => () => abortRef.current?.abort(), [])

  async function loadHistory(all: boolean) {
    if (!threadId || !messages.length || olderRequest.current || allLoaded) return
    const requestedThread = threadId
    olderRequest.current = requestedThread
    setOlderLoading(true)
    try {
      const detail = await chatApi.getThread(threadId, undefined, all ? undefined : { limit: 50, before: messages[0].id })
      if (requestedThread !== activeThreadIdRef.current) return
      scroll.prepend(() => setMessages(current => {
        const seen = new Set(current.map(item => item.id))
        return [...detail.messages.filter(item => !seen.has(item.id)), ...current]
      }))
      if (all || detail.messages.length < 50) setAllLoaded(true)
    } catch (error) {
      if (requestedThread === activeThreadIdRef.current) setChatError(errorMessage(error, 'Не удалось загрузить историю.'))
    } finally {
      if (olderRequest.current === requestedThread) olderRequest.current = null
      if (requestedThread === activeThreadIdRef.current) setOlderLoading(false)
    }
  }

  const filteredThreads = useMemo(() => {
    const q = searchQuery.trim().toLowerCase()
    if (!q) return threads
    return threads.filter(item => item.title.toLowerCase().includes(q))
  }, [searchQuery, threads])

  const selectedProjectId = activeThread ? activeThread.linked_project_id ?? '' : draftProjectId

  const openThread = useCallback(
    (nextId?: string) => {
      if (abortRef.current) {
        abortRef.current.abort()
        abortRef.current = null
        setSending(false)
        setStatusLabel('')
      }
      setDrawerOpen(false)
      setConfirmDeleteId(null)
      setEditingId(null)
      onNavigate?.(routePath({ name: 'chat', threadId: nextId }))
    },
    [onNavigate],
  )

  const handleStop = useCallback(() => {
    abortRef.current?.abort()
  }, [])

  const handleAttachFiles = useCallback(
    async (fileList: FileList | File[]) => {
      const files = Array.from(fileList)
      if (!files.length) return
      const remaining = MAX_CHAT_ATTACHMENTS - attachments.length
      if (remaining <= 0) {
        setChatError(`Можно прикрепить не более ${MAX_CHAT_ATTACHMENTS} файлов к одному сообщению.`)
        return
      }
      setExtractBusy(true)
      setChatError('')
      try {
        const added: ChatAttachmentInput[] = []
        for (const file of files.slice(0, remaining)) {
          const extracted = await chatApi.extractFile(file)
          added.push({
            filename: extracted.filename,
            source_format: extracted.source_format,
            content: extracted.content,
            truncated: extracted.truncated,
            pii_redacted: extracted.pii_redacted,
          })
        }
        const next = [...attachments, ...added].slice(0, MAX_CHAT_ATTACHMENTS)
        setAttachments(next)
        setFilesToRestore(current => current.filter(name => !added.some(item => item.filename === name)))
        const remainingNames = filesToRestore.filter(name => !added.some(item => item.filename === name))
        writeDraft(localDraftKey + '.files', JSON.stringify([...remainingNames, ...next.map(item => item.filename)]))
      } catch (error) {
        setChatError(errorMessage(error, 'Не удалось обработать прикреплённый файл.'))
      } finally {
        setExtractBusy(false)
      }
    },
    [attachments, filesToRestore, localDraftKey],
  )

  const handleDrop = useCallback(
    (event: DragEvent<HTMLDivElement>) => {
      event.preventDefault()
      setDragActive(false)
      if (event.dataTransfer.files?.length) {
        void handleAttachFiles(event.dataTransfer.files)
      }
    },
    [handleAttachFiles],
  )

  const handleProjectChange = useCallback(
    async (nextProjectId: string) => {
      const normalized = nextProjectId || null
      if (!activeThread) {
        setDraftProjectId(nextProjectId)
        return
      }
      setChatError('')
      try {
        const updated = await chatApi.updateThread(activeThread.id, {
          linked_project_id: normalized,
        })
        setActiveThread(updated)
        setThreads(prev => sortThreads(prev.map(item => (item.id === updated.id ? updated : item))))
      } catch (error) {
        setChatError(errorMessage(error, 'Не удалось изменить привязку проекта.'))
      }
    },
    [activeThread],
  )

  const handleSaveSystemPrompt = useCallback(async () => {
    if (!activeThread) {
      setDraftSystemPrompt(systemPromptInput.trim())
      setShowSystemPrompt(false)
      return
    }
    setSystemPromptSaving(true)
    setChatError('')
    try {
      const updated = await chatApi.updateThread(activeThread.id, {
        system_prompt: systemPromptInput.trim(),
      })
      setActiveThread(updated)
      setThreads(prev => sortThreads(prev.map(item => (item.id === updated.id ? updated : item))))
      setShowSystemPrompt(false)
    } catch (error) {
      setChatError(errorMessage(error, 'Не удалось сохранить системную инструкцию.'))
    } finally {
      setSystemPromptSaving(false)
    }
  }, [activeThread, systemPromptInput])

  const handleSaveRename = useCallback(async (targetId: string) => {
    const cleaned = editingTitle.trim()
    if (!cleaned) {
      setEditingId(null)
      return
    }
    setChatError('')
    try {
      const updated = await chatApi.updateThread(targetId, { title: cleaned })
      setThreads(prev => sortThreads(prev.map(item => (item.id === updated.id ? updated : item))))
      setActiveThread(prev => (prev?.id === updated.id ? updated : prev))
      nav?.refresh()
      setEditingId(null)
    } catch (error) {
      setChatError(errorMessage(error, 'Не удалось переименовать чат.'))
    }
  }, [editingTitle, nav?.refresh])

  const handleDeleteThread = useCallback(
    async (targetId: string) => {
      setChatError('')
      try {
        await chatApi.deleteThread(targetId)
        const owner = shellProps.profile?.id ?? 'anonymous'
        const key = draftKey(owner, targetId)
        writeDraft(key, '')
        writeDraft(key + '.retry', '')
        writeDraft(`gupkamentor.chat.pins.v1.${owner}.${targetId}`, '')
        setThreads(prev => prev.filter(item => item.id !== targetId))
        nav?.refresh()
        setConfirmDeleteId(null)
        if (activeThread?.id === targetId || threadId === targetId) {
          openThread(undefined)
        }
      } catch (error) {
        setChatError(errorMessage(error, 'Не удалось удалить чат.'))
      }
    },
    [activeThread?.id, openThread, threadId, shellProps.profile?.id],
  )

  const handleSend = useCallback(async (repeatText?: string) => {
    const content = (repeatText ?? composer).trim()
    if (!content || remaining || sending || sendLockRef.current || extractBusy || (repeatText === undefined && filesToRestore.length > 0) || threadLoading || (threadId && !activeThread) || messageLength(content) > MAX_MESSAGE_CHARS) return
    sendLockRef.current = true

    const controller = new AbortController()
    abortRef.current = controller
    const pendingAttachments = repeatText === undefined ? [...attachments] : []
    const key = JSON.stringify([activeThread?.id, content, pendingAttachments,
      activeThread ? null : [draftProjectId, draftSystemPrompt]])
    let savedRetry: { key?: string; id?: string } = {}
    if (!pendingAttachments.length) {
      try {
        const parsed: unknown = JSON.parse(readDraft(localDraftKey + '.retry') || '{}')
        if (parsed && typeof parsed === 'object') savedRetry = parsed as { key?: string; id?: string }
      } catch { /* Повреждённая запись не мешает отправке. */ }
    }
    const clientMessageId = retryRef.current?.key === key ? retryRef.current.id
      : savedRetry.key === key && typeof savedRetry.id === 'string' ? savedRetry.id : makeClientMessageId()
    retryRef.current = { key, id: clientMessageId }
    if (!pendingAttachments.length) writeDraft(localDraftKey + '.retry', JSON.stringify({ key, id: clientMessageId }))

    setLimitExceeded(false)
    setMessageSearch('')
    pins.setShowPinned(false)
    setSending(true)
    setPartial('')
    setQuestion(content)
    let buffer = ''
    let frame = 0
    const onDelta = (text: string) => {
      if (controller.signal.aborted) return
      buffer += text
      if (!frame) frame = requestAnimationFrame(() => {
        frame = 0
        if (!controller.signal.aborted && abortRef.current === controller) setPartial(buffer)
      })
    }
    setStatusLabel(CHAT_STATUS_LABELS.thinking)
    setChatError('')
    if (repeatText === undefined) setAttachments([])

    try {
      const response = activeThread
        ? await chatApi.sendTurnWithFallback({
            threadId: activeThread.id,
            payload: {
              content,
              client_message_id: clientMessageId,
              attachments: pendingAttachments,
            },
            options: {
              signal: controller.signal,
              onDelta,
              onStatus: status => setStatusLabel(CHAT_STATUS_LABELS[status] ?? 'Формирую ответ…'),
            },
          })
        : await chatApi.sendTurnWithFallback({
            threadId: null,
            payload: {
              content,
              client_message_id: clientMessageId,
              attachments: pendingAttachments,
              linked_project_id: draftProjectId || null,
              system_prompt: draftSystemPrompt,
            },
            options: {
              signal: controller.signal,
              onDelta,
              onStatus: status => setStatusLabel(CHAT_STATUS_LABELS[status] ?? 'Формирую ответ…'),
            },
          })

      controller.signal.throwIfAborted()
      retryRef.current = null
      writeDraft(localDraftKey + '.retry', '')
      if (repeatText === undefined) {
        setComposer('')
        writeDraft(localDraftKey + '.files', '')
        setFilesToRestore([])
      }
      setActiveThread(response.thread)
      setMessages(prev => {
        const next = activeThread ? [...prev] : []
        for (const item of [response.user_message, response.assistant_message]) {
          const index = next.findIndex(message => message.id === item.id)
          if (index >= 0) next[index] = item
          else next.push(item)
        }
        return next
      })
      setThreads(prev => {
        const rest = prev.filter(item => item.id !== response.thread.id)
        return sortThreads([response.thread, ...rest])
      })
      if (!activeThread) {
        setDraftProjectId('')
        setDraftSystemPrompt('')
        skipNextLoadIdRef.current = response.thread.id
        onNavigate?.(routePath({ name: 'chat', threadId: response.thread.id }), { replace: true })
      }
    } catch (error) {
      if (abortRef.current !== controller) return
      if (!controller.signal.aborted) pause(error)
      if (repeatText === undefined) {
        setComposer(content)
        setAttachments(pendingAttachments)
      }
      if (!controller.signal.aborted) setChatError(errorMessage(error, 'Не удалось получить ответ ассистента.'))
    } finally {
      cancelAnimationFrame(frame)
      sendLockRef.current = false
      if (abortRef.current === controller) {
        abortRef.current = null
        setSending(false)
        setStatusLabel('')
      }
    }
  }, [
    activeThread,
    attachments,
    composer,
    draftProjectId,
    draftSystemPrompt,
    extractBusy,
    filesToRestore,
    localDraftKey,
    threadId,
    threadLoading,
    onNavigate,
    sending,
    setComposer,
    pause,
    remaining,
  ])

  const handleComposerKeyDown = useCallback(
    (event: KeyboardEvent<HTMLTextAreaElement>) => {
      if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) {
        event.preventDefault()
        void handleSend()
      }
    },
    [handleSend],
  )

  return (
    <AppShell
      {...shellProps}
      activeRoute={{ name: 'chat', threadId }}
      mainClassName="chat-shell-main"
    >
      <div className="chat-layout">
        {drawerOpen && (
          <button
            type="button"
            className="chat-drawer-backdrop"
            aria-label="Закрыть историю чатов"
            onClick={() => setDrawerOpen(false)}
          />
        )}

        <aside
          className={drawerOpen ? 'chat-sidebar chat-sidebar--open' : 'chat-sidebar'}
          aria-label="История личных чатов"
        >
          <div className="chat-sidebar-head">
            <button
              type="button"
              className="chat-new-btn"
              onClick={() => openThread(undefined)}
            >
              <Plus size={16} aria-hidden="true" />
              <span>Новый чат</span>
            </button>
            <button
              type="button"
              className="chat-sidebar-close"
              aria-label="Скрыть список чатов"
              onClick={() => setDrawerOpen(false)}
            >
              <X size={16} aria-hidden="true" />
            </button>
          </div>

          <label className="chat-search-box">
            <Search size={14} aria-hidden="true" />
            <input
              type="search"
              placeholder="Поиск по чатам…"
              aria-label="Поиск по заголовкам чатов"
              value={searchQuery}
              onChange={event => setSearchQuery(event.target.value)}
            />
          </label>

          <div className="chat-thread-list">
            {threadsLoading && <p className="chat-sidebar-hint" role="status">Загрузка чатов…</p>}
            {!threadsLoading && threadsError && (
              <p className="chat-sidebar-error" role="alert">{threadsError}</p>
            )}
            {!threadsLoading && !threadsError && filteredThreads.length === 0 && (
              <p className="chat-sidebar-hint">
                {searchQuery ? 'Ничего не найдено.' : 'Пока нет диалогов. Напишите первый вопрос.'}
              </p>
            )}
            {filteredThreads.map(item => {
              const isSelected = activeThread?.id === item.id || (!activeThread && threadId === item.id)
              const isEditing = editingId === item.id
              const isConfirmingDelete = confirmDeleteId === item.id

              return (
                <div
                  key={item.id}
                  className={isSelected ? 'chat-thread-item chat-thread-item--active' : 'chat-thread-item'}
                >
                  {isEditing ? (
                    <div className="chat-thread-rename">
                      <input
                        type="text"
                        value={editingTitle}
                        autoFocus
                        maxLength={255}
                        aria-label="Новое название чата"
                        onChange={event => setEditingTitle(event.target.value)}
                        onKeyDown={event => {
                          if (event.key === 'Enter') void handleSaveRename(item.id)
                          if (event.key === 'Escape') setEditingId(null)
                        }}
                      />
                      <button
                        type="button"
                        className="chat-icon-btn"
                        aria-label="Сохранить название"
                        onClick={() => void handleSaveRename(item.id)}
                      >
                        <Check size={14} aria-hidden="true" />
                      </button>
                      <button
                        type="button"
                        className="chat-icon-btn"
                        aria-label="Отменить переименование"
                        onClick={() => setEditingId(null)}
                      >
                        <X size={14} aria-hidden="true" />
                      </button>
                    </div>
                  ) : isConfirmingDelete ? (
                    <div className="chat-thread-confirm">
                      <span>Удалить?</span>
                      <button
                        type="button"
                        className="chat-confirm-danger"
                        onClick={() => void handleDeleteThread(item.id)}
                      >
                        Да
                      </button>
                      <button
                        type="button"
                        className="chat-confirm-cancel"
                        onClick={() => setConfirmDeleteId(null)}
                      >
                        Нет
                      </button>
                    </div>
                  ) : (
                    <>
                      <button
                        type="button"
                        className="chat-thread-select"
                        onClick={() => openThread(item.id)}
                        aria-current={isSelected ? 'page' : undefined}
                      >
                        <MessageSquare size={14} className="chat-thread-icon" aria-hidden="true" />
                        <span className="chat-thread-title">{item.title}</span>
                      </button>
                      <div className="chat-thread-actions">
                        {!item.project_access_lost && <Favorite id={'chat:' + item.id} label={item.title} />}
                        <button
                          type="button"
                          className="chat-icon-btn"
                          aria-label={`Переименовать чат ${item.title}`}
                          onClick={() => {
                            setConfirmDeleteId(null)
                            setEditingId(item.id)
                            setEditingTitle(item.title)
                          }}
                        >
                          <Pencil size={13} aria-hidden="true" />
                        </button>
                        <button
                          type="button"
                          className="chat-icon-btn"
                          aria-label={`Удалить чат ${item.title}`}
                          onClick={() => {
                            setEditingId(null)
                            setConfirmDeleteId(item.id)
                          }}
                        >
                          <Trash2 size={13} aria-hidden="true" />
                        </button>
                      </div>
                    </>
                  )}
                </div>
              )
            })}
          </div>
        </aside>

        <section className="chat-main" aria-label="Свободный ИИ-чат">
          <header className="chat-topbar">
            <div className="chat-topbar-left">
              <button
                type="button"
                className="chat-drawer-toggle"
                aria-label="Открыть историю чатов"
                onClick={() => setDrawerOpen(true)}
              >
                <Menu size={18} aria-hidden="true" />
              </button>

              <label className="chat-project-selector">
                <FolderKanban size={14} aria-hidden="true" />
                <span className="chat-sr-only">Контекст проекта</span>
                <select
                  value={selectedProjectId}
                  onChange={event => void handleProjectChange(event.target.value)}
                  aria-label="Контекст проекта (только чтение)"
                >
                  <option value="">Без проекта</option>
                  {projects.map(project => (
                    <option key={project.id} value={project.id}>
                      {project.title}
                    </option>
                  ))}
                </select>
                {selectedProjectId && <span className="chat-readonly-badge">Read-only</span>}
              </label>
            </div>

            <div className="chat-topbar-right">
              <button
                type="button"
                className="chat-bar-btn"
                aria-expanded={showSystemPrompt}
                onClick={() => {
                  setSystemPromptInput(activeThread ? activeThread.system_prompt : draftSystemPrompt)
                  setShowSystemPrompt(prev => !prev)
                }}
              >
                <SlidersHorizontal size={14} aria-hidden="true" />
                <span>Инструкция</span>
              </button>
              <button
                type="button"
                className={llmSession.hasActiveByok ? 'chat-bar-btn chat-bar-btn--active' : 'chat-bar-btn'}
                onClick={() => setByokOpen(true)}
              >
                <span>{llmSession.hasActiveByok ? 'Модель ИИ · Свой API' : 'Модель ИИ'}</span>
              </button>
            </div>
          </header>

          {activeThread?.project_access_lost && (
            <div className="chat-notice" role="status">
              Доступ к привязанному проекту потерян — ответы формируются без проектного контекста.
            </div>
          )}

          {showSystemPrompt && (
            <div className="chat-system-prompt-panel">
              <RolePicker pick={setSystemPromptInput}/>
              <label htmlFor="chat-system-prompt" className="chat-system-prompt-label">
                Системная инструкция для этого чата (необязательно)
              </label>
              <textarea
                id="chat-system-prompt"
                rows={3}
                maxLength={4000}
                value={systemPromptInput}
                placeholder="Например: отвечай кратко, структурируй в таблицы и давай примеры кода на TypeScript."
                onChange={event => setSystemPromptInput(event.target.value)}
              />
              <div className="chat-system-prompt-actions">
                <button
                  type="button"
                  className="chat-bar-btn chat-bar-btn--active"
                  disabled={systemPromptSaving}
                  onClick={() => void handleSaveSystemPrompt()}
                >
                  {systemPromptSaving ? 'Сохраняю…' : 'Сохранить'}
                </button>
                <button
                  type="button"
                  className="chat-bar-btn"
                  onClick={() => setShowSystemPrompt(false)}
                >
                  Закрыть
                </button>
              </div>
            </div>
          )}

          {branches.length > 1 && <label className="conversation-search">Вариант диалога
            <select aria-label="Вариант диалога" value={threadId} onChange={event => openThread(event.target.value)}>
              {branches.map((branch, index) => <option key={branch.id} value={branch.id}>{index === 0 ? 'Исходный диалог' : `Вариант ${index}`}</option>)}
            </select>
          </label>}
          {messages.length > 0 && <div className="conversation-search">
            <span>Поиск в переписке</span>
            <input type="search" aria-label="Поиск в переписке" maxLength={200} value={messageSearch} placeholder="Найти сообщение" onChange={event => setMessageSearch(event.target.value)} />
            <button type="button" disabled={olderLoading} onClick={() => void (async () => {
              try {
                const items = threadId && !allLoaded ? (await chatApi.getThread(threadId)).messages : messages
                exportConversation(activeThread?.title ?? 'Чат', items.map(item => ({ role: item.role === 'user' ? 'Вы' : 'Ассистент', text: item.content })))
              } catch (error) { setChatError(errorMessage(error, 'Не удалось экспортировать историю.')) }
            })()}>Экспорт</button>
            <button type="button" aria-pressed={pins.showPinned} onClick={() => { setMessageSearch(''); pins.setShowPinned(!pins.showPinned) }}>Закреплённые {pins.pins.length}</button>
          </div>}
          <div className="chat-messages" data-long-history={messages.length > 150} role="log" aria-label="Переписка" {...scroll.list} onScroll={event => {
            scroll.list.onScroll()
            if (event.currentTarget.scrollTop < 80 && !threadLoading && !sending && !messageSearch.trim() && !pins.showPinned) void loadHistory(false)
          }}>
            {searchLoading && <p role="status">Поиск по истории…</p>}
            {messageSearch.trim() && searchHasMore && (
              <button type="button" className="conversation-pin" disabled={searchLoading}
                onClick={() => void loadEarlierMatches()}>Показать более ранние совпадения</button>
            )}
            {!allLoaded && !messageSearch.trim() && messages.length > 0 && <button type="button" className="chat-bar-btn" disabled={olderLoading} onClick={() => void loadHistory(false)}>{olderLoading ? 'Загрузка…' : 'Загрузить предыдущие сообщения'}</button>}
            {threadLoading && <p className="chat-empty-state" role="status">Загрузка сообщений…</p>}

            {!threadLoading && !sending && messages.length === 0 && (
              <div className="chat-welcome">
                <h1>Свободный чат</h1>
                <p>
                  Задайте любой вопрос, разберите код или прикрепите документ (.md, .txt, .pdf, .docx).
                  При необходимости подключите проект в режиме только чтения сверху.
                </p>
                <div className="chat-suggestions">
                  <button
                    type="button"
                    className="chat-suggestion-chip"
                    onClick={() => setComposer('Сформулируй 5 вопросов для проверки гипотезы о спросе')}
                  >
                    5 вопросов для проверки гипотезы
                  </button>
                  <button
                    type="button"
                    className="chat-suggestion-chip"
                    onClick={() => setComposer('Разбери риски запуска MVP и предложи таблицу приоритетов')}
                  >
                    Риски запуска MVP в таблице
                  </button>
                </div>
              </div>
            )}

            <ConversationRows box={scroll.list.ref} reveal={scroll.reveal}
              items={(messageSearch.trim() ? searchMessages : showPinned ? pinnedMessages : messages).filter(msg => !showPinned || pins.pins.includes(msg.id))}
              render={(msg, index) => <>
              {messageDay(msg.created_at) && messageDay(msg.created_at) !== messageDay((messageSearch.trim() ? searchMessages : showPinned ? pinnedMessages : messages)[index - 1]?.created_at) && <div className="conversation-date">{messageDay(msg.created_at)}</div>}
              <article data-response={msg.id} className={msg.role === 'user' ? 'chat-msg chat-msg--user' : 'chat-msg chat-msg--assistant'}>
                <div className="chat-msg-meta">
                  <span>{msg.role === 'user' ? 'Вы' : 'Ассистент'}</span>
                  {msg.model_id && <span className="chat-msg-model">{msg.model_id}</span>}
                  {msg.role === 'user' && msg.attachments_meta.length === 0 && <button type="button" className="conversation-pin" disabled={sending} onClick={() => setBranchEdit({ id: msg.id, text: msg.content })}>Изменить и создать вариант</button>}
                  <button type="button" className="conversation-pin" disabled={sending} onMouseDown={event => event.preventDefault()} onClick={event => {
                    const article = event.currentTarget.closest('article')
                    if (article) {
                      const next = [composer, quoteMessage(article, msg.content)].filter(Boolean).join('\n\n')
                      if (messageLength(next) > MAX_MESSAGE_CHARS) setLimitExceeded(true)
                      else setComposer(next)
                    }
                  }}>Цитировать</button>
                  <button type="button" className="conversation-pin" aria-pressed={pins.pins.includes(msg.id)} onClick={() => pins.toggle(msg.id)}>{pins.pins.includes(msg.id) ? 'Открепить' : 'Закрепить'}</button>
                </div>
                {branchEdit?.id === msg.id && <div>
                  <textarea aria-label="Изменённое сообщение" value={branchEdit.text} maxLength={MAX_MESSAGE_CHARS} onChange={event => setBranchEdit({ id: msg.id, text: event.target.value })} />
                  <button type="button" className="conversation-pin" disabled={branchBusy || !branchEdit.text.trim()} onClick={() => void (async () => {
                    if (!threadId || !branchEdit.text.trim()) return
                    setBranchBusy(true)
                    try {
                      const created = await chatApi.createBranch(threadId, msg.id)
                      const key = draftKey(shellProps.profile?.id ?? 'anonymous', created.id)
                      if (!writeDraft(key, branchEdit.text)) { setChatError('Вариант создан, но черновик не сохранился. Скопируйте изменённый текст и откройте вариант из списка.'); setThreads(prev => sortThreads([created, ...prev])); return }
                      setThreads(prev => sortThreads([created, ...prev]))
                      setBranchEdit(null)
                      openThread(created.id)
                    } catch (error) { setChatError(errorMessage(error, 'Не удалось создать вариант.')) }
                    finally { setBranchBusy(false) }
                  })()}>Создать вариант с черновиком</button>
                  <button type="button" className="conversation-pin" onClick={() => setBranchEdit(null)}>Отмена</button>
                </div>}
                {msg.attachments_meta.length > 0 && (
                  <div className="chat-msg-attachments">
                    {msg.attachments_meta.map((att, idx) => (
                      <span key={`${msg.id}-att-${idx}`} className="chat-attachment-chip">
                        <FileText size={12} aria-hidden="true" />
                        <span>{att.filename}</span>
                        {att.pii_redacted && <span className="chat-pii-tag">PII скрыты</span>}
                      </span>
                    ))}
                  </div>
                )}
                {msg.role === 'assistant' ? (
                  <><ChatMarkdown content={msg.content} />
                    <AnswerTools key={msg.id} source="chat" initial={msg.my_rating} id={msg.id} text={msg.content} projects={projects}/>
                    {!showPinned && !messageSearch.trim() && messages[index - 1]?.role === 'user' && messages[index - 1].attachments_meta.length === 0 && <button type="button" className="conversation-pin" disabled={sending || threadLoading}
                      onClick={() => void handleSend(messages[index - 1].content)}>Ответить заново в текущем контексте</button>}</>
                ) : (
                  <p className="chat-user-text">{msg.content}</p>
                )}
              </article>
              </>} />

            {sending && <article className="chat-msg chat-msg--user">
              <div className="chat-msg-meta">Вы</div>
              <p className="chat-user-text">{question}</p>
            </article>}
            {sending && partial && <article className="chat-msg chat-msg--assistant chat-partial" aria-busy="true">
              <div className="chat-msg-meta">Ассистент</div>
              <p className="chat-user-text">{partial}</p>
            </article>}
            {sending && (
              <div className="chat-live-status" role="status" aria-live="polite">
                <span className="chat-live-dot" aria-hidden="true" />
                <span>{partial ? 'Печатаю…' : statusLabel || 'Формирую ответ…'}</span>
                <span aria-hidden="true">{elapsed}</span>
              </div>
            )}

          </div>
          {scroll.jump}

          <ConnectionNotice />
          {filesToRestore.length > 0 && <div role="status">После перезагрузки выберите файлы заново: {filesToRestore.join(', ')}. <button type="button" className="chat-bar-btn" onClick={() => fileInputRef.current?.click()}>Выбрать файлы</button> <button type="button" className="chat-bar-btn" onClick={() => { setFilesToRestore([]); writeDraft(localDraftKey + '.files', attachments.length ? JSON.stringify(attachments.map(item => item.filename)) : '') }}>Продолжить без них</button></div>}
          {draftConflict && <div role="alert">Черновик изменён в другой вкладке. <button type="button" className="chat-bar-btn" onClick={() => resolveDraftConflict(false)}>Оставить текущий</button> <button type="button" className="chat-bar-btn" onClick={() => resolveDraftConflict(true)}>Взять из другой вкладки</button></div>}
          {!draftSaved && <p role="alert">Не удалось сохранить черновик в браузере. Скопируйте текст перед закрытием страницы и проверьте настройки хранилища.</p>}
          {chatError && (
            <div className="chat-error" role="alert">
              <span>{chatError}</span>
              {threadId && !activeThread && nav && <button className="chat-bar-btn" type="button"
                onClick={() => nav.go('/dashboard')}>
                В рабочий центр
              </button>}
              <button
                type="button"
                className="chat-icon-btn"
                aria-label="Скрыть ошибку"
                onClick={() => setChatError('')}
              >
                <X size={14} aria-hidden="true" />
              </button>
            </div>
          )}

          <div
            className={dragActive ? 'chat-composer chat-composer--drag' : 'chat-composer'}
            onDragOver={event => {
              event.preventDefault()
              setDragActive(true)
            }}
            onDragLeave={() => setDragActive(false)}
            onDrop={handleDrop}
          >
            {attachments.length > 0 && (
              <div className="chat-pending-attachments">
                {attachments.map((att, idx) => (
                  <span key={`${att.filename}-${idx}`} className="chat-attachment-chip">
                    <FileText size={12} aria-hidden="true" />
                    <span>{att.filename}</span>
                    {att.pii_redacted && <span className="chat-pii-tag">PII скрыты</span>}
                    <button
                      type="button"
                      className="chat-chip-remove"
                      aria-label={`Убрать файл ${att.filename}`}
                      onClick={() => { const next = attachments.filter((_, i) => i !== idx); setAttachments(next); const names = [...filesToRestore, ...next.map(item => item.filename)]; writeDraft(localDraftKey + '.files', names.length ? JSON.stringify(names) : '') }}
                    >
                      <X size={12} aria-hidden="true" />
                    </button>
                  </span>
                ))}
              </div>
            )}

            <textarea
              rows={2}
              disabled={sending}
              value={composer}
              placeholder="Напишите сообщение… (Enter — отправить, Shift+Enter — новая строка)"
              aria-label="Сообщение для ассистента"
              aria-describedby={limitExceeded || counter ? 'chat-character-count' : undefined}
              onChange={event => {
                const value = event.target.value
                const tooLong = messageLength(value) > MAX_MESSAGE_CHARS
                setLimitExceeded(tooLong)
                if (!tooLong) {
                  if (value !== composer) {
                    retryRef.current = null
                    writeDraft(localDraftKey + '.retry', '')
                  }
                  setComposer(value)
                }
              }}
              onKeyDown={handleComposerKeyDown}
            />

            {(limitExceeded || counter) && <small id="chat-character-count" role="status">
              {limitExceeded ? MESSAGE_LIMIT_NOTICE : counter}
            </small>}
            <div className="chat-composer-bar">
              <div className="chat-composer-left">
                <input
                  ref={fileInputRef}
                  type="file"
                  accept=".md,.txt,.pdf,.docx"
                  multiple
                  hidden
                  onChange={event => {
                    if (event.target.files?.length) {
                      void handleAttachFiles(event.target.files)
                    }
                    event.target.value = ''
                  }}
                />
                <button
                  type="button"
                  className="chat-bar-btn"
                  disabled={extractBusy || attachments.length >= MAX_CHAT_ATTACHMENTS}
                  onClick={() => fileInputRef.current?.click()}
                >
                  <Paperclip size={14} aria-hidden="true" />
                  <span>{extractBusy ? 'Читаю файл…' : '+ Файл'}</span>
                </button>
                <span className="chat-composer-hint">PII маскируются перед отправкой</span>
              </div>

              {sending ? (
                <button
                  type="button"
                  className="chat-send-btn chat-send-btn--stop"
                  onClick={handleStop}
                >
                  <Square size={14} aria-hidden="true" />
                  <span>Остановить</span>
                </button>
              ) : (
                <button
                  type="button"
                  className="chat-send-btn"
                  disabled={!composer.trim() || extractBusy || filesToRestore.length > 0 || remaining > 0 || threadLoading || Boolean(threadId && !activeThread)}
                  onClick={() => void handleSend()}
                >
                  <Send size={14} aria-hidden="true" />
                  <span>{remaining ? `Повтор через ${remaining} с` : 'Отправить'}</span>
                </button>
              )}
            </div>
          </div>
        </section>
      </div>

      <ByokSettingsModal open={byokOpen} onClose={() => setByokOpen(false)} />
    </AppShell>
  )
}
