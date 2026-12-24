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

test('SSE: sendTurnWithRecovery с useStream стримит status/step, передаёт BYOK-заголовки и завершается getDialog', async () => {
  const { setAccessToken } = await vite.ssrLoadModule('/src/api/client.ts')
  const { resetLlmSession, setByokSession } = await vite.ssrLoadModule('/src/api/llmSession.ts')
  const { sendTurnWithRecovery } = await vite.ssrLoadModule('/src/api/trainer.ts')

  resetLlmSession()
  setAccessToken('tok-sse')
  setByokSession({ apiKey: 'sk-test-ram-key', model: 'openai/gpt-4o-mini', baseUrl: 'https://openrouter.ai/api/v1' })

  const seenRequests = []
  globalThis.fetch = async (url, init) => {
    seenRequests.push({ url: String(url), init })
    if (String(url).endsWith('/messages/stream')) {
      return makeSseResponse([
        'event: status\ndata: {"type":"status","status":"thinking"}\n\n',
        'event: step\ndata: {"type":"step_started","tool_name":"search_materials","label_ru":"Поиск"}\n\n',
        'event: step\ndata: {"type":"tool_result","tool_name":"search_materials","source_codes":["M01"],"duration_ms":17}\n\n',
        'event: done\ndata: {"user_message":{"id":"u1"},"assistant_message":{"id":"a1"}}\n\n',
      ])
    }
    return new Response(
      JSON.stringify({ id: 'd1', title: 'T', module_type: null, turns: [] }),
      { status: 200, headers: { 'Content-Type': 'application/json' } },
    )
  }

  const statuses = []
  const steps = []
  try {
    await sendTurnWithRecovery({
      projectId: 'p1',
      dialogId: 'd1',
      isFirst: false,
      useStream: true,
      payload: {
        client_message_id: 'c1',
        content: 'Проверь материалы',
        mode: 'general',
        style: 'coach',
      },
      onStreamStatus: (status, label) => statuses.push({ status, label }),
      onStreamStep: step => steps.push(step),
    })
  } finally {
    resetLlmSession()
  }

  assert.equal(seenRequests.length, 2)
  assert.ok(seenRequests[0].url.endsWith('/projects/p1/dialogs/d1/messages/stream'))
  assert.equal(seenRequests[0].init.headers['X-LLM-Api-Key'], 'sk-test-ram-key')
  assert.equal(seenRequests[0].init.headers['X-LLM-Model'], 'openai/gpt-4o-mini')
  assert.equal(seenRequests[0].init.headers['X-LLM-Base-Url'], 'https://openrouter.ai/api/v1')
  assert.equal(statuses[0].status, 'thinking')
  assert.match(statuses[0].label, /Обдумывает/)
  assert.equal(steps[0].label_ru, 'Ищет в материалах (FTS5)')
  assert.deepEqual(steps[1].source_codes, ['M01'])
  assert.equal(steps[1].duration_ms, 17)
})

test('SSE: автоматический fallback на обычный POST при недоступном потоке до первого события', async () => {
  const { setAccessToken } = await vite.ssrLoadModule('/src/api/client.ts')
  const { resetLlmSession } = await vite.ssrLoadModule('/src/api/llmSession.ts')
  const { sendTurnWithRecovery } = await vite.ssrLoadModule('/src/api/trainer.ts')

  resetLlmSession()
  setAccessToken('tok-fb')

  const calls = []
  globalThis.fetch = async url => {
    const target = String(url)
    calls.push(target)
    if (target.endsWith('/messages/stream')) {
      return new Response(
        JSON.stringify({ error: { code: 'NOT_FOUND', message: 'No stream' } }),
        { status: 404, headers: { 'Content-Type': 'application/json' } },
      )
    }
    if (target.endsWith('/messages')) {
      return new Response(
        JSON.stringify({ user_message: { id: 'u1' }, assistant_message: { id: 'a1' } }),
        { status: 200, headers: { 'Content-Type': 'application/json' } },
      )
    }
    return new Response(
      JSON.stringify({ id: 'd1', title: 'T', module_type: null, turns: [] }),
      { status: 200, headers: { 'Content-Type': 'application/json' } },
    )
  }

  await sendTurnWithRecovery({
    projectId: 'p1',
    dialogId: 'd1',
    isFirst: false,
    useStream: true,
    payload: {
      client_message_id: 'c2',
      content: 'Привет',
      mode: 'general',
      style: 'coach',
    },
  })

  assert.equal(calls.length, 3)
  assert.ok(calls[0].endsWith('/messages/stream'))
  assert.ok(calls[1].endsWith('/messages'))
  assert.ok(calls[2].endsWith('/dialogs/d1'))
})

