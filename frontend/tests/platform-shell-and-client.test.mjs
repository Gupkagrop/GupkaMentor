import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import { after, beforeEach, test } from 'node:test'
import { fileURLToPath } from 'node:url'
import { createElement } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { createServer } from 'vite'

const storage = new Map()
Object.defineProperty(globalThis, 'localStorage', {
  configurable: true,
  value: {
    getItem: key => storage.get(key) ?? null,
    setItem: (key, value) => storage.set(key, String(value)),
    removeItem: key => storage.delete(key),
    clear: () => storage.clear(),
  },
})

const root = fileURLToPath(new URL('../', import.meta.url))
const vite = await createServer({
  root,
  configFile: false,
  optimizeDeps: { noDiscovery: true },
  server: { middlewareMode: true, hmr: false },
})
after(() => vite.close())

const originalFetch = globalThis.fetch

beforeEach(() => {
  storage.clear()
  globalThis.fetch = originalFetch
})

after(() => {
  globalThis.fetch = originalFetch
})

function makeSseResponse(chunks, init = {}) {
  const encoder = new TextEncoder()
  const stream = new ReadableStream({
    start(controller) {
      for (const chunk of chunks) {
        controller.enqueue(encoder.encode(chunk))
      }
      controller.close()
    },
  })
  return new Response(stream, {
    status: 200,
    headers: { 'Content-Type': 'text/event-stream; charset=utf-8' },
    ...init,
  })
}

test('appModules: фильтрация разделов для обычного пользователя, админа и мобильного бара', async () => {
  const { APP_MODULES, getVisibleAppModules } = await vite.ssrLoadModule('/src/platform/appModules.ts')
  assert.ok(APP_MODULES.some(mod => mod.id === 'chat'), 'Фаза 3 должна включать раздел /chat')

  assert.deepEqual(getVisibleAppModules(null, 'desktop'), [])
  assert.deepEqual(
    getVisibleAppModules({ is_admin: false }, 'desktop').map(m => m.id),
    ['projects', 'chat', 'search', 'notifications'],
  )
  assert.deepEqual(
    getVisibleAppModules({ is_admin: true }, 'desktop').map(m => m.id),
    ['projects', 'chat', 'search', 'notifications', 'admin'],
  )
  assert.deepEqual(
    getVisibleAppModules({ is_admin: true }, 'mobile').map(m => m.id),
    ['projects', 'chat', 'search', 'notifications'],
  )

  const projectsMod = APP_MODULES.find(m => m.id === 'projects')
  assert.equal(projectsMod.isActive({ name: 'projects' }), true)
  assert.equal(projectsMod.isActive({ name: 'workspace', projectId: 'p1' }), true)
  assert.equal(projectsMod.isActive({ name: 'export', projectId: 'p1' }), true)
  assert.equal(projectsMod.isActive({ name: 'search' }), false)
})

test('AppShell SSR: project-header, активный раздел, мобильный бар и гостевой режим', async () => {
  const { AppShell } = await vite.ssrLoadModule('/src/platform/AppShell.tsx')
  const profile = {
    id: 'u1',
    name: 'Денис',
    email: 'denis@example.com',
    is_admin: false,
    email_verified: true,
    created_at: '2026-01-01T00:00:00Z',
  }

  const authedHtml = renderToStaticMarkup(
    createElement(
      AppShell,
      { profile, activeRoute: { name: 'projects' } },
      createElement('div', null, 'Контент'),
    ),
  )
  assert.match(authedHtml, /<header class="project-header">/)
  assert.match(authedHtml, /class="app-shell-nav"/)
  assert.match(authedHtml, /class="app-shell-mobile-bar"/)
  assert.match(authedHtml, /aria-current="page"/)
  assert.match(authedHtml, /project-page--has-mobile-bar/)
  // По умолчанию ссылка Поиск в правом блоке скрывается, так как она уже в AppShell nav
  assert.doesNotMatch(authedHtml, /class="header-nav-link"/)

  const noMobileBarHtml = renderToStaticMarkup(
    createElement(
      AppShell,
      { profile, activeRoute: { name: 'workspace', projectId: 'p1' }, showMobileBar: false },
      createElement('div', null, 'Рабочая область'),
    ),
  )
  assert.doesNotMatch(noMobileBarHtml, /class="app-shell-mobile-bar"/)
  assert.doesNotMatch(noMobileBarHtml, /project-page--has-mobile-bar/)

  const guestHtml = renderToStaticMarkup(
    createElement(AppShell, null, createElement('div', null, 'Публичная страница')),
  )
  assert.match(guestHtml, /<header class="project-header">/)
  assert.doesNotMatch(guestHtml, /class="app-shell-nav"/)
  assert.doesNotMatch(guestHtml, /class="app-shell-mobile-bar"/)
})

