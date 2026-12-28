import { test } from 'node:test'
import assert from 'node:assert/strict'
import { webcrypto } from 'node:crypto'
import { seal, unseal } from '../public/offline-vault.js'

Object.defineProperty(globalThis, 'crypto', { value: webcrypto, configurable: true })

test('Зашифрованный материал читается только с правильным паролем и обнаруживает изменение данных', async () => {
  const content = { title: 'Исследование', content: 'Частная заметка' }
  const record = await seal(content, 'длинный пароль 123')
  assert.equal(JSON.stringify(record).includes('Частная заметка'), false)
  assert.equal(JSON.stringify(record).includes('Исследование'), false)
  assert.deepEqual(await unseal(record, 'длинный пароль 123'), content)
  await assert.rejects(unseal(record, 'неправильный пароль'))
  const altered = structuredClone(record)
  altered.data[0] ^= 1
  await assert.rejects(unseal(altered, 'длинный пароль 123'))
  await assert.rejects(seal(content, 'коротко'))
})