test('materialsApi.importFile: проверяет лимит 1,5 МБ, расширение и отправляет FormData с redact_pii=true', async () => {
  const { ApiError, setAccessToken } = await vite.ssrLoadModule('/src/api/client.ts')
  const { MAX_IMPORT_FILE_BYTES, materialsApi } = await vite.ssrLoadModule('/src/api/artifacts.ts')
  setAccessToken('tok-imp')

  const badExt = new File(['abc'], 'archive.exe', { type: 'application/octet-stream' })
  await assert.rejects(
    () => materialsApi.importFile('p1', badExt),
    err => err instanceof ApiError && err.status === 415,
  )

  const oversized = new File([new Uint8Array(MAX_IMPORT_FILE_BYTES + 1)], 'huge.md', { type: 'text/markdown' })
  await assert.rejects(
    () => materialsApi.importFile('p1', oversized),
    err => err instanceof ApiError && err.status === 413,
  )

  let capturedForm = null
  let capturedHeaders = null
  globalThis.fetch = async (_url, init) => {
    capturedForm = init.body
    capturedHeaders = init.headers
    return new Response(
      JSON.stringify({
        material: {
          id: 'm1',
          project_id: 'p1',
          code: 'M01',
          title: 'Заметка',
          kind: 'note',
          status: 'conducted',
          conducted_at: null,
          plan_action_ref: null,
          created_by: 'u1',
          content: 'Текст [EMAIL]',
          created_at: '2026-12-22T00:00:00Z',
        },
        source_filename: 'notes.md',
        source_format: 'md',
        extracted_chars: 14,
        truncated: false,
        pii_detected: true,
        pii_redacted: true,
      }),
      { status: 201, headers: { 'Content-Type': 'application/json' } },
    )
  }

  const valid = new File(['Текст test@example.com'], 'notes.md', { type: 'text/markdown' })
  const res = await materialsApi.importFile('p1', valid)
  assert.ok(capturedForm instanceof FormData)
  assert.equal(capturedHeaders['Content-Type'], undefined)
  assert.equal(capturedForm.get('redact_pii'), 'true')
  assert.equal(capturedForm.get('kind'), 'note')
  assert.equal(capturedForm.get('status'), 'conducted')
  assert.equal(res.material.code, 'M01')
  assert.equal(res.pii_redacted, true)
})

test('projectApi.downloadExport: поддерживает markdown/json/zip и fallback-имя файла', async () => {
  const { setAccessToken } = await vite.ssrLoadModule('/src/api/client.ts')
  const { projectApi } = await vite.ssrLoadModule('/src/api/projects.ts')
  setAccessToken('tok-exp')

  const requestedUrls = []
  globalThis.fetch = async url => {
    requestedUrls.push(String(url))
    const isZip = String(url).includes('format=zip')
    return new Response(isZip ? new Uint8Array([80, 75, 3, 4]) : 'data', {
      status: 200,
      headers: isZip
        ? { 'Content-Type': 'application/zip' }
        : { 'Content-Type': 'text/plain', 'Content-Disposition': 'attachment; filename="demo-export.md"' },
    })
  }

  const md = await projectApi.downloadExport('proj-12345678', 'markdown')
  const js = await projectApi.downloadExport('proj-12345678', 'json')
  const zp = await projectApi.downloadExport('proj-12345678', 'zip')

  assert.equal(md.filename, 'demo-export.md')
  assert.equal(js.filename, 'demo-export.md')
  assert.equal(zp.filename, 'gupkamentor-project-proj-123.zip')
  assert.ok(requestedUrls[0].endsWith('/projects/proj-12345678/export?format=markdown'))
  assert.ok(requestedUrls[1].endsWith('/projects/proj-12345678/export?format=json'))
  assert.ok(requestedUrls[2].endsWith('/projects/proj-12345678/export?format=zip'))
})

