import assert from 'node:assert/strict'
import { after, test } from 'node:test'
import { createServer } from 'vite'

const server = await createServer({ configFile: false, server: { middlewareMode: true, hmr: false }, optimizeDeps: { noDiscovery: true } })
after(() => server.close())
test('Новый мобильный раздел с длинным именем доступен один раз в командах', async () => {
  const { APP_MODULES } = await server.ssrLoadModule('/src/platform/appModules.ts')
  const { destinations } = await model()
  const label = 'Исследования'.repeat(12)
  APP_MODULES.push({ ...APP_MODULES[0], id: 'future', label, showInDesktopNav: false, showInMobileBar: true })
  try {
    assert.deepEqual(destinations({}, [], []).filter(row => row.key === 'module:future').map(row => row.label), [label])
  } finally {
    APP_MODULES.pop()
  }
})

const model = () => server.ssrLoadModule('/src/platform/navigation.ts')

test('Доступные объекты берутся из текущих прав, а не сохранённых заголовков', async () => {
  const { destinations, resolvePins } = await model()
  const profile = { is_admin: false }
  const projects = [{ id: 'a', title: 'А', onboarding_completed: true }, { id: 'b', title: 'Б', onboarding_completed: true }]
  const pins = ['tool:a:backlog', 'project:b', 'chat:t', 'module:admin', 'module:removed']
  const rows = destinations(profile, projects, [{ id: 't', title: 'Тема' }])
  const visible = resolvePins(pins, rows)
  assert.deepEqual(visible.map(x => x.key), pins.slice(0, 3))
  assert.equal(visible[0].href, '/projects/a?tool=backlog')
  assert.deepEqual(resolvePins(pins, destinations(profile, [], [])), [])
  assert.equal(resolvePins(pins, destinations({ is_admin: true }, [], []))[0].key, 'module:admin')
})

test('Порядок избранного общий, а быстрые ссылки и группы разделены по устройствам', async () => {
  const { initialNavigation, changeNavigation } = await model()
  let prefs = initialNavigation()
  const desktop = prefs.desktop
  for (const key of ['project:a','chat:t']) prefs = changeNavigation(prefs, 'mobile', { list: 'favorites', key })
  prefs = changeNavigation(prefs, 'desktop', { list: 'favorites', key: 'chat:t', move: -1 })
  prefs = changeNavigation(prefs, 'mobile', { list: 'collapsed', key: 'favorites' })
  prefs = changeNavigation(prefs, 'mobile', { list: 'quick', key: 'module:chat' })
  assert.deepEqual(prefs.favorites, ['chat:t','project:a'])
  assert.deepEqual(prefs.desktop, desktop)
  assert.deepEqual(prefs.mobile.collapsed, ['favorites'])
  assert.ok(!prefs.mobile.quick.includes('module:chat'))
})

test('Перестановка проходит через скрытый проект, не удаляя его настройки', async () => {
  const { initialNavigation, changeNavigation } = await model()
  const prefs = { ...initialNavigation(), favorites: ['project:a', 'project:hidden', 'project:b'] }
  const next = changeNavigation(prefs, 'desktop', { list: 'favorites', key: 'project:b', move: -1, neighbor: 'project:a' })
  assert.deepEqual(next.favorites, ['project:b', 'project:hidden', 'project:a'])
})

test('Загрузка настроек отбрасывает дубли, произвольные адреса и тексты', async () => {
  const { normalizeNavigation } = await model()
  const prefs = normalizeNavigation({ favorites: ['project:a','project:a','https://bad','module:chat',null], mobile: { quick: 42 } })
  assert.deepEqual(prefs.favorites, ['project:a','module:chat'])
  assert.ok(prefs.mobile.quick.length)
})
