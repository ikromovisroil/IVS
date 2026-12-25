import { useEffect, useState } from 'react'
import type { CSSProperties } from 'react'
import { currentSeason, isNewYear, useSeasonEnabled } from '../season'
import type { Season } from '../season'
import { SCENES, SHAPES } from './seasonShapes'
import './SeasonDecor.css'

const SIZE: Record<Season, number> = { winter: 15, spring: 18, summer: 13, autumn: 21 }

/** Chuqurlik: uzoqdagilar mayda, xira va sekin; yaqindagilar yirik va tezroq */
const DEPTHS = [
  { name: 'far', scale: 0.55, opacity: 0.5, seconds: 30 },
  { name: 'mid', scale: 1, opacity: 0.75, seconds: 21 },
  { name: 'far', scale: 0.7, opacity: 0.6, seconds: 26 },
  { name: 'near', scale: 1.5, opacity: 0.85, seconds: 15 },
]

/** 0..1 oralig'ida barqaror "tasodifiy" son: qayta chizilganda zarralar sakramaydi */
const rnd = (i: number, salt: number) => {
  const x = Math.sin(i * 127.1 + salt * 311.7) * 43758.5453
  return x - Math.floor(x)
}

function Particles({ season, count, salt }: { season: Season; count: number; salt: number }) {
  const shapes = SHAPES[season]
  return Array.from({ length: count }, (_, i) => {
    const n = i + salt
    const [shape, color] = shapes[Math.floor(rnd(n, 8) * shapes.length)]
    const depth = DEPTHS[i % DEPTHS.length]
    const fall = depth.seconds * (0.85 + rnd(n, 1) * 0.4)
    const sway = 5 + rnd(n, 9) * 5
    const style = {
      left: `${((i + rnd(n, 2)) / count) * 100}%`,
      width: SIZE[season] * depth.scale * (0.8 + rnd(n, 3) * 0.4),
      color,
      opacity: depth.opacity,
      '--ivs-fall': `${fall}s`,
      // Oltin kesim qadami: zarralar balandlik bo'yicha teng sochiladi, to'da bo'lib tushmaydi
      '--ivs-fall-at': `${-((n * 0.618034) % 1) * fall}s`,
      '--ivs-sway': `${sway}s`,
      '--ivs-sway-at': `${-rnd(n, 5) * sway * 2}s`,
      '--ivs-drift': `${(12 + rnd(n, 6) * 38) * (rnd(n, 7) > 0.5 ? 1 : -1)}px`,
      '--ivs-spin': `${20 + rnd(n, 4) * 100}deg`,
    } as CSSProperties
    return (
      <span key={i} className={`ivs-season-bit is-${depth.name}`} style={style}>
        <svg viewBox="0 0 24 24">{shape}</svg>
      </span>
    )
  })
}

const BULBS = ['#ff5a5f', '#ffd166', '#4be08a', '#6fc3ff', '#ff9df0']

/** Yangi yil chiroqlari: panel tepasida */
function Garland() {
  return (
    <div className="ivs-season-garland">
      {Array.from({ length: 6 }, (_, i) => (
        <svg key={i} viewBox="0 0 120 40">
          <path d="M0 2Q60 38 120 2" fill="none" stroke="rgba(255,255,255,.55)" strokeWidth="1.5" />
          {[0.12, 0.37, 0.63, 0.88].map((p, k) => {
            const bulb = i * 4 + k
            return (
              <ellipse
                key={p}
                className="ivs-season-bulb"
                cx={120 * p}
                cy={2 + 72 * p * (1 - p) + 6}
                rx="3.6"
                ry="5"
                fill={BULBS[bulb % BULBS.length]}
                style={{ animationDelay: `${-(bulb % 4) * 0.9}s` }}
              />
            )
          })}
        </svg>
      ))}
    </div>
  )
}

/**
 * Fasl bezagi: ekran ustidan sekin o'tadigan qor / gul / barg yoki quyosh nuri. Faqat ko'rinish — bosishga xalaqit bermaydi.
 * `panel` — kirish sahifasidagi rangli panel ichida (zichroq, pastida fasl manzarasi bilan).
 */
export default function SeasonDecor({ panel = false }: { panel?: boolean }) {
  const enabled = useSeasonEnabled()
  const [season] = useState(currentSeason)
  const [newYear] = useState(() => season === 'winter' && isNewYear(new Date()))

  useEffect(() => {
    if (panel) return
    const root = document.documentElement
    if (enabled) root.dataset.season = newYear ? 'newyear' : season
    else delete root.dataset.season
  }, [enabled, season, newYear, panel])

  if (!enabled) return null
  return (
    <div className={`ivs-season is-${season}${panel ? ' is-panel' : ''}`} aria-hidden="true">
      {season === 'summer' && <span className="ivs-season-sun" />}
      {panel && (
        <svg className="ivs-season-scene" viewBox="0 0 800 300" preserveAspectRatio="xMaxYMax slice">
          {SCENES[season]}
        </svg>
      )}
      {panel && newYear && <Garland />}
      <Particles season={season} count={panel ? 56 : 40} salt={panel ? 100 : 0} />
    </div>
  )
}
