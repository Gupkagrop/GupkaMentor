import assert from 'node:assert/strict'
import { after, test } from 'node:test'
import { fileURLToPath } from 'node:url'
import { createElement } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { createServer } from 'vite'

const root = fileURLToPath(new URL('../', import.meta.url))
const vite = await createServer({
  root,
  configFile: false,
  optimizeDeps: { noDiscovery: true },
  server: { middlewareMode: true, hmr: false },
})
after(() => vite.close())

const {
  AGENT_BRIEF_CONFLICT_MESSAGE,
  AGENT_BRIEF_CYCLE_STEPS,
  buildAgentBrief,
  getAgentBriefAcceptanceState,
  updateBacklogStatusFromBrief,
} = await vite.ssrLoadModule('/src/api/backlog.ts')
const { ApiError } = await vite.ssrLoadModule('/src/api/client.ts')
const { AgentBriefModalContent, Backlog } = await vite.ssrLoadModule('/src/workspace/Backlog.tsx')

const sampleItem = {
  id: 'item-1',
  project_id: 'proj-1',
  title: 'Собрать парсер выписок',
  item_type: 'task',
  priority: 'high',
  status: 'todo',
  epic: 'Импорт',
  assignee_user_id: null,
  executor: 'agent',
  executor_reason: 'Чёткая алгоритмическая спецификация',
  estimate_hours: 4,
  story_points: 3,
  acceptance_criteria: ['Выделяет регулярные списания', 'Покрыто модульными тестами'],
  position: 0,
  version: 2,
  created_at: '2026-12-14T10:00:00Z',
  updated_at: '2026-12-14T10:00:00Z',
}

