import { useState } from 'react'
import { apiRequest } from '../api/client'
import { useResource } from './useResource'
import { Panel } from './AdminControls'
import { useAction } from './Actions'

type Config = { chat:boolean; mentor:boolean; personal:boolean; budget:number; input_rate:number; output_rate:number }
type Status = { config:Config; spent:number; incomplete:number }
const route = '/admin/policy'
const features = [['chat','Свободный чат'],['mentor','Наставник проекта'],['personal','Личные провайдеры']] as const
const rates = [['budget','Бюджет на сутки'],['input_rate','За миллион входных токенов'],['output_rate','За миллион выходных токенов']] as const

function Editor({status,reload}:{status: Status; reload:()=>void}) {
  const [values,set] = useState(status.config)
  const action = useAction()
  return <form onSubmit={event=>{
    event.preventDefault()
    void action.run(async()=>{
      await apiRequest(route,{method:'PUT',body:values})
      reload()
    })
  }}>
    <h3>Доступ к ИИ и расчётный бюджет</h3>
    <p>Оценка за сегодня · {status.spent.toLocaleString('ru-RU',{maximumFractionDigits:6})}. Неполные данные у {status.incomplete} запросов.</p>
    <p>Единые ставки для моделей сайта в одной валюте. После достижения порога новые запросы остановятся до полуночи UTC+5. Текущие запросы продолжатся. Значение 0 отключает ограничение.</p>
    <fieldset disabled={action.busy} className="ev-row">
      <legend>Разрешённые функции</legend>
      {features.map(([k,label])=><label key={k}><input type="checkbox" checked={values[k]}
        onChange={e=>set({...values,[k]:e.target.checked})}/> {label}</label>)}
    </fieldset>
    <div className="ev-row">{rates.map(([k,label])=><label key={k}>{label}<br/>
      <input type="number" step="any" required max={1e9} min={k!=='budget' && values.budget?0.000001:0} value={values[k]}
        onChange={e=>set({...values,[k]:Number(e.target.value)})}/></label>)}</div>
    {action.notice}
    <button disabled={action.busy || values===status.config}>Сохранить настройки ИИ</button>
  </form>
}

export function PlatformPolicy() {
  const data = useResource<Status>(route)
  return <Panel source={data}>{status=><Editor status={status} reload={data.reload}/>}</Panel>
}
