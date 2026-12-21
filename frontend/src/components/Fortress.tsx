import { useEffect, useId, useMemo, useState, type KeyboardEvent, type ReactNode } from 'react'
import { ArrowRight } from 'lucide-react'

import type { SecurityScore } from '../services/api'
import {
  buildFortress,
  shouldCelebrate,
  type Fortress as FortressModel,
  type FortressPage,
  type PartId,
  type RiskLevel,
  type WallState,
} from '../utils/fortress'
import { type ScoreBand } from '../utils/score'
import { useWorkspace } from '../workspace'

// The drawing is 800 × 440 units and scales to the card. All shapes are plain
// SVG; animations are CSS (index.css) and switch off with reduced motion.
const W = 800
const H = 440
const GROUND = 330
const WALL_TOP = 262
const KEEP = { left: 360, right: 440, top: 150 }
const SIDE_WIDTH = 316 // from each side of the keep to the edge of the wall area
const MAX_SECTION_WIDTH = 40
const TOWER_TOP = 132 // tip of a watchtower's roof

// Stone is lit from the left: a light face, a shadow side and mortar lines.
const STONE = '#a9b6c8'
const STONE_LIGHT = '#cbd5e1'
const STONE_SHADOW = '#64748b'
const MORTAR = '#5b6b80'
const OPENING = '#0f172a'
const LAMP = '#fcd34d'
const SCAFFOLD = '#d97706'

interface Scenery {
  sky: [string, string, string]
  far: string // distant hills
  near: string // nearer hills
  grass: [string, string]
}

const SCENERY: Record<ScoreBand, Scenery> = {
  weak: { sky: ['#06080f', '#141626', '#2b2840'], far: '#1f2133', near: '#161b27', grass: ['#1a2a22', '#0c1511'] },
  fair: { sky: ['#0b1220', '#1e293b', '#4b5a70'], far: '#2c3b50', near: '#1e2c39', grass: ['#1d3529', '#0e1c16'] },
  good: { sky: ['#040a1c', '#0b1f42', '#1f5a7a'], far: '#173350', near: '#10283c', grass: ['#18412f', '#0b1f17'] },
  strong: { sky: ['#1e1b4b', '#9d3c5a', '#f59e0b'], far: '#6b2f5a', near: '#3d2145', grass: ['#224a31', '#10261a'] },
}

const FLAGS: Record<ScoreBand, string | null> = {
  weak: null,
  fair: '#fbbf24',
  good: '#34d399',
  strong: '#fde047',
}

const CAMP: Record<RiskLevel, { size: number; color: string }> = {
  critical: { size: 40, color: '#f87171' },
  high: { size: 32, color: '#fb923c' },
  medium: { size: 25, color: '#fbbf24' },
  low: { size: 19, color: '#94a3b8' },
}

const CAMP_SLOTS = [70, 730, 150, 650, 230, 570, 110, 690]
const TOWER_SLOTS = [235, 565, 150, 650]
const STARS = [
  [60, 40, 1.4], [120, 95, 1], [180, 30, 1.8], [250, 70, 1], [310, 25, 1.3], [380, 60, 1],
  [450, 35, 1.6], [520, 85, 1.1], [580, 30, 1], [700, 120, 1.4], [760, 50, 1.2], [30, 130, 1],
  [430, 110, 1], [280, 120, 1.2],
]
const TUFTS = [
  [40, 352], [120, 374], [205, 346], [290, 402], [520, 384], [605, 352], [690, 400], [762, 366], [330, 430], [480, 362],
]

const STORAGE_PREFIX = 'securityHub.fortress.lastScore.'

/** The fill for one of the shared gradients or patterns in <Defs>. */
const paint = (id: string, name: string) => `url(#${id}-${name})`

/** An arched opening (window or door) with its top at y. */
const arch = (x: number, y: number, width: number, height: number) => {
  const r = width / 2
  return `M${x} ${y + height} L${x} ${y + r} A${r} ${r} 0 0 1 ${x + width} ${y + r} L${x + width} ${y + height} Z`
}

function readNumber(key: string): number | null {
  try {
    const value = window.localStorage.getItem(key)
    return value === null || value === '' || Number.isNaN(Number(value)) ? null : Number(value)
  } catch {
    return null
  }
}

function writeNumber(key: string, value: number) {
  try {
    window.localStorage.setItem(key, String(value))
  } catch {
    // Storage can be unavailable (private mode); the fortress still works.
  }
}

// -----------------------------------------
// Layout
// -----------------------------------------

interface Section {
  index: number
  state: WallState
  x: number
  width: number
}

/** Wall sections alternate right and left of the keep, building outwards. */
function layoutWall(wall: WallState[]): Section[] {
  const perSide = Math.max(1, Math.ceil(wall.length / 2))
  const width = Math.min(MAX_SECTION_WIDTH, SIDE_WIDTH / perSide)
  return wall.map((state, index) => {
    const position = Math.floor(index / 2)
    const right = index % 2 === 0
    const x = right ? KEEP.right + position * width : KEEP.left - (position + 1) * width
    return { index, state, x, width }
  })
}

