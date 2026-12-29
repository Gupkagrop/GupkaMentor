import { useCallback, useLayoutEffect, useRef, useState, type ReactNode, type RefObject } from 'react'
import { defaultRangeExtractor, useVirtualizer, type Range } from '@tanstack/react-virtual'

interface ConversationRowsProps<T extends { id: string }> {
  items: readonly T[]
  box: RefObject<HTMLDivElement | null>
  reveal: RefObject<((id: string) => boolean) | null>
  render: (item: T, index: number) => ReactNode
}

export function ConversationRows<T extends { id: string }>({ items, box, reveal, render }: ConversationRowsProps<T>) {
  const layer = useRef<HTMLDivElement>(null)
  const [offset, setOffset] = useState(0)
  const [focusedId, setFocusedId] = useState<string>()
  const enabled = items.length > 150
  const focusedIndex = focusedId === undefined ? -1 : items.findIndex(item => item.id === focusedId)
  const rangeExtractor = useCallback((range: Range) => {
    const indexes = defaultRangeExtractor(range)
    if (focusedIndex >= 0 && !indexes.includes(focusedIndex)) indexes.push(focusedIndex)
    return indexes.sort((a, b) => a - b)
  }, [focusedIndex])
  const virtual = useVirtualizer({
    count: items.length,
    enabled,
    getScrollElement: () => box.current,
    getItemKey: index => items[index].id,
    estimateSize: () => 144,
    overscan: 8,
    scrollMargin: offset,
    rangeExtractor,
  })

  useLayoutEffect(() => {
    const list = box.current
    const rows = layer.current
    if (!enabled || !list || !rows) return
    const measureOffset = () => setOffset(Math.round(
      rows.getBoundingClientRect().top - list.getBoundingClientRect().top + list.scrollTop,
    ))
    measureOffset()
    const observer = new ResizeObserver(measureOffset)
    observer.observe(list)
    for (let item = rows.previousElementSibling; item; item = item.previousElementSibling) observer.observe(item)
    return () => observer.disconnect()
  })

  useLayoutEffect(() => {
    reveal.current = id => {
      if (!enabled) return false
      const index = items.findIndex(item => item.id === id)
      if (index < 0) return false
      virtual.scrollToIndex(index, { align: 'start' })
      return true
    }
    return () => { reveal.current = null }
  }, [enabled, items, reveal, virtual])

  if (!enabled) return items.map((item, index) => (
    <div key={item.id} className="conversation-inline-row">{render(item, index)}</div>
  ))

  return (
    <div ref={layer} className="conversation-virtual-layer" style={{ height: virtual.getTotalSize() }}>
      {virtual.getVirtualItems().map(({ key, index, start }) => (
        <div key={key} data-index={index} ref={virtual.measureElement} className="conversation-virtual-row"
          style={{ transform: `translateY(${start - offset}px)` }}
          onFocus={() => setFocusedId(items[index].id)}
          onBlur={event => {
            if (!event.currentTarget.contains(event.relatedTarget)) setFocusedId(undefined)
          }}>
          {render(items[index], index)}
        </div>
      ))}
    </div>
  )
}
