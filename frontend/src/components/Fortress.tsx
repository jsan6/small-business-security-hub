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
import { pageName, useWorkspace } from '../workspace'

// The drawing is 800 × 440 units and scales to the card. It's a raised view,
// like a diorama: a ring of wall round a courtyard with the keep in the
// middle, and a moat round the whole thing. Shapes are plain SVG, drawn from
// back to front; animations are CSS (index.css) and stop with reduced motion.
const W = 800
const H = 440
const HORIZON = 196 // where the grass meets the hills
const CENTER = { x: 400, y: 262 } // middle of the courtyard
const RING = { rx: 232, ry: 62 } // outside of the wall
const THICK = 12 // wall thickness
const INNER = { rx: RING.rx - THICK, ry: RING.ry - (THICK * RING.ry) / RING.rx }
const WALL_H = 48
const GATE_SPAN = 26 // degrees of the ring taken by the gatehouse, at the front
const MOAT_OUT = { rx: 296, ry: 88 }
const MOAT_IN = { rx: 258, ry: 72 }
const KEEP = { left: 358, right: 442, base: 240, top: 76, dx: 24, dy: -14 }
const TOWER = { r: 17, h: 112, roof: 44 }
// Watchtowers stand on the ring: back left, back right, then front left, front right.
const TOWER_ANGLES = [235, 305, 155, 25]

// Stone is lit from the front left.
const STONE = '#a9b6c8'
const STONE_LIGHT = '#cbd5e1'
const STONE_SHADOW = '#64748b'
const ROOF_STONE = '#bcc7d6'
const MORTAR = '#5b6b80'
const OPENING = '#0f172a'
const LAMP = '#fcd34d'
const SCAFFOLD = '#d97706'
const WATER = '#1f9cc0'
const DRY = '#3b3024'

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
  critical: { size: 80, color: '#f87171' },
  high: { size: 64, color: '#fb923c' },
  medium: { size: 50, color: '#fbbf24' },
  low: { size: 38, color: '#94a3b8' },
}

// Where camps go (base of each tent), outside the moat, highest risks first.
const CAMP_SLOTS: [number, number][] = [
  [70, 332], [730, 332], [150, 426], [650, 426], [268, 432], [532, 432], [42, 412], [758, 412],
]
const STARS = [
  [60, 40, 1.4], [120, 95, 1], [180, 30, 1.8], [250, 70, 1], [310, 25, 1.3], [380, 60, 1],
  [450, 35, 1.6], [520, 85, 1.1], [580, 30, 1], [700, 120, 1.4], [760, 50, 1.2], [30, 130, 1],
  [430, 110, 1], [280, 120, 1.2],
]
const TUFTS = [
  [40, 250], [92, 384], [196, 398], [300, 422], [498, 420], [606, 396], [716, 386], [758, 252], [26, 300], [772, 300],
]
const WEAK_CLOUDS = [
  { x: 160, y: 70, scale: 1.5 },
  { x: 650, y: 82, scale: 1.7 },
]

const STORAGE_PREFIX = 'securityHub.fortress.lastScore.'

/** The fill for one of the shared gradients or patterns in <Defs>. */
const paint = (id: string, name: string) => `url(#${id}-${name})`

/** An arched opening (window or door) with its top at y. */
const arch = (x: number, y: number, width: number, height: number) => {
  const r = width / 2
  return `M${x} ${y + height} L${x} ${y + r} A${r} ${r} 0 0 1 ${x + width} ${y + r} L${x + width} ${y + height} Z`
}

type Point = [number, number]

const rad = (deg: number) => (deg * Math.PI) / 180

/** A point on an ellipse round the courtyard; 90° is the front (nearest), 270° the back. */
function onRing(ellipse: { rx: number; ry: number }, deg: number): Point {
  return [CENTER.x + ellipse.rx * Math.cos(rad(deg)), CENTER.y + ellipse.ry * Math.sin(rad(deg))]
}

function arc(ellipse: { rx: number; ry: number }, from: number, to: number): Point[] {
  const steps = Math.max(2, Math.ceil(Math.abs(to - from) / 4))
  return Array.from({ length: steps + 1 }, (_, i) => onRing(ellipse, from + ((to - from) * i) / steps))
}

const raise = (points: Point[], by: number): Point[] => points.map(([x, y]) => [x, y - by])
const poly = (points: Point[]) => points.map(([x, y]) => `${x.toFixed(1)},${y.toFixed(1)}`).join(' ')
const ringPath = (outer: { rx: number; ry: number }, inner: { rx: number; ry: number }) => {
  const e = ({ rx, ry }: { rx: number; ry: number }) =>
    `M${CENTER.x - rx} ${CENTER.y} a${rx} ${ry} 0 1 0 ${rx * 2} 0 a${rx} ${ry} 0 1 0 ${-rx * 2} 0 Z`
  return `${e(outer)} ${e(inner)}`
}

/** Blend two #rrggbb colours (t = 0 gives a, 1 gives b). */
function mix(a: string, b: string, t: number) {
  const parse = (hex: string) => [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16))
  const [x, y] = [parse(a), parse(b)]
  const clamped = Math.max(0, Math.min(1, t))
  return `rgb(${x.map((v, i) => Math.round(v + (y[i] - v) * clamped)).join(',')})`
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
  from: number
  to: number
  /** True for the near half of the ring, where the outside of the wall faces us. */
  front: boolean
}

