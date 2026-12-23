import { useState } from 'react'
import { apiRequest } from '../api/client'
import { Modal,useAction } from './Actions'
import { Download, Pager, Panel } from './AdminControls'
import { useResource } from './useResource'

type Announcement = {id:string;title:string;text:string;is_banner:boolean}
type Report = {id:string;message:string;created_at:string;kind:string;status:string;route:string|null}
type Feedback = {id:string;source:string;rating:string;comment:string;reason:string;model_id:string}
type Page<T> = {items:T[];total:number}
const states:Record<string,string> = {new:'Новое',reviewed:'Рассмотрено',resolved:'Решено',dismissed:'Отклонено'}
const kinds:Record<string,string> = {idea:'Идея',bug:'Ошибка',ux:'Интерфейс'}

function Editor({initial,close,refresh}:{initial:Announcement;close:()=>void;refresh:()=>void}) {
  const [title,name] = useState(initial.title)
  const [text,write] = useState(initial.text)
  const [banner,toggle] = useState(initial.is_banner)
  const [confirm,ask] = useState<'publish'|'remove'|null>(null)
  const action = useAction()
  function submit() {
    void action.run(async()=>{
      const path='/admin/announcements'+(initial.id?'/'+initial.id:'')
      if (confirm==='remove') await apiRequest(path,{method:'DELETE'})
      else await apiRequest(path,{method:initial.id?'PATCH':'POST',body:{title:title.trim(),text:text.trim(),is_banner:banner}})
      close()
      refresh()
    })
  }
  return <Modal title={initial.id?'Изменить объявление':'Новое объявление'} close={close} busy={action.busy}>
    {!confirm ? <>
      <label>Заголовок<input maxLength={100} value={title} onChange={e=>name(e.target.value)}/></label>
      <label>Текст<textarea maxLength={2000} rows={5} value={text} onChange={e=>write(e.target.value)}/></label>
      <label><input type="checkbox" checked={banner} onChange={e=>toggle(e.target.checked)}/> Показывать баннер</label>
      <footer>{initial.id && <button className="ev-danger" onClick={()=>ask('remove')}>Удалить</button>}
        <button disabled={!title.trim()||!text.trim()} onClick={()=>ask('publish')}>Предпросмотр</button></footer>
    </> : <>
      <h3>{title}</h3><p>{text}</p>
      <p>{confirm==='remove'?'Удалить объявление у всех пользователей?':'Объявление увидят все пользователи.'}</p>
      <footer><button disabled={action.busy} onClick={()=>ask(null)}>Назад</button><button disabled={action.busy} onClick={submit}>
        {confirm==='remove'?'Подтвердить удаление':'Опубликовать'}</button></footer>
    </>}
    {action.notice}
  </Modal>
}

function Reports() {
  const [filter,pick] = useState('')
  const [offset,set] = useState(0)
  const [selected,open] = useState<Report|null>(null)
  const [status,change] = useState('')
  const reports = useResource<Page<Report>>('/admin/feedback/reports?limit=20&offset='+offset+(filter?'&status='+filter:''))
  const action = useAction()
  const options = Object.entries(states).map(([id,title])=><option key={id} value={id}>{title}</option>)
  return <>
    <div className="ev-row"><h2>Обращения</h2><select aria-label="Статус обращения" value={filter} onChange={e=>{pick(e.target.value);set(0)}}>
      <option value="">Все статусы</option>{options}</select><Download dataset="feedback_reports"/></div>
    <Panel source={reports}>{data=><>
      <ol className="ev-feed">{data.items.map(r=><li key={r.id}>
        <small>{kinds[r.kind]} · {new Date(r.created_at).toLocaleString('ru-RU')} · {r.route}</small>
        <p>{r.message}</p><button className="ev-button" onClick={()=>{open(r);change(r.status)}}>{states[r.status]} · Изменить</button>
      </li>)}</ol>
      {!data.items.length && <p>Нет обращений.</p>}<Pager offset={offset} set={set} more={offset+20<data.total}/>
    </>}</Panel>
    {selected && <Modal title="Статус обращения" busy={action.busy} close={()=>open(null)}>
      <p>{selected.message}</p><label>Новый статус<select value={status} onChange={e=>change(e.target.value)}>{options}</select></label>
      {action.notice}<footer><button disabled={status===selected.status||action.busy} onClick={()=>action.run(async()=>{
        await apiRequest('/admin/feedback/reports/'+selected.id,{method:'PATCH',body:{status}})
        open(null);reports.reload()
      })}>Сохранить</button></footer>
    </Modal>}
  </>
}

export function Ratings() {
  const [offset,set] = useState(0)
  const [rating,pick] = useState('')
  const ratings = useResource<Page<Feedback>>('/admin/feedback/ai?limit=20&offset='+offset+(rating?'&rating='+rating:''))
  return <>
    <div className="ev-row"><h2>Оценки ответов</h2><select aria-label="Оценка" value={rating} onChange={e=>{pick(e.target.value);set(0)}}>
      <option value="">Все оценки</option><option value="up">Полезные</option><option value="down">Неполезные</option></select><Download dataset="ai_feedback"/></div>
    <Panel source={ratings}>{data=><>
      <ol className="ev-feed">{data.items.map(r=><li key={r.id}>{r.rating==='up'?'Полезно':'Не помогло'} · {r.source==='chat'?'Чат':'Наставник'} · {r.model_id} {r.reason} {r.comment}</li>)}</ol>
      {!data.items.length && <p>Нет оценок.</p>}<Pager offset={offset} set={set} more={offset+20<data.total}/>
    </>}</Panel>
  </>
}

export function Messages() {
  const [offset,set] = useState(0)
  const [selected,open] = useState<Announcement|null>(null)
  const notices = useResource<Announcement[]>('/admin/announcements?limit=21&offset='+offset)
  return <>
    <div className="ev-row"><h2>Объявления</h2><button className="ev-main" onClick={()=>open({id:'',title:'',text:'',is_banner:false})}>Новое объявление</button></div>
    <Panel source={notices}>{list=><>
      <ol className="ev-feed">{list.slice(0,20).map(n=><li key={n.id}><div className="ev-row"><h2>{n.title}</h2>
        {n.is_banner && <small>Баннер</small>}<button onClick={()=>open(n)}>Изменить</button></div><p>{n.text}</p></li>)}</ol>
      {!list.length && <p>Нет объявлений.</p>}<Pager offset={offset} set={set} more={list.length>20}/>
    </>}</Panel>
    {selected && <Editor initial={selected} close={()=>open(null)} refresh={notices.reload}/>}
    <Reports/>
  </>
}
