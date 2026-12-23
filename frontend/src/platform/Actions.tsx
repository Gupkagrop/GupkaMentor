import { useId, useLayoutEffect, useRef, useState, type ReactNode } from 'react'
import { errorMessage } from '../api/client'
import './actions.css'

export function Modal({ title,close,children,busy }: { title:string; close:()=>void; children:ReactNode; busy?:boolean }) {
  const ref = useRef<HTMLDialogElement>(null)
  const id = useId()
  useLayoutEffect(() => {
    const node = ref.current!
    node.showModal()
    return () => node.close()
  },[])
  return <dialog className="ev-modal" ref={ref} aria-labelledby={id} onCancel={e => { e.preventDefault(); if (!busy) close() }}>
    <header><h2 id={id}>{title}</h2><button aria-label="Закрыть" disabled={busy} onClick={close}>×</button></header>
    {children}
  </dialog>
}

export function useAction() {
  const lock = useRef(false)
  const [busy,setBusy] = useState(false)
  const [error,setError] = useState('')
  async function run(action:()=>Promise<void>) {
    if (lock.current) return
    lock.current = true
    setBusy(true)
    setError('')
    try { await action() }
    catch (e) { setError(errorMessage(e,'Не удалось выполнить действие. Повторите ещё раз.')) }
    finally { lock.current = false; setBusy(false) }
  }
  return { busy,run,error,notice:error ? <p className="field-error" role="alert">{error}</p> : null }
}