/**
 * Wall sections go round the ring from the back, alternating right and left,
 * until the two sides meet the gatehouse at the front. The ring is always
 * closed: fewer controls make longer sections.
 */
function layoutWall(wall: WallState[]): Section[] {
  const side = 180 - GATE_SPAN / 2
  const right = Math.ceil(wall.length / 2)
  const left = Math.floor(wall.length / 2)
  return wall.map((state, index) => {
    const position = Math.floor(index / 2)
    const isRight = index % 2 === 0
    const span = side / (isRight ? right : left)
    const from = isRight ? 270 + position * span : 270 - (position + 1) * span
    const to = from + span
    return { index, state, from, to, front: Math.sin(rad((from + to) / 2)) > 0 }
  })
}

/** Nearer things are drawn later: sort by how far forward the middle is. */
const depth = (deg: number) => Math.sin(rad(deg))

interface SectionShape {
  base: Point[] // the bottom of the visible face
  face: Point[]
  roof: Point[]
  topEdge: Point[] // the top of the visible face
  tone: string
}

function shapeOf(section: Section, height: number): SectionShape {
  const visible = section.front ? RING : INNER
  const base = arc(visible, section.from, section.to)
  const topEdge = raise(base, height)
  const face = [...base, ...[...topEdge].reverse()]
  const roof = [...raise(arc(RING, section.from, section.to), height), ...raise(arc(INNER, section.to, section.from), height)]
  // Light comes from the front left: faces turned that way are lighter.
  const mid = rad((section.from + section.to) / 2)
  const normal: Point = section.front ? [Math.cos(mid), Math.sin(mid)] : [-Math.cos(mid), -Math.sin(mid)]
  const lit = normal[0] * -0.75 + normal[1] * 0.66
  const tone = mix('#5f6e84', '#d3dbe6', 0.5 + 0.42 * lit)
  return { base, face, roof, topEdge, tone }
}

/** Where a section can be pointed at: its face and the top of the wall. */
function hitArea(section: Section): Point[] {
  const lower = arc(section.front ? RING : INNER, section.from, section.to)
  const upper = raise(arc(section.front ? INNER : RING, section.to, section.from), WALL_H + 8)
  return [...lower, ...upper]
}

// -----------------------------------------
// Pieces
// -----------------------------------------

/** Gradients and the brick pattern every piece shares. */
function Defs({ band, id }: { band: ScoreBand; id: string }) {
  const { sky, grass } = SCENERY[band]
  return (
    <defs>
      <linearGradient id={`${id}-sky`} gradientUnits="userSpaceOnUse" x1="0" y1="0" x2="0" y2={HORIZON}>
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
      <linearGradient id={`${id}-grass`} gradientUnits="userSpaceOnUse" x1="0" y1={HORIZON} x2="0" y2={H}>
        <stop offset="0%" stopColor={grass[0]} />
        <stop offset="100%" stopColor={grass[1]} />
      </linearGradient>
      <linearGradient id={`${id}-keep`} x1="0" y1="0" x2="1" y2="0">
        <stop offset="0%" stopColor={STONE_LIGHT} />
        <stop offset="100%" stopColor={STONE} />
      </linearGradient>
      <linearGradient id={`${id}-tower`} x1="0" y1="0" x2="1" y2="0">
        <stop offset="0%" stopColor="#7d8ca2" />
        <stop offset="30%" stopColor="#c3cddb" />
        <stop offset="100%" stopColor="#47546a" />
      </linearGradient>
      <linearGradient id={`${id}-roof`} x1="0" y1="0" x2="1" y2="0">
        <stop offset="0%" stopColor="#4b6185" />
        <stop offset="35%" stopColor="#6b82aa" />
        <stop offset="100%" stopColor="#1e293b" />
      </linearGradient>
      <linearGradient id={`${id}-water`} gradientUnits="userSpaceOnUse" x1="0" y1={CENTER.y - MOAT_OUT.ry} x2="0" y2={CENTER.y + MOAT_OUT.ry}>
        <stop offset="0%" stopColor="#0e5a73" />
        <stop offset="100%" stopColor="#38bdf8" />
      </linearGradient>
      <pattern id={`${id}-bricks`} width={16} height={10} patternUnits="userSpaceOnUse">
        <path d="M0 0.5H16M0 5.5H16M8 0.5V5.5M0.5 5.5V10" stroke={MORTAR} strokeWidth={0.7} opacity={0.4} fill="none" />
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
          <circle cx={610} cy={118} r={150} fill={paint(id, 'glow')} opacity={0.45} />
          <circle cx={610} cy={118} r={32} fill={LAMP} />
          <g fill="#fbcfe8" opacity={0.25}>
            <ellipse cx={170} cy={72} rx={120} ry={6} />
            <ellipse cx={230} cy={88} rx={70} ry={4} />
            <ellipse cx={560} cy={52} rx={70} ry={4} />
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
          <Cloud x={180} y={70} scale={1.2} fill="#3b4a5f" rim="#56657c" />
          <Cloud x={620} y={84} scale={1.3} fill="#3b4a5f" rim="#56657c" />
        </g>
      )}

      {band === 'weak' && (
        <>
          {/* Rain falls from under each cloud. */}
          <g stroke="#7c8ba1" strokeWidth={1.2} opacity={0.55} className="fortress-rain">
            {WEAK_CLOUDS.flatMap(({ x, y, scale }) =>
              Array.from({ length: Math.round(8 * scale) }, (_, i) => {
                const rx = x - 52 * scale + (i * 104 * scale) / Math.round(8 * scale - 1)
                const top = y + 10 * scale + (i % 3) * 7
                return <line key={`${x}-${i}`} x1={rx} y1={top} x2={rx - 7} y2={top + 26} />
              }),
            )}
          </g>
          {WEAK_CLOUDS.map(({ x, y, scale }) => (
            <Cloud key={x} x={x} y={y} scale={scale} fill="#1b1a2b" rim="#2b2940" />
          ))}
        </>
      )}
    </>
  )
}

