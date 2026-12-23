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
  const [maintenance,service] = useState('')
  const reads = useRef(0)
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
    const snapshot = reads.current
    void apiRequest<{total_unread:number;maintenance_mode:boolean;maintenance_message:string|null}>('/notifications/unread-count',{signal}).then(v=>{
      if (signal.aborted) return
      if (snapshot === reads.current) set(v.total_unread)
      service(v.maintenance_mode ? v.maintenance_message || 'Идёт техническое обслуживание' : '')
    }).catch(()=>undefined)
    void apiRequest<Banner|null>('/notifications/banner',{signal}).then(v=>{
      if (!signal.aborted) show(v)
    }).catch(()=>undefined)
  },[active])
  useEffect(()=>{
    const timer=setTimeout(refresh,0)
    return ()=>clearTimeout(timer)
  },[route,refresh])
  useEffect(()=>{
    if (!active) return
    const timer=window.setInterval(refresh, 31000)
    function handle(e:Event) {
      const {code,message}=(e as CustomEvent<{code:string;message:string}>).detail
      if (code==='MAINTENANCE_MODE') service(message)
      else warn(message)
    }
    window.addEventListener('gm-service-warning',handle)
    window.addEventListener('focus',refresh)
    document.addEventListener('visibilitychange',refresh)
    return ()=>{
      window.clearInterval(timer)
      last.current=0
      pending.current?.abort()
      window.removeEventListener('gm-service-warning',handle)
      window.removeEventListener('focus',refresh)
      document.removeEventListener('visibilitychange',refresh)
    }
  },[active,refresh])
  return {unread, read:(all=false)=>{ reads.current++; set(n=>all?0:Math.max(0,n-1)) },
    message:active ? maintenance || warning || (banner && dismissed!==banner.id?banner.title+' · '+banner.text:'') : '',
    dismiss:()=>{if(maintenance)service('');else if(warning)warn('');else if(banner)hide(banner.id)}}
}
