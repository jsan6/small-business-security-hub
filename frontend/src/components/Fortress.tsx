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

const STONE = '#94a3b8'
const STONE_DARK = '#475569'
const MORTAR = '#64748b'

const SKIES: Record<ScoreBand, [string, string]> = {
  weak: ['#0b0f1a', '#24213a'],
  fair: ['#0f172a', '#334155'],
  good: ['#0b1d36', '#155e75'],
  strong: ['#1e1b4b', '#b45309'],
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

const STORAGE_PREFIX = 'securityHub.fortress.lastScore.'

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

function Sky({ band, id }: { band: ScoreBand; id: string }) {
  const [top, bottom] = SKIES[band]
  return (
    <>
      <defs>
        <linearGradient id={`${id}-sky`} x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stopColor={top} />
          <stop offset="100%" stopColor={bottom} />
        </linearGradient>
        <radialGradient id={`${id}-glow`}>
          <stop offset="0%" stopColor="#fcd34d" stopOpacity="0.9" />
          <stop offset="100%" stopColor="#fcd34d" stopOpacity="0" />
        </radialGradient>
      </defs>
      <rect width={W} height={H} fill={`url(#${id}-sky)`} />

      {band === 'strong' && (
        <>
          <circle cx={400} cy={GROUND} r={150} fill={`url(#${id}-glow)`} opacity={0.35} />
          <circle cx={400} cy={GROUND - 10} r={46} fill="#fbbf24" opacity={0.9} />
        </>
      )}
      {band === 'good' &&
        [
          [90, 50], [180, 90], [300, 40], [520, 70], [640, 45], [720, 100], [470, 110],
        ].map(([x, y]) => <circle key={`${x}-${y}`} cx={x} cy={y} r={1.6} fill="#e2e8f0" opacity={0.8} />)}
      {(band === 'fair' || band === 'weak') && (
        <g fill={band === 'weak' ? '#1e1b2e' : '#3b4a5f'} opacity={0.9}>
          <ellipse cx={170} cy={70} rx={90} ry={24} />
          <ellipse cx={230} cy={58} rx={60} ry={22} />
          <ellipse cx={600} cy={90} rx={110} ry={26} />
          <ellipse cx={660} cy={74} rx={60} ry={22} />
        </g>
      )}
      {band === 'weak' && (
        <g stroke="#64748b" strokeWidth={1.2} opacity={0.5} className="fortress-rain">
          {Array.from({ length: 28 }, (_, i) => (
            <line key={i} x1={20 + i * 28} y1={100 + (i % 4) * 12} x2={12 + i * 28} y2={124 + (i % 4) * 12} />
          ))}
        </g>
      )}
    </>
  )
}

function Ground({ band }: { band: ScoreBand }) {
  return (
    <>
      <path d={`M0 ${GROUND - 8} Q 400 ${GROUND - 26} ${W} ${GROUND - 8} L ${W} ${H} L 0 ${H} Z`} fill="#13261f" />
      <rect x={0} y={GROUND} width={W} height={H - GROUND} fill="#10201a" />
      {band === 'strong' && <rect x={20} y={GROUND + 4} width={W - 40} height={12} rx={6} fill="#0e7490" opacity={0.85} />}
    </>
  )
}

function Keep({ band }: { band: ScoreBand }) {
  const flag = FLAGS[band]
  const { left, right, top } = KEEP
  return (
    <g aria-hidden="true">
      <rect x={left} y={top} width={right - left} height={GROUND - top} fill={STONE} />
      {[0, 1, 2, 3].map((i) => (
        <rect key={i} x={left + 2 + i * 20} y={top - 12} width={12} height={12} fill={STONE} />
      ))}
      {[190, 230].map((y) => (
        <line key={y} x1={left} y1={y} x2={right} y2={y} stroke={MORTAR} strokeWidth={1} />
      ))}
      <rect x={393} y={185} width={14} height={22} rx={7} fill="#1e293b" />
      {/* Gate, with a lowered drawbridge over the moat when the score is Strong. */}
      <path d={`M380 ${GROUND} L380 300 Q400 280 420 300 L420 ${GROUND} Z`} fill="#1e293b" />
      {band === 'strong' && <rect x={378} y={GROUND} width={44} height={18} fill="#92400e" />}
      <line x1={400} y1={top - 12} x2={400} y2={top - 60} stroke="#cbd5e1" strokeWidth={2} />
      {flag && (
        <path
          className="fortress-flag"
          d={`M401 ${top - 60} L436 ${top - 52} L401 ${top - 42} Z`}
          fill={flag}
        />
      )}
      {band === 'strong' &&
        [KEEP.left - 4, KEEP.right + 4].map((x) => (
          <path key={x} className="fortress-flag" d={`M${x} ${top + 10} l${x < 400 ? -16 : 16} 6 l${x < 400 ? 16 : -16} 6 z`} fill="#fde047" />
        ))}
    </g>
  )
}

function WallSection({ section, build }: { section: Section; build: boolean }) {
  const { x, width, state, index } = section
  const inner = { x: x + 1, width: width - 2 }
  const height = GROUND - WALL_TOP
  const animation = build ? { className: 'fortress-build', style: { animationDelay: `${index * 45}ms` } } : {}

  switch (state) {
    case 'in_place':
      return (
        <g {...animation}>
          <rect x={inner.x} y={WALL_TOP} width={inner.width} height={height} fill={STONE} />
          <rect x={x + width * 0.25} y={WALL_TOP - 10} width={width * 0.5} height={10} fill={STONE} />
          <line x1={inner.x} y1={WALL_TOP + 22} x2={inner.x + inner.width} y2={WALL_TOP + 22} stroke={MORTAR} />
          <line x1={inner.x} y1={WALL_TOP + 45} x2={inner.x + inner.width} y2={WALL_TOP + 45} stroke={MORTAR} />
          <line x1={x + width / 2} y1={WALL_TOP + 22} x2={x + width / 2} y2={WALL_TOP + 45} stroke={MORTAR} />
        </g>
      )
    case 'needs_improvement':
      return (
        <g>
          <rect x={inner.x} y={WALL_TOP + 14} width={inner.width} height={height - 14} fill={STONE} opacity={0.6} />
          <path
            d={`M${x + width * 0.4} ${WALL_TOP + 16} l${width * 0.2} 14 l${-width * 0.15} 12 l${width * 0.2} 16`}
            stroke="#1e293b"
            strokeWidth={1.5}
            fill="none"
          />
          <g stroke="#f59e0b" strokeWidth={1.6}>
            <line x1={x + 3} y1={WALL_TOP - 4} x2={x + 3} y2={GROUND} />
            <line x1={x + width - 3} y1={WALL_TOP - 4} x2={x + width - 3} y2={GROUND} />
            <line x1={x + 3} y1={WALL_TOP + 8} x2={x + width - 3} y2={WALL_TOP + 8} />
            <line x1={x + 3} y1={GROUND - 4} x2={x + width - 3} y2={WALL_TOP + 8} />
          </g>
        </g>
      )
    case 'not_in_place':
      return (
        <g>
          {/* A broken stub with rubble: the wall is open here. */}
          <path
            d={`M${inner.x} ${GROUND} L${inner.x} ${GROUND - 24} L${x + width * 0.3} ${GROUND - 14} L${x + width * 0.55} ${GROUND - 22} L${x + width * 0.75} ${GROUND - 9} L${inner.x + inner.width} ${GROUND - 16} L${inner.x + inner.width} ${GROUND} Z`}
            fill={STONE}
            opacity={0.75}
          />
          <rect x={x + width * 0.15} y={GROUND + 2} width={width * 0.22} height={5} rx={1.5} fill={STONE} opacity={0.7} />
          <rect x={x + width * 0.55} y={GROUND + 4} width={width * 0.28} height={5} rx={1.5} fill={STONE} opacity={0.7} />
        </g>
      )
    case 'not_assessed':
      return (
        <rect
          x={inner.x + 1}
          y={WALL_TOP + 1}
          width={inner.width - 2}
          height={height - 2}
          fill="none"
          stroke="#64748b"
          strokeDasharray="4 3"
          opacity={0.8}
        />
      )
  }
}

function Towers({ devices, build }: { devices: NonNullable<FortressModel['devices']>; build: boolean }) {
  return (
    <>
      {TOWER_SLOTS.slice(0, devices.towers).map((cx, i) => (
        <g key={cx} className={build ? 'fortress-build' : undefined} style={build ? { animationDelay: `${300 + i * 120}ms` } : undefined}>
          <rect x={cx - 15} y={170} width={30} height={WALL_TOP - 170} fill={STONE_DARK} />
          <path d={`M${cx - 19} 172 L${cx} 146 L${cx + 19} 172 Z`} fill="#334155" />
          <rect x={cx - 5} y={186} width={10} height={14} rx={5} fill={devices.lit > 0 ? '#fcd34d' : '#1e293b'} />
        </g>
      ))}
    </>
  )
}

function Lanterns({ devices, span, build }: { devices: NonNullable<FortressModel['devices']>; span: [number, number]; build: boolean }) {
  const count = devices.lit + devices.dark
  if (count === 0) return null
  const [from, to] = [Math.min(span[0], 90), Math.max(span[1], 710)]
  const y = WALL_TOP - 26
  const points = Array.from({ length: count }, (_, i) => {
    const x = from + ((i + 0.5) / count) * (to - from)
    return { x, y: y + Math.sin((i / count) * Math.PI * 3) * 4, lit: i < devices.lit }
  })
  return (
    <>
      <polyline points={points.map((p) => `${p.x},${p.y - 7}`).join(' ')} fill="none" stroke="#475569" strokeWidth={1} />
      {points.map((p, i) => (
        <g key={i} className={build && p.lit ? 'fortress-light' : undefined} style={build ? { animationDelay: `${600 + i * 60}ms` } : undefined}>
          {p.lit && <circle cx={p.x} cy={p.y} r={10} fill="#fcd34d" opacity={0.22} />}
          <circle
            cx={p.x}
            cy={p.y}
            r={4.5}
            fill={p.lit ? '#fcd34d' : '#1e293b'}
            stroke={p.lit ? '#fde68a' : '#64748b'}
            strokeWidth={1}
          />
        </g>
      ))}
    </>
  )
}

function Camps({ camps, more }: { camps: RiskLevel[]; more: number }) {
  return (
    <>
      {camps.map((level, i) => {
        const { size, color } = CAMP[level]
        const cx = CAMP_SLOTS[i]
        const base = i % 4 < 2 ? 412 : 392
        return (
          <g key={i}>
            {level === 'critical' && (
              <g>
                <ellipse cx={cx} cy={base - size - 28} rx={30} ry={11} fill="#334155" />
                <ellipse cx={cx + 14} cy={base - size - 34} rx={18} ry={9} fill="#334155" />
                <path d={`M${cx + 2} ${base - size - 20} l-6 12 h6 l-4 12 l12 -16 h-6 l4 -8 z`} fill="#fde047" />
              </g>
            )}
            <path d={`M${cx - size / 2} ${base} L${cx} ${base - size} L${cx + size / 2} ${base} Z`} fill={color} />
            <path d={`M${cx} ${base - size * 0.55} L${cx - size * 0.12} ${base} L${cx + size * 0.12} ${base} Z`} fill="#1e293b" />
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
            d={`M${x} ${WALL_TOP - 2} q 7 12 0 22 q -7 12 0 22 q 7 10 0 20`}
            stroke="#22c55e"
            strokeWidth={2.2}
            fill="none"
          />
          {[12, 30, 50].map((dy) => (
            <ellipse key={dy} cx={x + (dy % 20 === 10 ? 5 : -5)} cy={WALL_TOP + dy} rx={4} ry={2.4} fill="#4ade80" />
          ))}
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
}: {
  fortress: FortressModel
  onNavigate?: (page: FortressPage) => void
  build?: boolean
  interactive?: boolean
  active?: PartId | null
  onActivate?: (id: PartId | null) => void
  title: string
  describedBy?: string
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
    <svg viewBox={`0 0 ${W} ${H}`} className="block h-auto w-full" role="group" aria-label={title} aria-describedby={describedBy}>
      <g aria-hidden="true">
        <Sky band={fortress.band} id={id} />
        <Ground band={fortress.band} />
      </g>

      {/* Towers stand behind the wall; their focusable part comes after it (below). */}
      {fortress.devices && (
        <g className={active === 'devices' ? 'fortress-part-active' : undefined}>
          <Towers devices={fortress.devices} build={build} />
        </g>
      )}

      <Keep band={fortress.band} />

      {wallGroups.map(({ state, part, sections: group }) => (
        <Part {...shared} key={state} id={state} label={part!.label} page={part!.page} active={active === state}>
          {group.map((section) => (
            <WallSection key={section.index} section={section} build={build && state === 'in_place'} />
          ))}
        </Part>
      ))}

      {fortress.devices && devicesPart && (
        <Part {...shared} id="devices" label={devicesPart.label} page={devicesPart.page} active={active === 'devices'}>
          <Lanterns devices={fortress.devices} span={span} build={build} />
          {/* Hover areas over the towers drawn behind the wall. */}
          {TOWER_SLOTS.slice(0, fortress.devices.towers).map((cx) => (
            <rect key={cx} x={cx - 19} y={146} width={38} height={WALL_TOP - 146 - 10} fill="transparent" />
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
          <Camps camps={fortress.camps} more={fortress.moreCamps} />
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
        <line x1={3} y1={1} x2={3} y2={15} stroke="#f59e0b" strokeWidth={1.6} />
        <line x1={15} y1={1} x2={15} y2={15} stroke="#f59e0b" strokeWidth={1.6} />
      </>
    ),
  },
  { label: 'Not in place (gap)', swatch: <path d="M2 15 L2 7 L7 11 L11 6 L16 10 L16 15 Z" fill={STONE} opacity={0.75} /> },
  {
    label: 'Not assessed',
    swatch: <rect x={2.5} y={2.5} width={13} height={11} fill="none" stroke="#64748b" strokeDasharray="3 2" />,
  },
  { label: 'Device check passing / failing', swatch: <><circle cx={5} cy={8} r={4} fill="#fcd34d" /><circle cx={13} cy={8} r={4} fill="#1e293b" stroke="#64748b" /></> },
  { label: 'Open risk', swatch: <path d="M2 15 L9 2 L16 15 Z" fill="#fb923c" /> },
  { label: 'Overdue action', swatch: <path d="M9 1 q 4 4 0 7 q -4 4 0 7" stroke="#22c55e" strokeWidth={2} fill="none" /> },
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
              <Sky band="good" id="empty" />
              <Ground band="good" />
              <rect
                x={KEEP.left}
                y={KEEP.top}
                width={KEEP.right - KEEP.left}
                height={GROUND - KEEP.top}
                fill="none"
                stroke="#475569"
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

