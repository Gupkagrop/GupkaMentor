import type { StageId, ToolId } from './panels'
import { getSidebarGroups, WORKSPACE_TOOLS } from './toolRegistry'

export const tools: Record<ToolId, { label: string; icon: string }> = WORKSPACE_TOOLS.reduce(
  (acc, item) => {
    acc[item.id] = { label: item.label, icon: item.icon }
    return acc
  },
  {} as Record<ToolId, { label: string; icon: string }>,
)

export const toolIds: ToolId[] = WORKSPACE_TOOLS.map(item => item.id)
export const pickerToolIds: ToolId[] = WORKSPACE_TOOLS.filter(item => item.showInPicker).map(item => item.id)

export const groups: { label: string; items: StageId[] }[] = getSidebarGroups().map(group => ({
  label: group.label,
  items: group.items as StageId[],
}))
