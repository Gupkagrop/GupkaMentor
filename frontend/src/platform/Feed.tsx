import { useState } from 'react'
import { apiRequest } from '../api/client'
import { SupportPageLayout,type HeaderAccountProps } from '../ui'
import { useNavigation } from './NavigationContext'
import { useResource } from './useResource'
import { Modal,useAction } from './Actions'
import { parseRoute } from '../router'

type Notice = { id:string;title:string;body:string;created_at:string;target_path:string|null;read:boolean;kind:'event'|'announcement' }
type Feed = { items:Notice[];total:number }
const kinds = { all:'Все', event:'События', announcement:'Объявления' }
export function safeTarget(path:string|null) {
  if (!path || !/^\/(projects|chat|notifications)(?:[/?]|$)/.test(path) || path.includes('\\')) return null
  return parseRoute(path.split('?')[0],'').name==='unknown'?null:path
}

export function Feedback() {
  const [open,show] = useState(false)
  const [message,set] = useState('')
  const [kind,pick] = useState('idea')
  const [sent,note] = useState(false)
  const action = useAction()
  return <>
    <button className="ev-button" onClick={()=>{note(false);show(true)}}>Обратная связь</button>
    {open && <Modal title="Обратная связь" close={()=>show(false)} busy={action.busy}>
      <label>Тема<select value={kind} onChange={e=>pick(e.target.value)}>
        <option value="idea">Идея</option><option value="bug">Ошибка</option><option value="ux">Удобство интерфейса</option>
      </select></label>
      <label>Сообщение<textarea rows={6} value={message} maxLength={2000} onChange={e=>set(e.target.value)}/></label>
      <p>Не указывайте пароли, ключи и данные участников.</p>{action.notice}
      <footer><button className="ev-main" disabled={action.busy||message.trim().length<3} onClick={()=>action.run(async()=>{
        await apiRequest('/feedback/reports',{method:'POST',body:{kind,message:message.trim(),route:'/notifications',viewport:innerWidth+'x'+innerHeight}})
        set('');note(true);show(false)
      })}>Отправить</button></footer>
    </Modal>}
    {sent && <p role="status">Сообщение отправлено.</p>}
  </>
}

type EmailSettings = {daily_events:boolean;weekly_digest:boolean}
function EmailPreferences() {
  const data = useResource<EmailSettings>('/notifications/email-settings')
  const action = useAction()
  async function change(key:keyof EmailSettings, value:boolean) {
    if (!data.data) return
    await action.run(async()=>{await apiRequest('/notifications/email-settings',{method:'PUT',body:{...data.data,[key]:value}});data.reload()})
  }
  return <details><summary>Письма на почту</summary>
    <p>Письма включаются по вашему выбору. В них только количество событий и задач, без содержимого проектов.</p>
    {data.error && <p role="alert">{data.error} <button onClick={data.reload}>Повторить</button></p>}
    {data.data && <div className="email-settings">
      <label><input type="checkbox" checked={data.data.daily_events} disabled={action.busy} onChange={e=>void change('daily_events',e.target.checked)}/> Ежедневно о непрочитанных событиях</label>
      <label><input type="checkbox" checked={data.data.weekly_digest} disabled={action.busy} onChange={e=>void change('weekly_digest',e.target.checked)}/> Еженедельная сводка проектов и задач</label>
    </div>}
    {action.notice}
  </details>
}

export function FeedPage({header,legacy}:{header:HeaderAccountProps;legacy:React.ReactNode}) {
  const nav = useNavigation()
  const [kind,pick] = useState('all')
  const [unread,filter] = useState(false)
  const [offset,page] = useState(0)
  const {data,error,loading,reload,status} = useResource<Feed>('/notifications/feed?kind='+kind+'&unread_only='+unread+'&offset='+offset+'&limit=20')
  const action = useAction()
  function mark(item?:Notice) {
    void action.run(async()=>{
      const path = item ? (item.kind==='event'?'events/':'')+encodeURIComponent(item.id)+'/read':'read-all'
      await apiRequest('/notifications/'+path,{method:'PUT'})
      nav?.inbox.read(!item)
      if (!item || (unread && data?.items.length===1 && offset)) page(item?offset-20:0)
      reload()
    })
  }
  if (status===404) return legacy
  return <SupportPageLayout {...header}>
    <article className="project-card support-card">
      <div className="ev-row"><h1>Уведомления</h1><Feedback/></div>
      <EmailPreferences/>
      <div className="ev-row ev-summary">
        <div className="ev-row" role="group" aria-label="Тип уведомления">
        {Object.entries(kinds).map(([id,title])=><button key={id} aria-pressed={kind===id} onClick={()=>{pick(id);page(0)}}>{title}</button>)}
        </div>
        <button aria-pressed={unread} onClick={()=>{filter(!unread);page(0)}}>Только непрочитанные</button>
        <button disabled={action.busy||(!nav?.inbox.unread&&!data?.items.some(i=>!i.read))} onClick={()=>mark()}>Прочитать всё</button>
      </div>
      {action.notice}
      {loading && <p role="status">Загрузка…</p>}
      {error && <p role="alert">{error} <button className="ev-button" onClick={reload}>Повторить</button></p>}
      {data && !data.items.length && <p role="status">{unread?'Всё прочитано':'Здесь пока нет уведомлений.'}</p>}
      <ol className="ev-feed">{data?.items.map(item=><li data-new={!item.read} key={item.kind+item.id}>
        <div className="ev-row"><h2>{item.title}</h2><time dateTime={item.created_at}>{new Date(item.created_at).toLocaleString('ru-RU')}</time></div>
        <p>{item.body}</p>
        <div className="ev-row">{safeTarget(item.target_path) && <a href={item.target_path!}>Перейти ↗</a>}
          {!item.read && <button disabled={action.busy} onClick={()=>mark(item)}>Отметить прочитанным</button>}</div>
      </li>)}</ol>
      <div className="ev-row">
        {offset>0 && <button onClick={()=>page(offset-20)}>Назад</button>}
        {data && offset+20<data.total && <button onClick={()=>page(offset+20)}>Далее</button>}
      </div>
    </article>
  </SupportPageLayout>
}
