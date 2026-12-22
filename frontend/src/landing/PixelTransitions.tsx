import { type ReactNode, useState } from 'react'
import { motion, useReducedMotion, useTransform, type MotionValue } from 'motion/react'
import {
  DISCOVERY_CAPSULES,
  DISCOVERY_GRID_COLS,
  DISCOVERY_GRID_LINES,
  DISCOVERY_GRID_ROWS,
  type DiscoveryCapsule,
} from './landingData'

type MosaicBlock = {
  x: number
  y: number
  w: number
  h: number
  o: number
  band: 0 | 1 | 2 | 3
}

const MOSAIC_CELL = 20
const MOSAIC_COLS = 72
const MOSAIC_BASE_Y = 120
const MOSAIC_HEIGHT = 136
const MOSAIC_STEPS = [
  1, 2, 1, 0, 2, 3, 2, 1, 0, 1, 2, 3, 1, 0, 2, 4, 2, 1,
  0, 1, 2, 1, 0, 2, 3, 1, 1, 0, 3, 2, 1, 0, 2, 3, 1, 0,
]

const HERO_MOSAIC_BLOCKS: readonly MosaicBlock[] = (() => {
  const blocks: MosaicBlock[] = []
  for (let i = 0; i < MOSAIC_COLS; i += 1) {
    const hSteps = MOSAIC_STEPS[i % MOSAIC_STEPS.length]
    const total = Math.min(4, hSteps + (i % 9 === 0 ? 1 : 0))
    if (total > 0) {
      const band = (i % 3) as 0 | 1 | 2
      blocks.push({
        x: i * MOSAIC_CELL,
        y: MOSAIC_BASE_Y - total * MOSAIC_CELL,
        w: MOSAIC_CELL,
        h: total * MOSAIC_CELL,
        o: 1,
        band,
      })
    }
    const hash = (i * 37 + 13) % 17
    if (hash === 0 || hash === 4) {
      const floatY = Math.max(0, MOSAIC_BASE_Y - (total + 1) * MOSAIC_CELL)
      blocks.push({
        x: i * MOSAIC_CELL,
        y: floatY,
        w: MOSAIC_CELL,
        h: MOSAIC_CELL,
        o: hash === 0 ? 0.94 : 0.62,
        band: 2,
      })
    }
    if (hash === 9 || hash === 13) {
      const floatY = Math.max(0, MOSAIC_BASE_Y - (total + 2) * MOSAIC_CELL)
      blocks.push({
        x: i * MOSAIC_CELL,
        y: floatY,
        w: MOSAIC_CELL,
        h: MOSAIC_CELL,
        o: hash === 9 ? 0.85 : 0.45,
        band: 3,
      })
    }
  }
  return blocks
})()

export type HeroMosaicDissolveProps = {
  scrollYProgress?: MotionValue<number>
}

/**
 * Крупный ступенчатый пиксельный переход нижнего края Hero в var(--gm-canvas).
 * При прокрутке 4 независимых слоя пикселей плавно поднимаются, усиливая растворение сцены.
 */
export function HeroMosaicDissolve({ scrollYProgress }: HeroMosaicDissolveProps = {}) {
  const renderRects = (band: 0 | 1 | 2 | 3) =>
    HERO_MOSAIC_BLOCKS.filter(block => block.band === band).map((block, index) => (
      <rect
        key={`${band}-${index}`}
        x={block.x}
        y={block.y}
        width={block.w}
        height={block.h}
        fill="var(--gm-canvas)"
        fillOpacity={block.o}
      />
    ))

  return (
    <div className="gm-hero-dissolve" aria-hidden="true">
      <svg
        className="gm-hero-dissolve-svg"
        viewBox={`0 0 1440 ${MOSAIC_HEIGHT}`}
        preserveAspectRatio="xMidYMax slice"
        shapeRendering="crispEdges"
      >
        <rect x={0} y={MOSAIC_BASE_Y} width={1440} height={MOSAIC_HEIGHT - MOSAIC_BASE_Y} fill="var(--gm-canvas)" />
        {scrollYProgress ? (
          <AnimatedMosaicBands scrollYProgress={scrollYProgress} renderRects={renderRects} />
        ) : (
          <>
            {renderRects(0)}
            {renderRects(1)}
            {renderRects(2)}
            {renderRects(3)}
          </>
        )}
      </svg>
    </div>
  )
}

function AnimatedMosaicBands({
  scrollYProgress,
  renderRects,
}: {
  scrollYProgress: MotionValue<number>
  renderRects: (band: 0 | 1 | 2 | 3) => ReactNode
}) {
  const shouldReduceMotion = useReducedMotion()
  const yBand0 = useTransform(scrollYProgress, [0, 0.55], [0, -6])
  const yBand1 = useTransform(scrollYProgress, [0, 0.55], [14, -10])
  const yBand2 = useTransform(scrollYProgress, [0, 0.55], [24, -18])
  const oBand2 = useTransform(scrollYProgress, [0, 0.25, 0.55], [0.55, 0.95, 1])
  const yBand3 = useTransform(scrollYProgress, [0, 0.55], [34, -26])
  const oBand3 = useTransform(scrollYProgress, [0, 0.28, 0.55], [0.25, 0.8, 1])

  if (shouldReduceMotion) {
    return (
      <>
        {renderRects(0)}
        {renderRects(1)}
        {renderRects(2)}
        {renderRects(3)}
      </>
    )
  }

  return (
    <>
      <motion.g style={{ y: yBand0 }}>{renderRects(0)}</motion.g>
      <motion.g style={{ y: yBand1 }}>{renderRects(1)}</motion.g>
      <motion.g style={{ y: yBand2, opacity: oBand2 }}>{renderRects(2)}</motion.g>
      <motion.g style={{ y: yBand3, opacity: oBand3 }}>{renderRects(3)}</motion.g>
    </>
  )
}

