import { useEffect, useState } from 'react'
import { normalizeProjectArtifacts, type NormalizedArtifactOut, type ProjectArtifacts } from '../../api/artifacts'
import { ApiError, apiRequest, errorMessage } from '../../api/client'
import { projectApi } from '../../api/projects'
import { sprintsApi } from '../../api/sprints'
import { trainerApi } from '../../api/trainer'
import type {
  BacklogListResponse,
  DialogOut,
  MaterialOut,
  ProjectMemberOut,
  ProjectOverviewOut,
  SprintDetailOut,
  TeamReviewOut,
  UserPreferencesOut,
  WorkspaceOut,
} from '../../api/types'
import { loadUserPreferences } from '../../api/preferences'
import { loadWorkspace } from '../workspaceStorage'

export interface WorkspaceInitialData {
  workspace: WorkspaceOut
  preferences: UserPreferencesOut
  overview: ProjectOverviewOut
  members: ProjectMemberOut[]
  ikr: NormalizedArtifactOut<'ikr'>
  researchPlan: NormalizedArtifactOut<'research_plan'>
  researchAnalysis: NormalizedArtifactOut<'research_analysis'>
  smarter: NormalizedArtifactOut<'smarter'>
  canvas: NormalizedArtifactOut<'canvas'>
  storyMap: NormalizedArtifactOut<'story_map'>
  materials: MaterialOut[]
  backlog: BacklogListResponse
  sprints: SprintDetailOut[]
  reviews: TeamReviewOut[]
  dialogs: DialogOut[]
}

export type WorkspaceLoadState =
  | { status: 'loading'; reloadNonce: number }
  | { status: 'error'; error: string; retry: () => void }
  | { status: 'ready'; data: WorkspaceInitialData; reloadNonce: number }

export function sortDialogsByActivity(dialogs: readonly DialogOut[]): DialogOut[] {
  return [...dialogs].sort((a, b) => b.last_activity_at.localeCompare(a.last_activity_at))
}

async function fetchInitialWorkspaceData(
  projectId: string,
  signal: AbortSignal,
): Promise<WorkspaceInitialData> {
  const [
    workspace,
    preferences,
    overview,
    resources,
    sprints,
    rawDialogs,
  ] = await Promise.all([
    loadWorkspace(projectId, signal),
    loadUserPreferences(signal, true),
    projectApi.getOverview(projectId, signal),
    apiRequest<Pick<WorkspaceInitialData, 'members' | 'materials' | 'backlog' | 'reviews'> & {
      artifacts: ProjectArtifacts
    }>(`/projects/${encodeURIComponent(projectId)}/workspace-resources`, { signal }),
    sprintsApi.listDetails(projectId, signal),
    trainerApi.listDialogs(projectId, signal),
  ])

  const dialogs = sortDialogsByActivity(rawDialogs)
  const { artifacts, ...data } = resources
  return {
    workspace,
    preferences,
    overview,
    ...data,
    ...normalizeProjectArtifacts(artifacts),
    sprints,
    dialogs,
  }
}

/** Загружает начальный срез рабочего пространства проекта и возвращает discriminated union состояния. */
export function useWorkspaceInitialData(
  projectId: string,
  onUnauthorized?: () => void,
): WorkspaceLoadState {
  const [initialData, setInitialData] = useState<WorkspaceInitialData | null>(null)
  const [loadError, setLoadError] = useState('')
  const [reloadNonce, setReloadNonce] = useState(0)

  useEffect(() => {
    const controller = new AbortController()
    setInitialData(null)
    setLoadError('')

    void fetchInitialWorkspaceData(projectId, controller.signal)
      .then(data => {
        if (controller.signal.aborted) return
        setInitialData(data)
      })
      .catch(error => {
        if (controller.signal.aborted) return
        if (error instanceof ApiError && error.status === 401) {
          onUnauthorized?.()
          return
        }
        setLoadError(errorMessage(error, 'Не удалось загрузить рабочее пространство проекта.'))
      })

    return () => controller.abort()
  }, [projectId, reloadNonce, onUnauthorized])

  if (loadError) {
    return {
      status: 'error',
      error: loadError,
      retry: () => setReloadNonce(n => n + 1),
    }
  }

  if (!initialData) {
    return { status: 'loading', reloadNonce }
  }

  return { status: 'ready', data: initialData, reloadNonce }
}
