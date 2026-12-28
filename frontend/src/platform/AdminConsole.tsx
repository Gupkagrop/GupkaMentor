import { useState } from 'react'
import { AdminMetrics, StorageSummary, type StorageHealth } from '../AdminMetrics'
import { apiRequest } from '../api/client'
import { SupportPageLayout,type HeaderAccountProps } from '../ui'
import { Modal,useAction } from './Actions'
import { PlatformPolicy } from './PlatformPolicy'
import { Accounts,Download,Panel,Table } from './AdminControls'
import { AdminLlmSettings } from './AdminLlmSettings'
import { Messages,Ratings } from './AdminMessages'
import { useResource } from './useResource'

type Triage = {new_feedback_reports:number;down_ai_ratings_7d:number;ai_errors_24h:number;stale_running_runs:number;users_at_quota_today:number;maintenance_mode:boolean}
type Product = {total_users:number;dau:number;wau:number;mau:number;daily_activity:{day:string;active_users:number}[]
  funnel:{label:string;users_count:number;conversion_from_prev_pct:number|null}[]
  retention:{period:string;cohort_size:number;retained_users:number;retention_pct:number}[]}
type Usage = {turns:number;model_requests:number;errors:number;prompt_tokens:number;completion_tokens:number}
type Ai = {errors_by_code:Record<string,number>;days:({day:string}&Record<string,string|number>)[]}
function usageRows(data:Ai) {
  return Object.entries(data).flatMap(([key,value])=>{
    if (!value || typeof value!=='object' || !('turns' in value)) return []
    const r = value as Usage
    const name = key==='billable'?'Сервер':key==='byok'?'Свой ключ':'Тестовый'
    return [[name,r.turns,r.model_requests,r.errors,r.prompt_tokens+' / '+r.completion_tokens]]
  })
}
type Runtime = {maintenance_mode:boolean;maintenance_message:string|null;registration_mode:string;daily_turn_limit_per_user:number;daily_turn_limit_global:number;has_global_limit_override:boolean;has_user_limit_override:boolean}
type Ops = {storage?:StorageHealth;runtime:Runtime;build_sha:string;db_size_bytes:number;sqlite_quick_check:string;fts_in_sync:boolean;running_agent_runs:number;running_chat_runs:number;stale_agent_runs:number;stale_chat_runs:number}
const tabs = ['Обзор','ИИ и квоты','Аккаунты и аудит','Объявления и обратная связь','Система','Провайдеры ИИ','Аналитика']

