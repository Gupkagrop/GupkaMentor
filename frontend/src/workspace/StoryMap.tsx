import { useEffect, useRef, useState, type ReactNode } from 'react'
import {
  MAX_ARTIFACT_JSON_BYTES,
  MAX_STORY_MAP_NODES,
  canAddStoryMapNodes,
  countStoryMapNodes,
} from '../api/artifacts'
import { errorMessage, pythonJsonByteLength } from '../api/client'
import { OVERVIEW_MODULE_TITLES, type ProjectOverviewModuleKey } from '../api/projects'
import type { StoryMapData, UsmGoal, UsmRole, UsmTask } from '../api/types'
import { Icon, IconButton } from './Icon'
import './artifact.css'
import './storyMap.css'

const MAX_USM_ROLES = 20
const MAX_USM_GOALS_PER_ROLE = 30
const MAX_USM_TASKS_PER_GOAL = 50

function findTaskInRole(role: UsmRole | null, taskId: string): { goal: UsmGoal; task: UsmTask } | null {
  if (!role || !taskId) return null
  for (const goal of role.goals) {
    const task = goal.tasks.find((item) => item.id === taskId)
    if (task) return { goal, task }
  }
  return null
}

function firstTaskInRole(role: UsmRole | null): UsmTask | null {
  if (!role) return null
  for (const goal of role.goals) {
    if (goal.tasks.length > 0) return goal.tasks[0]
  }
  return null
}

export interface StoryMapReviewBanner {
  triggerTitle: string | null
  reason: string
}

/** Возвращает данные спокойного баннера пересмотра User Story Map. */
export function getStoryMapReviewBanner(
  needsReview: boolean,
  reviewTrigger?: string | null,
): StoryMapReviewBanner | null {
  if (!needsReview) return null

  const triggerKey =
    typeof reviewTrigger === 'string' &&
    reviewTrigger !== 'story_map' &&
    Object.hasOwn(OVERVIEW_MODULE_TITLES, reviewTrigger)
      ? (reviewTrigger as ProjectOverviewModuleKey)
      : null
  const triggerTitle = triggerKey ? OVERVIEW_MODULE_TITLES[triggerKey] : null
  const reason = triggerTitle
    ? `Раздел «${triggerTitle}» обновился позже User Story Map — проверьте роли, цели и задачи.`
    : 'Обновился предыдущий этап — проверьте актуальность User Story Map и подтвердите решение.'

  return {
    triggerTitle,
    reason,
  }
}

