// Why the score changed, in a sentence. The server says what happened
// (backend/app/score_story.py); nothing is guessed here either.
import { CATALOGS } from '../data/controls.ts'

/** What moved one part of the score, as far as it's known (backend/app/score_story.py). */
export interface ScoreReason {
  part: 'controls' | 'devices' | 'risks' | 'actions' | 'network' | 'accounts'
  gain: number
  did: 'create' | 'update' | 'delete' | 'late' | 'switched' | 'joined' | 'left' | null
  name: string | null
  control: string | null
  status: string | null
}

const ANSWER: Record<string, string> = {
  in_place: 'in place', needs_improvement: 'needs improvement', not_in_place: 'not in place', not_applicable: 'doesn’t apply', not_assessed: 'not answered',
}
const COUNTED: Record<ScoreReason['part'], string> = {
  controls: 'The checklist', risks: 'Open risks', actions: 'Tasks', devices: 'Computers and phones', network: 'Your network', accounts: 'Your online accounts',
}

/** The item's title today, which may be written better than when it was answered. */
const titleOf = (key: string) => Object.values(CATALOGS).flatMap((one) => one.controls).find((one) => one.key === key)?.title

export function whyScoreChanged({ part, gain, did, name, control, status }: ScoreReason): string {
  const up = gain > 0
  if (did === 'joined') return `${COUNTED[part]} ${part === 'network' ? 'counts' : 'count'} from now on, so every part is worth a little less.`
  if (did === 'left') return `${COUNTED[part]} ${part === 'network' ? 'doesn’t' : 'don’t'} count any more, so the other parts are worth a little more.`
  if (part === 'controls') {
    if (did === 'switched') return 'The workspace switched to the other checklist, with other questions.'
    const title = (control && titleOf(control)) ?? name
    if (did === 'delete') return 'An answer on the checklist was cleared.'
    return title ? `“${title}” is now: ${ANSWER[status ?? ''] ?? 'changed'}.` : `The checklist went ${up ? 'up' : 'down'}.`
  }
  if (part === 'risks') {
    if (did === 'delete') return 'A risk was deleted.'
    if (!name) return up ? 'There’s less open risk.' : 'There’s more open risk.'
    if (did === 'create') return `New risk: “${name}”.`
    if (status === 'mitigated') return `The risk “${name}” is dealt with.`
    if (status === 'accepted') return `The risk “${name}” is accepted.`
    return status ? `The risk “${name}” is open again.` : `The risk “${name}” is ${up ? 'smaller' : 'bigger'} now.`
  }
  if (part === 'actions') {
    if (did === 'late') return 'A task’s date passed.'
    if (did === 'delete') return 'A late task was deleted.'
    if (!name) return up ? 'Fewer tasks are late.' : 'More tasks are late.'
    if (status === 'done') return `Done: “${name}”.`
    return up ? `“${name}” has a new date.` : `“${name}” is late.`
  }
  if (part === 'devices') return up ? 'More device checks pass.' : 'Fewer device checks pass, or a phone check got too old to count.'
  if (part === 'network') return up ? 'The network score went up.' : 'The network score went down.'
  return up ? 'Your online accounts are better protected.' : 'Something about an online account changed.'
}