function wallSpan(sections: Section[]): [number, number] {
  if (sections.length === 0) return [KEEP.left, KEEP.right]
  return [Math.min(...sections.map((s) => s.x)), Math.max(...sections.map((s) => s.x + s.width))]
}

// -----------------------------------------
// Pieces
// -----------------------------------------

/** Gradients and the brick pattern every piece shares. */
function Defs({ band, id }: { band: ScoreBand; id: string }) {
  const { sky, grass } = SCENERY[band]
  return (
    <defs>
      <linearGradient id={`${id}-sky`} gradientUnits="userSpaceOnUse" x1="0" y1="0" x2="0" y2={GROUND - 90}>
        <stop offset="0%" stopColor={sky[0]} />
        <stop offset="60%" stopColor={sky[1]} />
        <stop offset="100%" stopColor={sky[2]} />
      </linearGradient>
      <radialGradient id={`${id}-glow`}>
        <stop offset="0%" stopColor={LAMP} stopOpacity="0.9" />
        <stop offset="100%" stopColor={LAMP} stopOpacity="0" />
      </radialGradient>
      <radialGradient id={`${id}-moonglow`}>
        <stop offset="0%" stopColor="#e2e8f0" stopOpacity="0.35" />
        <stop offset="100%" stopColor="#e2e8f0" stopOpacity="0" />
      </radialGradient>
      <linearGradient id={`${id}-grass`} x1="0" y1="0" x2="0" y2="1">
        <stop offset="0%" stopColor={grass[0]} />
        <stop offset="100%" stopColor={grass[1]} />
      </linearGradient>
      <linearGradient id={`${id}-face`} x1="0" y1="0" x2="0" y2="1">
        <stop offset="0%" stopColor={STONE_LIGHT} />
        <stop offset="100%" stopColor="#8392a8" />
      </linearGradient>
      <linearGradient id={`${id}-keep`} x1="0" y1="0" x2="1" y2="0">
        <stop offset="0%" stopColor={STONE_LIGHT} />
        <stop offset="60%" stopColor={STONE} />
        <stop offset="100%" stopColor={STONE_SHADOW} />
      </linearGradient>
      <linearGradient id={`${id}-tower`} x1="0" y1="0" x2="1" y2="0">
        <stop offset="0%" stopColor="#56657c" />
        <stop offset="35%" stopColor="#8a99ae" />
        <stop offset="100%" stopColor="#3a4658" />
      </linearGradient>
      <linearGradient id={`${id}-roof`} x1="0" y1="0" x2="1" y2="0">
        <stop offset="0%" stopColor="#3b4d6b" />
        <stop offset="40%" stopColor="#5a6f93" />
        <stop offset="100%" stopColor="#1e293b" />
      </linearGradient>
      <linearGradient id={`${id}-water`} x1="0" y1="0" x2="0" y2="1">
        <stop offset="0%" stopColor="#22a3c3" />
        <stop offset="100%" stopColor="#0e5a73" />
      </linearGradient>
      <pattern id={`${id}-bricks`} width={22} height={14} patternUnits="userSpaceOnUse">
        <path d="M0 0.5H22M0 7.5H22M11 0.5V7.5M0.5 7.5V14" stroke={MORTAR} strokeWidth={0.8} opacity={0.35} fill="none" />
      </pattern>
    </defs>
  )
}

function Cloud({ x, y, scale, fill, rim }: { x: number; y: number; scale: number; fill: string; rim: string }) {
  const shape = (dy: number, color: string) => (
    <g fill={color} transform={`translate(${x} ${y + dy}) scale(${scale})`}>
      <ellipse cx={0} cy={0} rx={62} ry={15} />
      <circle cx={-26} cy={-8} r={18} />
      <circle cx={4} cy={-16} r={24} />
      <circle cx={32} cy={-6} r={16} />
    </g>
  )
  return (
    <>
      {shape(-2.5, rim)}
      {shape(0, fill)}
    </>
  )
}

