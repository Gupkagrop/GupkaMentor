import './documentApprovals.css'
import { useEffect, useState } from 'react'
import { apiRequest, errorMessage } from '../api/client'
import type { ProjectMemberOut } from '../api/types'

type Module = 'ikr' | 'research_plan' | 'research_analysis' | 'smarter' | 'canvas' | 'story_map'
type SectionOwner = {module_type:Module;user_id:string}
type ApprovalEvent = {id:string;module_type:Module;version:number;action:string;actor_id:string|null;created_at:string;excerpt:string;comment:string}
type Approval = {module_type: Module; version: number; status: string; requested_by: string; reviewer_id: string; current: boolean}
const labels: Record<Module, string> = {ikr:'ИКР',research_plan:'План исследования',research_analysis:'Анализ исследования',smarter:'SMARTER',canvas:'Canvas',story_map:'Карта историй'}

export function DocumentApprovals({projectId,userId,members,versions}:{projectId:string;userId:string;members:ProjectMemberOut[];versions:Record<Module,number>}) {
  const [items,setItems] = useState<Approval[]>([])
  const [history,setHistory] = useState<ApprovalEvent[]>([])
  const [owners,setOwners] = useState<SectionOwner[]>([])
  const [module,setModule] = useState<Module>('ikr')
  const [reviewer,setReviewer] = useState('')
  const [excerpt,setExcerpt] = useState('')
  const [comment,setComment] = useState('')
  const [error,setError] = useState('')
  const [busy,setBusy] = useState(false)
  const base = `/projects/${encodeURIComponent(projectId)}/approvals`
  useEffect(()=>{
    const controller = new AbortController()
    void Promise.all([apiRequest<Approval[]>(base,{signal:controller.signal}),apiRequest<ApprovalEvent[]>(base+'/history',{signal:controller.signal}),apiRequest<SectionOwner[]>(base+'/owners',{signal:controller.signal})]).then(([approvals,events,sectionOwners])=>{setItems(approvals);setHistory(events);setOwners(sectionOwners)}).catch(reason=>{if(!controller.signal.aborted)setError(errorMessage(reason,'Не удалось загрузить согласования'))})
    return ()=>controller.abort()
  },[base])
  async function submit(action:'request'|'approved'|'draft', target:Module, version:number) {
    setBusy(true);setError('')
    try {
      const path = `${base}/${target}`
      await apiRequest<Approval>(action==='request'?path:path+'/decision',{method:action==='request'?'PUT':'POST',body:action==='request'?{reviewer_id:reviewer,expected_version:version}:{decision:action,expected_version:version}})
      const [approvals,events] = await Promise.all([apiRequest<Approval[]>(base),apiRequest<ApprovalEvent[]>(base+'/history')]);setItems(approvals);setHistory(events)
    } catch(reason) {setError(errorMessage(reason,'Не удалось выполнить действие'))} finally {setBusy(false)}
  }
  async function assignOwner(id:string) {
    setBusy(true);setError('')
    try {
      await apiRequest(`${base}/${module}/owner`,{method:'PUT',body:{user_id:id || null}})
      setOwners(await apiRequest<SectionOwner[]>(base+'/owners'))
    } catch(reason) {setError(errorMessage(reason,'Не удалось назначить ответственного'))} finally {setBusy(false)}
  }
  async function submitComment() {
    setBusy(true);setError('')
    try {
      await apiRequest(`${base}/${module}/comments`,{method:'POST',body:{expected_version:versions[module],excerpt,comment}})
      setHistory(await apiRequest<ApprovalEvent[]>(base+'/history'));setExcerpt('');setComment('')
    } catch(reason) {setError(errorMessage(reason,'Не удалось сохранить комментарий'))} finally {setBusy(false)}
  }
  return <section className="document-approvals" aria-label="Согласование документов">
    <h3>Согласование документов</h3>
    {items.map(item=><div key={item.module_type}>
      <p><strong>{labels[item.module_type]}</strong> · версия {item.version} · {item.current && item.version===versions[item.module_type] ? ({pending:'На согласовании',approved:'Утверждено',draft:'Требует доработки'}[item.status] ?? item.status) : 'Документ изменился, требуется новое согласование'}</p>
      {item.current && item.version===versions[item.module_type] && item.status==='pending' && item.reviewer_id===userId && <div><button disabled={busy} onClick={()=>void submit('approved',item.module_type,item.version)}>Утвердить</button> <button disabled={busy} onClick={()=>void submit('draft',item.module_type,item.version)}>Вернуть на доработку</button></div>}
    </div>)}
    <label>Документ <select value={module} onChange={event=>setModule(event.target.value as Module)}>{Object.entries(labels).map(([id,label])=><option key={id} value={id}>{label}</option>)}</select></label>{' '}
    <label>Ответственный за раздел <select value={owners.find(owner=>owner.module_type===module)?.user_id ?? ''} disabled={busy || members.find(member=>member.user_id===userId)?.role!=='owner'} onChange={event=>void assignOwner(event.target.value)}><option value="">Не назначен</option>{members.map(member=><option key={member.user_id} value={member.user_id}>{member.name}</option>)}</select></label>
    <label>Согласующий <select value={reviewer} onChange={event=>setReviewer(event.target.value)}><option value="">Выберите участника</option>{members.filter(member=>member.user_id!==userId).map(member=><option key={member.user_id} value={member.user_id}>{member.name}</option>)}</select></label>{' '}
    <button disabled={busy||!reviewer||!versions[module]} onClick={()=>void submit('request',module,versions[module])}>Запросить согласование</button>
    {!versions[module] && <p>Сначала сохраните документ.</p>}
    <details><summary>Комментировать фрагмент документа</summary><label>Скопируйте фрагмент сохранённой версии<textarea maxLength={500} value={excerpt} onChange={event=>setExcerpt(event.target.value)} /></label><label>Комментарий к фрагменту<textarea maxLength={1200} value={comment} onChange={event=>setComment(event.target.value)} /></label><button disabled={busy||!versions[module]||!excerpt.trim()||!comment.trim()} onClick={()=>void submitComment()}>Добавить комментарий</button></details>
    {history.length>0 && <details><summary>История согласований</summary>{history.map(event=><p key={event.id}>{new Date(event.created_at).toLocaleString('ru-RU')} · {labels[event.module_type]} · версия {event.version} · {({requested:'Запрошено',approved:'Утверждено',draft:'Возвращено'} as Record<string,string>)[event.action] ?? event.action} · {members.find(member=>member.user_id===event.actor_id)?.name ?? 'Бывший участник'}{event.excerpt && <><br/><q>{event.excerpt}</q><br/>{event.comment}</>}</p>)}</details>}
    {error && <p role="alert">{error}</p>}
  </section>
}
