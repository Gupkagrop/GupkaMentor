import { readLocalDraft, storeLocalDraft } from '../api/client'

export function readDraft(key: string) { return readLocalDraft(key) ?? '' }
export const writeDraft = storeLocalDraft

export function draftKey(userId: string, conversationId?: string): string {
  return `gupkamentor.chat.draft.v1.${userId}.${conversationId ?? 'new'}`
}
