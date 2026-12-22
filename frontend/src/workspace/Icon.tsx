import type { ComponentPropsWithRef, CSSProperties } from 'react'

const icons = import.meta.glob<string>('./icons/*.svg', {
  eager: true,
  query: '?url',
  import: 'default',
})

const ICON_SIZES: Record<string, readonly [number, number]> = {
  'artifact-resize': [9.864, 9.864],
  backlog: [13.158, 13.158],
  'backlog-tab': [13.158, 13.158],
  calendar: [11.5132, 13.158],
  canvas: [13.1581, 13.158],
  'canvas-tab': [13.1581, 13.158],
  chevron: [11.511, 11.511],
  close: [8.63325, 11.511],
  folder: [13.1582, 13.158],
  idea: [9.8685, 13.158],
  'ikr-delete': [14, 14],
  'ikr-tab': [9.8685, 13.158],
  layers: [13.158, 11.696],
  materials: [13.1581, 11.696],
  maximize: [11.5133, 13.158],
  minimize: [11.5133, 13.158],
  'new-dialog': [17, 17],
  overview: [14, 14],
  'overview-arrow': [13, 13],
  'overview-folder': [13.1582, 13.158],
  'overview-recommendation': [9.8685, 13.158],
  'overview-tab': [13.1574, 13.1574],
  'panel-close': [11.51, 13.16],
  'picker-backlog': [13.158, 13.158],
  'picker-canvas': [13.1581, 13.158],
  'picker-ikr': [9.8685, 13.158],
  'picker-materials': [13.1581, 11.696],
  'picker-overview': [13.1574, 13.1574],
  'picker-research': [13.158, 13.1599],
  'picker-smarter': [13.158, 13.158],
  'picker-sprints': [11.5132, 13.158],
  'picker-stories': [13.158, 11.696],
  'picker-trainer': [16, 16],
  plus: [11.5132, 13.158],
  'prompt-idea': [9.8685, 13.158],
  'prompt-method': [13.158, 11.696],
  'prompt-route': [13.1574, 13.1574],
  'prompt-search': [13.158, 13.1599],
  'proposal-apply': [14, 14],
  'proposal-copy': [14, 14],
  'research-chevron': [13, 13],
  'research-remove': [14, 14],
  'research-resize': [9.864, 9.864],
  'research-tab': [13.158, 13.1599],
  'route-backlog': [13.158, 13.158],
  'route-canvas': [13.1581, 13.158],
  'route-ikr': [9.8685, 13.158],
  'route-research': [13.158, 13.1599],
  'route-smarter': [13.158, 13.158],
  'route-sprints': [11.5132, 13.158],
  'route-stories': [13.158, 11.696],
  search: [13.158, 13.1599],
  send: [13.1582, 13.1607],
  'smarter-chevron': [14, 14],
  'smarter-done': [18, 18],
  'smarter-tab': [13.158, 13.158],
  split: [14, 14],
  'sprints-tab': [11.5132, 13.158],
  'stories-tab': [13.158, 11.696],
  target: [13.158, 13.158],
  team: [14, 14],
  'theory-tab': [13.1581, 11.696],
  trainer: [14.805, 13.16],
  'trainer-nav': [14.805, 13.16],
}

const ACCENT_ICONS = new Set([
  'backlog-tab',
  'canvas-tab',
  'ikr-tab',
  'new-dialog',
  'overview-folder',
  'overview-recommendation',
  'overview-tab',
  'picker-trainer',
  'prompt-idea',
  'prompt-method',
  'prompt-route',
  'prompt-search',
  'research-tab',
  'smarter-tab',
  'sprints-tab',
  'stories-tab',
  'trainer',
  'trainer-nav',
])

const COLOR_PRESERVED_ICONS = new Set(['smarter-done'])

/** Иконка рабочего пространства, наследующая currentColor для обеих тем (кроме статус-галочки). */
export function Icon({ name }: { name: string }) {
  const src = icons[`./icons/${name}.svg`]
  if (COLOR_PRESERVED_ICONS.has(name)) {
    return (
      <img
        className="workspace-icon"
        src={src}
        alt=""
        aria-hidden="true"
        draggable={false}
      />
    )
  }

  const [width, height] = ICON_SIZES[name] ?? [14, 14]
  const style: CSSProperties = {
    width,
    height,
    WebkitMaskImage: src ? `url("${src}")` : undefined,
    maskImage: src ? `url("${src}")` : undefined,
  }
  const className = ACCENT_ICONS.has(name)
    ? 'workspace-icon workspace-icon--mask workspace-icon--accent'
    : 'workspace-icon workspace-icon--mask'

  return <span className={className} style={style} aria-hidden="true" />
}

export function IconButton({ icon, label, ...props }: ComponentPropsWithRef<'button'> & {
  icon: string
  label: string
}) {
  return (
    <button type="button" className="workspace-icon-button" title={label} aria-label={label} {...props}>
      <Icon name={icon} />
    </button>
  )
}