function Hills({ band }: { band: ScoreBand }) {
  const { far, near } = SCENERY[band]
  const g = HORIZON + 6
  return (
    <>
      <path
        d={`M0 ${g - 62} C 90 ${g - 104}, 170 ${g - 70}, 250 ${g - 86} S 420 ${g - 118}, 520 ${g - 82} S 700 ${g - 106}, 800 ${g - 70} L800 ${g} L0 ${g} Z`}
        fill={far}
      />
      <path
        d={`M0 ${g - 26} C 120 ${g - 56}, 220 ${g - 30}, 320 ${g - 38} S 520 ${g - 58}, 620 ${g - 36} S 760 ${g - 48}, 800 ${g - 30} L800 ${g} L0 ${g} Z`}
        fill={near}
      />
      <g fill="#000" opacity={0.25}>
        {[[14, 0], [30, 6], [48, 2], [752, 4], [770, -2], [788, 6]].map(([x, dy]) => (
          <path key={x} d={`M${x - 8} ${g - 14 + dy} L${x} ${g - 44 + dy} L${x + 8} ${g - 14 + dy} Z`} />
        ))}
      </g>
    </>
  )
}

/** The moat fills as the score rises: dry, puddles, mostly full, then full. */
// How full the moat is at each band, from a narrow channel to the brim.
const MOAT_LEVEL: Record<ScoreBand, number> = { weak: 0.35, fair: 0.6, good: 0.82, strong: 1 }
// How far the moat floor sits below the grass, so it reads as dug out.
const MOAT_DEPTH = 8

function Moat({ band, id }: { band: ScoreBand; id: string }) {
  const level = MOAT_LEVEL[band]
  const mid = { rx: (MOAT_OUT.rx + MOAT_IN.rx) / 2, ry: (MOAT_OUT.ry + MOAT_IN.ry) / 2 }
  const half = { rx: (MOAT_OUT.rx - MOAT_IN.rx) / 2, ry: (MOAT_OUT.ry - MOAT_IN.ry) / 2 }
  const water = ringPath(
    { rx: mid.rx + half.rx * level, ry: mid.ry + half.ry * level },
    { rx: mid.rx - half.rx * level, ry: mid.ry - half.ry * level },
  )
  // Shallow water lies on the floor; a full moat comes up to the grass.
  const waterDrop = MOAT_DEPTH * (1 - level)
  const trench = ringPath(MOAT_OUT, MOAT_IN)
  return (
    <g>
      <clipPath id={`${id}-moat`}>
        <path d={trench} clipRule="evenodd" />
      </clipPath>
      <g clipPath={`url(#${id}-moat)`}>
        {/* The far bank: what shows above the sunken floor. */}
        <path d={trench} fillRule="evenodd" fill="#2a2118" />
        <path d={trench} fillRule="evenodd" fill={DRY} transform={`translate(0 ${MOAT_DEPTH})`} />
        <path d={water} fillRule="evenodd" fill={paint(id, 'water')} transform={`translate(0 ${waterDrop})`} />
        {level >= 0.8 && (
          <g stroke="#a5f3fc" strokeWidth={1} opacity={0.5}>
            {[30, 60, 130, 160, 210, 330].map((deg) => {
              const [x, y] = onRing(mid, deg)
              return <line key={deg} x1={x - 9} y1={y + waterDrop} x2={x + 9} y2={y + waterDrop} />
            })}
          </g>
        )}
      </g>
      {/* The grass lip round both edges of the trench. */}
      <path d={trench} fillRule="evenodd" fill="none" stroke="#14532d" strokeOpacity={0.8} strokeWidth={2} />
    </g>
  )
}

function Ground({ band, id, castle = true }: { band: ScoreBand; id: string; castle?: boolean }) {
  return (
    <>
      <rect x={0} y={HORIZON} width={W} height={H - HORIZON} fill={paint(id, 'grass')} />
      <g stroke="#4d7a5c" strokeWidth={1.3} fill="none" opacity={0.6}>
        {TUFTS.map(([x, y]) => (
          <path key={`${x}-${y}`} d={`M${x} ${y} l2 -7 M${x + 3} ${y} l1 -9 M${x + 6} ${y} l-1 -6`} />
        ))}
      </g>
      {castle && (
        <>
          {/* The path from the gate, and the courtyard inside the walls. */}
          <path d={`M382 ${CENTER.y + MOAT_OUT.ry} L418 ${CENTER.y + MOAT_OUT.ry} L470 ${H} L330 ${H} Z`} fill="#4a4030" opacity={0.5} />
          <Moat band={band} id={id} />
          <ellipse cx={CENTER.x} cy={CENTER.y} rx={INNER.rx} ry={INNER.ry} fill="#3a3a2e" />
          <ellipse cx={CENTER.x} cy={CENTER.y + 4} rx={INNER.rx - 30} ry={INNER.ry - 12} fill="#45453a" opacity={0.6} />
        </>
      )}
    </>
  )
}

