/**
 * The Fortress: the security score drawn as a castle.
 *
 * This file decides what the castle shows, and nothing else (Fortress.tsx
 * draws it). Every element comes from a real part of the score, so the
 * picture can always be explained:
 *
 *   Controls        one wall section each (not applicable ones aren't counted):
 *                   in place = solid stone, needs improvement = scaffolding,
 *                   not in place = a gap, not assessed = an outline to build
 *   Devices         one watchtower per device, and a string of lanterns:
 *                   lit = a passing check, dark = a failing one. Self-checked
 *                   phones and tablets add hollow lanterns (a ring, glowing
 *                   for an item done), so they never look verified
 *   Open risks      a camp outside the walls for each, bigger for higher levels,
 *                   with a storm cloud over critical ones
 *   Overdue actions a vine growing over the wall for each
 *   Band            the sky, and how full the moat is (a little water at Needs work, full
 *                   with the drawbridge down and banners at Strong)
 *
 * A past month (Security Wrapped) only kept the points of each part, not the
 * controls or risks behind them, so fortressFromParts draws shares instead:
 * the wall built to the share of control points, lanterns lit to the share of
 * device points, one camp per 5 points open risks cost, and one vine per
 * overdue action (each costs exactly 5 points).
 */

import type { Say } from '../workspace'
import type { SecurityScore, WrappedParts } from '../services/api'
import { SCORE_BAND_LABELS, scoreBand, type ScoreBand } from './score'

export type WallState = 'in_place' | 'needs_improvement' | 'not_in_place' | 'not_assessed'
export type RiskLevel = 'critical' | 'high' | 'medium' | 'low'
export type FortressPage = 'Security Assessments' | 'Devices' | 'Risk Register' | 'Remediation'
export type PartId = WallState | 'devices' | 'risks' | 'overdue'

/** Most wall sections drawn; larger checklists are scaled to fit (the text says so). */
export const MAX_WALL = 40
export const MAX_LANTERNS = 20
export const MAX_TOWERS = 4
export const MAX_CAMPS = 8
export const MAX_VINES = 8

const WALL_ORDER: WallState[] = ['in_place', 'needs_improvement', 'not_in_place', 'not_assessed']
const RISK_ORDER: RiskLevel[] = ['critical', 'high', 'medium', 'low']

export interface FortressPart {
  id: PartId
  /** Short, plain description, e.g. "Gaps in the wall: 2 controls not in place". */
  label: string
  /** Where to go to improve it. */
  page: FortressPage
}

export interface Fortress {
  score: number
  band: ScoreBand
  bandLabel: string
  /** Wall sections in building order: in place first, then the rest. */
  wall: WallState[]
  /** True when the checklist was too long and the wall is drawn to scale. */
  wallScaled: boolean
  /** Null until a device's checks count towards the score. */
  devices: null | {
    towers: number
    /** Devices beyond the towers drawn. */
    moreTowers: number
    lit: number
    dark: number
    /** Hollow lanterns: self-checked items done, and not done. */
    selfLit: number
    selfDark: number
    passed: number
    failed: number
    selfDone: number
    selfNotDone: number
    lanternsScaled: boolean
  }
  /** One per open risk drawn, highest level first. */
  camps: RiskLevel[]
  moreCamps: number
  vines: number
  moreVines: number
  /** The parts someone can point at, in reading order. Only those present. */
  parts: FortressPart[]
  /** The whole castle in words, for screen readers and the info line. */
  summary: string
}

/** The moat round the castle fills as the score rises. */
const MOAT_SENTENCES: Record<ScoreBand, string> = {
  weak: 'The moat has a little water in it.',
  fair: 'The moat is about half full.',
  good: 'The moat is mostly full.',
  strong: 'The moat is full, the drawbridge is down and banners fly: a strong fortress.',
}

export function plural(count: number, word: string, many = `${word}s`) {
  return `${count} ${count === 1 ? word : many}`
}

/** Scale counts down to `max` in total, keeping each at least 1 if it was above 0. */
function scaleDown(counts: number[], max: number): number[] {
  const total = counts.reduce((sum, value) => sum + value, 0)
  if (total <= max) return counts
  const scaled = counts.map((value) => (value > 0 ? Math.max(1, Math.round((value / total) * max)) : 0))
  // Trim any rounding overshoot from the largest group.
  let over = scaled.reduce((sum, value) => sum + value, 0) - max
  while (over > 0) {
    const largest = scaled.indexOf(Math.max(...scaled))
    scaled[largest] -= 1
    over -= 1
  }
  return scaled
}

const wallLabels = (say: Say): Record<WallState, (count: number) => string> => {
  const item = say('control', 'checklist item')
  return {
    in_place: (n) => `Solid wall: ${plural(n, item)} in place`,
    needs_improvement: (n) => `Scaffolding: ${plural(n, item)} ${n === 1 ? 'needs' : 'need'} improvement`,
    not_in_place: (n) => `Gaps in the wall: ${plural(n, item)} not in place`,
    not_assessed: (n) => `Outlines still to build: ${plural(n, item)} ${say('not assessed', 'not answered')} yet`,
  }
}

