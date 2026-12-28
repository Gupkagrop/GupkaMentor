import { useState } from 'react'
import PublicShare from './PublicShare'
import { useResource } from './useResource'

type Share = {id:string;title:string;role:'customer'|'observer';expires_at:string}
export function SharedWithMe() {
  const [selected,select] = useState<string|null>(null)
  const {data,error,loading,reload} = useResource<Share[]>('/shared-with-me')
  if (selected) return <section className="dc-shared"><button onClick={()=>select(null)}>Назад к списку</button><PublicShare token="" sharedId={selected}/></section>
  return <section className="ev-public dc-shared"><h2>Доступные мне проекты</h2><p>Разделы, которыми поделились лично с вами.</p>
    {loading && <p role="status">Загрузка…</p>}
    {error && <><p role="alert">{error}</p><button onClick={reload}>Повторить</button></>}
    {data && !data.length && <p>Пока нет доступных проектов.</p>}
    {data?.map(item=><article key={item.id}><h2>{item.title}</h2><p>{item.role==='customer'?'Заказчик':'Наблюдатель'} · доступ до {new Date(item.expires_at).toLocaleString('ru-RU')}</p><button onClick={()=>select(item.id)}>Открыть</button></article>)}
  </section>
}
