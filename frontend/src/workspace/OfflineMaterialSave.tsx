import { useState, type FormEvent } from 'react'
import { Modal } from '../platform/Actions'
import type { MaterialOut } from '../api/types'
import { storeLocalDraft } from '../api/client'

export function OfflineMaterialSave({ material, close }: {material:MaterialOut;close:()=>void}) {
  const [password,setPassword] = useState('')
  const [confirm,setConfirm] = useState('')
  const [error,setError] = useState('')
  const [busy,setBusy] = useState(false)
  const [saved,setSaved] = useState(false)

  async function save(event:FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (busy) return
    if (password.length < 12) return setError('Пароль должен содержать не менее 12 символов.')
    if (password !== confirm) return setError('Пароли не совпадают.')
    setBusy(true);setError('')
    try {
      if (!('serviceWorker' in navigator) || !('caches' in window) || !crypto.subtle) throw new Error('В этом браузере автономное чтение недоступно.')
      const files = ['/offline.html','/offline-reader.css','/offline-reader.js','/offline-vault.js']
      const available = await Promise.all(files.map(file=>caches.match(file)))
      if (available.some(file=>!file)) throw new Error('Экран чтения ещё не готов. Обновите страницу и повторите попытку.')
      const path='/offline-vault.js'
      const vault: {seal:(value:unknown,password:string)=>Promise<unknown>;prefix:string} = await import(/* @vite-ignore */ path)
      const encrypted = await vault.seal({title:material.title,content:material.content},password)
      if (!storeLocalDraft(vault.prefix + crypto.randomUUID(),JSON.stringify(encrypted))) throw new Error('Не удалось сохранить копию. Проверьте доступность хранилища браузера.')
      setPassword('');setConfirm('');setSaved(true)
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Не удалось сохранить копию. Проверьте доступность хранилища браузера.')
    } finally {setBusy(false)}
  }
  return <Modal title="Копия для чтения без сети" close={close} busy={busy}>
    {saved ? <><p role="status">Зашифрованная копия сохранена в этом браузере.</p><a href="/offline.html">Открыть сохранённые материалы</a></> :
      <form onSubmit={event=>void save(event)}>
        <p>Будет сохранена текущая версия материала «{material.title}». Обновления с сервера не синхронизируются. При очистке данных браузера копия удалится. Забытый пароль восстановить нельзя.</p>
        <label>Пароль для этой копии<input type="password" autoComplete="new-password" minLength={12} required value={password} onChange={event=>setPassword(event.target.value)} /></label>
        <label>Повторите пароль<input type="password" autoComplete="new-password" minLength={12} required value={confirm} onChange={event=>setConfirm(event.target.value)} /></label>
        {error && <p role="alert">{error}</p>}
        <button type="submit" disabled={busy}>{busy?'Сохраняем…':'Зашифровать и сохранить'}</button>
      </form>}
  </Modal>
}