export function buildFortress(score: SecurityScore, say: Say): Fortress {
  const labels = wallLabels(say)
  const band = scoreBand(score.score)
  const parts: FortressPart[] = []
  const sentences: string[] = [`Score ${score.score} out of 100: ${SCORE_BAND_LABELS[band]}.`]

  // Controls → wall
  const wallCounts: Record<WallState, number> = {
    in_place: score.controls_in_place,
    needs_improvement: score.controls_needs_improvement,
    not_in_place: score.controls_not_in_place,
    not_assessed: score.controls_not_assessed,
  }
  const drawn = scaleDown(WALL_ORDER.map((state) => wallCounts[state]), MAX_WALL)
  const wall = WALL_ORDER.flatMap((state, index) => Array<WallState>(drawn[index]).fill(state))
  const wallScaled = drawn.some((value, index) => value !== wallCounts[WALL_ORDER[index]])

  const wallTotal = WALL_ORDER.reduce((sum, state) => sum + wallCounts[state], 0)
  const wallBits: string[] = []
  for (const state of WALL_ORDER) {
    const count = wallCounts[state]
    if (count > 0) {
      parts.push({ id: state, label: labels[state](count), page: 'Security Assessments' })
      wallBits.push(labels[state](count).toLowerCase())
    }
  }
  sentences.push(
    `The wall has ${plural(wallTotal, 'section')}, one per ${say('control', 'checklist item')}: ${wallBits.join('; ')}.` +
      (wallScaled ? ` It's drawn to scale with ${MAX_WALL} sections.` : ''),
  )

  // Devices → watchtowers and lanterns
  let devices: Fortress['devices'] = null
  if (score.devices_points !== null) {
    const passed = score.device_checks_passed
    const failed = score.device_checks_failed
    const selfDone = score.self_checks_done ?? 0
    const selfNotDone = score.self_checks_not_done ?? 0
    const selfDevices = score.self_checked_devices ?? 0
    const [lit, dark, selfLit, selfDark] = scaleDown([passed, failed, selfDone, selfNotDone], MAX_LANTERNS)
    const allDevices = score.devices_reporting + selfDevices
    const towers = Math.min(allDevices, MAX_TOWERS)
    devices = {
      towers,
      moreTowers: allDevices - towers,
      lit,
      dark,
      selfLit,
      selfDark,
      passed,
      failed,
      selfDone,
      selfNotDone,
      lanternsScaled: lit !== passed || dark !== failed || selfLit !== selfDone || selfDark !== selfNotDone,
    }
    const labelBits: string[] = []
    if (passed + failed > 0) labelBits.push(`${passed} of ${passed + failed} checks passing`)
    if (selfDone + selfNotDone > 0) labelBits.push(`${selfDone} of ${selfDone + selfNotDone} self-checked items done`)
    const label = `Watchtowers: ${plural(allDevices, 'device')}, ${labelBits.join('; ')}`
    parts.push({ id: 'devices', label, page: 'Devices' })
    const sentence: string[] = []
    if (score.devices_reporting > 0) {
      sentence.push(
        `${plural(score.devices_reporting, 'watchtower')} for paired devices, with ` +
          `${plural(passed, 'lantern')} lit for passing checks and ${failed} dark for failing ones.`,
      )
    }
    if (selfDevices > 0) {
      sentence.push(
        `${plural(selfDevices, 'watchtower')} for self-checked phones and tablets, with ` +
          `${plural(selfDone, 'hollow lantern')} glowing for items done and ${selfNotDone} dark for items not done.`,
      )
    }
    sentences.push(
      sentence.join(' ') + (devices.lanternsScaled ? ` Lanterns are drawn to scale with ${MAX_LANTERNS}.` : ''),
    )
  }

  // Open risks → camps
  const risks = score.open_risks
  const allCamps = RISK_ORDER.flatMap((level) => Array<RiskLevel>(risks[level] ?? 0).fill(level))
  const camps = allCamps.slice(0, MAX_CAMPS)
  if (allCamps.length > 0) {
    const byLevel = RISK_ORDER.filter((level) => (risks[level] ?? 0) > 0)
      .map((level) => `${risks[level]} ${level}`)
      .join(', ')
    const label = `Camps outside the walls: ${plural(allCamps.length, 'open risk')} (${byLevel})`
    parts.push({ id: 'risks', label, page: 'Risk Register' })
    sentences.push(`${plural(allCamps.length, 'camp')} outside the walls, one per open risk: ${byLevel}.`)
  } else {
    sentences.push('No camps outside the walls: there are no open risks.')
  }

  // Overdue actions → vines
  const overdue = score.overdue_actions
  const vines = Math.min(overdue, MAX_VINES)
  if (overdue > 0) {
    const label = `Vines on the wall: ${plural(overdue, 'action')} overdue`
    parts.push({ id: 'overdue', label, page: 'Remediation' })
    sentences.push(`${plural(overdue, 'vine')} growing over the wall, one per overdue action.`)
  }

  sentences.push(MOAT_SENTENCES[band])

  return {
    score: score.score,
    band,
    bandLabel: SCORE_BAND_LABELS[band],
    wall,
    wallScaled,
    devices,
    camps,
    moreCamps: allCamps.length - camps.length,
    vines,
    moreVines: overdue - vines,
    parts,
    summary: sentences.join(' '),
  }
}

