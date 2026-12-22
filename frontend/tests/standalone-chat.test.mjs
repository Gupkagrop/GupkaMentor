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
      for (const chunk of chunks) controller.enqueue(encoder.encode(chunk))
      controller.close()
    },
  })
  return new Response(stream, {
    status: 200,
    headers: { 'Content-Type': 'text/event-stream; charset=utf-8' },
    ...init,
  })
}

test('router, seo и robots.txt поддерживают приватный маршрут /chat и /chat/:threadId', async () => {
  const { parseRoute, routePath } = await vite.ssrLoadModule('/src/router.ts')
  const { resolveRouteSeo } = await vite.ssrLoadModule('/src/seo.ts')

  assert.deepEqual(parseRoute('/chat', ''), { name: 'chat' })
  assert.deepEqual(parseRoute('/chat/thread-42', ''), { name: 'chat', threadId: 'thread-42' })
  assert.equal(routePath({ name: 'chat' }), '/chat')
  assert.equal(routePath({ name: 'chat', threadId: 'abc 123' }), '/chat/abc%20123')

  const seo = resolveRouteSeo({ name: 'chat' })
  assert.equal(seo.robots, 'noindex, nofollow')
  assert.match(seo.title, /Свободный чат/)

  const robots = readFileSync(join(root, 'public/robots.txt'), 'utf8')
  assert.match(robots, /Disallow: \/chat\b/)
  assert.match(robots, /Disallow: \/chat\//)
})

test('chatApi: BYOK-заголовки, SSE-стриминг, fallback на JSON POST и валидация extractFile', async () => {
  const { chatApi } = await vite.ssrLoadModule('/src/api/chat.ts')
  const llm = await vite.ssrLoadModule('/src/api/llmSession.ts')
  const { setAccessToken } = await vite.ssrLoadModule('/src/api/client.ts')

  setAccessToken('tok-chat')
  llm.resetLlmSession()
  llm.setByokSession({ apiKey: 'sk-chat-1', model: 'openai/gpt-4o-mini', baseUrl: 'https://openrouter.ai/api/v1' })

  const sampleResponse = {
    thread: {
      id: 't1',
      title: 'Тестовый чат',
      linked_project_id: null,
      linked_project_title: null,
      project_access_lost: false,
      system_prompt: '',
      message_count: 2,
      last_activity_at: '2026-12-22T18:00:00Z',
      created_at: '2026-12-22T18:00:00Z',
      updated_at: '2026-12-22T18:00:00Z',
    },
    user_message: {
      id: 'm1',
      thread_id: 't1',
      role: 'user',
      content: 'Привет',
      attachments_meta: [],
      model_id: null,
      client_message_id: 'c1',
      created_at: '2026-12-22T18:00:00Z',
    },
    assistant_message: {
      id: 'm2',
      thread_id: 't1',
      role: 'assistant',
      content: 'Здравствуйте',
      attachments_meta: [],
      model_id: 'openai/gpt-4o-mini',
      client_message_id: null,
      created_at: '2026-12-22T18:00:01Z',
    },
    project_access_lost: false,
  }

  const seenUrls = []
  let seenKeyHeader = null
  const statuses = []
  globalThis.fetch = async (url, init) => {
    seenUrls.push(String(url))
    seenKeyHeader = new Headers(init?.headers).get('X-LLM-Api-Key')
    return makeSseResponse([
      'event: status\ndata: {"type":"status","status":"thinking"}\n\n',
      `event: done\ndata: ${JSON.stringify(sampleResponse)}\n\n`,
    ])
  }

  const result = await chatApi.sendTurnWithFallback({
    threadId: null,
    payload: { content: 'Привет', client_message_id: 'c1' },
    options: { onStatus: status => statuses.push(status) },
  })
  assert.equal(seenUrls[0], '/api/v1/chat/threads/first-message/stream')
  assert.equal(seenKeyHeader, 'sk-chat-1')
  assert.deepEqual(statuses, ['thinking'])
  assert.equal(result.thread.id, 't1')

  // Fallback на обычный POST при 404 на stream-эндпоинте.
  const fallbackUrls = []
  globalThis.fetch = async url => {
    fallbackUrls.push(String(url))
    if (String(url).endsWith('/stream')) {
      return new Response(JSON.stringify({ error: { code: 'NOT_FOUND', message: 'no stream' } }), {
        status: 404,
        headers: { 'Content-Type': 'application/json' },
      })
    }
    return new Response(JSON.stringify(sampleResponse), {
      status: 200,
      headers: { 'Content-Type': 'application/json' },
    })
  }
  await chatApi.sendTurnWithFallback({
    threadId: 't1',
    payload: { content: 'Ещё вопрос' },
  })
  assert.deepEqual(fallbackUrls, [
    '/api/v1/chat/threads/t1/messages/stream',
    '/api/v1/chat/threads/t1/messages',
  ])

  // Клиентская валидация запрещённых расширений.
  const badFile = new File(['abc'], 'archive.exe', { type: 'application/octet-stream' })
  await assert.rejects(() => chatApi.extractFile(badFile), err => err.status === 415)
})

test('ChatMarkdown безопасно рендерит код, таблицы и блокирует XSS/javascript: ссылки', async () => {
  const { ChatMarkdown } = await vite.ssrLoadModule('/src/chat/ChatMarkdown.tsx')
  const md = [
    '# Заголовок',
    '',
    'Текст с **жирным** и [опасной ссылкой](javascript:alert(1)) и [безопасной](https://example.com).',
    '',
    '<script>alert("xss")</script>',
    '',
    '| Колонка | Значение |',
    '| --- | --- |',
    '| A | 1 |',
    '',
    '```ts',
    'const x = 1',
    '```',
  ].join('\n')

  const html = renderToStaticMarkup(createElement(ChatMarkdown, { content: md }))
  assert.match(html, /class="chat-md-h1"/)
  assert.match(html, /class="chat-md-table"/)
  assert.match(html, /class="chat-md-code-block"/)
  assert.match(html, /Копировать/)
  assert.match(html, /href="https:\/\/example\.com"/)
  assert.doesNotMatch(html, /href="javascript:/i)
  assert.doesNotMatch(html, /<script>/i)
  assert.match(html, /&lt;script&gt;alert/)

  const source = readFileSync(join(root, 'src/chat/ChatMarkdown.tsx'), 'utf8')
  assert.doesNotMatch(source, /dangerouslySetInnerHTML/)
})

test('StandaloneChatPage SSR рендерится внутри AppShell с активной вкладкой Чат', async () => {
  const { default: StandaloneChatPage } = await vite.ssrLoadModule('/src/chat/StandaloneChatPage.tsx')
  const html = renderToStaticMarkup(
    createElement(StandaloneChatPage, {
      profile: {
        id: 'u1',
        name: 'Денис',
        email: 'denis@example.com',
        is_admin: false,
        email_verified: true,
        created_at: '2026-01-01T00:00:00Z',
      },
    }),
  )
  assert.match(html, /class="project-header"/)
  assert.match(html, /class="app-shell-nav"/)
  assert.match(html, /class="app-shell-mobile-bar"/)
  assert.match(html, /Свободный чат/)
  assert.match(html, /Контекст проекта/)
  assert.match(html, /href="\/chat" aria-current="page"/)
})