export function StoryMap({
  value: data,
  onChange,
  error,
  onFieldFocus,
  decisionTrail,
  needsReview = false,
  reviewTrigger = null,
  onConfirmReviewed,
}: {
  value: StoryMapData
  onFieldFocus?: (field: string) => void
  onChange: (next: StoryMapData) => void
  error?: string
  decisionTrail?: ReactNode
  needsReview?: boolean
  reviewTrigger?: string | null
  onConfirmReviewed?: () => Promise<void> | void
}) {
  const value: StoryMapData = Array.isArray(data.roles) ? data : { roles: [] }
  const [selectedRoleId, setSelectedRoleId] = useState<string | null>(value.roles[0]?.id ?? null)
  const [selectedTaskId, setSelectedTaskId] = useState<string>(
    firstTaskInRole(value.roles[0] ?? null)?.id ?? '',
  )
  const [confirmDeleteRoleId, setConfirmDeleteRoleId] = useState<string | null>(null)
  const [limitError, setLimitError] = useState('')
  const [confirming, setConfirming] = useState(false)
  const [confirmError, setConfirmError] = useState('')
  const [focusTarget, setFocusTarget] = useState<'role' | 'task' | null>(null)
  const [inspectorSheetOpen, setInspectorSheetOpen] = useState(false)
  const roleInputRef = useRef<HTMLInputElement | null>(null)
  const taskTitleRef = useRef<HTMLInputElement | null>(null)
  const inspectorCloseRef = useRef<HTMLButtonElement | null>(null)
  const taskCardRefs = useRef<Record<string, HTMLButtonElement | null>>({})
  const reviewBanner = getStoryMapReviewBanner(needsReview, reviewTrigger)

  const totalNodes = countStoryMapNodes(value)
  const canAdd = canAddStoryMapNodes(value, 1)
  const canAddRole = canAdd && value.roles.length < MAX_USM_ROLES

  const activeRole = value.roles.find((role) => role.id === selectedRoleId) ?? value.roles[0] ?? null
  const activeEntry = findTaskInRole(activeRole, selectedTaskId)
  const activeTask = activeEntry?.task ?? null
  const activeTaskIndex = activeEntry && activeTask
    ? activeEntry.goal.tasks.findIndex((task) => task.id === activeTask.id)
    : -1

  function closeInspectorSheet() {
    const returnTarget = activeTask ? taskCardRefs.current[activeTask.id] : null
    setInspectorSheetOpen(false)
    if (returnTarget) {
      requestAnimationFrame(() => returnTarget.focus())
    }
  }

  function selectTask(taskId: string) {
    setSelectedTaskId(taskId)
    setInspectorSheetOpen(true)
    if (typeof window !== 'undefined' && window.matchMedia?.('(max-width: 767px)').matches) {
      requestAnimationFrame(() => inspectorCloseRef.current?.focus())
    }
  }

  function handleMoveSelectedTask(direction: -1 | 1) {
    if (!activeRole || !activeEntry || !activeTask) return
    const currentIndex = activeEntry.goal.tasks.findIndex((task) => task.id === activeTask.id)
    const nextIndex = currentIndex + direction
    if (currentIndex < 0 || nextIndex < 0 || nextIndex >= activeEntry.goal.tasks.length) return
    updateRole(activeRole.id, (role) => ({
      ...role,
      goals: role.goals.map((goal) => {
        if (goal.id !== activeEntry.goal.id) return goal
        const tasks = [...goal.tasks]
        const [moved] = tasks.splice(currentIndex, 1)
        tasks.splice(nextIndex, 0, moved)
        return { ...goal, tasks }
      }),
    }))
  }

  function handleTransferSelectedTaskGoal(targetGoalId: string) {
    if (!activeRole || !activeEntry || !activeTask || targetGoalId === activeEntry.goal.id) return
    const targetGoal = activeRole.goals.find((goal) => goal.id === targetGoalId)
    if (!targetGoal || targetGoal.tasks.length >= MAX_USM_TASKS_PER_GOAL) {
      setLimitError(`В одной цели может быть не более ${MAX_USM_TASKS_PER_GOAL} задач.`)
      return
    }
    const movedTask = activeTask
    const sourceGoalId = activeEntry.goal.id
    updateRole(activeRole.id, (role) => ({
      ...role,
      goals: role.goals.map((goal) => {
        if (goal.id === sourceGoalId) {
          return { ...goal, tasks: goal.tasks.filter((task) => task.id !== movedTask.id) }
        }
        if (goal.id === targetGoalId) {
          return { ...goal, tasks: [...goal.tasks, movedTask] }
        }
        return goal
      }),
    }))
  }

  useEffect(() => {
    if (focusTarget === 'role' && roleInputRef.current) {
      roleInputRef.current.focus()
      setFocusTarget(null)
    } else if (focusTarget === 'task' && taskTitleRef.current) {
      taskTitleRef.current.focus()
      setFocusTarget(null)
    }
  }, [focusTarget, activeRole?.id, activeTask?.id])

  useEffect(() => {
    if (!needsReview) setConfirmError('')
  }, [needsReview])

  async function handleConfirmReviewed() {
    if (!onConfirmReviewed || confirming) return
    setConfirming(true)
    setConfirmError('')
    try {
      await onConfirmReviewed()
    } catch (err) {
      setConfirmError(errorMessage(err, 'Не удалось сохранить подтверждение актуальности User Story Map.'))
    } finally {
      setConfirming(false)
    }
  }

  function commitMap(next: StoryMapData): boolean {
    if (pythonJsonByteLength(next) > MAX_ARTIFACT_JSON_BYTES) {
      setLimitError('Превышен лимит размера карты (64 КБ). Сократите описания или число карточек.')
      return false
    }
    setLimitError('')
    onChange(next)
    return true
  }

  function updateRole(roleId: string, updater: (role: UsmRole) => UsmRole): boolean {
    return commitMap({
      roles: value.roles.map((role) => (role.id === roleId ? updater(role) : role)),
    })
  }

  function handleSelectRole(roleId: string) {
    setConfirmDeleteRoleId(null)
    setSelectedRoleId(roleId)
    const targetRole = value.roles.find((role) => role.id === roleId) ?? null
    setSelectedTaskId(firstTaskInRole(targetRole)?.id ?? '')
  }

  function handleAddRole() {
    if (!canAddRole) {
      setLimitError(`Достигнут лимит ролей (${MAX_USM_ROLES}) или общего числа узлов (${MAX_STORY_MAP_NODES}).`)
      return
    }
    const newRole: UsmRole = {
      id: crypto.randomUUID(),
      name: '',
      goals: [
        {
          id: crypto.randomUUID(),
          title: 'Цель 1',
          tasks: [],
        },
      ],
    }
    // Если добавление роли с первой целью превышает лимит, создаём только роль без цели.
    const nextRole = canAddStoryMapNodes(value, 2)
      ? newRole
      : { ...newRole, goals: [] }

    if (commitMap({ roles: [...value.roles, nextRole] })) {
      setConfirmDeleteRoleId(null)
      setSelectedRoleId(nextRole.id)
      setSelectedTaskId('')
      setFocusTarget('role')
    }
  }

  function handleDeleteRole(roleId: string) {
    const target = value.roles.find((role) => role.id === roleId)
    const hasTasks = Boolean(target?.goals.some((goal) => goal.tasks.length > 0))
    if (hasTasks && confirmDeleteRoleId !== roleId) {
      setConfirmDeleteRoleId(roleId)
      return
    }
    const nextRoles = value.roles.filter((role) => role.id !== roleId)
    if (commitMap({ roles: nextRoles })) {
      setConfirmDeleteRoleId(null)
      if (activeRole?.id === roleId) {
        const nextActive = nextRoles[0] ?? null
        setSelectedRoleId(nextActive?.id ?? null)
        setSelectedTaskId(firstTaskInRole(nextActive)?.id ?? '')
      }
    }
  }

  function handleAddGoal() {
    if (!activeRole || !canAdd || activeRole.goals.length >= MAX_USM_GOALS_PER_ROLE) {
      setLimitError(`У роли может быть не более ${MAX_USM_GOALS_PER_ROLE} целей (общий лимит ${MAX_STORY_MAP_NODES} узлов).`)
      return
    }
    const newGoal: UsmGoal = {
      id: crypto.randomUUID(),
      title: `Цель ${activeRole.goals.length + 1}`,
      tasks: [],
    }
    updateRole(activeRole.id, (role) => ({
      ...role,
      goals: [...role.goals, newGoal],
    }))
  }

  function handleRenameGoal(goalId: string, title: string) {
    if (!activeRole) return
    updateRole(activeRole.id, (role) => ({
      ...role,
      goals: role.goals.map((goal) => (goal.id === goalId ? { ...goal, title } : goal)),
    }))
  }

  function handleDeleteGoal(goalId: string) {
    if (!activeRole) return
    const removedGoal = activeRole.goals.find((goal) => goal.id === goalId)
    if (updateRole(activeRole.id, (role) => ({
      ...role,
      goals: role.goals.filter((goal) => goal.id !== goalId),
    })) && removedGoal?.tasks.some((task) => task.id === activeTask?.id)) {
      setSelectedTaskId('')
    }
  }

  function handleAddTask(goalId: string) {
    if (!activeRole || !canAdd) return
    const targetGoal = activeRole.goals.find((goal) => goal.id === goalId)
    if (!targetGoal || targetGoal.tasks.length >= MAX_USM_TASKS_PER_GOAL) {
      setLimitError(`В одной цели может быть не более ${MAX_USM_TASKS_PER_GOAL} задач.`)
      return
    }
    const newTask: UsmTask = {
      id: crypto.randomUUID(),
      title: '',
      short_description: '',
      description: '',
      expected_result: '',
    }
    if (updateRole(activeRole.id, (role) => ({
      ...role,
      goals: role.goals.map((goal) => (
        goal.id === goalId ? { ...goal, tasks: [...goal.tasks, newTask] } : goal
      )),
    }))) {
      setSelectedTaskId(newTask.id)
      setInspectorSheetOpen(true)
      setFocusTarget('task')
    }
  }

  function handleUpdateSelectedTask(patch: Partial<Omit<UsmTask, 'id'>>) {
    if (!activeRole || !activeTask) return
    updateRole(activeRole.id, (role) => ({
      ...role,
      goals: role.goals.map((goal) => ({
        ...goal,
        tasks: goal.tasks.map((task) => (task.id === activeTask.id ? { ...task, ...patch } : task)),
      })),
    }))
  }

  function handleDeleteSelectedTask() {
    if (!activeRole || !activeTask) return
    const targetId = activeTask.id
    if (updateRole(activeRole.id, (role) => ({
      ...role,
      goals: role.goals.map((goal) => ({
        ...goal,
        tasks: goal.tasks.filter((task) => task.id !== targetId),
      })),
    }))) {
      setInspectorSheetOpen(false)
      setSelectedTaskId('')
    }
  }

  return (
    <div className="artifact story-map">
      <header className="story-map-header">
        <h1>User Story Map</h1>
        <div className="story-map-header-actions">
          {!canAdd && (
            <span className="story-map-limit" role="status">
              Лимит {totalNodes}/{MAX_STORY_MAP_NODES} узлов
            </span>
          )}
          {activeRole && <button type="button" className="story-map-btn-soft" onClick={handleAddRole} disabled={!canAddRole}>
            + Добавить роль
          </button>}
        </div>
      </header>

      {reviewBanner && (
        <aside className="story-map-review-banner" aria-label="Требуется пересмотр User Story Map">
          <div className="story-map-review-copy">
            <strong>Нужно пересмотреть карту</strong>
            <p>{reviewBanner.reason}</p>
          </div>
          {onConfirmReviewed && (
            <button
              type="button"
              className="story-map-review-confirm-btn"
              disabled={confirming}
              aria-busy={confirming}
              onClick={() => void handleConfirmReviewed()}
            >
              {confirming ? 'Сохраняем…' : 'Проверено — сохранить актуальность'}
            </button>
          )}
          {confirmError && (
            <p className="field-error story-map-review-error" role="alert">
              {confirmError}
            </p>
          )}
        </aside>
      )}

      {decisionTrail}

      {!activeRole ? (
        <div className="story-map-empty">
          <p>В карте пока нет ролей пользователей. Добавьте первую роль, чтобы построить цели и задачи.</p>
          <button type="button" className="story-map-btn-primary" onClick={handleAddRole} disabled={!canAddRole}>
            + Добавить роль
          </button>
        </div>
      ) : (
        <>
          <div className="story-map-role-section" data-search-field="story_map:roles" tabIndex={-1}>
            {value.roles.length > 1 && (
              <div className="story-map-role-tabs" role="group" aria-label="Роли пользователей">
                {value.roles.map((role, index) => {
                  const isCurrent = role.id === activeRole.id
                  return (
                    <button
                      key={role.id}
                      type="button"
                      aria-pressed={isCurrent}
                      className={`story-map-role-tab${isCurrent ? ' story-map-role-tab--active' : ''}`}
                      onClick={() => handleSelectRole(role.id)}
                    >
                      {role.name.trim() || `Роль ${index + 1}`}
                    </button>
                  )
                })}
              </div>
            )}

            <div className="story-map-role-row">
              <div className="story-map-role-box">
                <span className="story-map-level-tag story-map-level-tag--role">Роль</span>
                <input
                  ref={roleInputRef}
                  maxLength={300}
                  className="story-map-role-input"
                  aria-label="Роль пользователя"
                  placeholder="Роль пользователя"
                  value={activeRole.name}
                  onFocus={() => onFieldFocus?.('roles')}
                  onChange={(event) => updateRole(activeRole.id, (role) => ({ ...role, name: event.target.value }))}
                />
                <IconButton
                  icon="ikr-delete"
                  label="Удалить роль"
                  onClick={() => handleDeleteRole(activeRole.id)}
                />
              </div>
              {confirmDeleteRoleId === activeRole.id && (
                <div className="story-map-confirm-inline" role="alert">
                  <span>Удалить роль со всеми задачами?</span>
                  <button type="button" className="story-map-delete-task" onClick={() => handleDeleteRole(activeRole.id)}>
                    Удалить
                  </button>
                  <button type="button" className="story-map-btn-soft" onClick={() => setConfirmDeleteRoleId(null)}>
                    Отмена
                  </button>
                </div>
              )}
            </div>
          </div>

          <div className="story-map-layout">
            <div className="story-map-left">
              <div className="story-map-board">
                <div className="story-map-goals">
                {activeRole.goals.map((goal, goalIndex) => (
                  <section key={goal.id} className="story-map-goal" aria-label={goal.title || `Цель ${goalIndex + 1}`}>
                    <div className="story-map-goal-header">
                      <span className="story-map-level-tag story-map-level-tag--goal">Цель</span>
                      <textarea
                        rows={1}
                        maxLength={300}
                        className="story-map-goal-input"
                        aria-label={`Название цели ${goalIndex + 1}`}
                        placeholder={`Цель ${goalIndex + 1}`}
                        value={goal.title}
                        onFocus={() => onFieldFocus?.('roles')}
                        onChange={(event) => handleRenameGoal(goal.id, event.target.value)}
                      />
                      <IconButton
                        icon="ikr-delete"
                        label={`Удалить цель ${goalIndex + 1}`}
                        onClick={() => handleDeleteGoal(goal.id)}
                      />
                    </div>

                    {goal.tasks.map((task) => {
                      const isSelected = activeTask?.id === task.id
                      return (
                        <button
                          key={task.id}
                          ref={(node) => {
                            taskCardRefs.current[task.id] = node
                          }}
                          type="button"
                          className={`story-map-task${isSelected ? ' story-map-task--active' : ''}`}
                          aria-pressed={isSelected}
                          onClick={() => selectTask(task.id)}
                        >
                          <span className="story-map-task-top">
                            <span className="story-map-level-tag story-map-level-tag--task">Задача</span>
                            {isSelected && <span className="story-map-task-selected-badge">Выбрано</span>}
                          </span>
                          <span className={`story-map-task-title${task.title ? '' : ' story-map-task-title--placeholder'}`}>
                            {task.title || 'Название задачи'}
                          </span>
                          <span className="story-map-task-desc">
                            {task.short_description || 'Краткое описание реализации в продукте'}
                          </span>
                        </button>
                      )
                    })}

                    <button
                      type="button"
                      className="story-map-btn-soft"
                      onClick={() => handleAddTask(goal.id)}
                      disabled={!canAdd || goal.tasks.length >= MAX_USM_TASKS_PER_GOAL}
                    >
                      + Добавить задачу
                    </button>
                  </section>
                ))}

                <button
                  type="button"
                  className="story-map-btn-soft story-map-add-goal"
                  onClick={handleAddGoal}
                  disabled={!canAdd || activeRole.goals.length >= MAX_USM_GOALS_PER_ROLE}
                >
                  + Добавить цель
                </button>
              </div>
              </div>
            </div>

          <div
            className={
              inspectorSheetOpen && activeTask
                ? 'story-map-inspector-backdrop story-map-inspector-backdrop--open'
                : 'story-map-inspector-backdrop'
            }
            aria-hidden="true"
            onClick={closeInspectorSheet}
          />
          <aside
            className="story-map-inspector"
            aria-label="Выбранная задача"
            data-sheet-open={inspectorSheetOpen && Boolean(activeTask) ? 'true' : undefined}
            onKeyDown={(event) => {
              if (event.key === 'Escape' && inspectorSheetOpen) {
                event.preventDefault()
                event.stopPropagation()
                closeInspectorSheet()
              }
            }}
          >
            <div className="story-map-inspector-header">
              <h2>Выбранная задача</h2>
              <div className="story-map-inspector-header-actions">
                {activeTask && (
                  <button
                    type="button"
                    className="story-map-delete-task"
                    onClick={handleDeleteSelectedTask}
                    aria-label="Удалить выбранную задачу"
                  >
                    <Icon name="ikr-delete" />
                    <span>Удалить</span>
                  </button>
                )}
                <button
                  ref={inspectorCloseRef}
                  type="button"
                  className="story-map-close-inspector"
                  aria-label="Закрыть инспектор задачи"
                  onClick={closeInspectorSheet}
                >
                  ✕
                </button>
              </div>
            </div>
            {activeEntry && activeRole && (
              <div className="story-map-inspector-context">
                <p className="story-map-route">
                  {activeRole.name || 'Роль'} › {activeEntry.goal.title || 'Цель'} › {activeEntry.task.title || 'Задача'}
                </p>
                <dl className="story-map-context-list">
                  <div className="story-map-context-row">
                    <dt>Роль</dt>
                    <dd>{activeRole.name.trim() || 'Без названия роли'}</dd>
                  </div>
                  <div className="story-map-context-row">
                    <dt>Цель</dt>
                    <dd>{activeEntry.goal.title.trim() || 'Без названия цели'}</dd>
                  </div>
                  <div className="story-map-context-row">
                    <dt>Задача</dt>
                    <dd>{activeEntry.task.title.trim() || 'Новая задача'}</dd>
                  </div>
                </dl>
              </div>
            )}

            {activeTask ? (
              <div className="story-map-inspector-fields">
                {activeEntry && activeRole && (activeEntry.goal.tasks.length > 1 || activeRole.goals.length > 1) && (
                  <div className="story-map-transfer-bar">
                    {activeEntry.goal.tasks.length > 1 && (
                      <div className="story-map-move-group" role="group" aria-label="Порядок задачи в цели">
                        <button
                          type="button"
                          className="story-map-move-btn"
                          aria-label="Поднять задачу выше в цели"
                          disabled={activeTaskIndex <= 0}
                          onClick={() => handleMoveSelectedTask(-1)}
                        >
                          ↑ Выше
                        </button>
                        <button
                          type="button"
                          className="story-map-move-btn"
                          aria-label="Опустить задачу ниже в цели"
                          disabled={activeTaskIndex < 0 || activeTaskIndex >= activeEntry.goal.tasks.length - 1}
                          onClick={() => handleMoveSelectedTask(1)}
                        >
                          ↓ Ниже
                        </button>
                      </div>
                    )}
                    {activeRole.goals.length > 1 && (
                      <label className="story-map-field story-map-transfer-field">
                        <span>Цель задачи</span>
                        <select
                          className="story-map-field-input"
                          aria-label="Перенести задачу в цель"
                          value={activeEntry.goal.id}
                          onChange={(event) => handleTransferSelectedTaskGoal(event.target.value)}
                        >
                          {activeRole.goals.map((goal, goalIdx) => (
                            <option key={goal.id} value={goal.id}>
                              {goal.title.trim() || `Цель ${goalIdx + 1}`}
                            </option>
                          ))}
                        </select>
                      </label>
                    )}
                  </div>
                )}
                <label className="story-map-field">
                  <span>Название</span>
                  <input
                    ref={taskTitleRef}
                    maxLength={300}
                    className="story-map-field-input"
                    placeholder="Название задачи"
                    value={activeTask.title}
                    onFocus={() => onFieldFocus?.('roles')}
                    onChange={(event) => handleUpdateSelectedTask({ title: event.target.value })}
                  />
                </label>

                <label className="story-map-field">
                  <span>Краткое описание</span>
                  <textarea
                    rows={2}
                    maxLength={500}
                    className="artifact-textarea story-map-field-short"
                    placeholder="Краткое описание реализации в продукте"
                    value={activeTask.short_description}
                    onFocus={() => onFieldFocus?.('roles')}
                    onChange={(event) => handleUpdateSelectedTask({ short_description: event.target.value })}
                  />
                </label>

                <label className="story-map-field">
                  <span>Полное описание</span>
                  <textarea
                    maxLength={2000}
                    className="artifact-textarea story-map-field-textarea"
                    placeholder="Как задача реализуется в продукте"
                    value={activeTask.description}
                    onFocus={() => onFieldFocus?.('roles')}
                    onChange={(event) => handleUpdateSelectedTask({ description: event.target.value })}
                  />
                </label>

                <label className="story-map-field">
                  <span>Ожидаемый результат</span>
                  <textarea
                    maxLength={2000}
                    className="artifact-textarea story-map-field-textarea"
                    placeholder="Что получит пользователь"
                    value={activeTask.expected_result}
                    onFocus={() => onFieldFocus?.('roles')}
                    onChange={(event) => handleUpdateSelectedTask({ expected_result: event.target.value })}
                  />
                </label>
              </div>
            ) : (
              <p className="story-map-inspector-empty">
                Выберите задачу слева или нажмите «+ Добавить задачу», чтобы заполнить описание и ожидаемый результат.
              </p>
            )}
          </aside>
        </div>
        </>
      )}

      {limitError && <p className="field-error" role="alert">{limitError}</p>}
      {error && <p className="field-error" role="alert">{error}</p>}
    </div>
  )
}
