import { useState, type ReactNode } from 'react'
import { apiDownload,apiRequest } from '../api/client'
import { triggerBlobDownload } from '../api/projects'
import { Modal,useAction } from './Actions'
import { useResource } from './useResource'

export function Panel<T>({source,children}:{source:ReturnType<typeof useResource<T>>;children:(data:T)=>ReactNode}) {
  if (source.error) return <p role="alert">{source.error} <button className="ev-button" onClick={source.reload}>Повторить</button></p>
  return source.data ? children(source.data) : <p role="status">Загрузка…</p>
}
export function Table({name,columns,rows}:{name:string;columns:string[];rows:ReactNode[][]}) {
  return <div tabIndex={0} role="region" aria-label={name} className="ev-scroll">
    <table role="table"><caption>{name}</caption>
      <thead role="rowgroup"><tr role="row">{columns.map(c=><th key={c} role="columnheader" scope="col">{c}</th>)}</tr></thead>
      <tbody role="rowgroup">{rows.map((row,i)=><tr role="row" key={i}>{row.map((cell,j)=><td role="cell" key={j}>
        <span className="ev-cell-label" aria-hidden="true">{columns[j]}</span><div>{cell}</div>
      </td>)}</tr>)}</tbody>
    </table>{!rows.length && <p>Нет записей по выбранным условиям.</p>}
  </div>
}
export function Pager({offset,set,more}:{offset:number;set:(n:number)=>void;more:boolean}) {
  if (!offset&&!more) return null
  return <div className="ev-row"><button disabled={!offset} onClick={()=>set(offset-20)}>Назад</button>
    <span>Страница {1+offset/20}</span><button disabled={!more} onClick={()=>set(offset+20)}>Далее</button></div>
}
export function Download({dataset}:{dataset:string}) {
  const action = useAction()
  const [open,show] = useState(false)
  const [format,pick] = useState('csv')
  return <>
    <button className="ev-button" onClick={()=>show(true)}>Экспорт</button>
    {open && <Modal title="Экспорт данных" close={()=>show(false)} busy={action.busy}>
      <p>Будет загружено до 1000 записей без фильтров. Файл может содержать персональные данные.</p>
      <label>Формат<select value={format} onChange={e=>pick(e.target.value)}><option value="csv">CSV</option><option value="json">JSON</option></select></label>
      {action.notice}<footer><button disabled={action.busy} onClick={()=>action.run(async()=>{
        const {blob} = await apiDownload('/admin/exports/'+dataset+'?format='+format)
        triggerBlobDownload(blob,dataset+'.'+format)
        show(false)
      })}>Скачать</button></footer>
    </Modal>}
  </>
}

type Account = {id:string;name:string;email:string;banned_until:string|null;is_admin:boolean;today_ai_turns:number;daily_ai_limit_override:number|null}
type Detail = Account & {effective_daily_ai_limit:number;active_projects_count:number;archived_projects_count:number;feedback_reports_count:number}
const operations = {quota:'Изменить квоту',sessions:'Завершить сеансы',ban:'Заблокировать',unban:'Разблокировать',remove:'Удалить аккаунт'}
type Op = keyof typeof operations
function AccountDialog({user,close,reload}:{user:Account;close:()=>void;reload:()=>void}) {
  const path = '/admin/users/'+encodeURIComponent(user.id)
  const info = useResource<Detail>(path)
  const action = useAction()
  const [op,select] = useState<Op|null>(null)
  const [reason,write] = useState('')
  const [until,date] = useState('')
  const [limit,edit] = useState(String(user.daily_ai_limit_override??''))
  const [email,verify] = useState('')
  const banned = !!user.banned_until && Date.parse(user.banned_until)>Date.now()
  function submit() {
    void action.run(async()=>{
      if (op==='quota') await apiRequest(path+'/quota',{method:'PUT',body:{reason,daily_ai_limit_override:limit?Number(limit):null}})
      if (op==='sessions') await apiRequest(path+'/revoke-sessions',{method:'POST',body:{reason}})
      if (op==='ban') await apiRequest(path+'/ban',{method:'PUT',body:{reason,until:new Date(until).toISOString()}})
      if (op==='unban') await apiRequest(path+'/ban',{method:'DELETE'})
      if (op==='remove') await apiRequest(path,{method:'DELETE',body:{reason}})
      close()
      reload()
    })
  }
  return <Modal title={user.name} close={close} busy={action.busy}>
    <p>{user.email}</p>
    <Panel source={info}>{u=><p>Проектов · {u.active_projects_count} активных, {u.archived_projects_count} в архиве. ИИ сегодня · {u.today_ai_turns} из {u.effective_daily_ai_limit}. Обращений · {u.feedback_reports_count}.</p>}</Panel>
    {!op ? <div className="ev-row">{(Object.keys(operations) as Op[]).filter(key=>key!==(banned?'ban':'unban') && (!user.is_admin||key==='quota')).map(key=>
      <button key={key} onClick={()=>select(key)}>{operations[key]}</button>)}</div> : <>
      <h3>{operations[op]}</h3>
      {op==='quota' && <label>Тарифный лимит <select aria-label="Шаблон квоты" value={['','20','50','100'].includes(limit)?limit:'custom'} onChange={e=>{if(e.target.value!=='custom')edit(e.target.value)}}><option value="">Общий</option><option value="20">Старт · 20</option><option value="50">Стандарт · 50</option><option value="100">Команда · 100</option><option value="custom" disabled>Индивидуальный</option></select>Лимит в день. Оставьте пустым для общего лимита<input type="number" min="1" value={limit} onChange={e=>edit(e.target.value)}/></label>}
      {op==='ban' && <label>До какого времени<input type="datetime-local" value={until} onChange={e=>date(e.target.value)}/></label>}
      {op==='remove' && <label>Для удаления без восстановления введите почту аккаунта<input value={email} onChange={e=>verify(e.target.value)}/></label>}
      {op!=='unban' && <label>Причина<textarea value={reason} maxLength={300} onChange={e=>write(e.target.value)}/></label>}
      <footer><button disabled={action.busy} onClick={()=>select(null)}>Назад</button>
        <button disabled={action.busy||(op!=='unban'&&reason.trim().length<3)||(op==='remove'&&email!==user.email)||
          (op==='ban'&&!(Date.parse(until)>Date.now()))||(op==='quota'&&!!limit&&Number(limit)<1)} onClick={submit}>Подтвердить</button></footer>
    </>}
    {action.notice}
  </Modal>
}

