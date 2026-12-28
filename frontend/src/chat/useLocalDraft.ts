import { useEffect, useRef, useState } from 'react'
import { readDraft, writeDraft } from './draftStorage'

/** Изменение ключа сразу переключает черновик, не перезаписывая соседний диалог. */
export function useLocalDraft(key: string) {
  const [snapshot, setSnapshot] = useState(() => ({ key, value: readDraft(key) }))
  const [failureKey, setFailureKey] = useState<string | null>(null)
  const [external, setExternal] = useState<{ key: string; value: string } | null>(null)
  const value = snapshot.key === key ? snapshot.value : readDraft(key)
  const current = useRef(value)
  current.current = value
  useEffect(() => {
    function onStorage(event: StorageEvent) {
      if (event.key === key && (event.newValue ?? '') !== current.current) {
        setExternal({ key, value: event.newValue ?? '' })
      }
    }
    window.addEventListener('storage', onStorage)
    return () => window.removeEventListener('storage', onStorage)
  }, [key])
  function update(next: string) {
    setFailureKey(writeDraft(key, next) ? null : key)
    setSnapshot({ key, value: next })
  }
  function resolveExternal(useOther: boolean) {
    const next = useOther && external?.key === key ? external.value : value
    update(next)
    setExternal(null)
  }
  return [value, update, failureKey !== key, external?.key === key, resolveExternal] as const
}