test('buildAgentBrief и AGENT_BRIEF_CYCLE_STEPS явно описывают внешний запуск и приёмку', () => {
  const brief = buildAgentBrief(sampleItem, [])
  assert.match(brief.brief_markdown, /## Передача внешнему агенту и приёмка/)
  assert.match(brief.brief_markdown, /вне DreamForge/)
  assert.match(brief.brief_markdown, /подтвердите статус задачи в бэклоге DreamForge/)

  assert.deepEqual(AGENT_BRIEF_CYCLE_STEPS, [
    'Скопируйте задание и передайте внешнему ИИ-агенту вне DreamForge',
    'Проверьте результат по критериям приёмки',
    'Подтвердите выполнение задачи',
  ])
})

test('getAgentBriefAcceptanceState рассчитывает доступность действий владельца по статусу и критериям', () => {
  const todoUnchecked = getAgentBriefAcceptanceState('todo', 2, 0)
  assert.equal(todoUnchecked.canStartWork, true)
  assert.equal(todoUnchecked.canConfirmDone, false)
  assert.equal(todoUnchecked.isDone, false)

  const todoOneChecked = getAgentBriefAcceptanceState('todo', 2, 1)
  assert.equal(todoOneChecked.canStartWork, true)
  assert.equal(todoOneChecked.canConfirmDone, true)
  assert.equal(todoOneChecked.isDone, false)

  const inProgressOneChecked = getAgentBriefAcceptanceState('in_progress', 2, 1)
  assert.equal(inProgressOneChecked.canStartWork, false)
  assert.equal(inProgressOneChecked.canConfirmDone, true)
  assert.equal(inProgressOneChecked.isDone, false)

  const todoNoCriteria = getAgentBriefAcceptanceState('todo', 0, 0)
  assert.equal(todoNoCriteria.canStartWork, true)
  assert.equal(todoNoCriteria.canConfirmDone, true)
  assert.equal(todoNoCriteria.isDone, false)

  const alreadyDone = getAgentBriefAcceptanceState('done', 2, 0)
  assert.equal(alreadyDone.canStartWork, false)
  assert.equal(alreadyDone.canConfirmDone, false)
  assert.equal(alreadyDone.isDone, true)

  const clampedOverflow = getAgentBriefAcceptanceState('todo', 2, 5)
  assert.match(clampedOverflow.hint, /Проверено критериев: 2 из 2/)
})

test('updateBacklogStatusFromBrief отправляет expected_version и обрабатывает 409 и обычные ошибки', async () => {
  let receivedArgs = null
  const updatedItem = { ...sampleItem, status: 'done', version: 3 }
  const okResult = await updateBacklogStatusFromBrief(sampleItem, 'done', async (id, payload) => {
    receivedArgs = { id, payload }
    return updatedItem
  })
  assert.deepEqual(receivedArgs, {
    id: 'item-1',
    payload: { status: 'done', expected_version: 2 },
  })
  assert.deepEqual(okResult, { ok: true, item: updatedItem })

  const conflictResult = await updateBacklogStatusFromBrief(sampleItem, 'done', async () => {
    throw new ApiError(409, 'BACKLOG_VERSION_CONFLICT', 'Старая версия')
  })
  assert.deepEqual(conflictResult, {
    ok: false,
    conflict: true,
    message: AGENT_BRIEF_CONFLICT_MESSAGE,
  })

  const apiErrorResult = await updateBacklogStatusFromBrief(sampleItem, 'in_progress', async () => {
    throw new ApiError(500, 'INTERNAL_ERROR', 'Сервер временно недоступен')
  })
  assert.deepEqual(apiErrorResult, {
    ok: false,
    conflict: false,
    message: 'Сервер временно недоступен',
  })

  const genericErrorResult = await updateBacklogStatusFromBrief(sampleItem, 'in_progress', async () => {
    throw new Error('Unexpected')
  })
  assert.deepEqual(genericErrorResult, {
    ok: false,
    conflict: false,
    message: 'Не удалось обновить статус задачи.',
  })
})

test('Backlog меню строки и AgentBriefModalContent: «Задание для агента», внешний запуск и приёмка владельцем', () => {
  const tableHtml = renderToStaticMarkup(createElement(Backlog, {
    items: [sampleItem],
    members: [],
    onCreate: async () => sampleItem,
    onUpdate: async () => sampleItem,
    onDelete: async () => {},
    onReorder: async () => {},
    backlogVersion: 1,
  }))
  assert.match(tableHtml, /aria-label="Задание для агента для «Собрать парсер выписок»"/)
  assert.match(tableHtml, />Задание для агента<\/button>/)
  assert.doesNotMatch(tableHtml, />AgentBrief<\/button>/)

  const sampleBrief = buildAgentBrief(sampleItem, [])

  const todoHtml = renderToStaticMarkup(createElement(AgentBriefModalContent, {
    item: sampleItem,
    brief: sampleBrief,
    loading: false,
    loadError: '',
    checkedCriteria: [],
    copied: false,
    updating: false,
    actionError: '',
    actionNotice: '',
    onToggleCriterion: () => {},
    onStatusChange: () => {},
    onCopy: () => {},
    onRetryLoad: () => {},
    onClose: () => {},
  }))
  assert.match(todoHtml, /<h2 id="backlog-brief-title">Задание для агента: Собрать парсер выписок<\/h2>/)
  assert.match(todoHtml, /class="backlog-modal-header backlog-modal-header--brief"/)
  assert.match(todoHtml, /class="backlog-brief-meta"/)
  assert.match(todoHtml, /Формат AgentBrief/)
  assert.match(todoHtml, /вне DreamForge/)
  assert.match(todoHtml, /Приёмка результата владельцем/)
  assert.equal((todoHtml.match(/type="checkbox"/g) ?? []).length, 2)
  assert.match(todoHtml, />Перевести в работу<\/button>/)
  assert.match(todoHtml, /disabled=""[^>]*>Критерии проверены — закрыть задачу<\/button>/)

  const inProgressCheckedHtml = renderToStaticMarkup(createElement(AgentBriefModalContent, {
    item: { ...sampleItem, status: 'in_progress' },
    brief: sampleBrief,
    loading: false,
    loadError: '',
    checkedCriteria: [0],
    copied: false,
    updating: false,
    actionError: '',
    actionNotice: '',
    onToggleCriterion: () => {},
    onStatusChange: () => {},
    onCopy: () => {},
    onRetryLoad: () => {},
    onClose: () => {},
  }))
  assert.doesNotMatch(inProgressCheckedHtml, />Перевести в работу<\/button>/)
  assert.match(inProgressCheckedHtml, /Проверено критериев: 1 из 2/)
  assert.match(inProgressCheckedHtml, /<button type="button" class="backlog-primary-btn">Критерии проверены — закрыть задачу<\/button>/)

  const noCriteriaHtml = renderToStaticMarkup(createElement(AgentBriefModalContent, {
    item: { ...sampleItem, acceptance_criteria: [] },
    brief: { ...sampleBrief, acceptance_criteria: [] },
    loading: false,
    loadError: '',
    checkedCriteria: [],
    copied: false,
    updating: false,
    actionError: '',
    actionNotice: '',
    onToggleCriterion: () => {},
    onStatusChange: () => {},
    onCopy: () => {},
    onRetryLoad: () => {},
    onClose: () => {},
  }))
  assert.match(noCriteriaHtml, /<button type="button" class="backlog-primary-btn">Критерии проверены — закрыть задачу<\/button>/)
  assert.match(
    noCriteriaHtml,
    /class="backlog-brief-step" data-step-state="active"><span class="backlog-brief-step-num" aria-hidden="true">1<\/span>/,
  )

  const doneHtml = renderToStaticMarkup(createElement(AgentBriefModalContent, {
    item: { ...sampleItem, status: 'done' },
    brief: sampleBrief,
    loading: false,
    loadError: '',
    checkedCriteria: [0],
    copied: false,
    updating: false,
    actionError: '',
    actionNotice: '',
    onToggleCriterion: () => {},
    onStatusChange: () => {},
    onCopy: () => {},
    onRetryLoad: () => {},
    onClose: () => {},
  }))
  assert.match(doneHtml, /backlog-pill--status-done">Готово<\/span>/)
  assert.match(doneHtml, /Выполнение подтверждено владельцем/)
  assert.doesNotMatch(doneHtml, />Перевести в работу<\/button>/)
  assert.doesNotMatch(doneHtml, />Критерии проверены — закрыть задачу<\/button>/)

  const conflictHtml = renderToStaticMarkup(createElement(AgentBriefModalContent, {
    item: sampleItem,
    brief: sampleBrief,
    loading: false,
    loadError: '',
    checkedCriteria: [0],
    copied: false,
    updating: false,
    actionError: AGENT_BRIEF_CONFLICT_MESSAGE,
    actionNotice: '',
    onToggleCriterion: () => {},
    onStatusChange: () => {},
    onCopy: () => {},
    onRetryLoad: () => {},
    onClose: () => {},
  }))
  assert.match(conflictHtml, /role="alert"/)
  assert.ok(conflictHtml.includes(AGENT_BRIEF_CONFLICT_MESSAGE))
})