function Keep({ band, id }: { band: ScoreBand; id: string }) {
  const flag = FLAGS[band]
  const { left, right, base, top, dx, dy } = KEEP
  const width = right - left
  const lit = band !== 'weak'
  const merlons = 5
  return (
    <g aria-hidden="true">
      <ellipse cx={(left + right + dx) / 2} cy={base + 2} rx={(right - left) / 2 + 20} ry={7} fill="#000" opacity={0.3} />
      {/* Front face, the right side in shadow, and the roof. */}
      <rect x={left} y={top} width={width} height={base - top} fill={paint(id, 'keep')} />
      <rect x={left} y={top} width={width} height={base - top} fill={paint(id, 'bricks')} />
      <polygon points={poly([[right, base], [right + dx, base + dy], [right + dx, top + dy], [right, top]])} fill={STONE_SHADOW} />
      <polygon points={poly([[right, base], [right + dx, base + dy], [right + dx, top + dy], [right, top]])} fill={paint(id, 'bricks')} />
      <polygon points={poly([[left, top], [right, top], [right + dx, top + dy], [left + dx, top + dy]])} fill={ROOF_STONE} />
      {/* Battlements along the front and side. */}
      {Array.from({ length: merlons }, (_, i) => {
        const x = left + i * ((width - 10) / (merlons - 1))
        return (
          <g key={i}>
            <rect x={x} y={top - 11} width={10} height={11} fill={STONE_LIGHT} />
            <rect x={x} y={top - 11} width={10} height={2.5} fill="#e2e8f0" />
          </g>
        )
      })}
      {[0.33, 0.8].map((t) => (
        <polygon
          key={t}
          points={poly([
            [right + dx * t, top + dy * t], [right + dx * t + 6, top + dy * t - 3.5],
            [right + dx * t + 6, top + dy * t - 14.5], [right + dx * t, top + dy * t - 11],
          ])}
          fill={STONE}
        />
      ))}

      {/* Windows: lit unless the score needs work. */}
      {lit && <circle cx={400} cy={top + 46} r={24} fill={paint(id, 'glow')} opacity={0.5} />}
      <path d={arch(392, top + 32, 16, 30)} fill={lit ? LAMP : OPENING} />
      <rect x={389} y={top + 62} width={22} height={3} fill={STONE_LIGHT} />
      {[372, 425].map((x) => (
        <rect key={x} x={x} y={top + 92} width={3.5} height={14} rx={1.75} fill={OPENING} />
      ))}
      <path d={arch(388, base - 40, 24, 40)} fill={OPENING} />
      <path d={arch(391, base - 37, 18, 37)} fill={lit ? '#7c2d12' : '#1e293b'} />

      {/* Flag on the keep; hanging banners when the score is Strong. */}
      <line x1={412} y1={top + dy / 2 - 10} x2={412} y2={top - 64} stroke="#cbd5e1" strokeWidth={2} />
      <circle cx={412} cy={top - 65} r={2.5} fill="#fde68a" />
      {flag && (
        <path className="fortress-flag" d={`M413 ${top - 62} q 9 -4 18 1 t 18 1 v 16 q -9 -4 -18 -1 t -18 -1 z`} fill={flag} />
      )}
      {band === 'strong' &&
        [left + 6, right - 18].map((x) => (
          <g key={x}>
            <path d={`M${x} ${top + 10} h12 v36 l-6 -6 l-6 6 z`} fill="#be123c" />
            <circle cx={x + 6} cy={top + 25} r={3} fill="#fde047" />
          </g>
        ))}
    </g>
  )
}

