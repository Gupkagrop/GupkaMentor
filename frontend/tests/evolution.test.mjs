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