/** Whether the build animation should play: only when the score went up since it was last seen. */
export function shouldCelebrate(lastSeen: number | null, current: number): boolean {
  return lastSeen !== null && current > lastSeen
}

// -----------------------------------------
// From a past score's parts (Security Wrapped)
// -----------------------------------------

const PARTS_WALL = 20
const PARTS_LANTERNS = 10
const OVERDUE_POINTS = 5 // backend score.OVERDUE_COST

export function fortressFromParts(parts: WrappedParts, say: Say): Fortress {
  const band = scoreBand(parts.score)
  const share = (points: number, max: number) => (max > 0 ? Math.min(1, Math.max(0, points / max)) : 0)

  const built = Math.round(PARTS_WALL * share(parts.controls_points, parts.controls_max))
  const wall: WallState[] = [
    ...Array<WallState>(built).fill('in_place'),
    ...Array<WallState>(PARTS_WALL - built).fill('not_assessed'),
  ]

  let devices: Fortress['devices'] = null
  if (parts.devices_points !== null && parts.devices_max > 0) {
    const lit = Math.round(PARTS_LANTERNS * share(parts.devices_points, parts.devices_max))
    devices = {
      towers: 2, moreTowers: 0, lit, dark: PARTS_LANTERNS - lit, selfLit: 0, selfDark: 0,
      passed: lit, failed: PARTS_LANTERNS - lit, selfDone: 0, selfNotDone: 0, lanternsScaled: true,
    }
  }

  // Risk points lost, as camps: a high one per 10, a medium one per 5, a low one for the rest.
  const lost = Math.max(0, parts.risks_max - parts.risks_points)
  const allCamps: RiskLevel[] = [
    ...Array<RiskLevel>(Math.floor(lost / 10)).fill('high'),
    ...(lost % 10 >= 5 ? (['medium'] as RiskLevel[]) : []),
    ...(lost % 5 > 0 ? (['low'] as RiskLevel[]) : []),
  ]
  const camps = allCamps.slice(0, MAX_CAMPS)

  const overdue = Math.round(Math.max(0, parts.actions_max - parts.actions_points) / OVERDUE_POINTS)
  const vines = Math.min(overdue, MAX_VINES)

  const sentences = [
    `Score ${parts.score} out of 100: ${SCORE_BAND_LABELS[band]}.`,
    `The wall is ${built} of ${PARTS_WALL} sections built, for ${parts.controls_points} of ${parts.controls_max} ${say('control', 'checklist')} points.`,
  ]
  if (devices) {
    sentences.push(`${plural(devices.lit, 'lantern')} of ${PARTS_LANTERNS} lit, for ${parts.devices_points} of ${parts.devices_max} device points.`)
  }
  sentences.push(
    lost > 0
      ? `${plural(allCamps.length, 'camp')} outside the walls: open risks cost ${plural(lost, 'point')}.`
      : 'No camps outside the walls: open risks cost no points.',
  )
  if (overdue > 0) sentences.push(`${plural(overdue, 'vine')} on the wall, one per overdue action.`)
  sentences.push(MOAT_SENTENCES[band])

  // Not pointed at (a past month is a still picture), but the scene draws each part it lists.
  const pieces: FortressPart[] = [
    { id: 'in_place', label: `Wall built: ${built} of ${PARTS_WALL} sections`, page: 'Security Assessments' },
    { id: 'not_assessed', label: `Wall still to build: ${PARTS_WALL - built} sections`, page: 'Security Assessments' },
    ...(devices ? [{ id: 'devices' as const, label: `Lanterns: ${devices.lit} of ${PARTS_LANTERNS} lit`, page: 'Devices' as const }] : []),
    ...(allCamps.length ? [{ id: 'risks' as const, label: `Camps: open risks cost ${plural(lost, 'point')}`, page: 'Risk Register' as const }] : []),
    ...(overdue ? [{ id: 'overdue' as const, label: `Vines: ${plural(overdue, 'action')} overdue`, page: 'Remediation' as const }] : []),
  ]

  return {
    score: parts.score,
    band,
    bandLabel: SCORE_BAND_LABELS[band],
    wall,
    wallScaled: true,
    devices,
    camps,
    moreCamps: allCamps.length - camps.length,
    vines,
    moreVines: overdue - vines,
    parts: pieces,
    summary: sentences.join(' '),
  }
}