function Sky({ band, id }: { band: ScoreBand; id: string }) {
  return (
    <>
      <rect width={W} height={H} fill={paint(id, 'sky')} />

      {band === 'strong' && (
        <>
          <circle cx={610} cy={GROUND - 118} r={170} fill={paint(id, 'glow')} opacity={0.45} />
          <circle cx={610} cy={GROUND - 118} r={34} fill={LAMP} />
          <g fill="#fbcfe8" opacity={0.25}>
            <ellipse cx={170} cy={92} rx={120} ry={6} />
            <ellipse cx={230} cy={108} rx={70} ry={4} />
            <ellipse cx={610} cy={118} rx={130} ry={6} />
            <ellipse cx={560} cy={72} rx={70} ry={4} />
          </g>
        </>
      )}

      {band === 'good' && (
        <>
          {STARS.map(([x, y, r]) => (
            <circle key={`${x}-${y}`} cx={x} cy={y} r={r} fill="#e2e8f0" opacity={0.85} />
          ))}
          <circle cx={660} cy={66} r={52} fill={paint(id, 'moonglow')} />
          <circle cx={660} cy={66} r={20} fill="#e5e7eb" />
          <circle cx={653} cy={60} r={4} fill="#cbd5e1" />
          <circle cx={667} cy={73} r={3} fill="#cbd5e1" />
          <circle cx={664} cy={57} r={2} fill="#cbd5e1" />
        </>
      )}

      {band === 'fair' && (
        <g opacity={0.9}>
          <Cloud x={180} y={78} scale={1.2} fill="#3b4a5f" rim="#56657c" />
          <Cloud x={610} y={96} scale={1.4} fill="#3b4a5f" rim="#56657c" />
          <Cloud x={420} y={50} scale={0.7} fill="#334155" rim="#4b5a70" />
        </g>
      )}

      {band === 'weak' && (
        <>
          <Cloud x={160} y={70} scale={1.5} fill="#1b1a2b" rim="#2b2940" />
          <Cloud x={420} y={48} scale={1.2} fill="#1f1e31" rim="#2b2940" />
          <Cloud x={650} y={82} scale={1.7} fill="#1b1a2b" rim="#2b2940" />
          <g stroke="#64748b" strokeWidth={1.2} opacity={0.5} className="fortress-rain">
            {Array.from({ length: 28 }, (_, i) => (
              <line key={i} x1={20 + i * 28} y1={100 + (i % 4) * 12} x2={12 + i * 28} y2={124 + (i % 4) * 12} />
            ))}
          </g>
        </>
      )}
    </>
  )
}

function Hills({ band }: { band: ScoreBand }) {
  const { far, near } = SCENERY[band]
  return (
    <>
      <path
        d={`M0 ${GROUND - 62} C 90 ${GROUND - 112}, 170 ${GROUND - 72}, 250 ${GROUND - 90} S 420 ${GROUND - 128}, 520 ${GROUND - 86} S 700 ${GROUND - 114}, 800 ${GROUND - 72} L800 ${GROUND} L0 ${GROUND} Z`}
        fill={far}
      />
      <path
        d={`M0 ${GROUND - 26} C 120 ${GROUND - 62}, 220 ${GROUND - 32}, 320 ${GROUND - 42} S 520 ${GROUND - 64}, 620 ${GROUND - 38} S 760 ${GROUND - 52}, 800 ${GROUND - 32} L800 ${GROUND} L0 ${GROUND} Z`}
        fill={near}
      />
      {/* A few pines at the edges, past the end of the wall. */}
      <g fill="#000" opacity={0.25}>
        {[[14, 0], [30, 6], [48, 2], [752, 4], [770, -2], [788, 6]].map(([x, dy]) => (
          <path key={x} d={`M${x - 8} ${GROUND - 20 + dy} L${x} ${GROUND - 50 + dy} L${x + 8} ${GROUND - 20 + dy} Z`} />
        ))}
      </g>
    </>
  )
}

function Ground({ band, id }: { band: ScoreBand; id: string }) {
  return (
    <>
      <rect x={0} y={GROUND - 4} width={W} height={H - GROUND + 4} fill={paint(id, 'grass')} />
      {/* The path down from the gate. */}
      <path d={`M382 ${GROUND} L418 ${GROUND} L478 ${H} L322 ${H} Z`} fill="#4a4030" opacity={0.45} />
      <g stroke="#4d7a5c" strokeWidth={1.3} fill="none" opacity={0.6}>
        {TUFTS.map(([x, y]) => (
          <path key={`${x}-${y}`} d={`M${x} ${y} l2 -7 M${x + 3} ${y} l1 -9 M${x + 6} ${y} l-1 -6`} />
        ))}
      </g>
      {band === 'strong' && (
        <>
          <rect x={20} y={GROUND + 4} width={W - 40} height={14} rx={7} fill={paint(id, 'water')} />
          <g stroke="#a5f3fc" strokeWidth={1} opacity={0.45}>
            {[90, 210, 300, 520, 610, 700].map((x) => (
              <line key={x} x1={x} y1={GROUND + 10} x2={x + 18} y2={GROUND + 10} />
            ))}
          </g>
        </>
      )}
    </>
  )
}

