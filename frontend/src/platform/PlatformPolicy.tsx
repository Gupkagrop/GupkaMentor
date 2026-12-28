import { useState } from 'react'
import { apiRequest } from '../api/client'
import { useResource } from './useResource'
import { Panel } from './AdminControls'
import { useAction } from './Actions'

type Rate = {model:string;input_rate:number;output_rate:number}
type Group = {name:string;users:string[];limit:number}
type Config = { rates:Rate[];groups:Group[];reserve_input:number;reserve_output:number; chat:boolean; mentor:boolean; personal:boolean; budget:number; input_rate:number; output_rate:number }
type Status = { reserved:number; config:Config; spent:number; incomplete:number }
const route = '/admin/policy'
const features = [['chat','Свободный чат'],['mentor','Наставник проекта'],['personal','Личные провайдеры']] as const
const rates = [['budget','Бюджет на сутки'],['input_rate','За миллион входных токенов'],['output_rate','За миллион выходных токенов']] as const

function Editor({status,reload}:{status: Status; reload:()=>void}) {
  const [values,set] = useState(status.config)
  const action = useAction()
  return <form className="gm-policy" onSubmit={event=>{
    event.preventDefault()
    void action.run(async()=>{
      await apiRequest(route,{method:'PUT',body:values})
      reload()
    })
  }}>
    <h3>Доступ к ИИ и расчётный бюджет</h3>
    <p>Оценка за сегодня · {status.spent.toLocaleString('ru-RU',{maximumFractionDigits:6})}. Неполные данные у {status.incomplete} запросов.</p>
    <p>Базовые ставки в одной валюте. Для активных запросов резервируем стоимость по наиболее дорогому тарифу. По завершении пересчитываем по доступным данным. Это оценка, а не счёт провайдера. После достижения порога новые запросы остановятся до полуночи UTC+5. Текущие запросы продолжатся. Значение 0 отключает ограничение.</p>
    <fieldset disabled={action.busy} className="ev-row">
      <legend>Разрешённые функции</legend>
      {features.map(([k,label])=><label key={k}><input type="checkbox" checked={values[k]}
        onChange={e=>set({...values,[k]:e.target.checked})}/> {label}</label>)}
    </fieldset>
    <div className="ev-row">{rates.map(([k,label])=><label key={k}>{label}<br/>
      <input type="number" step="any" required max={1e9} min={k!=='budget' && values.budget?0.000001:0} value={values[k]}
        onChange={e=>set({...values,[k]:Number(e.target.value)})}/></label>)}</div>
    <p>Резерв активных запросов · {status.reserved.toLocaleString('ru-RU',{maximumFractionDigits:6})}</p>
    <fieldset disabled={action.busy} className="ev-row">
      <legend>Оценка токенов на один запрос</legend>
      {(['reserve_input','reserve_output'] as const).map(k=><label key={k}>{k==='reserve_input'?'Вход':'Выход'}
        <input type="number" required min={1} max={k==='reserve_input'?2000000:200000} value={values[k]} onChange={e=>set({...values,[k]:Number(e.target.value)})}/></label>)}
    </fieldset>
    <details><summary>Тарифы моделей · {values.rates.length}</summary>
      <p>Точный идентификатор из статистики. Укажите цену за миллион токенов. Изменения пересчитают текущие сутки.</p>
      {values.rates.map((item,i)=><fieldset key={i} className="ev-row" disabled={action.busy}>
        <legend>Тариф {i+1}</legend>
        {(['model','input_rate','output_rate'] as const).map(k=><label key={k}>{{model:'Модель',input_rate:'Вход',output_rate:'Выход'}[k]}
          <input type={k==='model'?'text':'number'} required min={0} step="any" maxLength={128} value={item[k]} onChange={e=>set({...values,rates:values.rates.map((r,j)=>i===j?{...r,[k]:k==='model'?e.target.value:Number(e.target.value)}:r)})}/></label>)}
        <button type="button" onClick={()=>set({...values,rates:values.rates.filter((_,j)=>i!==j)})}>Убрать тариф</button>
      </fieldset>)}
      <button type="button" disabled={action.busy} onClick={()=>set({...values,rates:[...values.rates,{model:'',input_rate:0,output_rate:0}]})}>Добавить тариф</button>
    </details>
    <details><summary>Группы пользователей · {values.groups.length}</summary>
      <p>Квота действует на каждого участника. Личная настройка важнее групповой. Общий предел сайта сохраняется.</p>
      {values.groups.map((group,i)=>{
        const change=(patch:Partial<Group>)=>set({...values,groups:values.groups.map((g,j)=>i===j?{...g,...patch}:g)})
        return <fieldset key={i} className="ev-row" disabled={action.busy}><legend>Группа {i+1}</legend>
          <label>Название<input required maxLength={60} value={group.name} onChange={e=>change({name:e.target.value})}/></label>
          <label>Запросов в сутки<input required type="number" min={1} max={10000} value={group.limit} onChange={e=>change({limit:Number(e.target.value)})}/></label>
          <label>ID пользователей по одному на строку<textarea required rows={3} value={group.users.join('\n')} onChange={e=>change({users:e.target.value.split('\n')})} onBlur={()=>change({users:group.users.map(id=>id.trim()).filter(Boolean)})}/></label>
          <button type="button" onClick={()=>set({...values,groups:values.groups.filter((_,j)=>i!==j)})}>Убрать группу</button>
        </fieldset>})}
      <button type="button" disabled={action.busy} onClick={()=>set({...values,groups:[...values.groups,{name:'',users:[],limit:50}]})}>Создать группу</button>
    </details>
    {action.notice}
    <button disabled={action.busy || values===status.config}>Сохранить настройки ИИ</button>
  </form>
}

export function PlatformPolicy() {
  const data = useResource<Status>(route)
  return <Panel source={data}>{status=><Editor status={status} reload={data.reload}/>}</Panel>
}
