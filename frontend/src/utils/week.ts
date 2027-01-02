// "Your week": what changed in the last seven days, worked out from what the Overview already has.
// Nothing is stored for it, and nothing is compared with other people or with "a good week".
import type { WorkspaceProfile } from '../data/controls.ts'
import { changesSince, type ChangesInput } from './changes.ts'
import { localDateISO } from './dates.ts'
import { whyScoreChanged } from './scoreStory.ts'

export interface Week {
  /** YYYY-MM-DD, the first of the seven days. */
  from: string
  now: number
  /** Null if there was no score yet seven days ago. */
  before: number | null
  better: string[]
  lower: string[]
  /** "2 new tasks", "1 new risk": what was added, without a judgement. */
  added: string[]
}

const count = (number: number, one: string, many: string) => `${number} ${number === 1 ? one : many}`

export function yourWeek(data: ChangesInput, profile: WorkspaceProfile, today = new Date()): Week | null {
  if (!data.overview?.score) return null
  const first = new Date(today.getFullYear(), today.getMonth(), today.getDate() - 6)
  const from = localDateISO(first)
  const changes = changesSince(data, from, profile)
  const group = (title: string) => changes.groups.find((one) => one.title === title)?.items ?? []

  const better = new Set<string>()
  const lower = new Set<string>()
  const points = [...data.overview.history].reverse().filter((point) => new Date(point.recorded_at) >= first)
  for (const point of points) for (const reason of point.why) {
    if (reason.gain > 0) better.add(whyScoreChanged(reason))
    if (reason.gain < 0) lower.add(whyScoreChanged(reason))
  }
  // A task finished in time doesn't move the score, and is still worth seeing.
  for (const title of group('Tasks finished')) better.add(`Done: “${title}”.`)

  const added = ([['New tasks', 'new task', 'new tasks'], ['New risks', 'new risk', 'new risks'], ['Things added', 'thing added to your list', 'things added to your list']] as const)
    .flatMap(([title, one, many]) => (group(title).length ? [count(group(title).length, one, many)] : []))

  return { from, now: changes.score!.now, before: changes.score!.before, better: [...better], lower: [...lower], added }
}

export function weekLine({ now, before }: Week): string {
  if (before === null) return `Your score is ${now}. It’s your first week with one.`
  if (before === now) return `Your score is ${now}, the same as a week ago.`
  return `Your score went from ${before} to ${now}.`
}
