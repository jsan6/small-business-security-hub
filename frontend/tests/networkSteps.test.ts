// The server decides which steps a type of device gets; the words are on the
// page. This keeps the two together, run by Node's built-in runner (npm run test).
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { test } from 'node:test'

import { nextFor, stepWords } from '../src/data/networkSteps.ts'

const server = readFileSync(new URL('../../backend/app/network_steps.py', import.meta.url), 'utf8')
const lists = [...server.matchAll(/"(\w+)": (_SMART|\([^)]*\))/g)].map(([, kind, steps]) => ({
  kind, steps: [...(steps === '_SMART' ? server.match(/^_SMART = (.*)$/m)![1] : steps).matchAll(/"(\w+)"/g)].map((step) => step[1]),
}))

test('every step the server knows has words, for each type', () => {
  assert.ok(lists.length >= 14, `found only ${lists.length} lists`)
  for (const { kind, steps } of lists) {
    assert.ok(steps.length >= 2, kind)
    for (const step of steps) {
      const words = stepWords(kind, step)
      assert.ok(words?.title && words.why && words.how.length >= 2, `${kind}: ${step}`)
    }
  }
})

test('one next step, and only for what’s yours', () => {
  const device = (more: object) => ({ kind: 'tv', answer: 'mine', unreadable: false, checklist: [], computer: null, phone: null, maybe: null, steps: [], ...more })
  const link = { id: 1, name: 'x' }
  for (const [more, next] of [
    [{ checklist: ['update'] }, 'checklist'], [{ kind: 'computer' }, 'checker'], [{ kind: 'phone' }, 'phone'], [{ kind: 'tablet' }, 'phone'],
    [{ kind: 'computer', computer: link }, null], [{ kind: 'phone', phone: link }, null], [{ kind: 'unknown' }, null],
    // One with the same name: "It's the same one" is the step.
    [{ kind: 'computer', maybe: { ...link, place: 'computer' } }, null], [{ kind: 'phone', maybe: { ...link, place: 'phone' } }, null],
    [{ kind: 'computer', maybe: { ...link, place: 'asset' } }, 'checker'],
    ...[null, 'not_sure', 'not_mine'].map((answer) => [{ answer, checklist: ['update'] }, null]),
    [{ unreadable: true, checklist: ['update'] }, null],
  ] as [object, string | null][]) assert.equal(nextFor(device(more)), next, JSON.stringify(more))
})

test('every part and check of the score has words', async () => {
  const { CHECKS, PARTS } = await import('../src/data/networkScore.ts')
  const code = readFileSync(new URL('../../backend/app/network_score.py', import.meta.url), 'utf8')
  const keys = (name: string) => [...code.match(new RegExp(`^${name} = \\{(.*)\\}`, 'm'))![1].matchAll(/"(\w+)":/g)].map((key) => key[1])
  assert.deepEqual(Object.keys(PARTS), keys('PARTS'))
  assert.deepEqual(Object.keys(CHECKS).sort(), [...keys('SETUP'), ...keys('ACTIONS'), 'known', 'ports'].sort())
  for (const key of [...keys('SETUP'), ...keys('ACTIONS')]) assert.ok(CHECKS[key].fix && CHECKS[key].why, key)
})