function WallSection({ section, build, id }: { section: Section; build: boolean; id: string }) {
  const animation = build ? { className: 'fortress-build', style: { animationDelay: `${section.index * 45}ms` } } : {}

  switch (section.state) {
    case 'in_place': {
      const { face, roof, topEdge, tone } = shapeOf(section, WALL_H)
      // Battlements along the top of the visible face.
      const merlons = topEdge.filter((_, i) => i % 2 === 1)
      return (
        <g {...animation}>
          <polygon points={poly(face)} fill={tone} />
          <polygon points={poly(face)} fill={paint(id, 'bricks')} />
          <polygon points={poly(roof)} fill={ROOF_STONE} />
          {merlons.map(([x, y], i) => (
            <g key={i}>
              <rect x={x - 3.5} y={y - 8} width={7} height={8} fill={tone} />
              <rect x={x - 3.5} y={y - 8} width={7} height={2} fill="#e2e8f0" opacity={0.8} />
            </g>
          ))}
          <polyline points={poly(face.slice(0, face.length / 2))} fill="none" stroke="#000" strokeOpacity={0.25} strokeWidth={2} />
        </g>
      )
    }
    case 'needs_improvement': {
      const { face, roof, base, tone } = shapeOf(section, WALL_H * 0.6)
      const [first, last] = [base[0], base[base.length - 1]]
      return (
        <g>
          {/* Half-built, with scaffolding round it. */}
          <polygon points={poly(face)} fill={tone} opacity={0.9} />
          <polygon points={poly(face)} fill={paint(id, 'bricks')} />
          <polygon points={poly(roof)} fill={ROOF_STONE} opacity={0.85} />
          <g stroke={SCAFFOLD} strokeWidth={1.8}>
            {[first, last].map(([x, y]) => (
              <line key={x} x1={x} y1={y + 2} x2={x} y2={y - WALL_H - 6} />
            ))}
            <line x1={first[0]} y1={first[1] - WALL_H * 0.85} x2={last[0]} y2={last[1] - WALL_H * 0.85} strokeWidth={3} />
            <line x1={first[0]} y1={first[1] - 8} x2={last[0]} y2={last[1] - WALL_H * 0.8} strokeWidth={1.2} />
          </g>
        </g>
      )
    }
    case 'not_in_place': {
      // A broken stub with rubble: the wall is open here.
      const { base, tone } = shapeOf(section, 0)
      const jagged = base.map(([x, y], i): Point => [x, y - (i % 2 === 0 ? 16 : 7)])
      const ahead = section.front ? 6 : -4
      return (
        <g>
          <polygon points={poly([...base, ...[...jagged].reverse()])} fill={tone} opacity={0.85} />
          {base.filter((_, i) => i % 2 === 0).map(([x, y], i) => (
            <g key={i}>
              <rect x={x - 4 + (i % 2) * 5} y={y + ahead} width={8} height={4.5} rx={1.5} fill={STONE} />
              <rect x={x - 4 + (i % 2) * 5} y={y + ahead} width={8} height={1.4} fill={STONE_LIGHT} />
            </g>
          ))}
        </g>
      )
    }
    case 'not_assessed': {
      const { face, roof } = shapeOf(section, WALL_H)
      return (
        <g fill={STONE} fillOpacity={0.06} stroke="#7c8ba1" strokeDasharray="4 3">
          <polygon points={poly(face)} />
          <polygon points={poly(roof)} />
        </g>
      )
    }
  }
}

/** The gatehouse at the front of the ring, and the drawbridge (down when Strong). */
function Gatehouse({ band, id }: { band: ScoreBand; id: string }) {
  const [left] = onRing(RING, 90 + GATE_SPAN / 2)
  const [right] = onRing(RING, 90 - GATE_SPAN / 2)
  const base = CENTER.y + RING.ry + 2
  const top = base - WALL_H - 20
  const moatEdge = CENTER.y + MOAT_OUT.ry
  // Portcullis bars stop at the curve of the arch (centre 400, base - 30; radius 18).
  const archTop = (x: number) => base - 30 - Math.sqrt(Math.max(0, 18 * 18 - (x - 400) ** 2)) + 1
  return (
    <g>
      <rect x={left - 2} y={top} width={right - left + 4} height={base - top} fill={paint(id, 'keep')} />
      <rect x={left - 2} y={top} width={right - left + 4} height={base - top} fill={paint(id, 'bricks')} />
      <rect x={left - 2} y={top - 4} width={right - left + 4} height={4} fill={ROOF_STONE} />
      {Array.from({ length: 6 }, (_, i) => (
        <rect key={i} x={left - 2 + i * ((right - left - 6) / 5)} y={top - 13} width={10} height={9} fill={STONE_LIGHT} />
      ))}
      <path d={arch(378, base - 50, 44, 50)} fill={STONE_SHADOW} />
      <path d={arch(382, base - 46, 36, 46)} fill={OPENING} />
      {band === 'strong' ? (
        <>
          <path d={arch(382, base - 46, 36, 46)} fill="#f59e0b" opacity={0.3} />
          <polygon points={poly([[380, base], [420, base], [426, moatEdge + 4], [374, moatEdge + 4]])} fill="#92400e" />
          <g stroke="#78350f" strokeWidth={1}>
            {[0.25, 0.5, 0.75].map((t) => (
              <line key={t} x1={380 - 6 * t} y1={base + (moatEdge + 4 - base) * t} x2={420 + 6 * t} y2={base + (moatEdge + 4 - base) * t} />
            ))}
          </g>
          <g stroke="#475569" strokeWidth={1}>
            <line x1={383} y1={base - 34} x2={376} y2={moatEdge + 2} />
            <line x1={417} y1={base - 34} x2={424} y2={moatEdge + 2} />
          </g>
        </>
      ) : (
        <g stroke="#475569" strokeWidth={1.6}>
          {[388, 394, 400, 406, 412].map((x) => <line key={x} x1={x} y1={archTop(x)} x2={x} y2={base} />)}
          {[base - 36, base - 24, base - 12].map((y) => {
            const half = y < base - 30 ? Math.sqrt(Math.max(0, 18 * 18 - (base - 30 - y) ** 2)) : 18
            return <line key={y} x1={400 - half} y1={y} x2={400 + half} y2={y} />
          })}
        </g>
      )}
    </g>
  )
}

