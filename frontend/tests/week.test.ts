// "Your week": seven days, worked out from what's there, with nothing made up.
import assert from 'node:assert/strict'
import { test } from 'node:test'
import type { ChangesInput } from '../src/utils/changes.ts'
import { weekLine, yourWeek } from '../src/utils/week.ts'

const TODAY = new Date(2027, 0, 9, 15)
const day = (number: number, hour = 12) => new Date(2027, 0, number, hour).toISOString()
const why = (part: string, gain: number, more = {}) => ({ part, gain, did: null, name: null, control: null, status: null, ...more })
const data = (history: object[], more: object = {}) => ({
  assets: [], assessments: [], risks: [], actions: [], overview: { score: { score: 50 }, history, up: null }, ...more,
}) as unknown as ChangesInput

test('no score, no week', () => assert.equal(yourWeek({ ...data([]), overview: null }, 'personal', TODAY), null))

test('the last seven days, today included, and each sentence once', () => {
  const week = yourWeek(data([
    { recorded_at: day(1), score: 40, why: [] },
    { recorded_at: day(2, 23), score: 45, why: [why('risks', 5, { did: 'delete' })] }, // the day before the week began
    { recorded_at: day(3, 0), score: 47, why: [why('devices', 2)] },
    { recorded_at: day(5), score: 42, why: [why('actions', -5, { did: 'late' })] },
    { recorded_at: day(9), score: 50, why: [why('devices', 3), why('accounts', 5)] },
  ]), 'personal', TODAY)!
  assert.equal(week.from, '2027-01-03')
  assert.deepEqual([week.before, week.now], [45, 50])
  assert.deepEqual(week.better, ['More device checks pass.', 'Your online accounts are better protected.'])
  assert.deepEqual(week.lower, ['A task’s date passed.'])
  assert.equal(weekLine(week), 'Your score went from 45 to 50.')
})

test('a finished task is worth seeing, also when the score didn’t move, and isn’t said twice', () => {
  const done = { title: 'Call the bank', status: 'done', completed_at: day(8), created_at: day(1) }
  const week = yourWeek(data([{ recorded_at: day(1), score: 50, why: [] }, { recorded_at: day(8), score: 50, why: [why('actions', 5, { did: 'update', name: 'Call the bank', status: 'done' })] }], { actions: [done] }), 'personal', TODAY)!
  assert.deepEqual(week.better, ['Done: “Call the bank”.'])
  assert.equal(weekLine(week), 'Your score is 50, the same as a week ago.')
})

test('what was added is counted, without calling it good or bad', () => {
  const week = yourWeek(data([{ recorded_at: day(8), score: 50, why: [] }], {
    assets: [{ name: 'TV', created_at: day(7) }, { name: 'Phone', created_at: day(8) }], risks: [{ title: 'x', created_at: day(7) }],
  }), 'business', TODAY)!
  assert.deepEqual(week.added, ['1 new risk', '2 things added to your list'])
  assert.equal(weekLine(week), 'Your score is 50. It’s your first week with one.')
})
