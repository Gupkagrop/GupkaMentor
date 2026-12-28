import assert from 'node:assert/strict'
import { after, test } from 'node:test'
import { createServer } from 'vite'
const server = await createServer({ configFile: false, server: { middlewareMode: true, hmr: false }, optimizeDeps: { noDiscovery: true } })
after(() => server.close())
test('Разные поля объединяются, пересечение черновиков требует выбора', async () => {
  const {reconcileDrafts} = await server.ssrLoadModule('/src/workspace/draftMerge.ts')
  const state=(title,content,trainer_draft)=>({material_draft:{draft:{id:'m',title,content}},trainer_draft})
  const result=reconcileDrafts(state('a','1',''),state('b','1','я'),state('a','2','вы'))
  assert.deepEqual(result.fields.material_draft.draft,{id:'m',title:'b',content:'2'})
  assert.deepEqual(result.conflicts,['trainer_draft'])
  assert.deepEqual(reconcileDrafts(state('a','1'),state('a','2'),state('a','3')).conflicts,['material_draft'])
})

test('Очистка сохранённой заметки не конфликтует с серверной нормализацией черновика', async () => {
  const { reconcileDrafts } = await server.ssrLoadModule('/src/workspace/draftMerge.ts')
  const base = { material_draft: { draft: { id: null, title: 'M02', content: '' }, initial: null } }
  const saved = { material_draft: { initial: null, draft: { title: 'M02', content: '', updated_at: null, id: null } } }
  assert.deepEqual(reconcileDrafts(base, { material_draft: null }, saved).conflicts, [])
  saved.material_draft.draft.content = 'Правка в другой вкладке'
  assert.deepEqual(reconcileDrafts(base, { material_draft: null }, saved).conflicts, ['material_draft'])
})

test('Превью спринта наследует часы и резерв существующего спринта как при применении', async () => {
  const { sprintPreviewCapacity } = await server.ssrLoadModule('/src/workspace/Trainer.tsx')
  const patch = {
    capacity_unit: 'hours', capacity_limit: null,
    team_availability: { members: [], reserve_hours: 0 },
  }
  const sprint = {
    capacity_unit: 'hours', capacity_limit: 6,
    team_availability: { members: [{ hours: 8 }], reserve_hours: 2 },
  }
  assert.deepEqual(sprintPreviewCapacity(patch, sprint), {
    memberCount: 1, memberHours: 8, reserve: 2, limit: 6,
  })
  assert.equal(sprintPreviewCapacity({ ...patch, capacity_limit: 4 }, sprint).limit, 4)
  assert.equal(sprintPreviewCapacity(patch, undefined).memberCount, 0)
  const { sprintPreviewAvailability } = await server.ssrLoadModule('/src/api/sprints.ts')
  const misleading = { ...patch, team_availability: { ...patch.team_availability, notes: 'Часы не заданы' } }
  assert.deepEqual(sprintPreviewAvailability(misleading, sprint), { ...sprint.team_availability, notes: '' })
  const saved = { ...sprint, team_availability: { ...sprint.team_availability, notes: 'Отпуск' } }
  assert.deepEqual(sprintPreviewAvailability(misleading, saved), saved.team_availability)
})
test('Daily, Demo и Retro сохраняют ручной ввод и не удваивают пункты',async()=>{
  const {prefill}=await server.ssrLoadModule('/src/workspace/draftMerge.ts')
  const sprint={items:[{title:'Проверить',status:'done',result_url:'javascript:x'},{title:'План',status:'todo'}]}
  for(const kind of ['daily','demo','retro']){
    const first=prefill({kind,items:{completed:['Вручную'],planned:[],demonstrated:[]}},sprint)
    assert.deepEqual(first,prefill(first,sprint))
    assert.equal(first.items.completed[0],'Вручную')
    assert.ok(!JSON.stringify(first).includes('javascript'))
    assert.equal(first.items.planned.length,kind==='daily'?1:0)
  }
})
test('Публичная витрина не попадает в SEO, а ссылки ленты остаются в приложении',async()=>{
  const {parseRoute,routePath} = await server.ssrLoadModule('/src/router.ts')
  const {resolveRouteSeo} = await server.ssrLoadModule('/src/seo.ts')
  const {safeTarget} = await server.ssrLoadModule('/src/platform/Feed.tsx')
  const route=parseRoute('/share/a_test-token','')
  assert.equal(route.name,'share')
  assert.equal(routePath(route),'/share/a_test-token')
  assert.equal(resolveRouteSeo(route).robots,'noindex, nofollow')
  assert.equal(resolveRouteSeo(route).canonicalPath,null)
  for(const path of ['//example.org','https://example.org','javascript:x','/admin','/share/private']) assert.equal(safeTarget(path),null)
  assert.equal(safeTarget('/projects/p?tool=backlog&item=t'),'/projects/p?tool=backlog&item=t')
})
test('Витрина не посылает токен и не сбрасывает сеанс даже при 401',async()=>{
  const api=await server.ssrLoadModule('/src/api/client.ts')
  const original=globalThis.fetch
  const token=crypto.randomUUID()
  const requests=[]
  try {
    api.setAccessToken(token)
    globalThis.fetch=async (url,options)=>{
      requests.push([url,new Headers(options.headers).has('Authorization')])
      return new Response('{}',{status:401,headers:{'Content-Type':'application/json'}})
    }
    await assert.rejects(api.apiRequest('/public/share/sample',{auth:false}),e=>e.status===401)
    assert.deepEqual(requests,[['/api/v1/public/share/sample',false]])
    assert.equal(api.getAccessToken(),token)
  } finally {
    globalThis.fetch=original
    api.clearAccessToken()
  }
})
test('Мобильная раскладка помещает семь этапов на узком экране без пересечений', async()=>{
  const {fit,position}=await model()
  const view=fit(300,380,7,2)
  const cards=Array.from({length:7},(_,i)=>position(i,2))
  for (const [i,point] of cards.entries()){
    assert.ok(view.x+(point.x+202)*view.scale<=300)
    assert.ok(view.y+(point.y+120)*view.scale<=380)
    assert.ok(cards.slice(i+1).every(p=>Math.abs(p.x-point.x)>=202 || Math.abs(p.y-point.y)>=120))
  }
})
const model = () => server.ssrLoadModule('/src/workspace/projectMap.ts')

