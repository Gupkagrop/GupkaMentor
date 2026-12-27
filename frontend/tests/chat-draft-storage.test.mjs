import assert from 'node:assert/strict'
import { after, test } from 'node:test'
import { createServer } from 'vite'

const server = await createServer({ configFile: false, server: { middlewareMode: true, hmr: false }, optimizeDeps: { noDiscovery: true } })
after(() => server.close())

test('Черновики разделены по аккаунтам и диалогам и удаляются после отправки', async () => {
  const { draftKey, readDraft, writeDraft } = await server.ssrLoadModule('/src/chat/draftStorage.ts')
  const values = new Map()
  globalThis.localStorage = { getItem: key => values.get(key) ?? null, setItem: (key, value) => values.set(key, value), removeItem: key => values.delete(key) }
  const first = draftKey('a', '1')
  const second = draftKey('a', '2')
  const other = draftKey('b', '1')
  writeDraft(first, 'текст')
  assert.equal(readDraft(first), 'текст')
  assert.equal(readDraft(second), '')
  assert.equal(readDraft(other), '')
  writeDraft(first, '')
  assert.equal(values.has(first), false)
  delete globalThis.localStorage
})

test('Недоступное хранилище не мешает работе чата', async () => {
  const { readDraft, writeDraft } = await server.ssrLoadModule('/src/chat/draftStorage.ts')
  globalThis.localStorage = { getItem() { throw Error('blocked') }, setItem() { throw Error('blocked') }, removeItem() { throw Error('blocked') } }
  assert.equal(readDraft('x'), '')
  assert.doesNotThrow(() => writeDraft('x', 'текст'))
  delete globalThis.localStorage
})
