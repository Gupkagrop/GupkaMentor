import assert from 'node:assert/strict'
import { after, test } from 'node:test'
import { createServer } from 'vite'

const vite = await createServer({configFile:false,server:{middlewareMode:true,hmr:false},optimizeDeps:{noDiscovery:true}})
after(()=>vite.close())

test('Черновики идеи восстанавливаются отдельно для каждого проекта и аккаунта', async ()=>{
  const {readIdeaDraft,writeIdeaDraft} = await vite.ssrLoadModule('/src/workspace/ideaDraft.ts')
  const values = new Map()
  globalThis.localStorage = {getItem:key=>values.get(key)??null,setItem:(key,value)=>values.set(key,value)}
  const draft={idea:'Проблема',audience:'Студенты',result:'Пять проверок'}
  assert.equal(writeIdeaDraft('gm.idea.user1.project1',draft),true)
  assert.deepEqual(readIdeaDraft('gm.idea.user1.project1','Описание'),draft)
  assert.deepEqual(readIdeaDraft('gm.idea.user2.project1','Описание'),{idea:'Описание',audience:'',result:''})
  assert.deepEqual(readIdeaDraft('gm.idea.user1.project2','Описание'),{idea:'Описание',audience:'',result:''})
  values.set('bad','{broken')
  assert.deepEqual(readIdeaDraft('bad','Описание'),{idea:'Описание',audience:'',result:''})
  globalThis.localStorage.setItem=()=>{throw Error('Storage disabled')}
  assert.equal(writeIdeaDraft('bad',draft),false)
})
