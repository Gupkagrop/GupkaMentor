import { useEffect, useState } from 'react'
import { apiRequest } from '../api/client'
import { Modal, useAction } from './Actions'
import { useResource } from './useResource'

const sections = { overview:'Обзор',ikr:'ИКР',smarter:'Цели SMARTER',canvas:'Lean Canvas',backlog:'Бэклог',sprints:'Спринты' }
type Config = { active:boolean;token:string|null;sections:string[];expires_at:string|null }
type Operation = 'publish'|'rotate'|'revoke'

type PersonalGrant = {id:string;email:string;name:string;role:string;sections:string[];expires_at:string}
function PersonalAccess({url}:{url:string}) {
  const [email,setEmail] = useState('')
  const [role,setRole] = useState<'observer'|'customer'>('observer')
  const [days,setDays] = useState('30')
  const [selected,setSelected] = useState<string[]>(['overview'])
  const [grants,setGrants] = useState<PersonalGrant[]>([])
  const [error,setError] = useState('')
  const [busy,setBusy] = useState(false)
  const path=url.replace(/\/share$/, '/personal-shares')
  useEffect(()=>{const controller=new AbortController();void apiRequest<PersonalGrant[]>(path,{signal:controller.signal}).then(setGrants).catch(()=>{if(!controller.signal.aborted)setError('Не удалось загрузить список доступов')});return ()=>controller.abort()},[path])
  async function save() {
    setBusy(true);setError('')
    try {await apiRequest(path,{method:'POST',body:{email,role,sections:selected,days:Number(days)}});setGrants(await apiRequest<PersonalGrant[]>(path));setEmail('')}
    catch {setError('Не удалось предоставить доступ. Проверьте зарегистрированный адрес и срок.')}
    finally {setBusy(false)}
  }
  async function revoke(id:string) {
    setBusy(true);setError('')
    try {await apiRequest(path+'/'+encodeURIComponent(id),{method:'DELETE'});setGrants(await apiRequest<PersonalGrant[]>(path))}
    catch {setError('Не удалось отозвать доступ')}
    finally {setBusy(false)}
  }
  return <section><h3>Персональный доступ</h3><p>Аккаунт должен быть зарегистрирован. Пользователь увидит только выбранные разделы после входа.</p>
    {grants.map(grant=><p key={grant.id}>{grant.name} · {grant.email} · {grant.role==='customer'?'Заказчик':'Наблюдатель'} · до {new Date(grant.expires_at).toLocaleString('ru-RU')} <button disabled={busy} onClick={()=>void revoke(grant.id)}>Отозвать</button></p>)}
    <label>Почта аккаунта<input type="email" value={email} onChange={event=>setEmail(event.target.value)} /></label>
    <label>Роль<select value={role} onChange={event=>setRole(event.target.value as 'observer'|'customer')}><option value="observer">Наблюдатель</option><option value="customer">Заказчик</option></select></label>
    <label>Срок в днях<input type="number" min="1" max="365" value={days} onChange={event=>setDays(event.target.value)}/></label>
    <fieldset><legend>Разделы</legend>{Object.entries(sections).map(([id,label])=><label key={id}><input type="checkbox" checked={selected.includes(id)} onChange={event=>setSelected(event.target.checked?[...selected,id]:selected.filter(value=>value!==id))}/>{label}</label>)}</fieldset>
    <button disabled={busy||!email.trim()||!selected.length||!Number.isInteger(Number(days))||Number(days)<1||Number(days)>365} onClick={()=>void save()}>Предоставить доступ</button>{error && <p role="alert">{error}</p>}
  </section>
}

