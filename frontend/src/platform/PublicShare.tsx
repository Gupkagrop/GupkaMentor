import { useEffect } from 'react'
import { applyDocumentSeo,resolveRouteSeo } from '../seo'
import { ThemeToggleButton } from '../ui'
import { useResource } from './useResource'
import './community.css'

type Snapshot = {
  title:string;description:string;sections:string[]
  overview?:{phases:{title:string;done:number;total:number}[]}
  artifacts:Record<string,unknown>
  backlog?:{title:string;status:string;acceptance_criteria:string[]}[]
  sprints?:{title:string;goal:string;items_done:number;items_total:number}[]
}
const labels:Record<string,string> = { ikr:'ИКР',smarter:'Цели SMARTER',canvas:'Lean Canvas',todo:'К выполнению',in_progress:'В работе',done:'Готово',
  level_1_self_service:'Самообслуживание',level_2_no_system:'Без системы',level_3_no_need:'Без потребности',funnel_levels:'Уровни воронки',order:'Порядок',
  specific:'Конкретность',measurable:'Измеримость',achievable:'Достижимость',relevant:'Актуальность',time_bound:'Срок',evaluate:'Оценка',reevaluate:'Пересмотр',final_statement:'Итоговая цель',uvp:'Ценностное предложение',
  problem:'Проблема',solution:'Решение',channels:'Каналы',key_metrics:'Метрики',customer_segments:'Сегменты',unique_value_proposition:'Ценность',unfair_advantage:'Преимущество',cost_structure:'Расходы',revenue_streams:'Доходы',goal:'Цель',title:'Название',text:'Текст',ideal_result:'Идеальный результат',description:'Описание' }

function Content({value}:{value:unknown}) {
  if (value==null || value==='' || (Array.isArray(value) && !value.length)) return <>Пока не заполнено</>
  if (Array.isArray(value)) return <ul>{value.map((v,i)=><li key={i}><Content value={v}/></li>)}</ul>
  if (!value || typeof value!=='object') return <>{String(value??'')}</>
  if ('text' in value && typeof value.text==='string') return <>{value.text}</>
  return <dl>{Object.entries(value).map(([key,v])=><div key={key}>
    <dt>{labels[key]??key.replaceAll('_',' ')}</dt><dd><Content value={v}/></dd>
  </div>)}</dl>
}
export default function PublicShare({token,sharedId}:{token:string;sharedId?:string}) {
  useEffect(()=>{if(!sharedId) return applyDocumentSeo(resolveRouteSeo({name:'share',token}))},[token,sharedId])
  const path = sharedId ? '/shared-with-me/'+encodeURIComponent(sharedId) : token?'/public/share/'+encodeURIComponent(token):null
  const {data,loading,error,reload} = useResource<Snapshot>(path,Boolean(sharedId))
  const Container=sharedId?'section':'main'
  return <Container className="ev-public">
    {!sharedId&&<header><span>GupkaMentor</span><ThemeToggleButton/></header>}
    {loading ? <p role="status">Загружаем витрину…</p> : !data ? <>
      <h1>Витрина недоступна</h1><p>Проверьте ссылку или попросите владельца прислать новую.</p>
      {error && <button className="ev-button" onClick={reload}>Повторить</button>}
    </> : <>
      <small>Витрина проекта · Только чтение</small><h1>{data.title}</h1><p>{data.description}</p>
      {data.overview && <section><h2>Прогресс</h2>{data.overview.phases.map(p=>
        <div className="ev-row" key={p.title}><strong>{p.title}</strong><progress aria-label={p.title} value={p.done} max={p.total||1}/>{p.done} из {p.total}</div>)}</section>}
      {Object.entries(data.artifacts).map(([name,value])=><section key={name}><h2>{labels[name]??name}</h2><Content value={value}/></section>)}
      {data.backlog && <section><h2>Бэклог</h2>{data.backlog.map((t,i)=><article key={i}><small>{labels[t.status]??t.status}</small>
        <h3>{t.title}</h3><Content value={t.acceptance_criteria}/></article>)}</section>}
      {data.sprints && <section><h2>Спринты</h2>{data.sprints.map((s,i)=><article key={i}><h3>{s.title}</h3>{s.goal} · {s.items_done} из {s.items_total}</article>)}</section>}
    </>}
  </Container>
}
