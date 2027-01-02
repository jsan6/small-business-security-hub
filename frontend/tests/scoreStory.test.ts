// Why the score changed, in sentences: what happened, never more than is known, and no praise or blame.
import assert from 'node:assert/strict'
import { test } from 'node:test'
import type { ScoreReason } from '../src/services/api.ts'
import { whyScoreChanged } from '../src/utils/scoreStory.ts'

const said = (more: Partial<ScoreReason>) => whyScoreChanged({ part: 'controls', gain: 3, did: null, name: null, control: null, status: null, ...more })

const CASES: [Partial<ScoreReason>, string][] = [
  [{ did: 'create', control: 'AC-02', name: 'All staff accounts use MFA', status: 'in_place' }, '“All staff accounts use two-step sign-in” is now: in place.'],
  [{ did: 'update', control: 'OWN-1', name: 'The shed is locked', status: 'not_in_place', gain: -2 }, '“The shed is locked” is now: not in place.'],
  [{ did: 'delete', gain: -2 }, 'An answer on the checklist was cleared.'],
  [{ did: 'switched' }, 'The workspace switched to the other checklist, with other questions.'],
  [{ gain: -1 }, 'The checklist went down.'],
  [{ part: 'risks', did: 'create', name: 'Old laptop', status: 'open', gain: -10 }, 'New risk: “Old laptop”.'],
  [{ part: 'risks', did: 'update', name: 'Old laptop', status: 'mitigated' }, 'The risk “Old laptop” is dealt with.'],
  [{ part: 'risks', did: 'update', name: 'Old laptop', status: 'accepted' }, 'The risk “Old laptop” is accepted.'],
  [{ part: 'risks', did: 'update', name: 'Old laptop', status: 'open', gain: -5 }, 'The risk “Old laptop” is open again.'],
  [{ part: 'risks', did: 'update', name: 'Old laptop', gain: -5 }, 'The risk “Old laptop” is bigger now.'],
  [{ part: 'risks', did: 'delete' }, 'A risk was deleted.'],
  [{ part: 'risks' }, 'There’s less open risk.'],
  [{ part: 'actions', did: 'late', gain: -5 }, 'A task’s date passed.'],
  [{ part: 'actions', did: 'update', name: 'Call the bank', status: 'done' }, 'Done: “Call the bank”.'],
  [{ part: 'actions', did: 'update', name: 'Call the bank' }, '“Call the bank” has a new date.'],
  [{ part: 'actions', did: 'create', name: 'Call the bank', status: 'todo', gain: -5 }, '“Call the bank” is late.'],
  [{ part: 'devices', did: 'joined', gain: 0 }, 'Computers and phones count from now on, so every part is worth a little less.'],
  [{ part: 'network', did: 'left', gain: 0 }, 'Your network doesn’t count any more, so the other parts are worth a little more.'],
  [{ part: 'devices', gain: -2 }, 'Fewer device checks pass, or a phone check got too old to count.'],
  [{ part: 'accounts' }, 'Your online accounts are better protected.'],
]

for (const [reason, sentence] of CASES) test(sentence, () => assert.equal(said(reason), sentence))

test('no praise, no blame', () => {
  for (const [reason] of CASES) assert.doesNotMatch(said(reason), /!|great|well done|oh no|sadly|unfortunately|streak|should/i)
})