test('llmSession: хранение BYOK в RAM, заголовки X-LLM-*, кэш конфига и сброс при clearSession()', async () => {
  const llm = await vite.ssrLoadModule('/src/api/llmSession.ts')
  const { accountApi } = await vite.ssrLoadModule('/src/api/account.ts')
  const { setAccessToken } = await vite.ssrLoadModule('/src/api/client.ts')

  llm.resetLlmSession()
  assert.deepEqual(llm.getLlmRequestHeaders(), {})
  assert.equal(llm.getLlmSessionSnapshot().hasActiveByok, false)

  let notifications = 0
  const unsubscribe = llm.subscribeLlmSession(() => {
    notifications += 1
  })
  llm.setByokSession({
    apiKey: '  sk-test-123  ',
    model: '  openai/gpt-4o-mini  ',
    baseUrl: '  https://openrouter.ai/api/v1  ',
  })
  unsubscribe()

  assert.equal(notifications, 1)
  assert.equal(llm.getLlmSessionSnapshot().hasActiveByok, true)
  assert.deepEqual(llm.getLlmRequestHeaders(), {
    'X-LLM-Api-Key': 'sk-test-123',
    'X-LLM-Model': 'openai/gpt-4o-mini',
    'X-LLM-Base-Url': 'https://openrouter.ai/api/v1',
  })
  // Никаких следов ключа в localStorage
  assert.equal(storage.size, 0)

  let configCalls = 0
  globalThis.fetch = async url => {
    assert.equal(url, '/api/v1/llm/config')
    configCalls += 1
    return new Response(
      JSON.stringify({
        byok_enabled: true,
        byok_allowed_hosts: ['openrouter.ai'],
        default_provider: 'openrouter',
        default_model: `model-${configCalls}`,
      }),
      { status: 200, headers: { 'Content-Type': 'application/json' } },
    )
  }

  const first = await llm.fetchLlmConfig()
  const cached = await llm.fetchLlmConfig()
  const forced = await llm.fetchLlmConfig({ force: true })
  assert.equal(configCalls, 2)
  assert.equal(first.default_model, 'model-1')
  assert.equal(cached.default_model, 'model-1')
  assert.equal(forced.default_model, 'model-2')

  llm.clearByokSession()
  assert.equal(llm.getLlmSessionSnapshot().hasActiveByok, false)
  assert.equal(llm.getLlmSessionSnapshot().serverConfig?.default_model, 'model-2')

  llm.setByokSession({ apiKey: 'sk-again' })
  setAccessToken('jwt-token')
  accountApi.clearSession()
  assert.equal(llm.getLlmSessionSnapshot().hasActiveByok, false)
  assert.equal(llm.getLlmSessionSnapshot().serverConfig, null)
})

