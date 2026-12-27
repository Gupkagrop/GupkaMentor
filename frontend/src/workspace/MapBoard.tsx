import { useLayoutEffect, useRef, useState, type KeyboardEvent, type PointerEvent } from 'react'
import { Maximize, Minus, Plus, RotateCcw } from 'lucide-react'
import type { OverviewModuleOut } from '../api/types'
import { useNavigation } from '../platform/NavigationContext'
import { fit, position, zoom, type MapState, type Point, type RecordEntry } from './projectMap'

type Props = { id: string; steps: OverviewModuleOut[]; records: RecordEntry[]; selected: string; select: (key: string) => void }
const names = { done: 'Готово', in_progress: 'В работе', not_started: 'Не начато' }
const distance = ([a,b]: Point[]) => Math.hypot(a.x - b.x, a.y - b.y)
const middle = ([a,b]: Point[]) => ({ x: (a.x+b.x)/2, y: (a.y+b.y)/2 })

export function MapBoard({ id, steps, records, selected, select }: Props) {
  const cache = useNavigation()?.maps.current
  const area = useRef<HTMLDivElement>(null)
  const [map, setMap] = useState<MapState>(() => cache?.get(id) ?? { view: fit(680,460,steps.length), moved: {} })
  const { view, moved, columns=3 } = map
  const fingers = useRef(new Map<number, Point>())
  const drag = useRef({ key: '', moved: false, start: { x: 0, y: 0 } })
  const points = steps.map((step,i) => moved[step.key] ?? position(i,columns))
  const left = Math.min(0,...points.map(p=>p.x)), top = Math.min(0,...points.map(p=>p.y))
  const mapWidth = Math.max(202,...points.map(p=>p.x+202))-left
  const mapHeight = Math.max(120,...points.map(p=>p.y+120))-top

  function frame(reset: boolean) {
    const { clientWidth: w, clientHeight: h } = area.current!
    if (!w || !h) return
    const cols = w/h < 1.1 ? 2 : 3
    if (reset || !points.length) return setMap({ columns:cols, view: fit(w,h,steps.length,cols), moved: {} })
    const xs = points.map(p => p.x), ys = points.map(p => p.y)
    const left = Math.min(...xs), top = Math.min(...ys)
    const width = Math.max(...xs) - left + 202, height = Math.max(...ys) - top + 120
    const scale = Math.min(1.3, (w-30)/width, (h-30)/height)
    setMap({ columns, moved, view: { scale, x: (w-width*scale)/2-left*scale, y: (h-height*scale)/2-top*scale } })
  }
  useLayoutEffect(() => {
    if (!cache?.has(id)) frame(true)
  }, [id])
  useLayoutEffect(() => { cache?.set(id, map) }, [cache, id, map])
  useLayoutEffect(() => {
    const node = area.current!
    const wheel = (event: WheelEvent) => {
      event.preventDefault()
      const rect = node.getBoundingClientRect()
      setMap(old => ({ ...old, view: zoom(old.view, Math.exp(-event.deltaY * .002), event.clientX-rect.left, event.clientY-rect.top) }))
    }
    node.addEventListener('wheel', wheel, { passive: false })
    return () => node.removeEventListener('wheel', wheel)
  }, [])

  function center(point: Point) {
    const node = area.current
    if (!node) return
    setMap(old => ({ ...old, view: { ...old.view, x:node.clientWidth/2-(point.x+101)*old.view.scale, y:node.clientHeight/2-(point.y+60)*old.view.scale } }))
  }
  function magnify(factor: number) {
    setMap({ columns, moved, view: zoom(view, factor, area.current!.clientWidth/2, area.current!.clientHeight/2) })
  }
  function shift(key: string, dx: number, dy: number) {
    const point = points[steps.findIndex(s => s.key === key)]
    if (!point) return setMap({ columns, moved, view: { ...view, x:view.x+dx, y:view.y+dy } })
    setMap({ columns, view, moved: { ...moved, [key]: { x: point.x+dx/view.scale, y: point.y+dy/view.scale } } })
  }
  function start(e: PointerEvent<HTMLDivElement>) {
    if (e.button !== 0 || fingers.current.size >= 2) return
    const point = { x:e.clientX, y:e.clientY }
    const el = (e.target as Element).closest('button') ?? e.currentTarget
    el.setPointerCapture(e.pointerId)
    fingers.current.set(e.pointerId, point)
    drag.current = { key: el.dataset.step ?? '', moved: fingers.current.size > 1, start: point }
  }
  function move(e: PointerEvent<HTMLDivElement>) {
    const previous = fingers.current.get(e.pointerId)
    if (!previous) return
    const before = [...fingers.current.values()]
    const { start, key } = drag.current
    if (!drag.current.moved && Math.hypot(e.clientX-start.x,e.clientY-start.y)<4) return
    drag.current.moved = true
    fingers.current.set(e.pointerId, { x:e.clientX, y:e.clientY })
    if (before.length === 1) return shift(key,e.clientX-previous.x,e.clientY-previous.y)
    const after = [...fingers.current.values()], a = middle(before), b = middle(after)
    const rect = e.currentTarget.getBoundingClientRect()
    const next = zoom(view, distance(after)/Math.max(1,distance(before)), a.x-rect.left,a.y-rect.top)
    setMap({ columns, moved, view: { ...next, x:next.x+b.x-a.x, y:next.y+b.y-a.y } })
  }
  function keys(e: KeyboardEvent<HTMLDivElement>) {
    const dirs: Record<string,number[]> = { ArrowLeft:[-1,0],ArrowRight:[1,0],ArrowUp:[0,-1],ArrowDown:[0,1] }
    if (e.key === '+' || e.key === '=') magnify(1.2)
    else if (e.key === '-') magnify(1/1.2)
    else if (e.key === 'Home') frame(false)
    else if (Object.hasOwn(dirs,e.key)) {
      const [x,y] = dirs[e.key]
      shift((e.target as HTMLElement).dataset.step ?? '', x*16,y*16)
    } else return
    e.preventDefault()
  }
  return <>
    <div className="map-controls">
      <button aria-label="Уменьшить" onClick={() => magnify(1/1.2)}><Minus /></button>
      <output>{Math.round(view.scale*100)}%</output>
      <button aria-label="Увеличить" onClick={() => magnify(1.2)}><Plus /></button>
      <button title="Показать всё" aria-label="Показать всё" onClick={() => frame(false)}><Maximize /></button>
      <button title="Вернуть раскладку" aria-label="Вернуть раскладку" onClick={() => frame(true)}><RotateCcw /></button>
    </div>
    <div ref={area} className="map-board" tabIndex={0} role="group" aria-label="Карта проекта. Стрелки перемещают карту или карточку, плюс и минус меняют масштаб."
      onKeyDown={keys} onPointerDown={start} onPointerMove={move}
      onLostPointerCapture={e => { fingers.current.delete(e.pointerId); drag.current.key = '' }}>
      <div style={{ transform: 'translate('+view.x+'px,'+view.y+'px) scale('+view.scale+')', transformOrigin:'0 0' }}>
        <svg width="1" height="1" aria-hidden="true" style={{ position:'absolute',overflow:'visible' }}>
          <polyline points={points.map(p => (p.x+101)+','+(p.y+60)).join(' ')} fill="none" stroke="var(--gm-faint)" strokeDasharray="4 5" strokeWidth="2"/>
        </svg>
        {steps.map(({ key, title, status, needs_review },i) => {
          const recent = records.find(r => r.module === key)
          return <button key={key} className="map-node" data-review={needs_review} data-recent={!!recent && Date.now()-Date.parse(recent.date)<86400000} data-step={key} data-status={status}
            aria-pressed={selected === key} style={{ left:points[i].x, top:points[i].y }}
            onClick={e => { if (!e.detail || !drag.current.moved) select(key) }}>
            <small>{String(i+1).padStart(2,'0')} · {needs_review ? 'Пересмотр' : names[status]}</small>
            <strong>{title}</strong>
            <span key={recent?.date}>{recent ? new Date(recent.date).toLocaleDateString('ru-RU') : 'Нет изменений'}</span>
          </button>
        })}
      </div>
    </div>
    <nav className="map-minimap" aria-label="Мини-карта проекта">
      <svg className="map-minimap-preview" aria-hidden="true" viewBox={`${left} ${top} ${mapWidth} ${mapHeight}`} preserveAspectRatio="xMidYMid meet">
        <polyline points={points.map(p=>(p.x+101)+','+(p.y+60)).join(' ')} fill="none" stroke="var(--gm-faint)" strokeWidth="5"/>
        {points.map((point,i)=><rect key={steps[i].key} x={point.x} y={point.y} width="202" height="120" rx="16"
          fill={selected===steps[i].key?'var(--gm-accent-blue)':'var(--gm-raised)'} stroke="var(--gm-faint)" strokeWidth="5"/>)}
      </svg>
      <span>Перейти к этапу</span>
      {steps.map((step,i)=><button key={step.key} aria-label={'Показать '+step.title} aria-pressed={selected===step.key}
        onClick={()=>{center(points[i]);select(step.key)}}>{i+1}</button>)}
    </nav>
  </>
}
