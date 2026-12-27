import { useState } from 'react'
import { apiRequest, errorMessage } from '../api/client'

type DeletedTask = {id:string;title:string;deleted_at:string}

export function BacklogTrash({projectId,onRestore}:{projectId:string;onRestore:()=>Promise<void>}) {
  const [items,setItems] = useState<DeletedTask[]|null>(null)
  const [error,setError] = useState('')
  const [busy,setBusy] = useState('')
  async function load() {
    try { setItems(await apiRequest<DeletedTask[]>('/projects/'+projectId+'/backlog-trash'));setError('') }
    catch(e) { setError(errorMessage(e,'Не удалось загрузить корзину.')) }
  }
  async function restore(id:string) {
    setBusy(id)
    try {
      await apiRequest('/projects/'+projectId+'/backlog-trash/'+id+'/restore',{method:'POST'})
      await onRestore()
      await load()
    } catch(e) { setError(errorMessage(e,'Не удалось восстановить задачу.')) }
    finally { setBusy('') }
  }
  return <details onToggle={e=>{if(e.currentTarget.open)void load()}}>
    <summary>Корзина задач</summary>
    <p>Восстановленные задачи появятся в конце бэклога. Связи с завершёнными спринтами не изменяются.</p>
    {error && <p role="alert">{error}</p>}
    {items?.length === 0 && <p>Корзина пуста.</p>}
    <ul>{items?.map(item=><li key={item.id}>{item.title} · {new Date(item.deleted_at).toLocaleDateString('ru-RU')} {' '}
      <button disabled={!!busy} onClick={()=>void restore(item.id)}>{busy===item.id?'Восстанавливаем…':'Восстановить'}</button></li>)}</ul>
  </details>
}
