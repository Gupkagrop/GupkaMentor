import { chatApi, type ChatThreadOut } from '../api/chat'

/** Загружает полную историю и исключает дубликаты при обновлении страниц. */
export async function listAllThreads(signal: AbortSignal): Promise<ChatThreadOut[]> {
  const result: ChatThreadOut[] = []
  const seen = new Set<string>()
  for (let offset = 0; ; offset += 100) {
    signal.throwIfAborted()
    const page = await chatApi.listThreads({ limit: 100, offset, signal })
    let added = 0
    for (const thread of page) {
      if (!seen.has(thread.id)) { seen.add(thread.id); result.push(thread); added++ }
    }
    if (page.length < 100 || added === 0) return result
  }
}
