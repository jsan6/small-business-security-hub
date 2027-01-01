// The leaving checklist's steps: the same here and on the server.
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { test } from 'node:test'
import { LEAVING_STEPS } from '../src/data/leaving.ts'

const server = readFileSync(new URL('../../backend/app/leaving.py', import.meta.url), 'utf8')

test('the server knows the same steps, by the same names', () => {
  const steps = [.../^STEPS = \(([^)]*)\)/m.exec(server)![1].matchAll(/"(\w+)"/g)].map((found) => found[1])
  assert.deepEqual(steps, LEAVING_STEPS.map((step) => step.key))
  const titles = [.../^TITLES = \{([^}]*)\}/m.exec(server)![1].matchAll(/"(\w+)": "([^"]+)"/g)].map((found) => [found[1], found[2]])
  assert.deepEqual(titles, LEAVING_STEPS.map((step) => [step.key, step.title]))
  const typed = [.../^Step = Literal\[([^\]]*)\]/m.exec(server)![1].matchAll(/"(\w+)"/g)].map((found) => found[1])
  assert.deepEqual(typed, steps)
})

test('email comes first', () => assert.equal(LEAVING_STEPS[0].key, 'email'))
