import type { ArtifactModule } from '../api/types'
import { useEffect, useRef, useState, type FormEvent } from 'react'
import { errorMessage } from '../api/client'
import {
  MAX_MEMORY_CONTENT_CHARS,
  MAX_MEMORY_ENTRIES_PER_PROJECT,
  MEMORY_KIND_LABELS,
  memoryApi,
  type MemoryKind,
  type ProjectMemoryOut,
  type DecisionEvent,
  type MentorMaterial,
  type ChangeImpact,
} from '../api/memory'
import { captureOpener, focusInsideDialog, restoreOpenerFocus } from '../dialogFocus'
import '../platform/byokModal.css'

const MEMORY_KINDS: readonly MemoryKind[] = [
  'decision',
  'constraint',
  'fact',
  'preference',
  'summary',
] as const

export interface ProjectMemoryPanelProps {
  projectId: string
  entries: ProjectMemoryOut[]
  loading?: boolean
  loadError?: string
  onReview?: (module: ArtifactModule, request: string)=>void
  onEntriesChange: (next: ProjectMemoryOut[]) => void
}

/** Содержимое окна долговременной памяти проекта (вынесено отдельно для SSR-тестирования). */
export function ProjectMemoryPanel({
  projectId,
  entries,
  loading = false,
  loadError = '',
  onReview,
  onEntriesChange,
}: ProjectMemoryPanelProps) {
  const [kind, setKind] = useState<MemoryKind>('decision')
  const [content, setContent] = useState('')
  const [reason, setReason] = useState('')
  const [decisions, setDecisions] = useState<DecisionEvent[] | null>(null)
  const [materials, setMaterials] = useState<MentorMaterial[] | null>(null)
  const [updatingMaterial, setUpdatingMaterial] = useState('')
  const [impactSource, setImpactSource] = useState('research_plan')
  const [impact, setImpact] = useState<ChangeImpact[] | null>(null)
  const [impactLoading, setImpactLoading] = useState(false)
  const [submitting, setSubmitting] = useState(false)
  const [deletingId, setDeletingId] = useState<string | null>(null)
  const [formError, setFormError] = useState('')
  const [notice, setNotice] = useState('')
  const [context, setContext] = useState<Array<{kind: string; content: string; source_mode?: string}> | null>(null)
  const [contextLoading, setContextLoading] = useState(false)

  const [editing, edit] = useState<ProjectMemoryOut | null>(null)
  const atLimit = !editing && entries.length >= MAX_MEMORY_ENTRIES_PER_PROJECT
  const trimmedLen = content.trim().length

  async function handleAdd(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (submitting || atLimit) return
    setFormError('')
    setNotice('')
    if (trimmedLen < 3) {
      setFormError('Текст записи должен содержать минимум 3 символа.')
      return
    }
    setSubmitting(true)
    try {
      const created = editing ? await memoryApi.update(projectId, editing, kind, content, reason) : await memoryApi.create(projectId, { kind, content, reason })
      onEntriesChange([created, ...entries.filter(item => item.id !== created.id)])
      edit(null)
      setContent('')
      setReason('')
      setDecisions(null)
      setNotice('Запись сохранена в памяти проекта.')
    } catch (error) {
      setFormError(errorMessage(error, 'Не удалось сохранить запись памяти.'))
    } finally {
      setSubmitting(false)
    }
  }

  async function handleDelete(memoryId: string) {
    if (deletingId) return
    setFormError('')
    setNotice('')
    setDeletingId(memoryId)
    try {
      await memoryApi.remove(projectId, memoryId)
      setDecisions(null)
      onEntriesChange(entries.filter(item => item.id !== memoryId))
    } catch (error) {
      setFormError(errorMessage(error, 'Не удалось удалить запись памяти.'))
    } finally {
      setDeletingId(null)
    }
  }

  return (
    <div className="byok-panel">
      <div className="memory-meta-row">
        <span>Факты и решения, которые ИИ-тренер учитывает в следующих диалогах.</span>
        <strong>{entries.length} / {MAX_MEMORY_ENTRIES_PER_PROJECT}</strong>
      </div>
      <button type="button" className="byok-btn" disabled={contextLoading}
        onClick={() => {
          if (context) { setContext(null); return }
          setContextLoading(true)
          setFormError('')
          void memoryApi.context(projectId).then(setContext)
            .catch(error => setFormError(errorMessage(error, 'Не удалось загрузить контекст.')))
            .finally(() => setContextLoading(false))
        }}>
        {contextLoading ? 'Загрузка…' : context ? 'Скрыть контекст наставника' : 'Посмотреть контекст наставника'}
      </button>
      {context && <section aria-label="Контекст наставника">
        <p className="byok-note">Срез сохранённых записей и разделов для следующего сообщения. Личные данные скрываются автоматически. При изменении проекта обновите просмотр.</p>
        {context.length === 0 ? <p>Пока нет сохранённых данных для контекста.</p> :
          <ul className="memory-list">{context.map((item, index) =>
            <li className="memory-item" key={index}>
              <span className="memory-kind-badge">{item.source_mode || MEMORY_KIND_LABELS[item.kind as MemoryKind] || item.kind}</span>
              <p className="memory-item-content">{item.content}</p>
            </li>)}</ul>}
      </section>}
      <button type="button" className="byok-btn" onClick={() => {
        if (decisions) { setDecisions(null); return }
        void memoryApi.decisions(projectId).then(setDecisions)
          .catch(error => setFormError(errorMessage(error, 'Не удалось загрузить историю решений.')))
      }}>{decisions ? 'Скрыть историю решений' : 'История решений'}</button>
      <p className="byok-note">При удалении решения его текст останется в журнале команды. Не добавляйте сюда пароли и персональные данные.</p>
      {decisions && <section aria-label="История решений">
        <p className="byok-note">Здесь сохраняются изменения решений, начиная с включения истории.</p>
        {decisions.length === 0 ? <p>История пока пуста.</p> :
          <ul className="memory-list">{decisions.map(item =>
            <li className="memory-item" key={item.id}>
              <span className="memory-kind-badge">{item.action === 'created' ? 'Принято' : item.action === 'updated' ? 'Изменено' : 'Удалено'} · {new Date(item.created_at).toLocaleString('ru-RU')}</span>
              <p className="memory-item-content">{item.content}</p>
              {item.reason && <p className="byok-note">Причина: {item.reason}</p>}
            </li>)}</ul>}
      </section>}
      <button type="button" className="byok-btn" onClick={() => {
        if (materials) { setMaterials(null); return }
        void memoryApi.materials(projectId).then(setMaterials)
          .catch(error => setFormError(errorMessage(error, 'Не удалось загрузить материалы.')))
      }}>{materials ? 'Скрыть материалы' : 'Материалы для наставника'}</button>
      {materials && <section aria-label="Материалы для наставника">
        <p className="byok-note">Исключённые материалы недоступны для поиска и чтения в будущих запросах наставника. Ранее сформированные выводы, записи памяти и переписка сохраняются и могут содержать сведения из них.</p>
        {materials.length === 0 ? <p>Материалов пока нет.</p> :
          <ul className="memory-list">{materials.map(item =>
            <li className="memory-item" key={item.id}>
              <label><input type="checkbox" checked={!item.excluded} disabled={!!updatingMaterial}
                onChange={event => {
                  const excluded = !event.target.checked
                  setUpdatingMaterial(item.id)
                  void memoryApi.setMaterial(projectId, item.id, excluded)
                    .then(() => setMaterials(current => current?.map(row => row.id === item.id ? {...row, excluded} : row) ?? null))
                    .catch(error => setFormError(errorMessage(error, 'Не удалось изменить настройку материала.')))
                    .finally(() => setUpdatingMaterial(''))
                }} /> {item.code} · {item.title}</label>
            </li>)}</ul>}
      </section>}
      <section aria-label="Последствия изменения раздела">
        <h3>Что проверить после изменения</h3>
        <p className="byok-note">Покажем сохранённые разделы, которые могут зависеть от изменённого. Список составлен по порядку этапов проекта и требует проверки человеком.</p>
        <label className="byok-field">
          <span>Изменяемый раздел</span>
          <select disabled={impactLoading} value={impactSource} onChange={event => {setImpactSource(event.target.value); setImpact(null)}}>
            <option value="ikr">ИКР</option>
            <option value="research_plan">План исследования и аудитория</option>
            <option value="research_analysis">Анализ исследования</option>
            <option value="smarter">SMARTER</option>
            <option value="canvas">Lean Canvas</option>
            <option value="story_map">User Story Map</option>
          </select>
        </label>
        <button type="button" className="byok-btn" disabled={impactLoading} onClick={() => {
          setImpactLoading(true)
          setFormError('')
          void memoryApi.impact(projectId, impactSource).then(setImpact)
            .catch(error => setFormError(errorMessage(error, 'Не удалось рассчитать последствия.')))
            .finally(() => setImpactLoading(false))
        }}>{impactLoading ? 'Загрузка…' : 'Посмотреть последствия'}</button>
        {!!impact?.length&&<p className="byok-note">{onReview?'Вопрос появится в поле наставника. Перед отправкой его можно отредактировать.':'Чтобы подготовить вопрос, освободите поле ввода и место для вкладки.'}</p>}
        {impact && (impact.length === 0 ? <p className="byok-note">Нет сохранённых последующих разделов.</p> :
          <ul className="memory-list">{impact.map(item => <li className="memory-item" key={item.module}>
            {({research_plan:'План исследования', research_analysis:'Анализ исследования', smarter:'SMARTER', canvas:'Lean Canvas', story_map:'User Story Map'} as Record<string,string>)[item.module] ?? item.module}
            {' · версия '}{item.version}
            {onReview&&<button type="button" className="byok-btn" onClick={()=>onReview(item.module as ArtifactModule,
              'Проверь, как изменения в разделе '+impactSource+' влияют на '+item.module+' (версия '+item.version+'). Сошлись на сохранённых фактах, объясни последствия и предложи черновик только при необходимости.')}>Подготовить вопрос</button>}
          </li>)}</ul>)}
      </section>

      <form className="memory-form" onSubmit={handleAdd} noValidate>
        <label className="byok-field">
          <span>Тип записи</span>
          <select
            value={kind}
            disabled={submitting || atLimit}
            onChange={event => setKind(event.target.value as MemoryKind)}
          >
            {MEMORY_KINDS.map(item => (
              <option key={item} value={item}>{MEMORY_KIND_LABELS[item]}</option>
            ))}
          </select>
        </label>
        {(kind === 'decision' || editing?.kind === 'decision') && <label className="byok-field">
          <span>Причина решения или изменения</span>
          <textarea maxLength={1000} value={reason} onChange={event => setReason(event.target.value)} />
        </label>}
        <label className="byok-field">
          <span>{editing ? 'Исправить запись' : 'Что запомнить'}</span>
          <textarea
            maxLength={MAX_MEMORY_CONTENT_CHARS}
            disabled={submitting || atLimit}
            placeholder="Например: целевой запуск MVP — только для студентов 1–2 курса"
            value={content}
            onChange={event => {
              setContent(event.target.value)
              setFormError('')
            }}
          />
        </label>
        <div className="memory-form-footer">
          <small className="byok-note">{trimmedLen} / {MAX_MEMORY_CONTENT_CHARS} симв.</small>
          <button
            type="submit"
            className="byok-btn byok-btn--primary"
            disabled={submitting || atLimit || trimmedLen < 3}
          >
            {submitting ? 'Сохранение…' : editing ? 'Сохранить правку' : 'Добавить запись'}
          </button>
          {editing && <button type="button" className="byok-btn" disabled={submitting}
            onClick={()=>{edit(null); setContent(''); setFormError('')}}>Отменить правку</button>}

        </div>
      </form>

      {atLimit && (
        <p className="byok-error" role="status">
          Достигнут лимит {MAX_MEMORY_ENTRIES_PER_PROJECT} записей. Удалите устаревшие, чтобы добавить новые.
        </p>
      )}
      {loadError && <p className="byok-error" role="alert">{loadError}</p>}
      {formError && <p className="byok-error" role="alert">{formError}</p>}
      {notice && <p className="byok-notice" role="status">{notice}</p>}

      {loading ? (
        <p className="byok-note" role="status">Загрузка памяти проекта…</p>
      ) : entries.length === 0 ? (
        <p className="byok-note">Записей пока нет. Добавьте ключевое решение или ограничение проекта.</p>
      ) : (
        <ul className="memory-list">
          {entries.map(entry => (
            <li key={entry.id} className="memory-item">
              <div className="memory-item-header">
                <span className="memory-kind-badge">{MEMORY_KIND_LABELS[entry.kind] ?? entry.kind}</span>
                <button type="button" className="byok-btn" disabled={!!content || submitting || !!deletingId || !!editing}
                  onClick={event=>{
                    edit(entry); setContent(entry.content); setKind(entry.kind); setNotice('')
                    event.currentTarget.closest('.byok-panel')?.querySelector('textarea')?.focus()
                  }}>Изменить</button>
                <button
                  type="button"
                  className="memory-delete-btn"
                  disabled={!!deletingId || submitting || !!editing}
                  onClick={() => void handleDelete(entry.id)}
                >
                  {deletingId === entry.id ? 'Удаление…' : 'Удалить'}
                </button>
              </div>
              <p className="memory-item-content">{entry.content}</p>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}

export interface ProjectMemoryModalProps {
  open: boolean
  projectId: string
  entries: ProjectMemoryOut[]
  loading?: boolean
  loadError?: string
  onReview?: (module: ArtifactModule, request: string)=>void
  onEntriesChange: (next: ProjectMemoryOut[]) => void
  onClose: () => void
}

/** Модальное окно управления долговременной памятью проекта (project_memory). */
export function ProjectMemoryModal({
  open,
  projectId,
  entries,
  loading,
  loadError,
  onReview,
  onEntriesChange,
  onClose,
}: ProjectMemoryModalProps) {
  const dialogRef = useRef<HTMLDialogElement>(null)
  const openerRef = useRef<HTMLElement | null>(null)

  useEffect(() => {
    const dialog = dialogRef.current
    if (!dialog) return
    if (open && !dialog.open) {
      openerRef.current = captureOpener()
      dialog.showModal()
      const focusClose = () => focusInsideDialog(dialog, dialog.querySelector<HTMLElement>('.platform-modal-close'))
      if (typeof requestAnimationFrame === 'function') {
        const frame = requestAnimationFrame(focusClose)
        return () => cancelAnimationFrame(frame)
      }
      focusClose()
    } else if (!open && dialog.open) {
      dialog.close()
      restoreOpenerFocus(openerRef.current)
      openerRef.current = null
    }
  }, [open])

  return (
    <dialog
      ref={dialogRef}
      className="platform-modal-dialog"
      aria-labelledby="project-memory-modal-title"
      onCancel={event => {
        event.preventDefault()
        onClose()
      }}
      onClick={event => {
        if (event.target === dialogRef.current) onClose()
      }}
    >
      {open && (
        <div className="platform-modal-shell">
          <header className="platform-modal-header">
            <h2 id="project-memory-modal-title">Память ИИ проекта</h2>
            <button
              type="button"
              className="platform-modal-close"
              aria-label="Закрыть память проекта"
              onClick={onClose}
            >
              ✕
            </button>
          </header>
          <div className="platform-modal-body">
            <ProjectMemoryPanel
              projectId={projectId}
              entries={entries}
              loading={loading}
              loadError={loadError}
              onReview={onReview}
              onEntriesChange={onEntriesChange}
            />
          </div>
        </div>
      )}
    </dialog>
  )
}