function Tower({ deg, build, delay, lit, band, id }: { deg: number; build: boolean; delay: number; lit: boolean; band: ScoreBand; id: string }) {
  const [x, y] = onRing({ rx: RING.rx - THICK / 2, ry: RING.ry - THICK / 4 }, deg)
  const { r, h, roof } = TOWER
  const top = y - h
  const flag = FLAGS[band]
  return (
    <g className={build ? 'fortress-build' : undefined} style={build ? { animationDelay: `${delay}ms` } : undefined}>
      <ellipse cx={x} cy={y} rx={r} ry={6} fill={paint(id, 'tower')} />
      <rect x={x - r} y={top} width={r * 2} height={h} fill={paint(id, 'tower')} />
      <rect x={x - r} y={top} width={r * 2} height={h} fill={paint(id, 'bricks')} />
      <rect x={x - r - 3} y={top - 2} width={r * 2 + 6} height={9} fill={paint(id, 'tower')} />
      <ellipse cx={x} cy={top - 2} rx={r + 3} ry={6} fill={ROOF_STONE} />
      <path d={`M${x - r - 5} ${top - 2} L${x} ${top - roof} L${x + r + 5} ${top - 2} Z`} fill={paint(id, 'roof')} />
      <ellipse cx={x} cy={top - 2} rx={r + 5} ry={5} fill={paint(id, 'roof')} />
      <line x1={x} y1={top - roof} x2={x} y2={top - roof - 12} stroke="#cbd5e1" strokeWidth={1.5} />
      {flag && <path d={`M${x + 1} ${top - roof - 12} l11 3 l-11 3 z`} fill={flag} />}
      {lit && <circle cx={x} cy={top + 30} r={14} fill={paint(id, 'glow')} opacity={0.55} />}
      <path d={arch(x - 5, top + 20, 10, 18)} fill={lit ? LAMP : OPENING} />
      <rect x={x - 1.5} y={top + 60} width={3} height={11} rx={1.5} fill={OPENING} />
    </g>
  )
}

function towerBox(deg: number) {
  const [x, y] = onRing({ rx: RING.rx - THICK / 2, ry: RING.ry - THICK / 4 }, deg)
  return { x: x - TOWER.r - 6, y: y - TOWER.h - TOWER.roof - 14, width: TOWER.r * 2 + 12, height: TOWER.h + TOWER.roof + 20 }
}

function Lanterns({ devices, build, id }: { devices: NonNullable<FortressModel['devices']>; build: boolean; id: string }) {
  const verified = devices.lit + devices.dark
  const count = verified + devices.selfLit + devices.selfDark
  if (count === 0) return null
  // A string of lanterns along the top of the front wall: the checker's
  // first, then hollow ones for self-checked phones and tablets.
  const points = Array.from({ length: count }, (_, i) => {
    const deg = 168 - ((i + 0.5) / count) * 156
    const [x, y] = onRing(RING, deg)
    const hollow = i >= verified
    const lit = hollow ? i - verified < devices.selfLit : i < devices.lit
    return { x, y: y - WALL_H - 18, lit, hollow }
  })
  const string = points
    .map((p, i) => (i === 0 ? `M${p.x} ${p.y - 6}` : `Q${(points[i - 1].x + p.x) / 2} ${(points[i - 1].y + p.y) / 2 + 4} ${p.x} ${p.y - 6}`))
    .join(' ')
  return (
    <>
      <path d={string} fill="none" stroke="#334155" strokeWidth={1.2} />
      {points.map((p, i) => (
        <g key={i} className={build && p.lit ? 'fortress-light' : undefined} style={build ? { animationDelay: `${600 + i * 60}ms` } : undefined}>
          {p.lit && <circle cx={p.x} cy={p.y} r={p.hollow ? 9 : 13} fill={paint(id, 'glow')} opacity={p.hollow ? 0.45 : 0.7} />}
          {p.hollow ? (
            <circle cx={p.x} cy={p.y} r={4} fill="#0f172a" stroke={p.lit ? LAMP : '#64748b'} strokeWidth={2} />
          ) : (
            <circle cx={p.x} cy={p.y} r={4.5} fill={p.lit ? LAMP : '#1e293b'} stroke={p.lit ? '#fef3c7' : '#64748b'} strokeWidth={1} />
          )}
        </g>
      ))}
    </>
  )
}