function Keep({ band, id }: { band: ScoreBand; id: string }) {
  const flag = FLAGS[band]
  const { left, right, top } = KEEP
  const width = right - left
  const lit = band !== 'weak'
  // Portcullis bars stop at the curve of the gate arch (centre 400, 300; radius 19).
  const archTop = (x: number) => 300 - Math.sqrt(Math.max(0, 19 * 19 - (x - 400) ** 2)) + 1
  return (
    <g aria-hidden="true">
      <rect x={left} y={top} width={width} height={GROUND - top} fill={paint(id, 'keep')} />
      <rect x={left} y={top} width={width} height={GROUND - top} fill={paint(id, 'bricks')} />

      {/* Battlements jutting out on corbels. */}
      {Array.from({ length: 7 }, (_, i) => (
        <rect key={i} x={left + 4 + i * 12} y={top + 4} width={5} height={6} fill={STONE_SHADOW} />
      ))}
      <rect x={left - 6} y={top - 6} width={width + 12} height={10} fill={paint(id, 'keep')} />
      <rect x={left - 6} y={top - 6} width={width + 12} height={2} fill={STONE_LIGHT} />
      {Array.from({ length: 5 }, (_, i) => (
        <rect key={i} x={left - 6 + i * 20} y={top - 18} width={12} height={12} fill={paint(id, 'keep')} />
      ))}

      {/* Windows: lit unless the score needs work. */}
      {lit && <circle cx={400} cy={192} r={22} fill={paint(id, 'glow')} opacity={0.5} />}
      <path d={arch(393, 178, 14, 26)} fill={lit ? LAMP : OPENING} />
      <rect x={391} y={204} width={18} height={3} fill={STONE_LIGHT} />
      {[372, 425].map((x) => (
        <rect key={x} x={x} y={232} width={3} height={12} rx={1.5} fill={OPENING} />
      ))}

      {/* Gate: a stone arch, the portcullis down unless the score is Strong. */}
      <path d={arch(376, 276, 48, GROUND - 276)} fill={STONE_SHADOW} />
      <path d={arch(381, 281, 38, GROUND - 281)} fill={OPENING} />
      {band === 'strong' ? (
        <>
          <path d={arch(381, 281, 38, GROUND - 281)} fill="#f59e0b" opacity={0.3} />
          <g stroke="#475569" strokeWidth={1.6}>
            {[388, 400, 412].map((x) => <line key={x} x1={x} y1={archTop(x)} x2={x} y2={290} />)}
          </g>
          <rect x={378} y={GROUND} width={44} height={20} fill="#92400e" />
          <g stroke="#78350f" strokeWidth={1}>
            {[GROUND + 5, GROUND + 10, GROUND + 15].map((y) => <line key={y} x1={378} y1={y} x2={422} y2={y} />)}
          </g>
          <g stroke="#475569" strokeWidth={1}>
            <line x1={381} y1={300} x2={379} y2={GROUND + 18} />
            <line x1={419} y1={300} x2={421} y2={GROUND + 18} />
          </g>
        </>
      ) : (
        <g stroke="#475569" strokeWidth={1.6}>
          {[386, 393, 400, 407, 414].map((x) => <line key={x} x1={x} y1={archTop(x)} x2={x} y2={GROUND} />)}
          {[294, 306, 318].map((y) => {
            const half = y < 300 ? Math.sqrt(19 * 19 - (300 - y) ** 2) : 19
            return <line key={y} x1={400 - half} y1={y} x2={400 + half} y2={y} />
          })}
        </g>
      )}

      {/* Flag on the keep; hanging banners when the score is Strong. */}
      <line x1={400} y1={top - 18} x2={400} y2={top - 70} stroke="#cbd5e1" strokeWidth={2} />
      <circle cx={400} cy={top - 71} r={2.5} fill="#fde68a" />
      {flag && (
        <path
          className="fortress-flag"
          d={`M401 ${top - 68} q 9 -4 18 1 t 18 1 v 16 q -9 -4 -18 -1 t -18 -1 z`}
          fill={flag}
        />
      )}
      {band === 'strong' &&
        [left + 5, right - 17].map((x) => (
          <g key={x}>
            <path d={`M${x} ${top + 14} h12 v34 l-6 -6 l-6 6 z`} fill="#be123c" />
            <circle cx={x + 6} cy={top + 28} r={3} fill="#fde047" />
          </g>
        ))}
    </g>
  )
}