/**
 * Завершающая зелёная пиксельная травяная кромка (~76px) с тихой надписью GupkaMentor.
 */
export function FooterGrassFringe() {
  const shouldReduceMotion = useReducedMotion()
  const cell = 12
  const cols = 120
  const crownHeights = [
    1, 2, 1, 1, 2, 3, 2, 1, 1, 2, 1, 0, 1, 2, 3, 2, 1, 2, 1, 0,
    1, 1, 2, 3, 1, 2, 1, 1, 2, 2, 3, 1, 0, 1, 2, 2, 1, 3, 2, 1,
  ]
  const tufts: Array<{ x: number; y: number; w: number; h: number; fill: string }> = []

  for (let i = 0; i < cols; i += 1) {
    const h = crownHeights[i % crownHeights.length]
    const shadeIdx = (i * 11 + 3) % 4
    const shade =
      shadeIdx === 0
        ? 'var(--gm-grass-light)'
        : shadeIdx === 1
          ? 'var(--gm-grass-mid)'
          : shadeIdx === 2
            ? 'var(--gm-grass-base)'
            : 'var(--gm-grass-deep)'

    if (h > 0) {
      tufts.push({
        x: i * cell,
        y: 36 - h * cell,
        w: cell,
        h: h * cell + 4,
        fill: shade,
      })
    }

    if ((i * 7) % 3 === 0) {
      tufts.push({
        x: i * cell,
        y: 36 + ((i % 2) * cell),
        w: cell,
        h: cell,
        fill: 'var(--gm-grass-mid)',
      })
    }
    if ((i * 13) % 5 === 0) {
      tufts.push({
        x: i * cell,
        y: 48 + ((i % 2) * cell),
        w: cell,
        h: cell,
        fill: 'var(--gm-grass-deep)',
      })
    }
    if (i % 17 === 4) {
      tufts.push({
        x: i * cell,
        y: Math.max(0, 24 - h * cell),
        w: cell,
        h: cell,
        fill: 'var(--gm-grass-light)',
      })
    }
    if (i % 29 === 9) {
      tufts.push({
        x: i * cell,
        y: 28,
        w: 8,
        h: 8,
        fill: '#f4e06d',
      })
    }
  }

  return (
    <motion.div
      className="gm-footer-fringe"
      aria-hidden="true"
      initial={shouldReduceMotion ? false : { opacity: 0.72, y: 12 }}
      whileInView={{ opacity: 1, y: 0 }}
      viewport={{ once: true, amount: 0.1 }}
      transition={shouldReduceMotion ? { duration: 0 } : { duration: 0.55, ease: [0.23, 1, 0.32, 1] }}
    >
      <svg
        className="gm-footer-fringe-svg"
        viewBox="0 0 1440 76"
        preserveAspectRatio="xMidYMax slice"
        shapeRendering="crispEdges"
      >
        <rect x={0} y={36} width={1440} height={40} fill="var(--gm-grass-base)" />
        <rect x={0} y={60} width={1440} height={16} fill="var(--gm-grass-deep)" />
        {tufts
          .filter(tuft => !(tuft.x >= 600 && tuft.x < 840 && tuft.y >= 36))
          .map((tuft, index) => (
            <rect
              key={index}
              x={tuft.x}
              y={tuft.y}
              width={tuft.w}
              height={tuft.h}
              fill={tuft.fill}
            />
          ))}
        <rect x={604} y={42} width={232} height={26} fill="var(--gm-grass-deep)" />
        <text
          x={720}
          y={55}
          textAnchor="middle"
          dominantBaseline="central"
          className="gm-footer-fringe-text"
        >
          GupkaMentor
        </text>
      </svg>
    </motion.div>
  )
}

function buildSteppedCapsulePath(capsule: DiscoveryCapsule, cellW: number, cellH: number): string {
  const padX = 5
  const padY = 12
  const x1 = Math.round(capsule.startCol * cellW + padX)
  const x2 = Math.round((capsule.startCol + capsule.length) * cellW - padX)
  const y1 = Math.round(capsule.row * cellH + padY)
  const y2 = Math.round((capsule.row + 1) * cellH - padY)
  const step = 4

  return [
    `M ${x1 + step * 2} ${y1}`,
    `H ${x2 - step * 2}`,
    `V ${y1 + step}`,
    `H ${x2 - step}`,
    `V ${y1 + step * 2}`,
    `H ${x2}`,
    `V ${y2 - step * 2}`,
    `H ${x2 - step}`,
    `V ${y2 - step}`,
    `H ${x2 - step * 2}`,
    `V ${y2}`,
    `H ${x1 + step * 2}`,
    `V ${y2 - step}`,
    `H ${x1 + step}`,
    `V ${y2 - step * 2}`,
    `H ${x1}`,
    `V ${y1 + step * 2}`,
    `H ${x1 + step}`,
    `V ${y1 + step}`,
    `H ${x1 + step * 2}`,
    'Z',
  ].join(' ')
}

