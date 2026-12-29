import { useLayoutEffect, useRef, useState } from 'react'
import { ArrowDown } from 'lucide-react'
import { flushSync } from 'react-dom'
import './conversationScroll.css'

export function latestReply(messages:readonly {role:string;id:string}[]|undefined) {
  if(!messages) return
  for(let i=messages.length-1;i>=0;i--) {
    const item=messages[i]
    if(item.role==='assistant'||item.role==='trainer') return item.id
  }
}

/** Обновляем только ленту. Чтение истории имеет приоритет над новыми ответами. */
export function useConversationScroll(id: string | undefined, keepPosition = false, responseId?: string) {
  const box = useRef<HTMLDivElement>(null)
  const reveal = useRef<((id: string) => boolean) | null>(null)
  const pinned = useRef(true)
  const [reading, setReading] = useState(false)

  const last = useRef({ id, responseId })
  const [unread,setUnread] = useState<string>()
  useLayoutEffect(()=>{
    const previous=last.current
    last.current={id,responseId}
    if(previous.id!==id || !responseId) setUnread(undefined)
    else if(!pinned.current && previous.responseId && previous.responseId!==responseId)
      setUnread(first=>first??responseId)
  },[id,responseId])

  function follow(value: boolean) {
    if(value) setUnread(undefined)
    pinned.current = value
    setReading(!value)
  }

  function toLatest() {
    const node = box.current
    if (node) node.scrollTop = node.scrollHeight
  }

  useLayoutEffect(() => {
    if (!keepPosition) follow(true)
    const node = box.current
    if (!node) return
    const resize = new ResizeObserver(() => {
      if (pinned.current) toLatest()
      else if (node.scrollHeight <= node.clientHeight) follow(true)
    })
    resize.observe(node)
    return () => resize.disconnect()
  }, [id])

  useLayoutEffect(() => {
    if (pinned.current) toLatest()
  })

  function prepend(update: () => void) {
    const node = box.current
    if (!node) { update(); return }
    const height = node.scrollHeight
    const top = node.scrollTop
    follow(false)
    flushSync(update)
    node.scrollTop = top + node.scrollHeight - height
  }

  return {
    prepend,
    reveal,
    list: {
      ref: box,
      tabIndex: 0,
      onScroll() {
        const node = box.current
        if (node) follow(node.scrollHeight - node.clientHeight - node.scrollTop <= 8)
      },
    },
    jump: reading && (
      <div className="conversation-jump">
        {unread&&<button type="button" className="conversation-first" onClick={()=>{
          const node=box.current
          if(!node) return
          const target=Array.from(node.querySelectorAll<HTMLElement>('[data-response]')).find(el=>el.dataset.response===unread)
          if(target) node.scrollTop+=target.getBoundingClientRect().top-node.getBoundingClientRect().top
          else reveal.current?.(unread)
          setUnread(undefined)
        }}>К первому непрочитанному</button>}
        <button type="button" aria-label="К последним сообщениям" title="К последним сообщениям"
          onClick={() => {
            follow(true)
            toLatest()
            box.current?.focus({ preventScroll: true })
          }}>
          <ArrowDown size={18} aria-hidden="true" />
        </button>
      </div>
    ),
  }
}
