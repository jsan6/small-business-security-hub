import type { ScorePoint } from '../services/api'
import { localDateISO } from './dates'

export type ScoreBand = 'strong' | 'good' | 'fair' | 'weak'

export function scoreBand(score: number): ScoreBand {
  if (score >= 90) return 'strong'
  if (score >= 75) return 'good'
  if (score >= 50) return 'fair'
  return 'weak'
}

export const SCORE_BAND_LABELS: Record<ScoreBand, string> = {
  strong: 'Strong',
  good: 'Good',
  fair: 'Fair',
  weak: 'Needs work',
}

export interface DailyScore {
  /** YYYY-MM-DD in the browser's time zone. */
  date: string
  /** The score at the end of that day; null before the first recorded score. */
  score: number | null
}

/**
 * One value per local day for the last `days` days, ending today. Each day
 * takes the last score recorded on or before it, because the score holds
 * until it next changes.
 */
export function dailyScores(history: ScorePoint[], days: number, now = new Date()): DailyScore[] {
  const points = history
    .map((point) => ({ time: new Date(point.recorded_at).getTime(), score: point.score }))
    .sort((a, b) => a.time - b.time)

  const result: DailyScore[] = []
  let index = 0
  let current: number | null = null

  for (let offset = days - 1; offset >= 0; offset -= 1) {
    const day = new Date(now.getFullYear(), now.getMonth(), now.getDate() - offset)
    const endOfDay = new Date(day.getFullYear(), day.getMonth(), day.getDate() + 1).getTime()

    while (index < points.length && points[index].time < endOfDay) {
      current = points[index].score
      index += 1
    }

    result.push({ date: localDateISO(day), score: current })
  }

  return result
}

/** Score changes inside the window, oldest first, each with the change from the one before. */
export function scoreChanges(history: ScorePoint[], days: number, now = new Date()) {
  const start = new Date(now.getFullYear(), now.getMonth(), now.getDate() - (days - 1)).getTime()
  const sorted = [...history].sort((a, b) => a.recorded_at.localeCompare(b.recorded_at))

  return sorted
    .map((point, index) => ({
      ...point,
      change: index > 0 ? point.score - sorted[index - 1].score : null,
    }))
    .filter((point) => new Date(point.recorded_at).getTime() >= start)
}
