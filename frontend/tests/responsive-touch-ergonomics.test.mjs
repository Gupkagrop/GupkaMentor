import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import { after, test } from 'node:test'
import { fileURLToPath } from 'node:url'
import { createElement } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { createServer } from 'vite'

const root = fileURLToPath(new URL('../', import.meta.url))
const srcDir = join(root, 'src')

test('Q: на телефоне cookie остаётся в потоке сразу после формы, а интерактивные элементы имеют зону нажатия', () => {
  const css = file => readFileSync(join(srcDir, file), 'utf8')
  assert.match(css('styles.css'), /\.registration:has\(\+ \.cookie-notice\)\s*\{[^}]*min-height: 0/)
  assert.match(css('platform/navigation.css'), /\.gm-frame \.gm-wordmark\s*\{[^}]*min-height: 44px/)
  assert.match(css('workspace/workspace.css'), /\.trainer-history-handle\s*\{[^}]*width: 24px/)
  assert.match(css('chat/chat.css'), /\.chat-search-box:focus-within\s*\{[^}]*outline:/)
  assert.match(css('chat/chat.css'), /\.chat-project-selector select\s*\{[^}]*min-height: 32px/)
})
const vite = await createServer({
  root,
  configFile: false,
  optimizeDeps: { noDiscovery: true },
  server: { middlewareMode: true, hmr: false },
})
after(() => vite.close())

const [
  { resolveTabletPanels },
  { resolveTrainerEventIndicator },
  { Ikr },
  { Backlog },
  { StoryMap },
  { Sprints },
  { WorkspaceSidebar },
  { WorkspaceContext },
] = await Promise.all([
  vite.ssrLoadModule('/src/workspace/hooks/useWorkspaceLayout.ts'),
  vite.ssrLoadModule('/src/workspace/Workspace.tsx'),
  vite.ssrLoadModule('/src/workspace/Ikr.tsx'),
  vite.ssrLoadModule('/src/workspace/Backlog.tsx'),
  vite.ssrLoadModule('/src/workspace/StoryMap.tsx'),
  vite.ssrLoadModule('/src/workspace/Sprints.tsx'),
  vite.ssrLoadModule('/src/workspace/WorkspaceSidebar.tsx'),
  vite.ssrLoadModule('/src/workspace/WorkspaceContext.tsx'),
])

test('resolveTabletPanels: стартовый экран тренера остаётся на месте, а инструмент + тренер выносит тренера в drawer', () => {
  const trainerOnly = [{ id: 'left', tabs: ['trainer'], active: 'trainer' }]
  assert.deepEqual(resolveTabletPanels(trainerOnly), {
    mainPanels: trainerOnly,
    trainerInDrawer: false,
  })

  const toolAndTrainer = [
    { id: 'left', tabs: ['ikr', 'canvas'], active: 'ikr' },
    { id: 'right', tabs: ['trainer'], active: 'trainer' },
  ]
  assert.deepEqual(resolveTabletPanels(toolAndTrainer), {
    mainPanels: [{ id: 'left', tabs: ['ikr', 'canvas'], active: 'ikr' }],
    trainerInDrawer: true,
  })

  const mixed = { id: 'right', tabs: ['sprints', 'trainer'], active: 'trainer' }
  assert.deepEqual(resolveTabletPanels([toolAndTrainer[0], mixed]), {
    mainPanels: [toolAndTrainer[0]],
    trainerInDrawer: true,
  })
  assert.deepEqual(mixed.tabs, ['sprints', 'trainer'])

  const twoTools = [
    { id: 'left', tabs: ['ikr'], active: 'ikr' },
    { id: 'right', tabs: ['smarter'], active: 'smarter' },
  ]
  assert.deepEqual(resolveTabletPanels(twoTools), {
    mainPanels: twoTools,
    trainerInDrawer: true,
  })
})

