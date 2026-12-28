import assert from 'node:assert/strict'
import { after, test } from 'node:test'
import { createServer } from 'vite'
const server = await createServer({ configFile: false, server: { middlewareMode: true, hmr: false }, optimizeDeps: { noDiscovery: true } })
after(() => server.close())
test('Дата сообщения не зависит от числа перерисовок и некорректные данные не показываются', async () => {
  const { messageDay } = await server.ssrLoadModule('/src/chat/conversationTools.ts')
  assert.match(messageDay('2026-02-14T12:00:00Z'), /2026/)
  assert.equal(messageDay('не дата'), '')
})
test('Цитируется выбранный фрагмент внутри сообщения или всё сообщение', async () => {
  const { quoteMessage } = await server.ssrLoadModule('/src/chat/conversationTools.ts')
  const node = {}
  const selection = { rangeCount: 1, anchorNode: node, focusNode: node, toString: () => 'часть\nтекста' }
  globalThis.window = { getSelection: () => selection }
  assert.equal(quoteMessage({ contains: candidate => candidate === node }, 'полный текст'), '> часть\n> текста')
  assert.equal(quoteMessage({ contains: () => false }, 'полный текст'), '> полный текст')
  delete globalThis.window
})