function WallSection({ section, build, id }: { section: Section; build: boolean; id: string }) {
  const { x, width, state, index } = section
  const inner = { x: x + 1, width: width - 2 }
  const height = GROUND - WALL_TOP
  const animation = build ? { className: 'fortress-build', style: { animationDelay: `${index * 45}ms` } } : {}

  switch (state) {
    case 'in_place': {
      const merlons = Math.max(1, Math.round(inner.width / 13))
      const slot = inner.width / merlons
      return (
        <g {...animation}>
          <rect x={inner.x} y={WALL_TOP} width={inner.width} height={height} fill={paint(id, 'face')} />
          <rect x={inner.x} y={WALL_TOP} width={inner.width} height={height} fill={paint(id, 'bricks')} />
          {Array.from({ length: merlons }, (_, i) => (
            <rect key={i} x={inner.x + i * slot + slot * 0.18} y={WALL_TOP - 10} width={slot * 0.64} height={10} fill={STONE} />
          ))}
          <rect x={inner.x} y={WALL_TOP - 1} width={inner.width} height={4} fill={STONE_LIGHT} />
          <rect x={inner.x} y={WALL_TOP + 3} width={inner.width} height={3} fill="#000" opacity={0.15} />
          {inner.width >= 22 && <rect x={x + width / 2 - 1.5} y={WALL_TOP + 20} width={3} height={11} rx={1.5} fill={OPENING} />}
          <rect x={inner.x + inner.width - 2} y={WALL_TOP} width={2} height={height} fill="#000" opacity={0.12} />
          <rect x={inner.x} y={GROUND - 5} width={inner.width} height={5} fill="#000" opacity={0.18} />
        </g>
      )
    }
    case 'needs_improvement':
      return (
        <g>
          {/* Half-built: lower courses up, a few loose blocks on top, scaffolding round it. */}
          <rect x={inner.x} y={WALL_TOP + 16} width={inner.width} height={height - 16} fill={paint(id, 'face')} opacity={0.85} />
          <rect x={inner.x} y={WALL_TOP + 16} width={inner.width} height={height - 16} fill={paint(id, 'bricks')} />
          <rect x={inner.x} y={WALL_TOP + 10} width={inner.width * 0.45} height={6} fill={STONE} />
          <path
            d={`M${x + width * 0.4} ${WALL_TOP + 18} l${width * 0.2} 14 l${-width * 0.15} 12 l${width * 0.2} 16`}
            stroke={OPENING}
            strokeWidth={1.5}
            fill="none"
          />
          <g stroke={SCAFFOLD} strokeWidth={1.8}>
            <line x1={x + 3} y1={WALL_TOP - 6} x2={x + 3} y2={GROUND} />
            <line x1={x + width - 3} y1={WALL_TOP - 6} x2={x + width - 3} y2={GROUND} />
            <line x1={x + 3} y1={GROUND - 4} x2={x + width - 3} y2={WALL_TOP + 8} strokeWidth={1.2} />
          </g>
          <rect x={x + 1} y={WALL_TOP + 5} width={width - 2} height={3} fill={SCAFFOLD} />
          <rect x={x + 1} y={WALL_TOP + 36} width={width - 2} height={3} fill={SCAFFOLD} />
        </g>
      )
    case 'not_in_place':
      return (
        <g>
          {/* A broken stub with rubble: the wall is open here. */}
          <path
            d={`M${inner.x} ${GROUND} L${inner.x} ${GROUND - 24} L${x + width * 0.3} ${GROUND - 14} L${x + width * 0.55} ${GROUND - 22} L${x + width * 0.75} ${GROUND - 9} L${inner.x + inner.width} ${GROUND - 16} L${inner.x + inner.width} ${GROUND} Z`}
            fill={paint(id, 'face')}
            opacity={0.8}
          />
          {[
            [0.12, 2, 0.24],
            [0.5, 4, 0.3],
            [0.34, 8, 0.18],
          ].map(([at, dy, size]) => (
            <g key={at}>
              <rect x={x + width * at} y={GROUND + dy} width={width * size} height={5} rx={1.5} fill={STONE} opacity={0.8} />
              <rect x={x + width * at} y={GROUND + dy} width={width * size} height={1.5} rx={0.75} fill={STONE_LIGHT} opacity={0.8} />
            </g>
          ))}
        </g>
      )
    case 'not_assessed':
      return (
        <rect
          x={inner.x + 1}
          y={WALL_TOP + 1}
          width={inner.width - 2}
          height={height - 2}
          fill={STONE}
          fillOpacity={0.06}
          stroke="#7c8ba1"
          strokeDasharray="4 3"
        />
      )
  }
}

function Towers({ devices, build, band, id }: { devices: NonNullable<FortressModel['devices']>; build: boolean; band: ScoreBand; id: string }) {
  const flag = FLAGS[band]
  const lit = devices.lit > 0
  return (
    <>
      {TOWER_SLOTS.slice(0, devices.towers).map((cx, i) => (
        <g key={cx} className={build ? 'fortress-build' : undefined} style={build ? { animationDelay: `${300 + i * 120}ms` } : undefined}>
          <rect x={cx - 15} y={174} width={30} height={WALL_TOP - 174} fill={paint(id, 'tower')} />
          <rect x={cx - 15} y={174} width={30} height={WALL_TOP - 174} fill={paint(id, 'bricks')} />
          <rect x={cx - 18} y={166} width={36} height={9} fill={paint(id, 'tower')} />
          <rect x={cx - 18} y={175} width={36} height={2} fill="#000" opacity={0.2} />
          <path d={`M${cx - 21} 168 L${cx} ${TOWER_TOP} L${cx + 21} 168 Z`} fill={paint(id, 'roof')} />
          <line x1={cx} y1={TOWER_TOP} x2={cx} y2={TOWER_TOP - 12} stroke="#cbd5e1" strokeWidth={1.5} />
          {flag && <path d={`M${cx + 1} ${TOWER_TOP - 12} l11 3 l-11 3 z`} fill={flag} />}
          {lit && <circle cx={cx} cy={195} r={14} fill={paint(id, 'glow')} opacity={0.55} />}
          <path d={arch(cx - 5, 186, 10, 17)} fill={lit ? LAMP : OPENING} />
        </g>
      ))}
    </>
  )
}

