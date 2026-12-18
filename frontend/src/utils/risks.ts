import type { Risk } from '../services/api'

export type RiskLevel = 'low' | 'medium' | 'high'

const SCORE = { low: 1, medium: 2, high: 3 }

/** Likelihood × impact, from 1 (low × low) to 9 (high × high). */
export function riskScore(risk: Pick<Risk, 'likelihood' | 'impact'>) {
  return SCORE[risk.likelihood] * SCORE[risk.impact]
}

/** Same thresholds as the Risk Register: 6+ high, 3+ medium. */
export function riskLevel(risk: Pick<Risk, 'likelihood' | 'impact'>): RiskLevel {
  const score = riskScore(risk)
  if (score >= 6) return 'high'
  if (score >= 3) return 'medium'
  return 'low'
}

export function isOpenRisk(risk: Risk) {
  return risk.status === 'open' || risk.status === 'in_progress'
}
