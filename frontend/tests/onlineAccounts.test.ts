import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { test } from 'node:test'

import { byUrgency, IMPORTANCE, KINDS, START_WITH, stepsFor, TWO_STEP } from '../src/data/onlineAccounts.ts'

const NOW = Date.parse('2026-12-31T12:00:00Z')
const account = (more: object = {}) => ({
  id: 1, name: 'Made-up', kind: 'bank', importance: 'normal', two_step: 'app', recovery: 'yes', codes_saved: 'yes', reviewed_at: '2026-12-01T12:00:00Z', unreadable: false, ...more,
})
const keys = (more: object) => stepsFor(account(more), NOW).map((step) => step.key)

test('the words cover exactly what the server accepts', () => {
  const server = readFileSync(new URL('../../backend/app/online_accounts.py', import.meta.url), 'utf8')
  const allowed = (name: string) => [...server.match(new RegExp(`^${name} = Literal\\[([^\\]]+)\\]`, 'm'))![1].matchAll(/"(\w+)"/g)].map((found) => found[1]).sort()
  assert.deepEqual(Object.keys(KINDS).sort(), allowed('Kind'))
  assert.deepEqual(Object.keys(TWO_STEP).sort(), allowed('TwoStep'))
  assert.deepEqual(Object.keys(IMPORTANCE).sort(), allowed('Importance'))
  for (const kind of START_WITH) assert.ok(KINDS[kind], kind)
})

test('the next step is the one that helps most', () => {
  assert.deepEqual(keys({}), [])
  assert.deepEqual(keys({ two_step: 'no', recovery: 'no', codes_saved: 'no' }), ['two_step', 'recovery']) // no codes without two-step
  assert.deepEqual(keys({ two_step: 'text', codes_saved: 'unknown' }), ['codes_saved', 'stronger'])
  assert.deepEqual(keys({ reviewed_at: '2025-12-01T12:00:00Z' }), ['review'])
  assert.deepEqual(keys({ unreadable: true, two_step: null, recovery: null, codes_saved: null, reviewed_at: '2024-12-01T12:00:00Z' }), [])
})

test('“not checked yet” asks to check, and never says it’s off', () => {
  const [step] = stepsFor(account({ two_step: 'unknown' }), NOW)
  assert.equal(step.title, 'Check whether two-step sign-in is on')
  assert.equal(stepsFor(account({ two_step: 'no' }), NOW)[0].title, 'Turn on two-step sign-in')
})

test('links go only to the companies’ own help pages', () => {
  const hosts = new Set<string>()
  for (const kind of Object.keys(KINDS)) {
    for (const two_step of ['no', 'text']) {
      for (const step of stepsFor(account({ kind, two_step, recovery: 'no', codes_saved: 'no' }), NOW)) {
        for (const link of step.links) hosts.add(new URL(link.url).origin)
      }
    }
  }
  assert.deepEqual([...hosts].sort(), ['https://support.apple.com', 'https://support.google.com', 'https://support.microsoft.com'])
})

test('what matters most and has no two-step sign-in comes first', () => {
  const list = [
    account({ id: 1, name: 'Fine' }), account({ id: 2, name: 'Not checked', two_step: 'unknown', importance: 'high' }),
    account({ id: 3, name: 'Shop', two_step: 'no', importance: 'low' }), account({ id: 4, name: 'Zebra bank', two_step: 'no', importance: 'high' }),
    account({ id: 5, name: null, unreadable: true, two_step: null }), account({ id: 6, name: 'No codes', codes_saved: 'no' }),
  ]
  assert.deepEqual(byUrgency(list).map((item) => item.id), [4, 3, 2, 6, 1, 5])
  assert.equal(list[0].id, 1) // the list itself stays as it was
})