function Lanterns({ devices, span, build, id }: { devices: NonNullable<FortressModel['devices']>; span: [number, number]; build: boolean; id: string }) {
  const count = devices.lit + devices.dark
  if (count === 0) return null
  const [from, to] = [Math.min(span[0], 90), Math.max(span[1], 710)]
  const y = WALL_TOP - 26
  const points = Array.from({ length: count }, (_, i) => ({
    x: from + ((i + 0.5) / count) * (to - from),
    y,
    lit: i < devices.lit,
  }))
  // The string sags a little between each pair of lanterns.
  const string = points
    .map((p, i) => (i === 0 ? `M${p.x} ${p.y - 6}` : `Q${(points[i - 1].x + p.x) / 2} ${p.y + 2} ${p.x} ${p.y - 6}`))
    .join(' ')
  return (
    <>
      <path d={string} fill="none" stroke="#334155" strokeWidth={1.2} />
      {points.map((p, i) => (
        <g key={i} className={build && p.lit ? 'fortress-light' : undefined} style={build ? { animationDelay: `${600 + i * 60}ms` } : undefined}>
          {p.lit && <circle cx={p.x} cy={p.y} r={13} fill={paint(id, 'glow')} opacity={0.7} />}
          <circle cx={p.x} cy={p.y} r={4.5} fill={p.lit ? LAMP : '#1e293b'} stroke={p.lit ? '#fef3c7' : '#64748b'} strokeWidth={1} />
        </g>
      ))}
    </>
  )
}

function Camps({ camps, more, id }: { camps: RiskLevel[]; more: number; id: string }) {
  return (
    <>
      {camps.map((level, i) => {
        const { size, color } = CAMP[level]
        const cx = CAMP_SLOTS[i]
        const base = i % 4 < 2 ? 412 : 392
        const apex = base - size
        const fire = level === 'critical' || level === 'high'
        const fx = cx + size * 0.72
        return (
          <g key={i}>
            {level === 'critical' && (
              <g>
                <Cloud x={cx} y={apex - 26} scale={0.6} fill="#334155" rim="#475569" />
                <path d={`M${cx + 2} ${apex - 22} l-6 12 h6 l-4 12 l12 -16 h-6 l4 -8 z`} fill="#fde047" />
              </g>
            )}
            <ellipse cx={cx} cy={base + 1} rx={size * 0.7} ry={3.5} fill="#000" opacity={0.3} />
            <path d={`M${cx - size / 2} ${base} L${cx} ${apex} L${cx + size / 2} ${base} Z`} fill={color} />
            <path d={`M${cx} ${apex} L${cx + size / 2} ${base} L${cx} ${base} Z`} fill="#000" opacity={0.22} />
            <path d={`M${cx} ${base - size * 0.55} L${cx - size * 0.13} ${base} L${cx + size * 0.13} ${base} Z`} fill="#1e293b" />
            <line x1={cx} y1={apex} x2={cx} y2={apex - 8} stroke="#e2e8f0" strokeWidth={1.2} />
            <path d={`M${cx} ${apex - 8} l7 2 l-7 2 z`} fill={color} />
            {fire && (
              <g>
                <circle cx={fx} cy={base - 4} r={12} fill={paint(id, 'glow')} opacity={0.6} />
                <path d={`M${fx - 4} ${base} q -1 -6 4 -11 q 0 5 4 7 q 1 3 -1 4 z`} fill="#fb923c" />
                <path d={`M${fx - 1.5} ${base} q 0 -4 2 -6 q 1 3 2 6 z`} fill="#fde047" />
                <line x1={fx - 6} y1={base + 1} x2={fx + 6} y2={base - 1} stroke="#78350f" strokeWidth={2} />
              </g>
            )}
          </g>
        )
      })}
      {more > 0 && (
        <text x={CAMP_SLOTS[1] - 30} y={360} fill="#e2e8f0" fontSize={16} fontWeight={600}>
          +{more}
        </text>
      )}
    </>
  )
}

function Vines({ count, sections }: { count: number; sections: Section[] }) {
  if (count === 0) return null
  // Spread across the standing wall, or over the keep if there's no wall yet.
  const standing = sections.filter((s) => s.state !== 'not_in_place' && s.state !== 'not_assessed')
  const anchors =
    standing.length > 0
      ? Array.from({ length: count }, (_, j) => {
          const s = standing[Math.floor(((j + 0.5) / count) * standing.length)]
          return s.x + s.width / 2
        })
      : Array.from({ length: count }, (_, j) => KEEP.left + 10 + (j * 60) / Math.max(1, count - 1))
  return (
    <>
      {anchors.map((x, i) => (
        <g key={i}>
          <path
            d={`M${x} ${WALL_TOP - 4} q 7 12 0 22 q -7 12 0 22 q 7 10 0 22`}
            stroke="#16a34a"
            strokeWidth={2.4}
            fill="none"
          />
          {[6, 16, 28, 38, 50, 60].map((dy, k) => {
            const side = k % 2 === 0 ? 1 : -1
            return (
              <path
                key={dy}
                d={`M${x} ${WALL_TOP + dy} q ${side * 5} -5 ${side * 10} -1 q ${side * -5} 5 ${side * -10} 1 z`}
                fill={k % 3 === 0 ? '#86efac' : '#4ade80'}
              />
            )
          })}
        </g>
      ))}
    </>
  )
}

// -----------------------------------------
// Interactive parts
// -----------------------------------------