function Camps({ camps, more, id }: { camps: RiskLevel[]; more: number; id: string }) {
  // Farther camps first, so nearer ones overlap them.
  const placed = camps.map((level, i) => ({ level, slot: CAMP_SLOTS[i], i })).sort((a, b) => a.slot[1] - b.slot[1])
  return (
    <>
      {placed.map(({ level, slot: [cx, base], i }) => {
        const { size, color } = CAMP[level]
        const k = size / 40
        const apex = base - size
        const fire = level === 'critical' || level === 'high'
        const fx = cx + size * 0.72
        return (
          <g key={i}>
            {level === 'critical' && (
              <g>
                <Cloud x={cx} y={apex - 30} scale={0.9} fill="#334155" rim="#475569" />
                <path d={`M${cx + 2} ${apex - 26} l-8 16 h8 l-5 15 l15 -20 h-8 l5 -11 z`} fill="#fde047" />
              </g>
            )}
            <ellipse cx={cx} cy={base + 1} rx={size * 0.7} ry={3 * k} fill="#000" opacity={0.3} />
            <path d={`M${cx - size / 2} ${base} L${cx} ${apex} L${cx + size / 2} ${base} Z`} fill={color} />
            <path d={`M${cx} ${apex} L${cx + size / 2} ${base} L${cx} ${base} Z`} fill="#000" opacity={0.22} />
            <path d={`M${cx - size * 0.25} ${base - size * 0.5} L${cx} ${apex}`} stroke="#fff" strokeOpacity={0.25} strokeWidth={1.5 * k} />
            <path d={`M${cx} ${base - size * 0.55} L${cx - size * 0.13} ${base} L${cx + size * 0.13} ${base} Z`} fill="#1e293b" />
            <line x1={cx} y1={apex} x2={cx} y2={apex - 8 * k} stroke="#e2e8f0" strokeWidth={1.2 * k} />
            <path d={`M${cx} ${apex - 8 * k} l${7 * k} ${2 * k} l${-7 * k} ${2 * k} z`} fill={color} />
            {fire && (
              <g transform={`translate(${fx} ${base}) scale(${k})`}>
                <circle cx={0} cy={-4} r={12} fill={paint(id, 'glow')} opacity={0.6} />
                <path d="M-4 0 q -1 -6 4 -11 q 0 5 4 7 q 1 3 -1 4 z" fill="#fb923c" />
                <path d="M-1.5 0 q 0 -4 2 -6 q 1 3 2 6 z" fill="#fde047" />
                <line x1={-6} y1={1} x2={6} y2={-1} stroke="#78350f" strokeWidth={2} />
              </g>
            )}
          </g>
        )
      })}
      {more > 0 && (
        <text x={CAMP_SLOTS[1][0] - 84} y={CAMP_SLOTS[1][1] - 10} fill="#e2e8f0" fontSize={18} fontWeight={600}>
          +{more}
        </text>
      )}
    </>
  )
}

