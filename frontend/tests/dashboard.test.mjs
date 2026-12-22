import assert from 'node:assert/strict'
import { after, test } from 'node:test'
import { createServer } from 'vite'

const vite = await createServer({ configFile: false, server: { middlewareMode: true, hmr: false }, optimizeDeps: { noDiscovery: true } })
after(() => vite.close())

test('Личный центр имеет приватный маршрут и не заменяет публичную главную', async () => {
  const { parseRoute, routePath } = await vite.ssrLoadModule('/src/router.ts')
  const { resolveRouteSeo } = await vite.ssrLoadModule('/src/seo.ts')
  const route = parseRoute('/dashboard', '')
  assert.equal(route.name, 'dashboard')
  assert.equal(routePath(route), '/dashboard')
  assert.equal(parseRoute('/', '').name, 'home')
  assert.match(resolveRouteSeo(route).robots, /noindex/)
})

test('Одна задача — один спринт, активный раньше черновиков и завершённых', async () => {
  const { taskSprint } = await vite.ssrLoadModule('/src/dashboard/preview.ts')
  const sprint = (status, number) => ({ status, number, items: [{ id: 'a' }] })
  const all = [sprint('completed', 7), sprint('draft', 3), sprint('draft', 5), sprint('active', 2)]
  assert.equal(taskSprint(all, 'a').number, 2)
  assert.equal(taskSprint(all.slice(0, 3), 'a').number, 5)
  assert.equal(taskSprint(all, 'b'), undefined)
})

test('После обсуждения спринта задача открывается рядом с тренером, сохраняя вкладку спринта', async () => {
  const { initialLayout, updateLayout } = await vite.ssrLoadModule('/src/workspace/panels.ts')
  const sprint = updateLayout(initialLayout, { type: 'open-trainer-beside', stage: 'sprints' })
  const paired = updateLayout(sprint, { type: 'open-trainer-beside', stage: 'backlog' })
  const result = updateLayout(paired, { type: 'open', tool: 'backlog' })
  assert.equal(result.panels.find(p => p.id === result.focused).active, 'backlog')
  assert.ok(result.panels.some(p => p.active === 'trainer'))
  assert.ok(result.panels.some(p => p.tabs.includes('sprints')))
})

test('Возврат персональный, исключает чужие и недоступные проекты', async () => {
  const { rememberVisit, resumeTarget } = await vite.ssrLoadModule('/src/dashboard/preview.ts')
  const a = { id: 'a', title: 'А', onboarding_completed: true, updated_at: '2026-01-01' }
  const b = { ...a, id: 'b', updated_at: '2026-02-01' }
  rememberVisit('me', a.id)
  assert.equal(resumeTarget([b, a], 'me').project_id, 'a')
  assert.equal(resumeTarget([a, b], 'other').project_id, 'b')
  assert.equal(resumeTarget([b], 'me').source, 'recent_fallback')
  assert.equal(resumeTarget([], 'me'), null)
})