function Part({
  id,
  label,
  page,
  active,
  onActivate,
  onNavigate,
  interactive,
  children,
}: {
  id: PartId
  label: string
  page: FortressPage
  active: boolean
  onActivate: (id: PartId | null) => void
  onNavigate?: (page: FortressPage) => void
  interactive: boolean
  children: ReactNode
}) {
  if (!interactive || !onNavigate) return <g>{children}</g>

  function handleKey(event: KeyboardEvent<SVGGElement>) {
    if (event.key === 'Enter' || event.key === ' ') {
      event.preventDefault()
      onNavigate?.(page)
    }
  }

  return (
    <g
      role="button"
      tabIndex={0}
      aria-label={`${label}. Open ${page}.`}
      className={`fortress-part${active ? ' fortress-part-active' : ''}`}
      onMouseEnter={() => onActivate(id)}
      onMouseLeave={() => onActivate(null)}
      onFocus={() => onActivate(id)}
      onBlur={() => onActivate(null)}
      onClick={() => onNavigate(page)}
      onKeyDown={handleKey}
    >
      <title>{label}</title>
      {children}
    </g>
  )
}

// -----------------------------------------
// The scene
// -----------------------------------------

export function FortressScene({
  fortress,
  onNavigate,
  build = false,
  interactive = true,
  active = null,
  onActivate = () => {},
  title,
  describedBy,
  frame,
}: {
  fortress: FortressModel
  onNavigate?: (page: FortressPage) => void
  build?: boolean
  interactive?: boolean
  active?: PartId | null
  onActivate?: (id: PartId | null) => void
  title: string
  describedBy?: string
  /** Where to place it inside another drawing (a Wrapped card), instead of filling its container. */
  frame?: { x: number; y: number; width: number; height: number }
}) {
  const id = useId().replace(/:/g, '')
  const sections = useMemo(() => layoutWall(fortress.wall), [fortress.wall])
  const span = wallSpan(sections)
  const labelOf = (part: PartId) => fortress.parts.find((p) => p.id === part)

  const wallGroups = (['in_place', 'needs_improvement', 'not_in_place', 'not_assessed'] as WallState[])
    .map((state) => ({ state, part: labelOf(state), sections: sections.filter((s) => s.state === state) }))
    .filter((group) => group.part && group.sections.length > 0)

  const devicesPart = labelOf('devices')
  const risksPart = labelOf('risks')
  const overduePart = labelOf('overdue')
  const shared = { active: false, onActivate, onNavigate, interactive }

  return (
    <svg
      viewBox={`0 0 ${W} ${H}`}
      {...(frame ?? { className: 'block h-auto w-full' })}
      role="group"
      aria-label={title}
      aria-describedby={describedBy}
    >
      <Defs band={fortress.band} id={id} />
      <g aria-hidden="true">
        <Sky band={fortress.band} id={id} />
        <Hills band={fortress.band} />
        <Ground band={fortress.band} id={id} />
      </g>

      {/* Towers stand behind the wall; their focusable part comes after it (below). */}
      {fortress.devices && (
        <g className={active === 'devices' ? 'fortress-part-active' : undefined}>
          <Towers devices={fortress.devices} build={build} band={fortress.band} id={id} />
        </g>
      )}

      <Keep band={fortress.band} id={id} />

      {wallGroups.map(({ state, part, sections: group }) => (
        <Part {...shared} key={state} id={state} label={part!.label} page={part!.page} active={active === state}>
          {group.map((section) => (
            <WallSection key={section.index} section={section} build={build && state === 'in_place'} id={id} />
          ))}
        </Part>
      ))}

      {fortress.devices && devicesPart && (
        <Part {...shared} id="devices" label={devicesPart.label} page={devicesPart.page} active={active === 'devices'}>
          <Lanterns devices={fortress.devices} span={span} build={build} id={id} />
          {/* Hover areas over the towers drawn behind the wall. */}
          {TOWER_SLOTS.slice(0, fortress.devices.towers).map((cx) => (
            <rect key={cx} x={cx - 21} y={TOWER_TOP - 12} width={42} height={WALL_TOP - TOWER_TOP + 2} fill="transparent" />
          ))}
        </Part>
      )}

      {overduePart && (
        <Part {...shared} id="overdue" label={overduePart.label} page={overduePart.page} active={active === 'overdue'}>
          <Vines count={fortress.vines} sections={sections} />
        </Part>
      )}

      {risksPart && (
        <Part {...shared} id="risks" label={risksPart.label} page={risksPart.page} active={active === 'risks'}>
          <Camps camps={fortress.camps} more={fortress.moreCamps} id={id} />
        </Part>
      )}
    </svg>
  )
}

// -----------------------------------------
// Legend
// -----------------------------------------