function Chart({title,points}:{title:string;points:[string,number][]}) {
  const max = Math.max(1,...points.map(([,n])=>n))
  return <figure className="ev-chart">
    <figcaption>{title}</figcaption>
    <div aria-hidden="true" style={points.length>90?{gap:0}:undefined}>{points.map(([date,n])=><i key={date} title={date+' · '+n} style={{height:Math.max(2,100*n/max)+'%',opacity:n?1:.18}}/>)}</div>
    <details><summary>Значения · {points.length}</summary><Table name={title} columns={['Дата','Количество']} rows={points}/></details>
  </figure>
}
function Stats({values}:{values:Record<string,number|string>}) {
  return <dl className="ev-stats">{Object.entries(values).map(([label,n])=><div key={label}><dt>{label}</dt><dd>{n}</dd></div>)}</dl>
}
function Period({value,set}:{value:string;set:(s:string)=>void}) {
  return <select aria-label="Период" value={value} onChange={e=>set(e.target.value)}>
    {[7,14,30,90].map(n=><option key={n} value={n}>{n} дней</option>)}</select>
}
const sectionLabels:Record<string,string>={ikr:'ИКР',research_plan:'План исследования',research_analysis:'Анализ исследования',smarter:'SMARTER',canvas:'Lean Canvas',story_map:'Карта историй'}
type Insights={first_document:number;creators:number;onboarded:number;stalled:Record<string,number>;ratings:Record<string,number[]>;registrations:number;idle_projects:number;sections:Record<string,number>;first_apply_minutes:number|null;drafts:number;applied:number;performance:{provider:string;model:string;channel:string;drafts:number;applied:number;count:number;success:number;timeouts:number;mean_ms:number;p95_ms:number;first_ms:number|null;input_tokens:number;output_tokens:number}[]}
function EvalReports(){
 const [rows,set]=useState<string[][]>([])
 const [error,fail]=useState('')
 async function load(files:FileList|null){
  try{
   const next:string[][]=[]
   for(const f of Array.from(files??[])){
    if(f.size>1000000)throw Error()
    const report:unknown=JSON.parse(await f.text())
    if(!report||typeof report!=='object'||!('results' in report)||!Array.isArray(report.results))throw Error()
    for(const entry of report.results){
     if(!entry||typeof entry.model!=='string'||typeof entry.case_id!=='string'||!['PASS','FAIL','INCOMPLETE'].includes(entry.status)||next.length>=1000)throw Error()
     next.push([entry.model,entry.case_id,entry.status,String(entry.latency_ms??'—')])
    }
   }
   set(next);fail('')
  }catch{set([]);fail('Проверьте формат отчётов run_evals и размер до 1 МБ.')}
 }
 return <details><summary>Сравнить контрольные сценарии</summary>
  <label>JSON из run_evals · обрабатывается в браузере <input type="file" accept=".json" multiple onChange={e=>void load(e.target.files)}/></label>
  {error&&<p role="alert">{error}</p>}
  {rows.length>0&&<Table name="Контрольные прогоны" columns={['Модель','Сценарий','Итог','мс']} rows={rows}/>}
 </details>
}
function Estimate({run}:{run:Insights['performance'][number]}){
 const [input,setInput]=useState('')
 const [output,setOutput]=useState('')
 return <details><summary>Оценить</summary>
  <label>Вход за 1 млн<input type="number" min="0" step="any" value={input} onChange={e=>setInput(e.target.value)}/></label>
  <label>Выход за 1 млн<input type="number" min="0" step="any" value={output} onChange={e=>setOutput(e.target.value)}/></label>
  {input&&output&&+input>=0&&+output>=0&&<output>≈ {((+input*run.input_tokens + +output*run.output_tokens)/1e6).toFixed(4)} в валюте тарифа</output>}
 </details>
}
function InsightsPanel({days}:{days:string}){
 const source=useResource<Insights>('/admin/insights?days='+days)
 return <Panel source={source}>{p=><>
  <h2>Активация и использование</h2>
  <Stats values={{'Регистрации':p.registrations,'Проекты без обновлений':p.idle_projects,'Черновики':p.drafts,'Из них применено':p.applied}}/>
  <Stats values={{'Создали свой проект':p.creators,'Завершили знакомство':p.onboarded,'Сохранили документ':p.first_document}}/>
  <p>Уникальные владельцы новых проектов за период без учебных примеров.</p>
  <Table name="Новые проекты без обновлений 7 дней" columns={['Этап','Проекты']} rows={Object.entries(p.stalled).map(([k,n])=>[sectionLabels[k]??k,n])}/>
  <Table name="Оценки ответов" columns={['Модель','Полезно','Всего']} rows={Object.entries(p.ratings).map(([m,[up,total]])=>[m,up,total])}/>
  <p>От регистрации до первого применения, медиана за период — {p.first_apply_minutes==null?'нет данных':p.first_apply_minutes+' мин'}.</p>
  <Table name="Обновлённые документы" columns={['Раздел','Проекты']} rows={Object.entries(p.sections).map(([k,n])=>[sectionLabels[k]??k,n])}/>
  <Table name="Модели сайта" columns={['Канал','Модель','Успешно','Применено черновиков','Таймауты','Среднее, мс','P95, мс','Первый фрагмент, медиана, мс','Вход / выход','Стоимость']} rows={p.performance.map(m=>[m.channel,m.provider+' · '+m.model,m.success+' / '+m.count,m.drafts?m.applied+' / '+m.drafts:'—',m.timeouts,m.mean_ms,m.p95_ms,m.first_ms??'—',m.input_tokens+' / '+m.output_tokens,<Estimate key={m.provider+m.model+m.channel} run={m}/>])}/>
  <EvalReports/>
 </>}</Panel>
}