test('memoryApi: list, create и remove используют корректные маршруты и методы', async () => {
  const { setAccessToken } = await vite.ssrLoadModule('/src/api/client.ts')
  const { memoryApi } = await vite.ssrLoadModule('/src/api/memory.ts')
  setAccessToken('tok-mem')

  const calls = []
  globalThis.fetch = async (url, init) => {
    calls.push({ url: String(url), method: init?.method ?? 'GET', body: init?.body })
    if ((init?.method ?? 'GET') === 'DELETE') {
      return new Response(null, { status: 204 })
    }
    return new Response(
      JSON.stringify(
        init?.method === 'POST'
          ? { id: 'mem1', project_id: 'p1', kind: 'decision', content: 'MVP только веб', created_at: '', updated_at: '' }
          : [],
      ),
      { status: init?.method === 'POST' ? 201 : 200, headers: { 'Content-Type': 'application/json' } },
    )
  }

  await memoryApi.list('p1')
  const created = await memoryApi.create('p1', { kind: 'decision', content: '  MVP только веб  ' })
  await memoryApi.remove('p1', 'mem1')

  assert.equal(calls[0].method, 'GET')
  assert.ok(calls[0].url.endsWith('/projects/p1/memory'))
  assert.equal(calls[1].method, 'POST')
  assert.deepEqual(JSON.parse(calls[1].body), { kind: 'decision', content: 'MVP только веб' })
  assert.equal(created.id, 'mem1')
  assert.equal(calls[2].method, 'DELETE')
  assert.ok(calls[2].url.endsWith('/projects/p1/memory/mem1'))
})

test('SSR: ByokSettingsPanel и ProjectMemoryPanel рендерят ключевые подсказки и не содержат browser storage', async () => {
  const { ByokSettingsPanel } = await vite.ssrLoadModule('/src/platform/ByokSettingsModal.tsx')
  const { ProjectMemoryPanel } = await vite.ssrLoadModule('/src/workspace/ProjectMemoryModal.tsx')

  const byokHtml = renderToStaticMarkup(createElement(ByokSettingsPanel))
  assert.match(byokHtml, /Серверная модель/)
  assert.match(byokHtml, /Подключения, ключи и выбор модели сохраняются в этом браузере для вашего аккаунта/)

  const memoryHtml = renderToStaticMarkup(
    createElement(ProjectMemoryPanel, {
      projectId: 'p1',
      entries: [
        {
          id: 'm1',
          project_id: 'p1',
          kind: 'constraint',
          content: 'Без сторонних Markdown-библиотек',
          created_at: '2026-12-22T00:00:00Z',
          updated_at: '2026-12-22T00:00:00Z',
        },
      ],
      onEntriesChange: () => {},
    }),
  )
  assert.match(memoryHtml, /1 \/ 50/)
  assert.match(memoryHtml, /Ограничение/)
  assert.match(memoryHtml, /Без сторонних Markdown-библиотек/)

  for (const rel of ['src/platform/ByokSettingsModal.tsx', 'src/workspace/ProjectMemoryModal.tsx', 'src/api/memory.ts']) {
    const text = readFileSync(join(root, rel), 'utf8')
    assert.ok(!/localStorage|sessionStorage/.test(text), `${rel} не должен обращаться к хранилищам браузера`)
  }
})
