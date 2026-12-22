import { useState } from 'react'
import {
  DISCOVERY_CAPSULES,
  DISCOVERY_GRID_COLS,
  DISCOVERY_GRID_LINES,
  DISCOVERY_GRID_ROWS,
  type DiscoveryCapsule,
} from './landingData'

/**
 * Чёткий ступенчатый пиксельный переход нижнего края Hero в фон var(--gm-canvas).
 * Без сглаживания волнами и без blur — чистая квадратная сетка crispEdges.
 */
export function HeroMosaicDissolve() {
  // Детерминированные ступенчатые блоки (x, y, w, h, opacity) в сетке 1440x76
  const cell = 12
  const cols = 120
  const blocks: Array<{ x: number; y: number; w: number; h: number; o: number }> = []

  // Сплошная нижняя полоса, исключающая щель между Hero и следующей секцией
  blocks.push({ x: 0, y: 60, w: 1440, h: 16, o: 1 })

  // Повторяемый несимметричный силуэт ступеней без случайности при SSR/гидрации
  const stepHeights = [
    1, 2, 1, 0, 1, 3, 2, 1, 0, 0, 2, 1, 2, 3, 1, 0, 1, 2, 1, 0,
    2, 3, 2, 1, 0, 1, 1, 2, 0, 1, 3, 2, 1, 0, 2, 1, 0, 1, 2, 3,
  ]

  for (let i = 0; i < cols; i += 1) {
    const hSteps = stepHeights[i % stepHeights.length]
    const waveOffset = Math.floor((Math.sin(i * 0.27) + 1) * 0.8)
    const total = Math.min(4, hSteps + (i % 7 === 0 ? 1 : 0))
    if (total > 0) {
      blocks.push({
        x: i * cell,
        y: 60 - total * cell,
        w: cell,
        h: total * cell,
        o: 1,
      })
    }
    // Отдельные парящие пиксели чуть выше линии эрозии
    const hash = (i * 37 + 13) % 19
    if (hash === 0 || hash === 5) {
      const floatY = Math.max(0, 60 - (total + 1 + waveOffset) * cell)
      blocks.push({
        x: i * cell,
        y: floatY,
        w: cell,
        h: cell,
        o: hash === 0 ? 0.92 : 0.48,
      })
    }
    if (hash === 11) {
      blocks.push({
        x: i * cell,
        y: Math.max(0, 60 - (total + 2) * cell),
        w: cell,
        h: cell,
        o: 0.72,
      })
    }
  }

  return (
    <div className="gm-hero-dissolve" aria-hidden="true">
      <svg
        className="gm-hero-dissolve-svg"
        viewBox="0 0 1440 76"
        preserveAspectRatio="xMidYMax slice"
        shapeRendering="crispEdges"
      >
        {blocks.map((block, index) => (
          <rect
            key={index}
            x={block.x}
            y={block.y}
            width={block.w}
            height={block.h}
            fill="var(--gm-canvas)"
            fillOpacity={block.o}
          />
        ))}
      </svg>
    </div>
  )
}

/**
 * Завершающая зелёная пиксельная травяная кромка (~76px) с тихой надписью GupkaMentor.
 */
export function FooterGrassFringe() {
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

    // Второй ряд светлой пиксельной фактуры внутри полосы травы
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
    // Редкие высокие пиксели-травинки и цветочные искорки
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
    <div className="gm-footer-fringe" aria-hidden="true">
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
    </div>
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

  // Ступенчатый пиксельный контур-капсула (без сглаженных кривых Безье)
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
 */
export function DiscoveryWordGrid() {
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
      {/* Десктопная пиксельная матрица (>= 920px) */}
      <div className="gm-discovery-desktop">
        <svg
          className="gm-discovery-svg"
          viewBox={`0 0 ${width} ${height}`}
          width={width}
          height={height}
          role="group"
          aria-label="Ключевые методы PDLC в GupkaMentor: ИКР, Интервью, SMARTER, FTS5, Canvas, Бэклог, Story Map, Спринт, BYOK"
        >
          {/* Подсветка букв матрицы */}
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

          {/* Ступенчатые пиксельные капсулы поверх слов */}
          {DISCOVERY_CAPSULES.map(cap => {
            const isPinned = pinnedId === cap.id
            const isSelected = activeId === cap.id
            return (
              <path
                key={cap.id}
                d={buildSteppedCapsulePath(cap, cellW, cellH)}
                className={`gm-discovery-capsule${isSelected ? ' is-active' : ''}`}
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

      {/* Компактная сетка для экранов уже 920px */}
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