function isInsideCapsule(row: number, col: number): string | null {
  for (const cap of DISCOVERY_CAPSULES) {
    if (cap.row === row && col >= cap.startCol && col < cap.startCol + cap.length) {
      return cap.id
    }
  }
  return null
}

/**
 * Фирменная матрица находок GupkaMentor (~864x434px на десктопе, компактные пилюли ниже 920px).
 * При попадании в кадр ступенчатые капсулы последовательно «прорисовываются» вокруг терминов.
 */
export function DiscoveryWordGrid() {
  const shouldReduceMotion = useReducedMotion()
  const [hoveredId, setHoveredId] = useState<string | null>(null)
  const [pinnedId, setPinnedId] = useState<string | null>(null)

  const cellW = 48
  const cellH = 62
  const width = DISCOVERY_GRID_COLS * cellW
  const height = DISCOVERY_GRID_ROWS * cellH

  const activeId = hoveredId ?? pinnedId
  const activeCapsule = activeId
    ? DISCOVERY_CAPSULES.find(item => item.id === activeId) ?? null
    : null

  return (
    <div className="gm-discovery is-revealed">
      <div className="gm-discovery-desktop">
        <svg
          className="gm-discovery-svg"
          viewBox={`0 0 ${width} ${height}`}
          width={width}
          height={height}
          role="group"
          aria-label="Ключевые методы PDLC в GupkaMentor: ИКР, Интервью, SMARTER, FTS5, Canvas, Бэклог, Story Map, Спринт, BYOK"
        >
          {DISCOVERY_GRID_LINES.map((line, row) =>
            Array.from(line).map((char, col) => {
              if (char === ' ') return null
              const capId = isInsideCapsule(row, col)
              const isHighlighted = capId !== null && (activeId === null || activeId === capId)
              return (
                <text
                  key={`${row}-${col}`}
                  x={col * cellW + cellW / 2}
                  y={row * cellH + cellH / 2}
                  textAnchor="middle"
                  dominantBaseline="central"
                  className={`gm-discovery-char${capId ? ' is-word' : ''}${isHighlighted ? ' is-bright' : ''}`}
                >
                  {char}
                </text>
              )
            }),
          )}

          {DISCOVERY_CAPSULES.map((cap, idx) => {
            const isPinned = pinnedId === cap.id
            const isSelected = activeId === cap.id
            return (
              <motion.path
                key={cap.id}
                d={buildSteppedCapsulePath(cap, cellW, cellH)}
                className={`gm-discovery-capsule${isSelected ? ' is-active' : ''}`}
                initial={shouldReduceMotion ? false : { pathLength: 0, opacity: 0.2 }}
                whileInView={{ pathLength: 1, opacity: 1 }}
                viewport={{ once: true, amount: 0.25 }}
                transition={
                  shouldReduceMotion
                    ? { duration: 0 }
                    : {
                        pathLength: { duration: 0.62, delay: idx * 0.08, ease: [0.23, 1, 0.32, 1] },
                        opacity: { duration: 0.28, delay: idx * 0.08 },
                      }
                }
                tabIndex={0}
                role="button"
                aria-pressed={isPinned}
                aria-label={`${cap.word}: ${cap.note}`}
                onMouseEnter={() => setHoveredId(cap.id)}
                onMouseLeave={() => setHoveredId(prev => (prev === cap.id ? null : prev))}
                onFocus={() => setHoveredId(cap.id)}
                onBlur={() => setHoveredId(prev => (prev === cap.id ? null : prev))}
                onClick={() => setPinnedId(prev => (prev === cap.id ? null : cap.id))}
                onKeyDown={event => {
                  if (event.key === 'Enter' || event.key === ' ') {
                    event.preventDefault()
                    setPinnedId(prev => (prev === cap.id ? null : cap.id))
                  }
                }}
              />
            )
          })}
        </svg>

        <p className="gm-discovery-caption" aria-live="polite">
          {activeCapsule
            ? `${activeCapsule.word} — ${activeCapsule.note}`
            : 'Наведите или выберите термин в рамке, чтобы увидеть его роль в потоке PDLC'}
        </p>
      </div>

      <ul className="gm-discovery-compact" aria-label="Ключевые методы PDLC в GupkaMentor">
        {DISCOVERY_CAPSULES.map(cap => (
          <li key={cap.id} className="gm-discovery-pill">
            <span className="gm-discovery-pill-word">{cap.word}</span>
            <span className="gm-discovery-pill-note">{cap.note}</span>
          </li>
        ))}
      </ul>
    </div>
  )
}