test('resolveTrainerEventIndicator: показывает черновик и новый ответ только при скрытом тренере', () => {
  assert.equal(
    resolveTrainerEventIndicator({ isTrainerHidden: false, hasPendingDraft: true, hasUnreadReply: true }),
    null,
  )
  assert.equal(
    resolveTrainerEventIndicator({ isTrainerHidden: true, hasPendingDraft: true, hasUnreadReply: true }),
    'draft',
  )
  assert.equal(
    resolveTrainerEventIndicator({ isTrainerHidden: true, hasPendingDraft: false, hasUnreadReply: true }),
    'reply',
  )
  assert.equal(
    resolveTrainerEventIndicator({ isTrainerHidden: true, hasPendingDraft: false, hasUnreadReply: false }),
    null,
  )
})

test('Ikr и Backlog предоставляют touch/клавиатурные альтернативы перестановки строк', () => {
  const ikrHtml = renderToStaticMarkup(
    createElement(Ikr, {
      value: {
        levels: ['', '', ''],
        funnel: [
          { id: 'f1', text: 'Шаг 1', order: 1 },
          { id: 'f2', text: 'Шаг 2', order: 2 },
        ],
      },
      onChange: () => {},
      error: '',
    }),
  )
  assert.match(ikrHtml, /aria-label="Поднять уровень 1"[^>]*disabled=""/)
  assert.match(ikrHtml, /aria-label="Опустить уровень 1"/)
  assert.match(ikrHtml, /aria-label="Поднять уровень 2"/)
  assert.match(ikrHtml, /aria-label="Опустить уровень 2"[^>]*disabled=""/)

  const backlogHtml = renderToStaticMarkup(
    createElement(Backlog, {
      items: [
        {
          id: 'b1',
          project_id: 'p1',
          title: 'Первая задача',
          item_type: 'story',
          priority: 'high',
          status: 'todo',
          executor: 'human',
          assignee_user_id: null,
          epic: '',
          estimate_hours: 2,
          story_points: 2,
          executor_reason: '',
          acceptance_criteria: [],
          order: 1,
          version: 1,
        },
        {
          id: 'b2',
          project_id: 'p1',
          title: 'Вторая задача',
          item_type: 'task',
          priority: 'medium',
          status: 'todo',
          executor: 'agent',
          assignee_user_id: null,
          epic: '',
          estimate_hours: 1,
          story_points: 1,
          executor_reason: '',
          acceptance_criteria: [],
          order: 2,
          version: 1,
        },
      ],
      members: [],
      onCreate: async () => ({}),
      onUpdate: async () => ({}),
      onDelete: async () => {},
      onReorder: async () => {},
      backlogVersion: 1,
    }),
  )
  assert.match(backlogHtml, /class="backlog-card-reorder"/)
  assert.match(backlogHtml, /aria-keyshortcuts="Alt\+ArrowUp Alt\+ArrowDown"/)
  assert.match(backlogHtml, /aria-label="Сдвинуть выше «Первая задача»"[^>]*disabled=""/)
  assert.match(backlogHtml, /aria-label="Сдвинуть ниже «Первая задача»"/)
  assert.match(backlogHtml, />Поднять выше</)
  assert.match(backlogHtml, />Опустить ниже</)
})

