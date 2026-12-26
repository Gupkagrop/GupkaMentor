import type { WorkspaceState } from './WorkspaceContext'
import type { StageId } from './panels'

type Check={stage:StageId; message:string}
export function checkProject(s:WorkspaceState,previous?:unknown):Check[]{
 const checks:Check[]=[]
 const plan=s.researchEditor.value
 const criteria=s.smarterEditor.value.criteria
 const stories=s.storyMapEditor.value.roles.flatMap(r=>r.goals.flatMap(g=>g.tasks))
 const unclear=stories.filter(t=>!t.expected_result?.trim())
 if(unclear.length)checks.push({stage:'stories',message:'Нет ожидаемого результата у историй: '+unclear.map(t=>t.title).join(', ')})
 const unverified=plan.hypotheses.filter(h=>h.text.trim() && (!h.status||h.status==='unverified'))
 if(unverified.length)checks.push({stage:'research',message:'Непроверенные гипотезы: '+unverified.length})
 if(criteria.specific && !/\d/.test(criteria.measurable))checks.push({stage:'smarter',message:'Уточните числовой критерий достижения цели.'})
 if(criteria.specific && !s.analysisEditor.value.findings.length)checks.push({stage:'research',message:'Для цели пока нет выводов исследования.'})
 for(const sp of s.sprints)if(!sp.completed_at && sp.capacity_summary.over_capacity)checks.push({stage:'sprints',message:'Превышена ёмкость спринта «'+sp.title+'».'})
 if(typeof previous==='string' && previous.trim().length>2 && typeof plan.audience==='string' && !plan.audience.toLowerCase().includes(previous.toLowerCase())){
   const stale=(x:unknown)=>JSON.stringify(x).toLowerCase().includes(previous.toLowerCase())
   if(stale(criteria))checks.push({stage:'smarter',message:'В цели осталась прежняя аудитория «'+previous+'».'})
   const old=stories.filter(stale)
   if(old.length)checks.push({stage:'stories',message:'Прежняя аудитория «'+previous+'» в историях: '+old.map(t=>t.title).join(', ')})
 }
 return checks
}
