import {useEffect,useState} from 'react'
import {ArrowUp,ArrowDown,SlidersHorizontal} from 'lucide-react'
import {readLocalDraft,storeLocalDraft} from '../api/client'
import {installApp,canInstall} from '../platform/install'

const names={start:'Варианты старта',resume:'Продолжить работу',projects:'Проекты',tasks:'Мои задачи',actions:'Требуют внимания',history:'Последние действия'}
export type Block = keyof typeof names
const defaults=Object.keys(names) as Block[]
type Layout={order:Block[];hidden:Block[]}
function read(key:string):Layout {
  try {
    const value=JSON.parse(readLocalDraft(key)??'null') as Layout
    if(Array.isArray(value?.order)&&Array.isArray(value.hidden)){
      const order=[...new Set([...value.order,...defaults])].filter(id=>defaults.includes(id))
      return {order,hidden:defaults.filter(id=>value.hidden.includes(id)&&id!=='projects')}
    }
  } catch { /* Повреждённую раскладку можно заново сохранить. */ }
  return {order:defaults,hidden:['history']}
}

export function useHomeLayout(user:string) {
  const key='gm.home.layout.'+user
  const [layout,set]=useState(()=>read(key))
  const [notice,notify]=useState('')
  const [ready,setReady]=useState(canInstall)
  useEffect(()=>{
    const update=()=>setReady(canInstall())
    window.addEventListener('gm-install-ready',update)
    return ()=>window.removeEventListener('gm-install-ready',update)
  },[])
  function save(next:Layout) {
    set(next)
    notify(storeLocalDraft(key,JSON.stringify(next))?'':'Изменения действуют до перезагрузки')
  }
  function move(id:Block,index:number){
    const order=layout.order.filter(item=>item!==id)
    order.splice(index,0,id)
    save({...layout,order})
  }
  const controls=<details className="dc-custom">
    <summary><SlidersHorizontal size={16}/> Настроить рабочий центр</summary>
    <div>{layout.order.map((id,i)=><div key={id} draggable
      onDragStart={event=>event.dataTransfer.setData('text/gm-block',id)}
      onDragOver={event=>event.preventDefault()}
      onDrop={event=>{event.preventDefault();const source=event.dataTransfer.getData('text/gm-block') as Block;if(defaults.includes(source))move(source,i)}}>
      <label><input type="checkbox" checked={!layout.hidden.includes(id)} disabled={id==='projects'}
        onChange={e=>save({...layout,hidden:e.target.checked?layout.hidden.filter(x=>x!==id):[...layout.hidden,id]})}/>{names[id]}</label>
      <button disabled={!i} aria-label={names[id]+' выше'} onClick={()=>move(id,i-1)}><ArrowUp size={16}/></button>
      <button disabled={i===layout.order.length-1} aria-label={names[id]+' ниже'} onClick={()=>move(id,i+1)}><ArrowDown size={16}/></button>
    </div>)}</div>
    <button onClick={()=>save({order:defaults,hidden:['history']})}>Вернуть исходный вид</button>
    {ready?<button onClick={()=>void installApp().catch(()=>notify('Откройте меню браузера для установки'))}>Установить приложение</button>:
      !window.matchMedia('(display-mode: standalone)').matches&&<p>Для установки откройте меню браузера или «Поделиться» и выберите добавление на главный экран.</p>}
    {notice&&<p role="status">{notice}</p>}
  </details>
  return {controls,visible:layout.order.filter(id=>!layout.hidden.includes(id))}
}