test('llmSession: раздельный выбор моделей сайта и личных провайдеров', async () => {
  const llm = await vite.ssrLoadModule('/src/api/llmSession.ts')
  llm.resetLlmSession()
  const personal = { apiKey: 'test-browser-key', baseUrl: 'https://models.example.com/v1', model: 'personal/model' }
  llm.setByokSession(personal)
  llm.selectSiteModel('cloudru|example/model')
  assert.deepEqual(llm.getLlmRequestHeaders(), { 'X-LLM-Site-Model': 'cloudru|example/model' })
  assert.deepEqual(llm.getLlmSessionSnapshot().profiles, [personal])
  llm.setByokSession(personal)
  assert.equal(llm.getLlmRequestHeaders()['X-LLM-Api-Key'], personal.apiKey)
  assert.equal(llm.getLlmRequestHeaders()['X-LLM-Site-Model'], undefined)
  llm.removeByokProfile(personal.baseUrl)
  assert.deepEqual(llm.getLlmRequestHeaders(), {})
  assert.deepEqual(llm.getLlmSessionSnapshot().profiles, [])
  assert.equal(storage.size, 0)
})

test('llmSession: восстановление выбора и ключей по аккаунту, редактирование и удаление', async () => {
  const llm = await vite.ssrLoadModule('/src/api/llmSession.ts')
  const personal = { apiKey: 'fixture-key-one', baseUrl: 'https://models.example.com/v1', model: 'personal/model' }
  const backup = { apiKey: 'fixture-key-two', baseUrl: 'https://other.example.com/v1', model: 'backup/model' }
  llm.bindLlmSession('account-one')
  try {
    llm.setByokSession(backup)
    llm.setByokSession(personal)
    llm.resetLlmSession()
    assert.deepEqual(llm.getLlmRequestHeaders(), {})
    llm.bindLlmSession('account-two')
    assert.deepEqual(llm.getLlmSessionSnapshot().profiles, [])
    llm.selectSiteModel('openrouter|other/model')
    llm.bindLlmSession('account-one')
    assert.deepEqual(llm.getLlmSessionSnapshot().profiles, [backup, personal])
    assert.deepEqual(llm.getLlmRequestHeaders(), {
      'X-LLM-Api-Key': personal.apiKey,
      'X-LLM-Model': personal.model,
      'X-LLM-Base-Url': personal.baseUrl,
    })

    const updated = { ...personal, baseUrl: 'https://updated.example.com/v1', apiKey: 'fixture-key-new' }
    llm.setByokSession(updated, personal.baseUrl)
    llm.resetLlmSession()
    llm.bindLlmSession('account-one')
    assert.deepEqual(llm.getLlmSessionSnapshot().profiles, [backup, updated])
    assert.equal(llm.getLlmRequestHeaders()['X-LLM-Api-Key'], updated.apiKey)
    llm.removeByokProfile(updated.baseUrl)
    llm.resetLlmSession()
    llm.bindLlmSession('account-one')
    assert.deepEqual(llm.getLlmRequestHeaders(), {})
    assert.deepEqual(llm.getLlmSessionSnapshot().profiles, [backup])
    llm.removeByokProfile(backup.baseUrl)
    assert.equal(storage.size, 1)

    llm.bindLlmSession('account-two')
    assert.deepEqual(llm.getLlmRequestHeaders(), { 'X-LLM-Site-Model': 'openrouter|other/model' })
  } finally {
    llm.resetLlmSession()
  }
})

