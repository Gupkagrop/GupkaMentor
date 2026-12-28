import assert from 'node:assert/strict'
import { after, test } from 'node:test'
import { createServer } from 'vite'
const server = await createServer({ configFile: false, server: { middlewareMode: true, hmr: false }, optimizeDeps: { noDiscovery: true } })
after(() => server.close())
test('История содержит диалоги за пределом первой сотни', async () => {
  const { chatApi } = await server.ssrLoadModule('/src/api/chat.ts')
  const { listAllThreads } = await server.ssrLoadModule('/src/chat/listAllThreads.ts')
  const saved = chatApi.listThreads
  chatApi.listThreads = async ({ offset }) => Array.from({ length: offset === 0 ? 100 : 2 }, (_, index) => ({ id: String(offset + index) }))
  try { assert.equal((await listAllThreads(new AbortController().signal)).length, 102) }
  finally { chatApi.listThreads = saved }
})
