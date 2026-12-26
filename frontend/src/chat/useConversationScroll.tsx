import { useLayoutEffect, useRef, useState } from 'react'
import { ArrowDown } from 'lucide-react'
import './conversationScroll.css'

/** Обновляем только ленту. Чтение истории имеет приоритет над новыми ответами. */
export function useConversationScroll(id: string | undefined, keepPosition = false) {
  const box = useRef<HTMLDivElement>(null)
  const pinned = useRef(true)
  const [reading, setReading] = useState(false)

  function follow(value: boolean) {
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

  return {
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
