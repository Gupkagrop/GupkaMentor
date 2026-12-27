import { readLocalDraft, storeLocalDraft } from '../api/client'
import { useEffect, useMemo, useRef, useState } from 'react'
import { apiRequest, errorMessage } from '../api/client'
import { useResource } from '../platform/useResource'
import { useWorkspaceContext } from './WorkspaceContext'
import './discussion.css'

type Item = {id:string; text:string; target:string; author_id:string; mentions:string[]; parent_id:string|null; created_at:string; updated_at:string|null}
type Feed = { items:Item[]; online:string[]; unread:Record<string,number>; subscriptions:string[] }
const targets:Record<string,string> = {overview:'Общее',ikr:'ИКР',research:'Исследование',smarter:'SMARTER',canvas:'Lean Canvas',story_map:'Истории',backlog:'Бэклог',sprints:'Спринты'}

export function Discussion(){
 const {state:s}=useWorkspaceContext()
 const path='/projects/'+s.project.id+'/discussion'
 const draftKey='gm:discussion:'+s.profile.id+':'+s.project.id
 const {data,reload,error}=useResource<Feed>(path)
 const [initial] = useState(()=>{
   try {
     const item:unknown=JSON.parse(readLocalDraft(draftKey)??'null')
     if(item && typeof item==='object' && 'text' in item && typeof item.text==='string'){
       return {
         text:item.text.slice(0,1200),
         target:'target' in item && typeof item.target==='string'?item.target:'overview',
         mentions:'mentions' in item && Array.isArray(item.mentions)?item.mentions.filter((id):id is string=>typeof id==='string').slice(0,7):[],
         parent:'parent' in item && typeof item.parent==='string'?item.parent:null,
         id:'id' in item && typeof item.id==='string' && /^[a-f0-9-]{36}$/i.test(item.id)?item.id:undefined,
       }
     }
   } catch { return undefined }
 })
 const [target,choose]=useState(initial?.target??'overview')
 const [text,edit]=useState(initial?.text??'')
 const [mentions,setMentions]=useState<string[]>(initial?.mentions??[])
 const [parent,setParent]=useState<string|null>(initial?.parent??null)
 const [editing,setEditing]=useState<string|null>(null)
 const [editText,setEditText]=useState('')
 const [issue,fail]=useState('')
 const [busy,lock]=useState(false)
 const [opened,setOpened]=useState(false)
 const sendLock=useRef(false)
 const retry=useRef<{body:string;id:string}|null>(initial?.id?{body:JSON.stringify({target,text,mentions,parent}),id:initial.id}:null)
 const [stored,persisted]=useState(true)
 useEffect(()=>{
   const body=JSON.stringify({target,text,mentions,parent})
   if(retry.current?.body!==body)retry.current=null
   persisted(storeLocalDraft(draftKey,text?JSON.stringify({target,text,mentions,parent,id:retry.current?.id}):''))
 },[draftKey,text,target,mentions,parent])
 useEffect(()=>{
   const refresh=()=>{if(!document.hidden && navigator.onLine) reload()}
   const timer=setInterval(refresh,30000)
   document.addEventListener('visibilitychange',refresh)
   return ()=>{clearInterval(timer);document.removeEventListener('visibilitychange',refresh)}
 },[reload])
 useEffect(()=>{
   if(!opened || !data?.unread[target])return
   void apiRequest(path+'/read',{method:'PUT',body:{target}}).then(reload).catch(()=>fail('Не удалось отметить раздел прочитанным.'))
 },[opened,target,data?.unread,path,reload])
 const names=new Map(s.members.map(m=>[m.user_id,m.name]))
 const labels={...targets,...Object.fromEntries(s.backlog.map(t=>['task:'+t.id,t.title]))}
 const notes=useMemo(()=>data?.items.filter(i=>i.target===target).slice().reverse()??[],[data,target])
 const totalUnread=Object.entries(data?.unread??{}).reduce((a,[key,n])=>key in labels?a+n:a,0)
 async function submit(){
   if(sendLock.current||!text.trim())return
   sendLock.current=true;lock(true);fail('')
   try{
     const body=JSON.stringify({target,text,mentions,parent})
     const id=retry.current?.body===body?retry.current.id:crypto.randomUUID()
     retry.current={body,id}
     persisted(storeLocalDraft(draftKey,JSON.stringify({target,text,mentions,parent,id})))
     await apiRequest(path,{method:'POST',body:{target,text,mentions,parent_id:parent,client_message_id:id}})
     retry.current=null
     storeLocalDraft(draftKey,'')
     edit('');setMentions([]);setParent(null);reload()
   }catch(e){fail(errorMessage(e,'Не удалось опубликовать комментарий.'))}
   finally{sendLock.current=false;lock(false)}
 }
 async function saveEdit(){
   if(!editing||!editText.trim()||sendLock.current)return
   sendLock.current=true;lock(true);fail('')
   try{await apiRequest(path+'/'+editing,{method:'PATCH',body:{text:editText}});setEditing(null);reload()}
   catch(e){fail(errorMessage(e,'Не удалось изменить комментарий.'))}
   finally{sendLock.current=false;lock(false)}
 }
 async function subscribe(){
   const subscribed=!data?.subscriptions.includes(target)
   try{await apiRequest(path+'/subscription',{method:'PUT',body:{target,subscribed}});reload()}
   catch(e){fail(errorMessage(e,'Не удалось изменить подписку.'))}
 }
 function renderNote(item:Item,depth:number):React.ReactNode{
   const children=notes.filter(n=>n.parent_id===item.id)
   return <article key={item.id} className="discussion-note" style={{marginInlineStart:Math.min(depth,3)*12}}>
    <small>{names.get(item.author_id)??'Бывший участник'} · {new Date(item.created_at).toLocaleString('ru-RU')}{item.updated_at&&' · изменено'}</small>
    {editing===item.id?<><textarea aria-label="Изменить комментарий" maxLength={1200} value={editText} onChange={e=>setEditText(e.target.value)}/><button type="button" disabled={busy||!editText.trim()} onClick={()=>void saveEdit()}>Сохранить</button><button type="button" onClick={()=>setEditing(null)}>Отмена</button></>:<>
     <p>{item.mentions.map(id=>names.has(id)?'@'+names.get(id)+' ':'')}{item.text}</p>
     <button type="button" onClick={()=>{setParent(item.id);document.getElementById('discussion-composer')?.focus()}}>Ответить</button>
     {item.author_id===s.profile.id&&<button type="button" onClick={()=>{setEditing(item.id);setEditText(item.text)}}>Изменить</button>}
    </>}
    {children.map(child=>renderNote(child,depth+1))}
   </article>
 }
 const ids=new Set(notes.map(i=>i.id))
 return <details className="project-lab discussion" onToggle={e=>setOpened(e.currentTarget.open)}>
  <summary>Обсуждение {totalUnread>0&&'· непрочитано '+totalUnread} · {data?.online.length??'—'} в обзоре</summary>
  <p>{data?.online.map(id=>names.get(id)).filter(Boolean).join(', ')}</p>
  <label>Раздел или задача<select disabled={busy} value={target} onChange={e=>{choose(e.target.value);setParent(null)}}>{Object.entries(labels).map(([k,v])=><option key={k} value={k}>{v}{data?.unread[k]?' · '+data.unread[k]:''}</option>)}</select></label>
  <button type="button" aria-pressed={data?.subscriptions.includes(target)??false} onClick={()=>void subscribe()}>{data?.subscriptions.includes(target)?'Отписаться от раздела':'Подписаться на раздел'}</button>
  <form onSubmit={e=>{e.preventDefault();void submit()}}>
   <fieldset disabled={busy}>
    <details><summary>Упомянуть участников {mentions.length>0&&'· '+mentions.length}</summary>{s.members.filter(m=>m.user_id!==s.profile.id).map(m=><label className="discussion-mention" key={m.user_id}><input type="checkbox" checked={mentions.includes(m.user_id)} onChange={e=>setMentions(v=>e.target.checked?[...v,m.user_id]:v.filter(id=>id!==m.user_id))}/>@{m.name}</label>)}</details>
    {parent&&<p>Ответ на комментарий <button type="button" onClick={()=>setParent(null)}>Отменить ответ</button></p>}
    <textarea id="discussion-composer" aria-label="Комментарий" placeholder="Напишите команде…" maxLength={1200} required value={text} onChange={e=>edit(e.target.value)}/>
    <small>{stored?'Черновик сохраняется в этом браузере до публикации.':'Хранилище недоступно. Скопируйте текст перед закрытием страницы.'}</small><br/>
    <button disabled={!text.trim()}>Опубликовать</button>
   </fieldset>
  </form>
  {(issue||error)&&<p role="alert">{issue||error} <button type="button" onClick={reload}>Обновить</button></p>}
  {notes.filter(i=>!i.parent_id||!ids.has(i.parent_id)).map(i=>renderNote(i,0))}
 </details>
}
