import { useEffect, useMemo, useState } from 'react'
import { readDraft, writeDraft } from './draftStorage'

function load(key: string): string[] {
  try {
    const value: unknown = JSON.parse(readDraft(key) || '[]')
    return Array.isArray(value) ? value.filter((id): id is string => typeof id === 'string').slice(0, 100) : []
  } catch { return [] }
}

/** Закрепления личные и хранятся на устройстве. */
export function useMessagePins(userId: string, conversationId?: string) {
  const key = `gupkamentor.chat.pins.v1.${userId}.${conversationId ?? 'new'}`
  const [snapshot, setSnapshot] = useState(() => ({ key, pins: load(key) }))
  const storedPins = useMemo(() => load(key), [key])
  const pins = snapshot.key === key ? snapshot.pins : storedPins
  const [showPinned, setShowPinned] = useState(false)
  useEffect(() => { setShowPinned(false) }, [key])
  function toggle(id: string) {
    const next = pins.includes(id) ? pins.filter(item => item !== id) : [...pins, id].slice(-100)
    writeDraft(key, next.length ? JSON.stringify(next) : '')
    setSnapshot({ key, pins: next })
  }
  return { pins, showPinned, setShowPinned, toggle }
}