test('client.ts: FormData без Content-Type JSON, extraHeaders без перезаписи Authorization, apiDownload и 401', async () => {
  const client = await vite.ssrLoadModule('/src/api/client.ts')
  client.setAccessToken('valid-jwt')

  let capturedHeaders = null
  let capturedBody = null
  globalThis.fetch = async (_url, init) => {
    capturedHeaders = init.headers
    capturedBody = init.body
    return new Response(JSON.stringify({ ok: true }), {
      status: 200,
      headers: { 'Content-Type': 'application/json' },
    })
  }

  const form = new FormData()
  form.append('file', new Blob(['hello'], { type: 'text/plain' }), 'notes.txt')
  await client.apiRequest('/projects/p1/materials/import', {
    method: 'POST',
    body: form,
    extraHeaders: {
      Authorization: 'Bearer spoofed',
      authorization: 'Bearer spoofed-lower',
      'content-type': 'application/json',
      accept: 'text/plain',
      'X-LLM-Api-Key': 'sk-demo',
    },
  })

  assert.equal(capturedBody, form)
  assert.equal(capturedHeaders['Content-Type'], undefined)
  assert.equal(capturedHeaders['content-type'], undefined)
  assert.equal(capturedHeaders.accept, undefined)
  assert.equal(capturedHeaders.Accept, 'application/json')
  assert.equal(capturedHeaders.authorization, undefined)
  assert.equal(capturedHeaders['X-LLM-Api-Key'], 'sk-demo')
  assert.equal(capturedHeaders.Authorization, 'Bearer valid-jwt')

  assert.equal(
    client.parseContentDispositionFilename("attachment; filename*=UTF-8''%D0%9F%D1%80%D0%BE%D0%B5%D0%BA%D1%82.md"),
    'Проект.md',
  )
  assert.equal(
    client.parseContentDispositionFilename('attachment; filename="export.zip"'),
    'export.zip',
  )
  assert.equal(client.parseContentDispositionFilename(null), null)

  globalThis.fetch = async () =>
    new Response(new Uint8Array([1, 2, 3]), {
      status: 200,
      headers: { 'Content-Disposition': 'attachment; filename="project.zip"' },
    })
  const downloaded = await client.apiDownload('/projects/p1/export?format=zip')
  assert.equal(downloaded.filename, 'project.zip')
  assert.equal(downloaded.blob.size, 3)

  let unauthorizedToken = null
  client.setUnauthorizedHandler(token => {
    unauthorizedToken = token
  })
  globalThis.fetch = async () =>
    new Response(
      JSON.stringify({ error: { code: 'AUTH_TOKEN_EXPIRED', message: 'Сессия истекла' } }),
      { status: 401, headers: { 'Content-Type': 'application/json' } },
    )
  await assert.rejects(
    () => client.apiDownload('/projects/p1/export?format=json'),
    err => err instanceof client.ApiError && err.status === 401 && err.code === 'AUTH_TOKEN_EXPIRED',
  )
  assert.equal(unauthorizedToken, 'valid-jwt')
  client.setUnauthorizedHandler(null)
})

test('client.ts: parseSseChunk и apiStreamSse (status/step/done/error/STREAM_INCOMPLETE)', async () => {
  const client = await vite.ssrLoadModule('/src/api/client.ts')

  const parsed = client.parseSseChunk(
    ': keep-alive\n\nevent: status\ndata: {"status":"thinking"}\n\nevent: step\ndata: {"label":"FTS5"}\n\nevent: par',
  )
  assert.equal(parsed.frames.length, 2)
  assert.equal(parsed.frames[0].event, 'status')
  assert.deepEqual(parsed.frames[0].data, { status: 'thinking' })
  assert.equal(parsed.frames[1].event, 'step')
  assert.equal(parsed.remainder, 'event: par')

  const seen = []
  globalThis.fetch = async (_url, init) => {
    assert.equal(init.headers.Accept, 'text/event-stream')
    return makeSseResponse([
      'event: status\ndata: {"status":"thinking"}\r\n\r\n',
      'event: step\ndata: {"step":"search"',
      '}\n\nevent: done\ndata: {"reply":"Готово"}\n\n',
    ])
  }
  const done = await client.apiStreamSse('/projects/p1/dialogs/d1/messages/stream', {
    method: 'POST',
    body: { message: 'Привет' },
    onEvent: frame => seen.push(frame.event),
  })
  assert.deepEqual(done, { reply: 'Готово' })
  assert.deepEqual(seen, ['status', 'step', 'done'])

  globalThis.fetch = async () =>
    makeSseResponse([
      'event: status\ndata: {"status":"thinking"}\n\n',
      'event: error\ndata: {"code":"LLM_TIMEOUT","message":"Таймаут","status_code":504}\n\n',
    ])
  await assert.rejects(
    () => client.apiStreamSse('/test/error', { method: 'POST' }),
    err => err instanceof client.ApiError && err.status === 504 && err.code === 'LLM_TIMEOUT',
  )

  globalThis.fetch = async () =>
    makeSseResponse(['event: status\ndata: {"status":"thinking"}\n\n'])
  await assert.rejects(
    () => client.apiStreamSse('/test/incomplete', { method: 'POST' }),
    err => err instanceof client.ApiError && err.code === 'STREAM_INCOMPLETE',
  )
})

