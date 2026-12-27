import { useState } from 'react'
import { apiRequest } from '../api/client'
import { Modal, useAction } from './Actions'
import { useResource } from './useResource'

const sections = { overview:'Обзор',ikr:'ИКР',smarter:'Цели SMARTER',canvas:'Lean Canvas',backlog:'Бэклог',sprints:'Спринты' }
type Config = { active:boolean;token:string|null;sections:string[];expires_at:string|null }
type Operation = 'publish'|'rotate'|'revoke'

function Settings({config,url,close}:{config:Config;url:string;close:()=>void}) {
  const [selected,select] = useState(config.sections)
  const [current,set] = useState(config)
  const [days,choose] = useState(config.expires_at?'7':'')
  const [operation,ask] = useState<Operation|null>(null)
  const [notice,notify] = useState('')
  const action = useAction()
  const link = current.token ? location.origin+'/share/'+encodeURIComponent(current.token) : ''
  function confirm() {
    void action.run(async()=>{
      if (operation==='revoke') {
        await apiRequest(url,{method:'DELETE'})
        set({...current,active:false,token:null,expires_at:null})
        notify('Доступ по ссылке закрыт.')
      } else {
        const next = await apiRequest<Config>(url,{method:'PUT',body:{
          sections:selected, expires_in_days:days?Number(days):null, rotate:operation==='rotate'||!current.active,
        }})
        set({...next,token:next.token ?? current.token})
        notify('Настройки сохранены.')
      }
      ask(null)
    })
  }
  return <Modal title="Витрина проекта" close={close} busy={action.busy}>
    <p>Покажите заказчику или преподавателю выбранные разделы в режиме чтения. Получатель сможет открыть их без входа.</p>
    <p>{current.active?'Открыта для всех по ссылке'+(current.expires_at?' до '+new Date(current.expires_at).toLocaleString('ru-RU'):' без ограничения срока'):'Витрина закрыта'}</p>
    {link ? <><label>Скопируйте ссылку до закрытия окна<input readOnly value={link} onFocus={e=>e.target.select()}/></label>
      <button onClick={()=>action.run(async()=>{ await navigator.clipboard.writeText(link);notify('Ссылка скопирована.') })}>Скопировать ссылку</button> <a href={link} target="_blank" rel="noopener noreferrer">Посмотреть как получатель ↗</a></>
      : current.active && <p>Ссылка показывается один раз. Если она потеряна, выпустите новую.</p>}
    <fieldset disabled={action.busy||Boolean(operation)}><legend>Публичные разделы</legend>
      {Object.entries(sections).map(([id,label])=><label key={id}><input type="checkbox" checked={selected.includes(id)}
        onChange={e=>select(e.target.checked?[...selected,id]:selected.filter(s=>s!==id))}/> {label}</label>)}
    </fieldset>
    <label>Срок после сохранения<select value={days} disabled={Boolean(operation)} onChange={e=>choose(e.target.value)}>
      <option value="">Без ограничения</option><option value="7">7 дней</option><option value="30">30 дней</option>
    </select></label>
    {operation ? <>
      <p>{operation==='revoke'?'Закрыть доступ по ссылке?':(operation==='rotate'?'Старая ссылка перестанет работать. ':'')+'Открыть название, описание и отмеченные разделы всем, у кого есть ссылка?'}</p>
      <footer><button disabled={action.busy} onClick={()=>ask(null)}>Отмена</button>
        <button className="ev-main" disabled={action.busy} onClick={confirm}>Подтвердить</button></footer>
    </> : <footer>
      {current.active && <><button onClick={()=>ask('revoke')}>Отозвать</button><button disabled={!selected.length} onClick={()=>ask('rotate')}>Сменить ссылку</button></>}
      <button className="ev-main" disabled={!selected.length} onClick={()=>ask('publish')}>{current.active?'Сохранить':'Создать ссылку'}</button>
    </footer>}
    {action.notice}<p role="status">{notice}</p>
  </Modal>
}

export function ShareSettings({path}:{path:string}) {
  const [open,show] = useState(false)
  const url = path+'/share'
  const {data,error,loading} = useResource<Config>(open?url:null)
  return <>
    <button disabled={loading} onClick={()=>show(true)}>Витрина проекта</button>
    {open && data && <Settings config={data} url={url} close={()=>show(false)}/>}
    {open && error && <Modal title="Витрина недоступна" close={()=>show(false)}><p role="alert">{error}</p></Modal>}
  </>
}
