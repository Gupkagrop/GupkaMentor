import assert from 'node:assert/strict'
import { after, test } from 'node:test'
import { createServer } from 'vite'
import { readFileSync } from 'node:fs'
import vm from 'node:vm'

const vite = await createServer({ configFile: false, server: { middlewareMode: true, hmr: false } })
after(() => vite.close())
const { consent, screenPath } = await vite.ssrLoadModule('/src/analytics.ts')

test('Прочтение старого уведомления не разрешает сбор', () => {
  assert.equal(consent('gm_cookie_notice=1'), undefined)
  assert.equal(consent('xgm_analytics=yes'), undefined)
  assert.equal(consent('gm_analytics=no'), false)
  assert.equal(consent('foo=1; gm_analytics=yes'), true)
})

test('Маршруты не раскрывают секреты и идентификаторы', () => {
  for (const name of ['invite','share','admin','unknown','search','__proto__']) assert.equal(screenPath(name), undefined)
  assert.equal(screenPath('workspace'), '/projects/workspace')
  assert.equal(screenPath('home'), '/')
})

test('Изолированная страница принимает только известные события родителя', () => {
  const origin = 'https://gupka-mentor-ai.denislopuhov.ru'
  const scripts = []
  let receive
  const context = {parent:{},addEventListener: (_,fn)=>{receive=fn},
    document:{createElement:()=>({}),head:{append:s=>scripts.push(s.src)}}}
  context.window = context
  vm.runInNewContext(readFileSync('../deploy/analytics.js','utf8'),context)
  const send = (data, from=origin, source=context.parent)=>receive({data,origin:from,source})
  send('/', 'https://example.org')
  send('/',origin,{})
  send('/register?token=secret')
  send('sign_up')
  assert.equal(scripts.length,0)
  send('/register')
  send('sign_up')
  send('project_created')
  send('mentor_reply')
  send('private_text')
  assert.deepEqual(scripts,['https://mc.yandex.ru/metrika/tag.js?id=116157583'])
  assert.equal(context.gtag,undefined)
  assert.deepEqual(Array.from(context.ym.a,a=>a[1]),['init','hit','reachGoal','reachGoal','reachGoal'])
  assert.deepEqual(Array.from(context.ym.a).slice(2).map(a=>a[2]),['sign_up','project_created','mentor_reply'])
})
