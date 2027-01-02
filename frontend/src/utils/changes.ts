// "What changed since…" in the report: worked out from the records there are
// now. Nothing is stored for it, so something deleted since can't be listed.

import type { Asset, Assessment, OverviewData, RemediationAction, Risk, WorkspaceProfile } from '../services/api'
import { latestForProfile } from './assessments'
import { localDateISO } from './dates'

const ANSWERS = { in_place: 'In place', needs_improvement: 'Needs improvement', not_in_place: 'Not in place', not_applicable: 'Doesn’t apply', not_assessed: 'Not answered' }

export interface ChangesInput {
  assets: Asset[]
  assessments: Assessment[]
  risks: Risk[]
  actions: RemediationAction[]
  /** Null if it couldn't be loaded: then the score is left out. */
  overview: OverviewData | null
}

export interface Changes {
  /** YYYY-MM-DD */
  since: string
  score: { before: number | null; now: number } | null
  groups: { title: string; items: string[] }[]
}

export const CHANGES_NOTE = 'From the records as they are now. Anything deleted since then isn’t listed.'

/** Everything that happened on or after that day, in this browser's time zone. */
export function changesSince(data: ChangesInput, since: string, profile: WorkspaceProfile): Changes {
  const recent = (iso: string | null) => iso !== null && localDateISO(new Date(iso)) >= since
  const [year, month, day] = since.split('-').map(Number)
  const start = new Date(year, month - 1, day).getTime()
  const before = data.overview?.history.filter((point) => new Date(point.recorded_at).getTime() < start).at(-1)

  return {
    since,
    score: data.overview?.score ? { before: before?.score ?? null, now: data.overview.score.score } : null,
    groups: [
      {
        title: 'Tasks finished',
        items: data.actions.filter((action) => action.status === 'done' && recent(action.completed_at)).map((action) => action.title),
      },
      {
        title: 'Answers given or changed',
        items: [...latestForProfile(data.assessments, profile).values()].filter((one) => recent(one.assessed_at)).map((one) => `${one.title}: ${ANSWERS[one.status]}`),
      },
      { title: 'New risks', items: data.risks.filter((risk) => recent(risk.created_at)).map((risk) => risk.title) },
      {
        title: 'New tasks',
        items: data.actions.filter((action) => action.status !== 'done' && recent(action.created_at)).map((action) => action.title),
      },
      { title: 'Things added', items: data.assets.filter((asset) => recent(asset.created_at)).map((asset) => asset.name) },
    ].filter((group) => group.items.length > 0),
  }
}

export function scoreLine({ score }: Changes) {
  if (!score) return null
  if (score.before === null) return `Security score: ${score.now}. There wasn’t one yet on that day.`
  const by = score.now - score.before
  return `Security score: ${score.before} then, ${score.now} now${by === 0 ? ' (the same)' : ` (${by > 0 ? 'up' : 'down'} ${Math.abs(by)})`}.`
}

/** One sentence for the first page: the score, then how many of each. The lists come with the details. */
export function changesInShort(changes: Changes) {
  const counts = changes.groups.map((group) => `${group.title.toLowerCase()}: ${group.items.length}`).join(', ')
  return [scoreLine(changes), counts ? `${counts[0].toUpperCase()}${counts.slice(1)}.` : 'Nothing was added, answered or finished.'].filter(Boolean).join(' ')
}

// ----------------------------------------- the day of the last report

const KEY = 'securityHub.report.made'

function read(): string[] {
  try {
    const days: unknown = JSON.parse(window.localStorage.getItem(KEY) ?? '[]')
    return Array.isArray(days) ? days.filter((one) => /^\d{4}-\d\d-\d\d$/.test(String(one))) : []
  } catch {
    return []
  }
}

/** The day of the last report made in this browser, before today. '' if there is none. */
export function lastReportDay(today: string) {
  return read().filter((one) => one < today).at(-1) ?? ''
}

export function rememberReport(today: string) {
  try {
    window.localStorage.setItem(KEY, JSON.stringify([...read().filter((one) => one !== today), today].slice(-2)))
  } catch {
    // Storage can be unavailable (private mode); the date can still be chosen.
  }
}