function Overview({issues}:{issues:Triage}) {
  const [days,set] = useState('30')
  const product = useResource<Product>('/admin/analytics/product?days='+days)
  return <>
    <div className="ev-row"><h2>Активность пользователей</h2><Period value={days} set={set}/></div>
    <Panel source={product}>{p=><>
      <Stats values={{'Всего':p.total_users,'За день':p.dau,'За неделю':p.wau,'За месяц':p.mau}}/>
      <Chart title="Активные пользователи" points={p.daily_activity.map(d=>[d.day,d.active_users])}/>
      <h2>Требуют внимания</h2>
      <Stats values={{'Новые обращения':issues.new_feedback_reports,'Ошибки ИИ за сутки':issues.ai_errors_24h,'Негативные оценки за неделю':issues.down_ai_ratings_7d,'Достигли лимита':issues.users_at_quota_today,'Зависшие запуски':issues.stale_running_runs}}/>
      <Table name="Путь пользователя" columns={['Этап','Участники','Конверсия']} rows={p.funnel.map(r=>[r.label,r.users_count,r.conversion_from_prev_pct==null?'—':r.conversion_from_prev_pct+'%'])}/>
      <Table name="Возвращаемость" columns={['Период','Когорта','Вернулись','Доля']} rows={p.retention.map(r=>[r.period,r.cohort_size,r.retained_users,r.cohort_size?r.retention_pct+'%':'—'])}/>
    </>}</Panel>
  </>
}

function RuntimeEditor({runtime,quota,close,refresh}:{runtime:Runtime;quota:boolean;close:()=>void;refresh:()=>void}) {
  const [user,setUser] = useState(runtime.has_user_limit_override?String(runtime.daily_turn_limit_per_user):'')
  const [global,setGlobal] = useState(runtime.has_global_limit_override?String(runtime.daily_turn_limit_global):'')
  const [maintenance,toggle] = useState(runtime.maintenance_mode)
  const [message,set] = useState(runtime.maintenance_message??'')
  const [registration,pick] = useState(runtime.registration_mode)
  const [clean,reap] = useState(false)
  const [reason,write] = useState('')
  const [confirm,ask] = useState(false)
  const action = useAction()
  function submit() {
    void action.run(async()=>{
      const values = quota ? {daily_turn_limit_per_user:user?Number(user):null,daily_turn_limit_global:global?Number(global):null}
        : {registration_mode:registration,maintenance_mode:maintenance,maintenance_message:message||null,reap_stale_runs_now:clean}
      await apiRequest('/admin/ops',{method:'PATCH',body:{...values,reason:reason.trim()}})
      close()
      refresh()
    })
  }
  return <Modal title={quota?'Суточные лимиты ИИ':'Настройки системы'} close={close} busy={action.busy}>
    <fieldset disabled={confirm}>
      {quota ? <>
        <p>Пустое поле возвращает настройку окружения.</p>
        <label>На пользователя<input type="number" min="1" max="100000" value={user} onChange={e=>setUser(e.target.value)}/></label>
        <label>На платформу<input type="number" min="1" max="1000000" value={global} onChange={e=>setGlobal(e.target.value)}/></label>
      </> : <>
        <label>Регистрация<select value={registration} onChange={e=>pick(e.target.value)}>
          <option value="env">Из окружения</option><option value="open">Открыта</option><option value="invite_only">По приглашению</option><option value="closed">Закрыта</option>
        </select></label>
        <label><input type="checkbox" checked={maintenance} onChange={e=>toggle(e.target.checked)}/> Режим обслуживания</label>
        <label>Сообщение<textarea maxLength={300} value={message} onChange={e=>set(e.target.value)}/></label>
        <label><input type="checkbox" checked={clean} onChange={e=>reap(e.target.checked)}/> Завершить зависшие запуски</label>
      </>}
      <label>Причина<textarea value={reason} maxLength={300} onChange={e=>write(e.target.value)}/></label>
    </fieldset>
    {action.notice}
    {confirm && <p>Изменения затронут всю платформу.{!quota&&maintenance?' Пользователи временно не смогут сохранять изменения.':''}</p>}
    <footer>{confirm && <button disabled={action.busy} onClick={()=>ask(false)}>Назад</button>}
      <button disabled={reason.trim().length<3||action.busy} onClick={()=>confirm?submit():ask(true)}>{confirm?'Подтвердить':'Проверить изменения'}</button></footer>
  </Modal>
}

function Resources({history = []}: StorageHealth) {
  if (!history.length) return <p>Ожидаем первый замер ресурсов сервера.</p>
  const metrics = [['Доступно RAM, МиБ', 1, 1048576], ['Нагрузка за минуту', 2, 1], ['Свободно на диске, ГиБ', 3, 1073741824]] as const
  return <details><summary>История ресурсов · до 7 дней, каждые 15 минут</summary>
    {metrics.map(([title,index,scale])=><Chart key={title} title={title} points={history.map(row=>[
      new Date(row[0]*1000).toLocaleString('ru-RU'),Number((row[index]/scale).toFixed(2))
    ])}/>)}
  </details>
}