test('Карта учитывает только реальные события, без автора из назначения и плановых дат', async () => {
  const { activity } = await model()
  const records = activity([{ title: 'Проверка', updated_at: '2026-03-01', assignee_user_id: 'a', status:'done' }],
    [{ title:'Спринт', start_date:'2027-01-01', created_at:'2026-02-01' }], [], [])
  assert.deepEqual(records.map(x => x.date), ['2026-03-01','2026-02-01'])
  assert.ok(records.every(x => !x.author))
})
test('Масштабирование удерживает точку под пальцем, вписывание включает все карточки', async () => {
  const { fit, zoom } = await model()
  const view = fit(320,400,7)
  assert.ok(view.scale*660 <= 320)
  const next = zoom(view, 1.5, 210, 170)
  assert.ok(Math.abs((210-view.x)/view.scale-(210-next.x)/next.scale)<1e-6)
})

test('Проверка проекта отмечает старую аудиторию, перегрузку и непроверенные гипотезы без изменений',async()=>{
 const {checkProject}=await server.ssrLoadModule('/src/workspace/projectChecks.ts')
 const s={researchEditor:{value:{audience:'Редакторы',hypotheses:[{text:'Есть спрос'}]}},
  smarterEditor:{value:{criteria:{specific:'Пилот для студентов',measurable:'Рост'}}},
  storyMapEditor:{value:{roles:[{goals:[{tasks:[{title:'Портал для студентов'}]}]}]}},
  analysisEditor:{value:{findings:[]}},sprints:[{title:'Май',capacity_summary:{over_capacity:true}}]}
 const before=structuredClone(s)
 const checks=checkProject(s,'студентов')
 assert.equal(checks.length,7)
 assert.deepEqual(checks.filter(c=>c.message.includes('студентов')&&c.message.includes('аудитория')).map(c=>c.stage),['smarter','stories'])
 assert.equal(checkProject(s,'Редакторы').length,5)
 assert.deepEqual(s,before)
})

test('История выбирает последнюю сохранённую версию каждого документа на указанную дату', async () => {
  const {versionsAt}=await server.ssrLoadModule('/src/workspace/projectMap.ts')
  const history=[
    {artifact:'ikr',module:'ikr',version:2,date:'2026-03-01T10:00:00Z',title:'вторая'},
    {artifact:'canvas',module:'canvas',version:1,date:'2026-02-01T10:00:00Z',title:'первая'},
    {artifact:'ikr',module:'ikr',version:1,date:'2026-01-01T10:00:00Z',title:'первая'},
  ]
  assert.deepEqual(versionsAt(history,'2026-02-15T00:00:00Z').map(e=>[e.artifact,e.version]).sort(),[['canvas',1],['ikr',1]])
  assert.deepEqual(versionsAt(history,'2025-01-01T00:00:00Z'),[])
  assert.deepEqual(versionsAt(history,'не дата'),[])
  assert.equal(versionsAt(history,'2026-03-01T10:00:00Z').find(e=>e.artifact==='ikr').version,2)
})
