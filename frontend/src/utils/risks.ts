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
 * Chart fills, from index.css: 3:1 or better on a card, in light and in dark
 * (tests/colors.test.ts). Each level is always labelled in words too.
 * Text on a fill uses RISK_LEVEL_INK (4.5:1 or better on each).
 */
export const RISK_LEVEL_COLORS: Record<RiskLevel, string> = {
  critical: 'var(--risk-critical)',
  high: 'var(--risk-high)',
  medium: 'var(--risk-medium)',
  low: 'var(--risk-low)',
}

export const RISK_LEVEL_INK: Record<RiskLevel, string> = {
  critical: '#ffffff',
  high: 'var(--on-risk)',
  medium: 'var(--on-risk)',
  low: 'var(--on-risk)',
}

/** Badge styles for tables and lists (text on a tinted background). */
export const RISK_LEVEL_BADGES: Record<RiskLevel, string> = {
  critical: 'bg-bad-fill text-on-bad ring-bad-fill',
  high: 'bg-bad-soft text-bad ring-bad-line',
  medium: 'bg-warn-soft text-warn ring-warn-line',
  low: 'bg-good-soft text-good ring-good-line',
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