function Operations({quota=false,changed}:{quota?:boolean;changed:()=>void}) {
  const data = useResource<Ops>('/admin/ops')
  const [open,show] = useState(false)
  return <Panel source={data}>{ops=><>
    <div className="ev-row"><h2>{quota?'Лимиты в сутки':'Состояние системы'}</h2><button onClick={()=>show(true)}>{quota?'Изменить лимиты':'Настройки системы'}</button></div>
    {!quota && ops.storage && <><StorageSummary storage={ops.storage}/><Resources {...ops.storage}/></>}
    {quota ? <Stats values={{'На пользователя':ops.runtime.daily_turn_limit_per_user,'На платформу':ops.runtime.daily_turn_limit_global}}/> :
      <Table name="Диагностика" columns={['Показатель','Значение']} rows={[
        ['Сборка',ops.build_sha],['База данных',(ops.db_size_bytes/1048576).toFixed(2)+' МБ'],['Проверка SQLite',ops.sqlite_quick_check],
        ['Поисковый индекс',ops.fts_in_sync?'Синхронизирован':'Есть расхождения'],['Запуски ИИ',ops.running_agent_runs+ops.running_chat_runs],
        ['Зависшие',ops.stale_agent_runs+ops.stale_chat_runs],['Регистрация',ops.runtime.registration_mode],['Обслуживание',ops.runtime.maintenance_mode?'Включено':'Выключено'],
      ]}/>}
    {open && <RuntimeEditor runtime={ops.runtime} quota={quota} close={()=>show(false)} refresh={()=>{data.reload();changed()}}/>}
  </>}</Panel>
}

function Models() {
  const [days,set] = useState('14')
  const ai = useResource<Ai>('/admin/analytics/ai?days='+days)
  return <>
    <div className="ev-row"><h2>Использование ИИ</h2><Period value={days} set={set}/><Download dataset="ai_runs"/></div>
    <Panel source={ai}>{a=><>
      <Chart title="Обращения к ИИ" points={a.days.map(d=>[d.day,Object.entries(d).reduce((total,[key,n])=>key.endsWith('_turns') ? total+Number(n) : total,0)])}/>
      <Chart title="Среднее время ответа, мс" points={a.days.map(d=>[d.day,Number(d.avg_duration_ms??0)])}/>
      <Chart title="Токены на входе" points={a.days.map(d=>[d.day,Number(d.prompt_tokens??0)])}/>
      <Chart title="Токены на выходе" points={a.days.map(d=>[d.day,Number(d.completion_tokens??0)])}/>
      <Table name="Режимы" columns={['Источник','Обращения','Запросы','Ошибки','Вход / выход']} rows={usageRows(a)}/>
      {Object.keys(a.errors_by_code).length>0 && <Stats values={a.errors_by_code}/>}
    </>}</Panel>
    <PlatformPolicy/>
    <Ratings/>
  </>
}

export function AdminConsole({header,legacy}:{header:HeaderAccountProps;legacy:React.ReactNode}) {
  const [tab,pick] = useState(0)
  const [period,choosePeriod] = useState('30')
  const info = useResource<Triage>('/admin/triage')
  if (info.status===404) return legacy
  return <SupportPageLayout {...header}>
    <article className="ev-console">
      <h1>Администрирование</h1>
      <div className="ev-row ev-summary" role="group" aria-label="Разделы администрирования">
        {tabs.map((name,i)=><button key={name} aria-pressed={tab===i} onClick={()=>pick(i)}>{name}</button>)}
      </div>
      <Panel source={info}>{issues=><>
        {issues.maintenance_mode && <p className="ev-banner">Идёт техническое обслуживание</p>}
        {tab===0 && <Overview issues={issues}/>}
        {tab===1 && <><Operations quota changed={info.reload}/><Models/></>}
        {tab===2 && <Accounts/>}
        {tab===3 && <Messages/>}
        {tab===4 && <Operations changed={info.reload}/>}
        {tab===5 && <><AdminLlmSettings/><AdminMetrics/></>}
        {tab===6 && <><div className="ev-row"><h2>Аналитика</h2><Period value={period} set={choosePeriod}/></div><InsightsPanel days={period}/></>}
      </>}</Panel>
    </article>
  </SupportPageLayout>
}