type Audit = {created_at:string;action:string;actor_id:string;target_type:string;target_id:string;reason:string}
function AuditLog() {
  const [offset,set] = useState(0)
  const [filter,search] = useState('')
  const data = useResource<Audit[]>('/admin/audit?limit=21&offset='+offset+(filter?'&action='+encodeURIComponent(filter):''))
  return <>
    <div className="ev-row"><h2>Аудит</h2><input placeholder="Код действия" aria-label="Код действия" maxLength={48} value={filter} onChange={e=>{search(e.target.value);set(0)}}/><Download dataset="audit"/></div>
    <Panel source={data}>{list=><><Table name="Действия администраторов" columns={['Время','Действие','Автор','Объект','Причина']}
      rows={list.slice(0,20).map(r=>[new Date(r.created_at).toLocaleString('ru-RU'),r.action,r.actor_id,r.target_type+' · '+(r.target_id??'—'),r.reason??'—'])}/>
      <Pager offset={offset} set={set} more={list.length>20}/></>}</Panel>
  </>
}

export function Accounts() {
  const [filter,pick] = useState('all')
  const [query,search] = useState('')
  const [selected,open] = useState<Account|null>(null)
  const [offset,set] = useState(0)
  const users = useResource<Account[]>('/admin/users?limit=21&offset='+offset+'&status='+filter+'&q='+encodeURIComponent(query.trim()))
  const [revision,bump] = useState(0)
  return <>
    <div className="ev-row"><h2>Аккаунты</h2>
      <input type="search" aria-label="Найти аккаунт" placeholder="Имя или почта" maxLength={120} value={query} onChange={e=>{search(e.target.value);set(0)}}/>
      <select aria-label="Статус аккаунта" value={filter} onChange={e=>{pick(e.target.value);set(0)}}>
        <option value="all">Все</option><option value="active">Активные</option><option value="banned">Заблокированные</option><option value="admin">Администраторы</option>
      </select><Download dataset="users"/></div>
    <Panel source={users}>{list=><><Table name="Доступ и использование ИИ" columns={['Пользователь','Почта','Статус','ИИ сегодня','Действия']}
      rows={list.slice(0,20).map(u=>[u.name,u.email,u.is_admin?'Администратор':u.banned_until&&Date.parse(u.banned_until)>Date.now()?'Заблокирован':'Активен',
        u.today_ai_turns,<button className="ev-button" onClick={()=>open(u)}>Управление</button>])}/>
      <Pager offset={offset} set={set} more={list.length>20}/></>}</Panel>
    {selected && <AccountDialog user={selected} close={()=>open(null)} reload={()=>{users.reload();bump(n=>n+1)}}/>}
    <AuditLog key={revision}/>
  </>
}
