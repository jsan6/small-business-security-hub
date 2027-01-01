import type { Risk } from '../services/api'

export type RiskLevel = 'critical' | 'high' | 'medium' | 'low'
export type RiskRating = Risk['likelihood']

/** Most to least severe; also the order charts stack and list levels in. */
export const RISK_LEVELS: readonly RiskLevel[] = ['critical', 'high', 'medium', 'low']

export const RISK_LEVEL_LABELS: Record<RiskLevel, string> = {
  critical: 'Critical',
  high: 'High',
  medium: 'Medium',
  low: 'Low',
}

/**
 * Chart fills, checked with the dataviz palette validator on the card surface
 * (#0d1524): neighbouring levels stay apart for colour-blind readers and all
 * clear 3:1 against the surface. Each level is always labelled in words too.
 * Text on a fill uses RISK_LEVEL_INK (4.5:1 or better on each).
 */
export const RISK_LEVEL_COLORS: Record<RiskLevel, string> = {
  critical: '#d92d5b',
  high: '#ee7d3b',
  medium: '#fbbf24',
  low: '#0aac23',
}

export const RISK_LEVEL_INK: Record<RiskLevel, string> = {
  critical: '#ffffff',
  high: '#0b0b0b',
  medium: '#0b0b0b',
  low: '#0b0b0b',
}

/** Badge styles for tables and lists (text on a tinted background). */
export const RISK_LEVEL_BADGES: Record<RiskLevel, string> = {
  critical: 'bg-rose-500/15 text-rose-200 ring-rose-400/40',
  high: 'bg-orange-500/15 text-orange-200 ring-orange-400/40',
  medium: 'bg-amber-500/15 text-amber-200 ring-amber-400/40',
  low: 'bg-emerald-500/15 text-emerald-200 ring-emerald-400/40',
}

const SCORE: Record<RiskRating, number> = { low: 1, medium: 2, high: 3 }

/** Likelihood × impact, from 1 (low × low) to 9 (high × high). */
export function riskScore(risk: Pick<Risk, 'likelihood' | 'impact'>) {
  return SCORE[risk.likelihood] * SCORE[risk.impact]
}

/** Level for a likelihood × impact score: 9 critical, 6 high, 3–4 medium, 1–2 low. */
export function levelForScore(score: number): RiskLevel {
  if (score >= 9) return 'critical'
  if (score >= 6) return 'high'
  if (score >= 3) return 'medium'
  return 'low'
}

/** Same thresholds as the backend (score.risk_level). */
export function riskLevel(risk: Pick<Risk, 'likelihood' | 'impact'>): RiskLevel {
  return levelForScore(riskScore(risk))
}

export function isOpenRisk(risk: Risk) {
  return risk.status === 'open' || risk.status === 'in_progress'
}

/** Whole days since the risk last changed, counted in the local calendar. */
export function daysSinceUpdate(risk: Pick<Risk, 'updated_at'>, now = new Date()) {
  const then = new Date(risk.updated_at)
  const startOf = (value: Date) => new Date(value.getFullYear(), value.getMonth(), value.getDate()).getTime()
  return Math.max(0, Math.round((startOf(now) - startOf(then)) / 86_400_000))
}

/** An average score: "4.5", or "6" rather than "6.0". */
export function formatScore(value: number) {
  return value.toFixed(1).replace(/\.0$/, '')
}
