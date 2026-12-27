import { useState } from 'react'
import { useWorkspaceContext } from './WorkspaceContext'
import { checkProject } from './projectChecks'
import type { StageId } from './panels'
import type { TrainerMode } from '../api/types'

const areas = [
  ['ikr','ИКР','ikr'],['research','Исследование','research_plan'],['smarter','Цели','smarter'],
  ['stories','Истории','story_map'],['canvas','Canvas','canvas'],['sprints','Спринты','sprint'],
] as const

export function ProjectReview() {
  const {state:s, actions:a} = useWorkspaceContext()
  const [focus,choose] = useState<StageId>('research')
  const [note,setNote] = useState('')
  const section = areas.find(row=>row[0]===focus)!
  const start = (mode:TrainerMode, content:string) => {
    a.dispatchLayout({type:'open-trainer-beside',stage:focus})
    if (s.isTablet) a.setTabletTrainerOpen(true)
    void a.send(content,undefined,[],false,{mode,activeField:null,style:mode==='general'?'consultant':'autonomous',preserveComposer:true})
  }
  function review() {
    const issues = checkProject(s).map(issue=>issue.message.slice(0,200)).slice(0,8)
    start('general',[
      'Проанализируй проект по сохранённым данным. Сопоставь аудиторию, цели, выводы исследований и истории.',
      'Укажи до пяти противоречий. Для каждого назови раздел, поле, подтверждение и точечную правку. Отделяй предположения от фактов. Отметь, каких данных не хватает.',
      'Начни с раздела «'+section[1]+'».',
      ...(issues.length ? ['Локальные проверки для перепроверки',...issues] : []),
    ].join('\n'))
  }
  return <details className="project-lab">
    <summary>Анализ с наставником</summary>
    <p>Наставник получит выдержки из сохранённых разделов и результаты проверок. Ответ появится в чате. Один запуск расходует одно обращение.</p>
    <label>На чём сосредоточиться
      <select value={focus} onChange={event=>choose(event.target.value as StageId)}>
        {areas.map(([id,label])=><option key={id} value={id}>{label}</option>)}
      </select>
    </label>
    <button disabled={!!s.pendingDialog} onClick={review}>Проанализировать проект</button>{' '}
    <button onClick={()=>a.openTool(focus)}>К источнику ↗</button>
    <label>Какое замечание исправить
      <textarea maxLength={1500} value={note} onChange={e=>setNote(e.target.value)} placeholder="Вставьте замечание или опишите правку"/>
    </label>
    <button disabled={!!s.pendingDialog || !note.trim()} onClick={()=>start(section[2],
      'Подготовь точечный черновик для раздела «'+section[1]+'». Сохрани остальные данные. Замечание: '+note.trim())}>Предложить черновик</button>
  </details>
}
