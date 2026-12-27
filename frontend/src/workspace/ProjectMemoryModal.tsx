import { useEffect, useRef, useState, type FormEvent } from 'react'
import { errorMessage } from '../api/client'
import {
  MAX_MEMORY_CONTENT_CHARS,
  MAX_MEMORY_ENTRIES_PER_PROJECT,
  MEMORY_KIND_LABELS,
  memoryApi,
  type MemoryKind,
  type ProjectMemoryOut,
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
  onEntriesChange: (next: ProjectMemoryOut[]) => void
}

/** Содержимое окна долговременной памяти проекта (вынесено отдельно для SSR-тестирования). */
export function ProjectMemoryPanel({
  projectId,
  entries,
  loading = false,
  loadError = '',
  onEntriesChange,
}: ProjectMemoryPanelProps) {
  const [kind, setKind] = useState<MemoryKind>('decision')
  const [content, setContent] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const [deletingId, setDeletingId] = useState<string | null>(null)
  const [formError, setFormError] = useState('')
  const [notice, setNotice] = useState('')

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
      const created = editing ? await memoryApi.update(projectId, editing, kind, content) : await memoryApi.create(projectId, { kind, content })
      onEntriesChange([created, ...entries.filter(item => item.id !== created.id)])
      edit(null)
      setContent('')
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
              onEntriesChange={onEntriesChange}
            />
          </div>
        </div>
      )}
    </dialog>
  )
}
