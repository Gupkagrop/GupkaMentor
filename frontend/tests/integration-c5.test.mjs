import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { after, test } from 'node:test'
import { createServer } from 'vite'
const server = await createServer({ configFile:false, server:{middlewareMode:true,hmr:false},optimizeDeps:{noDiscovery:true} })
after(()=>server.close())

test('Квота остаётся локальной ошибкой, обслуживание вызывает общий баннер', async t=>{
  const {apiRequest}=await load('api/client')
  const events=[]
  const previous=globalThis.window
  globalThis.window=new EventTarget()
  t.after(()=>{if(previous===undefined)delete globalThis.window
    else globalThis.window=previous})
  window.addEventListener('gm-service-warning',e=>events.push(e.detail.code))
  for(const [status,code] of [[429,'AI_DAILY_QUOTA_EXCEEDED'],[503,'MAINTENANCE_MODE']]){
    const f=t.mock.method(globalThis,'fetch',async()=>Response.json({error:{code,message:'Сообщение'}},{status}))
    await assert.rejects(apiRequest('/test'),{status,code})
    f.mock.restore()
  }
  assert.deepEqual(events,['MAINTENANCE_MODE'])
})

test('Приватный рабочий центр закрыт для обеих групп роботов',()=>{
  const robots=readFileSync(new URL('../public/robots.txt',import.meta.url),'utf8')
  const groups=robots.split('User-agent:').slice(1)
  assert.ok(groups.length>=2)
  for(const group of groups) assert.match(group,/^Disallow: \/dashboard$/m)
})

test('Конфликт меню сохраняет другое устройство и не инвертирует совпавшие правки',async()=>{
  const { replay }=await load('platform/useSettings')
  const { initialNavigation }=await load('platform/navigation')
  const state=initialNavigation()
  state.mobile.quick=['module:chat']
  const add={device:'desktop',edit:{list:'favorites',key:'module:projects'},selected:true}
  const next=replay(state,add)
  assert.deepEqual(next.favorites,['module:projects'])
  assert.equal(replay(next,add),next)
  const move={device:'desktop',edit:{list:'quick',key:'module:projects',neighbor:'module:dashboard',move:-1},selected:true}
  const moved=replay(next,move)
  assert.equal(moved.desktop.quick[0],'module:projects')
  assert.equal(replay(moved,move),moved)
  assert.deepEqual(moved.mobile.quick,['module:chat'])
  const full=initialNavigation()
  assert.equal(replay(full,{device:'mobile',edit:{list:'quick',key:'module:search'},selected:true}),full)
})

test('Клиент сохраняет статус, код, детали и Retry-After',async t=>{
  const { apiRequest }=await load('api/client')
  for(const status of [401,403,404,409,422,429,503]){
    const f=t.mock.method(globalThis,'fetch',async()=>Response.json({error:{code:'TEST',message:'Ошибка',details:{current_revision:7}}},{status,headers:{'Retry-After':'4'}}))
    await assert.rejects(apiRequest('/test',{auth:false}),{status,code:'TEST',details:{current_revision:7},retryAfterSeconds:4})
    f.mock.restore()
  }
})

test('Отмена и тайм-аут различаются, следующий запрос проходит',async t=>{
  const { apiRequest }=await load('api/client')
  const f=t.mock.method(globalThis,'fetch',(_,options)=>new Promise((_,reject)=>{
    options.signal.addEventListener('abort',()=>reject(options.signal.reason))
  }))
  const controller=new AbortController()
  const request=apiRequest('/test',{auth:false,signal:controller.signal})
  controller.abort()
  await assert.rejects(request,{name:'AbortError'})
  await assert.rejects(apiRequest('/test',{auth:false,timeoutMs:5}),{code:'LLM_TIMEOUT'})
  f.mock.mockImplementation(async()=>Response.json({ok:true}))
  assert.deepEqual(await apiRequest('/test',{auth:false}),{ok:true})
})
const load = name=>server.ssrLoadModule('/src/'+name+'.ts')

test('Длинное сообщение и черновик используют лимит OpenAPI, включая эмодзи',async()=>{
  const { MAX_MESSAGE_CHARS, messageLength, messageCounter }=await load('api/messageLimits')
  const schemas=JSON.parse(readFileSync(new URL('../../contracts/openapi.json',import.meta.url),'utf8')).components.schemas
  for(const name of ['ChatSendRequest','ChatFirstMessageRequest','FirstMessageRequest','SendMessageRequest']){
    assert.equal(schemas[name].properties.content.maxLength,MAX_MESSAGE_CHARS)
  }
  assert.equal(schemas.WorkspaceState.properties.trainer_draft.anyOf[0].maxLength,MAX_MESSAGE_CHARS)
  assert.equal(messageLength('🙂'.repeat(16000)),MAX_MESSAGE_CHARS)
  assert.equal(messageCounter('Я'.repeat(14399)),'')
  assert.equal(messageCounter('🙂'.repeat(16000)),'16000 / 16000')
})

test('Центр запрашивает одну страницу личных задач с серверными фильтрами',async()=>{
  const { taskPath }=await load('api/hub')
  const url=new URL(taskPath({project:'p',priority:'high',sprint:'s',status:'done',offset:20}),'http://localhost')
  assert.equal(url.pathname,'/users/me/tasks')
  assert.deepEqual(Object.fromEntries(url.searchParams),{project_id:'p',priority:'high',sprint_id:'s',status:'done',limit:'20',offset:'20'})
  assert.equal(taskPath({status:'all',offset:0}),'/users/me/tasks?limit=20&offset=0')
})
test('Возврат и действия центра не раскрывают удалённый проект',async()=>{
  const {resumePath,actionPath}=await load('api/hub')
  const p={id:'a',onboarding_completed:true}
  assert.equal(resumePath({project_id:'b'},[p]),null)
  assert.equal(resumePath({project_id:'a'},[p]),'/projects/a')
  assert.equal(resumePath({project_id:'a'},[{...p,onboarding_completed:false}]),'/projects/a/onboarding')
  assert.equal(actionPath({project_id:'a',kind:'retro_improvement',review_id:'r'},[p]),'/projects/a?tool=sprints&review=r')
})
test('Отмена учитывает нулевую версию и серверное подтверждение после перезагрузки',async()=>{
  const {undoPair}=await load('api/hub')
  const draft={status:'applied',base_revisions:{artifact:0},applied_version:1}
  assert.deepEqual(undoPair(draft),{previous:0,expected:1})
  assert.equal(undoPair({...draft,applied_version:null}),null)
  assert.equal(undoPair({...draft,base_revisions:{artifact:null}}),null)
  assert.equal(undoPair({...draft,applied_version:3}),null)
})
