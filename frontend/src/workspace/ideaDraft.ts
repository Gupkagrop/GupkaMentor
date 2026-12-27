import { readLocalDraft, storeLocalDraft } from '../api/client'
export type IdeaDraft = { idea:string; audience:string; result:string }

/** Изолирует черновики по пользователю и проекту, игнорируя повреждённые данные. */
export function readIdeaDraft(key:string, fallback:string):IdeaDraft {
  const empty = {idea:fallback,audience:'',result:''}
  try {
    const raw:unknown = JSON.parse(readLocalDraft(key) ?? 'null')
    if (!raw || typeof raw !== 'object') return empty
    const data = raw as Record<string,unknown>
    return {
      idea:typeof data.idea === 'string' ? data.idea.slice(0,2500) : empty.idea,
      audience:typeof data.audience === 'string' ? data.audience.slice(0,400) : '',
      result:typeof data.result === 'string' ? data.result.slice(0,400) : '',
    }
  } catch { return empty }
}

export function writeIdeaDraft(key:string, draft:IdeaDraft):boolean {
  return storeLocalDraft(key, JSON.stringify(draft))
}