function Settings({config,url,close}:{config:Config;url:string;close:()=>void}) {
  const [selected,select] = useState(config.sections)
  const [current,set] = useState(config)
  const [days,choose] = useState(config.active && config.expires_at?'keep':config.active?'':'7')
  const [customDays,setCustomDays] = useState('')
  const [operation,ask] = useState<Operation|null>(null)
  const [notice,notify] = useState('')
  const action = useAction()
  const link = current.token ? location.origin+'/share/'+encodeURIComponent(current.token) : ''
  const duration = days === 'custom' ? Number(customDays) : Number(days)
  const invalidDuration = days === 'custom' && (!Number.isInteger(duration) || duration < 1 || duration > 365)
  function confirm() {
    void action.run(async()=>{
      if (operation==='revoke') {
        await apiRequest(url,{method:'DELETE'})
        set({...current,active:false,token:null,expires_at:null})
        notify('Доступ по ссылке закрыт.')
      } else {
        const next = await apiRequest<Config>(url,{method:'PUT',body:{
          sections:selected, ...(days==='keep'?{}:{expires_in_days:days?duration:null}), rotate:operation==='rotate'||!current.active,
        }})
        set({...next,token:next.token ?? current.token})
        notify('Настройки сохранены.')
      }
      ask(null)
    })
  }
  return <Modal title="Витрина проекта" close={close} busy={action.busy}>
    <p>Предоставьте наблюдателю или заказчику доступ к выбранным разделам в режиме чтения. Ссылка не добавляет получателя в команду. Её сможет открыть любой, у кого она есть.</p>
    <p>{current.active?'Открыта для всех по ссылке'+(current.expires_at?' до '+new Date(current.expires_at).toLocaleString('ru-RU'):' без ограничения срока'):'Витрина закрыта'}</p>
    {link ? <><label>Скопируйте ссылку до закрытия окна<input readOnly value={link} onFocus={e=>e.target.select()}/></label>
      <button onClick={()=>action.run(async()=>{ await navigator.clipboard.writeText(link);notify('Ссылка скопирована.') })}>Скопировать ссылку</button> <a href={link} target="_blank" rel="noopener noreferrer">Посмотреть как получатель ↗</a></>
      : current.active && <p>Ссылка показывается один раз. Если она потеряна, выпустите новую.</p>}
    <fieldset disabled={action.busy||Boolean(operation)}><legend>Публичные разделы</legend>
      {Object.entries(sections).map(([id,label])=><label key={id}><input type="checkbox" checked={selected.includes(id)}
        onChange={e=>select(e.target.checked?[...selected,id]:selected.filter(s=>s!==id))}/> {label}</label>)}
    </fieldset>
    <label>Срок после сохранения<select value={days} disabled={Boolean(operation)} onChange={e=>choose(e.target.value)}>
      <option value="keep" disabled>Сохранить текущий срок</option><option value="">Без ограничения</option><option value="7">7 дней</option><option value="30">30 дней</option><option value="90">90 дней</option><option value="365">1 год</option><option value="custom">Другой срок</option>
    </select></label>
    {days==='custom' && <label>Число дней от 1 до 365<input type="number" min="1" max="365" step="1" value={customDays} onChange={event=>setCustomDays(event.target.value)} aria-invalid={invalidDuration}/></label>}
    {operation ? <>
      <p>{operation==='revoke'?'Закрыть доступ по ссылке?':(operation==='rotate'?'Старая ссылка перестанет работать. ':'')+'Открыть название, описание и отмеченные разделы всем, у кого есть ссылка?'}</p>
      <footer><button disabled={action.busy} onClick={()=>ask(null)}>Отмена</button>
        <button className="ev-main" disabled={action.busy} onClick={confirm}>Подтвердить</button></footer>
    </> : <footer>
      {current.active && <><button onClick={()=>ask('revoke')}>Отозвать</button><button disabled={!selected.length||invalidDuration} onClick={()=>ask('rotate')}>Сменить ссылку</button></>}
      <button className="ev-main" disabled={!selected.length||invalidDuration} onClick={()=>ask('publish')}>{current.active?'Сохранить':'Создать ссылку'}</button>
    </footer>}
    <PersonalAccess url={url}/>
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
