const GRASS_CELL = 12
const GRASS_COLS = 120
const GRASS_CROWN_HEIGHTS = [
  1, 2, 1, 1, 2, 3, 2, 1, 1, 2, 1, 0, 1, 2, 3, 2, 1, 2, 1, 0,
  1, 1, 2, 3, 1, 2, 1, 1, 2, 2, 3, 1, 0, 1, 2, 2, 1, 3, 2, 1,
]

type GrassTuft = { x: number; y: number; w: number; h: number; fill: string }

function buildGrassTufts(): GrassTuft[] {
  const tufts: GrassTuft[] = []
  for (let i = 0; i < GRASS_COLS; i += 1) {
    const h = GRASS_CROWN_HEIGHTS[i % GRASS_CROWN_HEIGHTS.length]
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
        x: i * GRASS_CELL,
        y: 36 - h * GRASS_CELL,
        w: GRASS_CELL,
        h: h * GRASS_CELL + 4,
        fill: shade,
      })
    }

    if ((i * 7) % 3 === 0) {
      tufts.push({
        x: i * GRASS_CELL,
        y: 36 + ((i % 2) * GRASS_CELL),
        w: GRASS_CELL,
        h: GRASS_CELL,
        fill: 'var(--gm-grass-mid)',
      })
    }
    if ((i * 13) % 5 === 0) {
      tufts.push({
        x: i * GRASS_CELL,
        y: 48 + ((i % 2) * GRASS_CELL),
        w: GRASS_CELL,
        h: GRASS_CELL,
        fill: 'var(--gm-grass-deep)',
      })
    }
    if (i % 17 === 4) {
      tufts.push({
        x: i * GRASS_CELL,
        y: Math.max(0, 24 - h * GRASS_CELL),
        w: GRASS_CELL,
        h: GRASS_CELL,
        fill: 'var(--gm-grass-light)',
      })
    }
    if (i % 29 === 9) {
      tufts.push({
        x: i * GRASS_CELL,
        y: 28,
        w: 8,
        h: 8,
        fill: '#f4e06d',
      })
    }
  }
  return tufts.filter(tuft => !(tuft.x >= 600 && tuft.x < 840 && tuft.y >= 36))
}

const GRASS_TUFTS = buildGrassTufts()

/**
 * Завершающая зелёная пиксельная травяная кромка (~76px) с тихой надписью GupkaMentor.
 * Вынесена в отдельный лёгкий модуль без зависимости от motion/react для переиспользования на /faq и правовых страницах.
 */
export function FooterGrassFringe({ className = 'gm-footer-fringe' }: { className?: string }) {
  return (
    <div className={className} aria-hidden="true">
      <svg
        className="gm-footer-fringe-svg"
        viewBox="0 0 1440 76"
        preserveAspectRatio="xMidYMax slice"
        shapeRendering="crispEdges"
      >
        <rect x={0} y={36} width={1440} height={40} fill="var(--gm-grass-base)" />
        <rect x={0} y={60} width={1440} height={16} fill="var(--gm-grass-deep)" />
        {GRASS_TUFTS.map((tuft, index) => (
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
