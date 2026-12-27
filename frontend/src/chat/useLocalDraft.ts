import { useState } from 'react'
import { readDraft, writeDraft } from './draftStorage'

/** Изменение ключа сразу переключает черновик, не перезаписывая соседний диалог. */
export function useLocalDraft(key: string) {
  const [snapshot, setSnapshot] = useState(() => ({ key, value: readDraft(key) }))
  const value = snapshot.key === key ? snapshot.value : readDraft(key)
  function update(next: string) {
    writeDraft(key, next)
    setSnapshot({ key, value: next })
  }
  return [value, update] as const
}
