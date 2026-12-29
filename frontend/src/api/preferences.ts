import { apiRequest, createSharedRead, getAccessToken } from './client'
import type { UserPreferencesOut } from './types'

const path = '/users/me/preferences'
const readPreferences = createSharedRead<UserPreferencesOut>()
let latest: { token: string | null; data: UserPreferencesOut; at: number } | undefined
let generation = 0

export async function loadUserPreferences(signal?: AbortSignal, reuseRecent = false): Promise<UserPreferencesOut> {
  signal?.throwIfAborted()
  const token = getAccessToken()
  if (reuseRecent && latest && latest.token === token && performance.now() - latest.at < 5000) {
    return latest.data
  }
  const started = generation
  const data = await readPreferences(path, signal)
  if (generation === started) latest = { token, data, at: performance.now() }
  return data
}

type PreferencesUpdate = Partial<Pick<UserPreferencesOut, 'navigation' | 'theory_seen_tools'>> & {
  expected_navigation_revision?: number
}

export async function updateUserPreferences(body: PreferencesUpdate, signal?: AbortSignal) {
  latest = undefined
  readPreferences.invalidate(path)
  generation++
  try {
    return await apiRequest<UserPreferencesOut>(path, { method: 'PUT', body, signal })
  } finally {
    latest = undefined
    readPreferences.invalidate(path)
    generation++
  }
}