const LEGEND: { label: string; swatch: ReactNode }[] = [
  { label: 'In place', swatch: <rect x={2} y={2} width={14} height={12} fill={STONE} /> },
  {
    label: 'Needs improvement',
    swatch: (
      <>
        <rect x={2} y={4} width={14} height={10} fill={STONE} opacity={0.6} />
        <line x1={3} y1={1} x2={3} y2={15} stroke={SCAFFOLD} strokeWidth={1.6} />
        <line x1={15} y1={1} x2={15} y2={15} stroke={SCAFFOLD} strokeWidth={1.6} />
      </>
    ),
  },
  { label: 'Not in place (gap)', swatch: <path d="M2 15 L2 7 L7 11 L11 6 L16 10 L16 15 Z" fill={STONE} opacity={0.75} /> },
  {
    label: 'Not assessed',
    swatch: <rect x={2.5} y={2.5} width={13} height={11} fill="none" stroke="#7c8ba1" strokeDasharray="3 2" />,
  },
  { label: 'Device check passing / failing', swatch: <><circle cx={5} cy={8} r={4} fill={LAMP} /><circle cx={13} cy={8} r={4} fill="#1e293b" stroke="#64748b" /></> },
  { label: 'Open risk', swatch: <path d="M2 15 L9 2 L16 15 Z" fill="#fb923c" /> },
  { label: 'Overdue action', swatch: <path d="M9 1 q 4 4 0 7 q -4 4 0 7" stroke="#16a34a" strokeWidth={2} fill="none" /> },
]

function Legend() {
  return (
    <ul className="mt-3 flex flex-wrap gap-x-4 gap-y-1.5 text-xs text-slate-400" aria-label="What the fortress shows">
      {LEGEND.map((item) => (
        <li key={item.label} className="flex items-center gap-1.5">
          <svg width={18} height={16} viewBox="0 0 18 16" aria-hidden="true">{item.swatch}</svg>
          {item.label}
        </li>
      ))}
    </ul>
  )
}

// -----------------------------------------
// The card on the Overview
// -----------------------------------------

export default function Fortress({
  score,
  onNavigate,
  viewer,
  headerAction,
}: {
  score: SecurityScore | null
  onNavigate: (page: FortressPage) => void
  /** Whose last visit to compare with (their email). */
  viewer: string
  headerAction?: ReactNode
}) {
  const { name } = useWorkspace()
  const headingId = useId()
  const summaryId = useId()
  const emptyId = useId().replace(/:/g, '')
  const [active, setActive] = useState<PartId | null>(null)
  const fortress = useMemo(() => (score ? buildFortress(score) : null), [score])

  const storageKey = STORAGE_PREFIX + viewer.toLowerCase()
  // Decided once, when the fortress first appears: did the score rise since last time?
  const [build] = useState(() => (score ? shouldCelebrate(readNumber(storageKey), score.score) : false))

  useEffect(() => {
    if (score) writeNumber(storageKey, score.score)
  }, [score, storageKey])

  const title = name ? `${name}'s fortress` : 'Your fortress'
  const activePart = fortress?.parts.find((part) => part.id === active)

  return (
    <section aria-labelledby={headingId} className="rounded-xl border border-slate-800 bg-[#0d1524] p-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 id={headingId} className="font-semibold text-white">{title}</h2>
          <p className="mt-0.5 text-xs text-slate-400">
            Drawn from your security score: what's recorded, not a guarantee.
          </p>
        </div>
        {headerAction}
      </div>

      {fortress ? (
        <>
          <div className="mt-4 overflow-hidden rounded-lg border border-slate-800">
            <FortressScene
              fortress={fortress}
              onNavigate={onNavigate}
              build={build}
              active={active}
              onActivate={setActive}
              title={`${title}. ${fortress.bandLabel}, score ${fortress.score}. Each part is a button.`}
              describedBy={summaryId}
            />
          </div>
          <p aria-live="polite" className="mt-3 min-h-6 text-sm text-slate-200">
            {activePart ? (
              <>
                {activePart.label}.{' '}
                <span className="text-cyan-300">Select to open {activePart.page}.</span>
              </>
            ) : (
              <span className="text-slate-400">
                Point at or tab to a part of the fortress to see what it shows, and select it to improve it.
              </span>
            )}
          </p>
          <p id={summaryId} className="sr-only">{fortress.summary}</p>
          <Legend />
          {build && (
            <p className="mt-2 text-sm font-medium text-emerald-300">
              Your score went up since your last visit, so your fortress grew.
            </p>
          )}
        </>
      ) : (
        <div className="mt-4">
          <div className="overflow-hidden rounded-lg border border-slate-800">
            <svg viewBox={`0 0 ${W} ${H}`} className="block h-auto w-full" aria-hidden="true">
              <Defs band="good" id={emptyId} />
              <Sky band="good" id={emptyId} />
              <Hills band="good" />
              <Ground band="good" id={emptyId} />
              <rect
                x={KEEP.left}
                y={KEEP.top}
                width={KEEP.right - KEEP.left}
                height={GROUND - KEEP.top}
                fill={STONE}
                fillOpacity={0.06}
                stroke="#94a3b8"
                strokeDasharray="6 5"
              />
            </svg>
          </div>
          <p className="mt-4 text-sm leading-6 text-slate-300">
            An empty hill, for now. Each control you assess becomes a section of wall, and the
            fortress grows as your score does.
          </p>
          <button
            type="button"
            onClick={() => onNavigate('Security Assessments')}
            className="mt-4 inline-flex items-center gap-2 rounded-lg bg-blue-600 px-4 py-2.5 text-sm font-semibold text-white hover:bg-blue-700"
          >
            Lay your first stone <ArrowRight size={16} aria-hidden="true" />
          </button>
        </div>
      )}
    </section>
  )
}

