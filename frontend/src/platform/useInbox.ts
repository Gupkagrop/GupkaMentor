import { useCallback, useEffect, useRef, useState } from 'react'
import { apiRequest } from '../api/client'
import type { Route } from '../router'
import './community.css'

type Banner = { id:string;title:string;text:string }
export function useInbox(route:Route) {
  const [unread,set] = useState(0)
  const [dismissed,hide] = useState('')
  const [banner,show] = useState<Banner|null>(null)
  const [warning,warn] = useState('')
  const last = useRef(0)
  const pending = useRef<AbortController|null>(null)
  const active = !['home','legal','invite','share','login','register','help','unknown'].includes(route.name)
  const refresh = useCallback(()=>{
    if (!active || document.hidden || Date.now()-last.current<30000) return
    last.current=Date.now()
    const request = new AbortController()
    pending.current?.abort()
    pending.current=request
    const {signal} = request
    void apiRequest<{total_unread:number}>('/notifications/unread-count',{signal}).then(v=>{
      if (!signal.aborted) set(v.total_unread)
    }).catch(()=>undefined)
    void apiRequest<Banner|null>('/notifications/banner',{signal}).then(v=>{
      if (!signal.aborted) show(v)
    }).catch(()=>undefined)
  },[active])
  useEffect(()=>{ refresh() },[route,refresh])
  useEffect(()=>{
    function handle(e:Event) { warn((e as CustomEvent<string>).detail) }
    window.addEventListener('gm-service-warning',handle)
    window.addEventListener('focus',refresh)
    document.addEventListener('visibilitychange',refresh)
    return ()=>{
      last.current=0
      pending.current?.abort()
      window.removeEventListener('gm-service-warning',handle)
      window.removeEventListener('focus',refresh)
      document.removeEventListener('visibilitychange',refresh)
    }
  },[refresh])
  return {unread, read:(all=false)=>{ pending.current?.abort(); set(n=>all?0:Math.max(0,n-1)) },
    message:active ? warning || (banner && dismissed!==banner.id?banner.title+' · '+banner.text:'') : '',
    dismiss:()=>{if(warning)warn('');else if(banner)hide(banner.id)}}
}