function Vines({ count, sections }: { count: number; sections: Section[] }) {
  if (count === 0) return null
  // On the outside of the front wall, or over the keep if no front wall stands yet.
  const standing = sections.filter((s) => s.front && (s.state === 'in_place' || s.state === 'needs_improvement'))
  const anchors: Point[] =
    standing.length > 0
      ? Array.from({ length: count }, (_, j) => {
          const s = standing[Math.floor(((j + 0.5) / count) * standing.length)]
          const [x, y] = onRing(RING, (s.from + s.to) / 2)
          return [x, y - (s.state === 'in_place' ? WALL_H : WALL_H * 0.6)]
        })
      : Array.from({ length: count }, (_, j): Point => [KEEP.left + 12 + (j * 60) / Math.max(1, count - 1), KEEP.top + 80])
  return (
    <>
      {anchors.map(([x, y], i) => (
        <g key={i}>
          <path d={`M${x} ${y} q 6 10 0 18 q -6 10 0 18 q 6 8 0 14`} stroke="#16a34a" strokeWidth={2.4} fill="none" />
          {[5, 13, 23, 31, 41].map((dy, k) => {
            const side = k % 2 === 0 ? 1 : -1
            return (
              <path
                key={dy}
                d={`M${x} ${y + dy} q ${side * 5} -5 ${side * 10} -1 q ${side * -5} 5 ${side * -10} 1 z`}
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
  const { profile } = useWorkspace()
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
      aria-label={`${label}. Open ${pageName(page, profile)}.`}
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
  const labelOf = (part: PartId) => fortress.parts.find((p) => p.id === part)
  const byDepth = (list: Section[]) => [...list].sort((a, b) => depth((a.from + a.to) / 2) - depth((b.from + b.to) / 2))
  const back = byDepth(sections.filter((s) => !s.front))
  const front = byDepth(sections.filter((s) => s.front))

  const wallGroups = (['in_place', 'needs_improvement', 'not_in_place', 'not_assessed'] as WallState[])
    .map((state) => ({ state, part: labelOf(state), sections: sections.filter((s) => s.state === state) }))
    .filter((group) => group.part && group.sections.length > 0)

  const devicesPart = labelOf('devices')
  const risksPart = labelOf('risks')
  const overduePart = labelOf('overdue')
  const shared = { active: false, onActivate, onNavigate, interactive }
  const towers = fortress.devices ? TOWER_ANGLES.slice(0, fortress.devices.towers) : []
  const tower = (deg: number, i: number) => (
    <Tower key={deg} deg={deg} build={build} delay={300 + i * 120} lit={(fortress.devices?.lit ?? 0) + (fortress.devices?.selfLit ?? 0) > 0} band={fortress.band} id={id} />
  )
  const wall = (section: Section) => (
    <WallSection key={section.index} section={section} build={build && section.state === 'in_place'} id={id} />
  )

  return (
    <svg
      viewBox={`0 0 ${W} ${H}`}
      {...(frame ?? { className: 'block h-auto w-full' })}
      role="group"
      aria-label={title}
      aria-describedby={describedBy}
    >
      <Defs band={fortress.band} id={id} />

      {/* The picture, drawn from back to front. */}
      <g aria-hidden="true">
        <Sky band={fortress.band} id={id} />
        <Hills band={fortress.band} />
        <Ground band={fortress.band} id={id} />
        {back.map(wall)}
        {towers.map((deg, i) => (depth(deg) < 0 ? tower(deg, i) : null))}
        <Keep band={fortress.band} id={id} />
        {front.map(wall)}
        <Gatehouse band={fortress.band} id={id} />
        {towers.map((deg, i) => (depth(deg) >= 0 ? tower(deg, i) : null))}
      </g>

      {/* What can be pointed at, in reading order: the wall, devices, vines, camps. */}
      {interactive && wallGroups.map(({ state, part, sections: group }) => (
        <Part {...shared} key={state} id={state} label={part!.label} page={part!.page} active={active === state}>
          {group.map((section) => (
            <polygon key={section.index} className="fortress-hit" fill="transparent" points={poly(hitArea(section))} />
          ))}
        </Part>
      ))}

      {fortress.devices && devicesPart && (
        <Part {...shared} id="devices" label={devicesPart.label} page={devicesPart.page} active={active === 'devices'}>
          <Lanterns devices={fortress.devices} build={build} id={id} />
          {interactive &&
            towers.map((deg) => <rect key={deg} className="fortress-hit" fill="transparent" {...towerBox(deg)} rx={6} />)}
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

const block = (height: number, fill: string) => (
  <>
    <polygon points={`2,${15 - height} 12,${15 - height} 16,${12 - height} 6,${12 - height}`} fill={ROOF_STONE} />
    <rect x={2} y={15 - height} width={10} height={height} fill={fill} />
    <polygon points={`12,15 16,12 16,${12 - height} 12,${15 - height}`} fill={STONE_SHADOW} />
  </>
)

const LEGEND: { label: string; swatch: ReactNode }[] = [
  { label: 'In place', swatch: block(10, STONE_LIGHT) },
  {
    label: 'Needs improvement',
    swatch: (
      <>
        {block(6, STONE)}
        <line x1={2} y1={2} x2={2} y2={15} stroke={SCAFFOLD} strokeWidth={1.6} />
        <line x1={12} y1={2} x2={12} y2={15} stroke={SCAFFOLD} strokeWidth={1.6} />
        <line x1={2} y1={4} x2={12} y2={4} stroke={SCAFFOLD} strokeWidth={1.6} />
      </>
    ),
  },
  { label: 'Not in place (gap)', swatch: <path d="M2 15 L2 9 L6 12 L10 8 L14 11 L14 15 Z" fill={STONE} opacity={0.85} /> },
  {
    label: 'Not assessed',
    swatch: <rect x={2.5} y={4.5} width={11} height={10} fill="none" stroke="#7c8ba1" strokeDasharray="3 2" />,
  },
  { label: 'Device check passing / failing', swatch: <><circle cx={5} cy={8} r={4} fill={LAMP} /><circle cx={13} cy={8} r={4} fill="#1e293b" stroke="#64748b" /></> },
  {
    label: 'Self-checked item done / not done',
    swatch: <><circle cx={5} cy={8} r={3.2} fill="#0f172a" stroke={LAMP} strokeWidth={1.8} /><circle cx={13} cy={8} r={3.2} fill="#0f172a" stroke="#64748b" strokeWidth={1.8} /></>,
  },
  { label: 'Open risk', swatch: <path d="M2 15 L9 2 L16 15 Z" fill="#fb923c" /> },
  { label: 'Overdue action', swatch: <path d="M9 1 q 4 4 0 7 q -4 4 0 7" stroke="#16a34a" strokeWidth={2} fill="none" /> },
  { label: 'Moat: fuller as the score rises', swatch: <ellipse cx={9} cy={9} rx={8} ry={4} fill={WATER} /> },
]

function Legend() {
  const { say } = useWorkspace()
  return (
    <ul className="mt-3 flex flex-wrap gap-x-4 gap-y-1.5 text-xs text-slate-400" aria-label="What the fortress shows">
      {LEGEND.map((item) => (
        <li key={item.label} className="flex items-center gap-1.5">
          <svg width={18} height={16} viewBox="0 0 18 16" aria-hidden="true">{item.swatch}</svg>
          {item.label === 'Not assessed' ? say('Not assessed', 'Not answered') : item.label}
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
  const { name, say } = useWorkspace()
  const headingId = useId()
  const summaryId = useId()
  const emptyId = useId().replace(/:/g, '')
  const [active, setActive] = useState<PartId | null>(null)
  const fortress = useMemo(() => (score ? buildFortress(score, say) : null), [score, say])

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
              <Ground band="good" id={emptyId} castle={false} />
              <g fill={STONE} fillOpacity={0.06} stroke="#94a3b8" strokeDasharray="6 5">
                <ellipse cx={CENTER.x} cy={CENTER.y} rx={RING.rx} ry={RING.ry} />
                <rect x={KEEP.left} y={KEEP.top} width={KEEP.right - KEEP.left} height={KEEP.base - KEEP.top} />
              </g>
            </svg>
          </div>
          <p className="mt-4 text-sm leading-6 text-slate-300">
            An empty hill, for now. Each {say('control you assess', 'question you answer')} becomes a section of wall, and the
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

