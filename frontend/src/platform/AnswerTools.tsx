import { useState } from 'react'
import { ThumbsDown, ThumbsUp } from 'lucide-react'
import { apiRequest } from '../api/client'
import { memoryApi } from '../api/memory'
import type { ProjectOut } from '../api/types'
import { Modal, useAction } from './Actions'

type Rating = 'up'|'down'
const roles = [
  ['Продуктовый наставник','Помогай проверить гипотезу, задай один уточняющий вопрос и предложи следующий эксперимент.'],
  ['Исследователь','Разделяй наблюдения и интерпретации. Предлагай нейтральные вопросы для интервью.'],
  ['Аналитик','Уточняй исходные данные и метрики, показывай расчёты и ограничения.'],
  ['Критик','Ищи контрпримеры и риски, указывай, какие факты могли бы изменить вывод.'],
  ['Технический лидер','Разбирай зависимости, варианты реализации, риски и критерии приёмки.'],
]
export function RolePicker({pick}:{pick:(text:string)=>void}) {
  return <label className="ev-field">Роль ассистента
    <select value="" onChange={e=>pick(e.target.value)}>
      <option value="" disabled>Подставить инструкцию</option>
      {roles.map(([role,text])=><option key={role} value={text}>{role}</option>)}
    </select>
  </label>
}

export function AnswerTools({id,source,initial,projects,text}:{id:string;source:'chat'|'trainer';initial?:Rating|null;projects?:ProjectOut[];text:string}) {
  const [rating,set] = useState(initial)
  const [open,show] = useState(false)
  const [ratingOpen,showRating] = useState(false)
  const [reason,setReason] = useState('')
  const [comment,setComment] = useState('')
  const [target,pick] = useState('')
  const [content,edit] = useState(text)
  const [saved,note] = useState('')
  const action = useAction()
  function rate(value:Rating, details?: { reason: string; comment: string }) {
    void action.run(async()=>{
      if (rating===value) await apiRequest('/feedback/ai/'+source+'/'+encodeURIComponent(id),{method:'DELETE'})
      else await apiRequest('/feedback/ai',{method:'PUT',body:{source,message_id:id,rating:value,reason:details?.reason || null,comment:details?.comment.trim() || null}})
      set(rating===value?null:value)
      showRating(false)
    })
  }
  return <div className="ev-row ev-answer">
    {(['up','down'] as const).map(value=><button type="button" key={value} aria-pressed={value===rating}
      aria-label={value===rating?'Снять оценку':value==='up'?'Полезный ответ':'Неполезный ответ'}
      disabled={action.busy} onClick={()=>value==='down' && rating!=='down' ? showRating(true) : rate(value)}>{value==='up'?<ThumbsUp size={16}/>:<ThumbsDown size={16}/>}</button>)}
    {projects?.length ? <button type="button" onClick={()=>show(true)}>В память проекта</button> : null}
    {saved && <small role="status">{saved}</small>}
    {ratingOpen && <Modal title="Что не так с ответом?" close={()=>showRating(false)} busy={action.busy}>
      <p>Причина и комментарий необязательны. Они помогут улучшить наставника.</p>
      <label>Причина<select value={reason} onChange={event=>setReason(event.target.value)}>
        <option value="">Не указывать</option>
        <option value="inaccurate">Неточности или выдуманные факты</option>
        <option value="irrelevant">Ответ не по теме</option>
        <option value="incomplete">Недостаточно подробностей</option>
        <option value="unclear">Непонятное объяснение</option>
        <option value="other">Другая причина</option>
      </select></label>
      <label>Комментарий<textarea maxLength={1000} rows={3} value={comment} onChange={event=>setComment(event.target.value)}/></label>
      {action.notice}
      <footer><button type="button" disabled={action.busy} onClick={()=>rate('down',{reason,comment})}>Отправить оценку</button></footer>
    </Modal>}
    {open ? <Modal title="Сохранить ответ в памяти" close={()=>show(false)} busy={action.busy}>
      <p>Текст станет доступен команде выбранного проекта.</p>
      <label>Проект<select value={target} onChange={e=>pick(e.target.value)}>
        <option value="">Выберите проект</option>{projects?.map(p=><option value={p.id} key={p.id}>{p.title}</option>)}
      </select></label>
      <label>Текст · {content.length}/1000<textarea rows={6} value={content} onChange={e=>edit(e.target.value)}/></label>
      {action.notice}
      <footer><button type="button" disabled={action.busy||!projects?.some(p=>p.id===target)||content.trim().length<3||content.length>1000}
        onClick={()=>action.run(async()=>{
          await memoryApi.create(target,{kind:'summary',content:content.trim(),source_mode:'chat'})
          note('Ответ сохранён')
          show(false)
        })}>Сохранить</button></footer>
    </Modal> : action.notice}
  </div>
}