test('toolRegistry: все 16 ToolId, режимы тренера, маппинг модулей и скрытый пустой слот integrations', async () => {
  const registry = await vite.ssrLoadModule('/src/workspace/toolRegistry.ts')
  const { toolIds } = await vite.ssrLoadModule('/src/workspace/tools.ts')
  const { moduleKeyToToolId } = await vite.ssrLoadModule('/src/api/projects.ts')

  assert.equal(registry.WORKSPACE_TOOLS.length, 16)
  assert.deepEqual(
    toolIds,
    registry.WORKSPACE_TOOLS.map(item => item.id),
  )

  const sidebarGroups = registry.getSidebarGroups()
  assert.deepEqual(
    sidebarGroups.map(g => g.id),
    ['research', 'design', 'delivery'],
  )
  assert.equal(
    sidebarGroups.some(g => g.id === 'integrations'),
    false,
    'Пустой слот integrations не должен отображаться в сайдбаре',
  )

  assert.equal(registry.resolveTrainerModeForScope(undefined, 'plan', 'sprints'), 'general')
  assert.equal(registry.resolveTrainerModeForScope('research', 'plan', 'sprints'), 'research_plan')
  assert.equal(registry.resolveTrainerModeForScope('research', 'analysis', 'sprints'), 'research_analysis')
  assert.equal(registry.resolveTrainerModeForScope('sprints', 'plan', 'sprints'), 'sprint')
  assert.equal(registry.resolveTrainerModeForScope('sprints', 'plan', 'reviews'), 'team_review')

  assert.equal(moduleKeyToToolId('general'), 'trainer')
  assert.equal(moduleKeyToToolId('research_analysis'), 'research')
  assert.equal(moduleKeyToToolId('story_map'), 'stories')
  assert.equal(moduleKeyToToolId('sprint'), 'sprints')
  assert.equal(moduleKeyToToolId('unknown_key'), null)

  assert.equal(registry.resolvePrimaryModuleKeyForStage('research'), 'research_plan')
  assert.equal(registry.resolvePrimaryModuleKeyForStage('stories'), 'story_map')
  assert.equal(registry.resolvePrimaryModuleKeyForStage('sprints'), 'sprint')
  assert.equal(registry.resolvePrimaryModuleKeyForStage('ikr'), 'ikr')
})

test('App.tsx: сбрасывает BYOK в памяти при смене токена и привязывает после авторизации', () => {
  const appSource = readFileSync(join(root, 'src/App.tsx'), 'utf8')
  assert.match(appSource, /import\s*\{\s*bindLlmSession,\s*resetLlmSession\s*\}\s*from\s*'\.\/api\/llmSession'/)
  assert.match(appSource, /bindLlmSession\(user\.id\)\s*sessionUserRef\.current = user/)
  assert.match(appSource, /bindLlmSession\(next\.user\.id\)\s*sessionUserRef\.current = next\.user/)
  assert.match(
    appSource,
    /if \(currentToken && failedToken && currentToken !== failedToken\)\s*\{\s*resetLlmSession\(\)/,
  )
  assert.match(
    appSource,
    /if \(action === 'ignore'\) return\s*resetLlmSession\(\)/,
  )
})