test('WorkspacePanel, StoryMap и Sprints содержат тач-перенос вкладок, карточный инспектор и перестановку без drag-and-drop', () => {
  const panelSource = readFileSync(join(srcDir, 'workspace/WorkspacePanel.tsx'), 'utf8')
  assert.match(panelSource, /Сдвинуть вкладку/)
  assert.match(panelSource, /Перенести вкладку/)
  assert.match(panelSource, /workspace-tabs-menu-actions/)

  const storyMapHtml = renderToStaticMarkup(
    createElement(StoryMap, {
      value: {
        roles: [
          {
            id: 'r1',
            name: 'Продакт',
            goals: [
              {
                id: 'g1',
                title: 'Цель 1',
                tasks: [
                  { id: 't1', title: 'Задача 1', short_description: '', description: '', expected_result: '' },
                  { id: 't2', title: 'Задача 2', short_description: '', description: '', expected_result: '' },
                ],
              },
              { id: 'g2', title: 'Цель 2', tasks: [] },
            ],
          },
        ],
      },
      onChange: () => {},
    }),
  )
  assert.match(storyMapHtml, /class="story-map-close-inspector"/)
  assert.match(storyMapHtml, /aria-label="Поднять задачу выше в цели"[^>]*disabled=""/)
  assert.match(storyMapHtml, /aria-label="Опустить задачу ниже в цели"/)
  assert.match(storyMapHtml, /aria-label="Перенести задачу в цель"/)
  assert.match(storyMapHtml, /class="story-map-inspector-context"/)

  const makeSprint = (id, title, items = [], plan = []) => ({
    id,
    title,
    status: 'draft',
    goal: 'Цель',
    start_date: '2026-12-01',
    end_date: '2026-12-14',
    capacity_unit: 'hours',
    capacity_limit: 20,
    team_availability: { members: [], reserve_hours: 0, notes: '' },
    implementation_plan: plan,
    items,
    capacity_summary: {
      capacity_unit: 'hours',
      capacity_limit: 20,
      raw_member_hours: 20,
      available_hours: 20,
      planned_total: 2,
      remaining_capacity: 18,
      over_capacity: false,
      unestimated_count: 0,
    },
    version: 1,
    definition_of_done: '',
  })

  const sprintItem = {
    id: 'item-1',
    project_id: 'p1',
    title: 'Задача спринта',
    item_type: 'task',
    priority: 'medium',
    status: 'todo',
    executor: 'human',
    assignee_user_id: null,
    epic: '',
    estimate_hours: 2,
    story_points: 1,
    executor_reason: '',
    acceptance_criteria: [],
    order: 1,
    version: 1,
  }

  const sprintsHtml = renderToStaticMarkup(
    createElement(Sprints, {
      sprints: [
        makeSprint(
          's1',
          'Спринт 1',
          [sprintItem],
          [
            { action: 'Шаг 1', executor: 'human', assignee_user_id: null, deadline: null },
            { action: 'Шаг 2', executor: 'agent', assignee_user_id: null, deadline: null },
          ],
        ),
        makeSprint('s2', 'Спринт 2'),
      ],
      activeSprintId: 's1',
      backlogItems: [],
      members: [],
      onSelectSprint: () => {},
      onChangeSprints: () => {},
      onCreateSprint: async () => {},
    }),
  )
  assert.match(sprintsHtml, /aria-label="Перенести «Задача спринта» в другой спринт"/)
  assert.match(sprintsHtml, /aria-label="Поднять действие 1"[^>]*disabled=""/)
  assert.match(sprintsHtml, /aria-label="Опустить действие 1"/)
  assert.match(sprintsHtml, /aria-label="Поднять действие 2"/)
})

test('WorkspaceSidebar в компактном drawer показывает быстрые ссылки на Проекты и Свободный чат', () => {
  const ctx = {
    state: {
      profile: { id: 'user-local' },
      collapsed: false,
      isCompactViewport: true,
      mobileNavOpen: true,
      project: {
        id: 'p1',
        title: 'Демо-проект',
        description: '',
        onboarding_completed: true,
        onboarding: { idea_summary: '', needs_idea_help: false, team_info: '', experience_level: '' },
        backlog_version: 1,
        created_at: '2026-12-10T00:00:00Z',
        updated_at: '2026-12-10T00:00:00Z',
      },
      members: [],
      selectedTool: 'ikr',
      scope: 'ikr',
      visiblePanels: [{ id: 'left', tabs: ['ikr'], active: 'ikr' }],
    },
    actions: {
      closeMobileNav: () => {},
      openTheory: () => {},
      openTool: () => {},
      setCollapsed: () => {},
      setTeamModalOpen: () => {},
      onProjects: () => {},
      onOpenChat: () => {},
    },
    meta: {
      mobileNavCloseRef: { current: null },
    },
  }

  const html = renderToStaticMarkup(
    createElement(WorkspaceContext, { value: ctx }, createElement(WorkspaceSidebar)),
  )
  assert.match(html, /class="workspace-mobile-quick-links"/)
  assert.match(html, /href="\/projects"[^>]*>← Все проекты<\/a>/)
  assert.match(html, /href="\/chat"[^>]*>Свободный чат<\/a>/)
})
