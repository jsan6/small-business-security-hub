import assert from 'node:assert/strict'
import { test } from 'node:test'

import { nextStep } from '../src/data/passport.ts'

const made = (more: object = {}) => ({
  kind: 'tv', answer: 'mine' as string | null, unreadable: false, is_router: false, steps: [] as string[], checklist: ['update', 'password', 'guest'],
  computer: null, phone: null, weaknesses: null, doors: null, ...more,
})
const says = (more: object) => nextStep(made(more), (door) => `the ${door} door`)

test('the most urgent thing comes first', () => {
  const everything = { weaknesses: { count: 1, settled: false }, doors: { found: { to_close: ['telnet'] } } }
  assert.match(says({ ...everything, answer: 'not_mine' }), /isn’t yours\. Block it/)
  assert.match(says({ ...everything, answer: null }), /Find out whether it’s yours/)
  assert.match(says({ ...everything, answer: 'not_sure' }), /Find out whether it’s yours/)
  assert.match(says(everything), /latest update.*may be affected/)
  assert.match(says({ ...everything, weaknesses: { count: 1, settled: true } }), /the telnet door/)
  assert.equal(says({}), 'Update it.')
  assert.equal(says({ steps: ['update'] }), 'Give its account a password of its own.')
})

test('after “Not mine”, the steps in order, then that they’re done', () => {
  assert.match(says({ answer: 'not_mine', steps: ['block'] }), /Change your Wi-Fi password/)
  assert.match(says({ answer: 'not_mine', steps: ['block', 'wifi_password', 'reconnect'] }), /all three steps/)
})

test('computers, phones and the router have steps elsewhere', () => {
  assert.match(says({ kind: 'computer', checklist: [] }), /checker/)
  assert.match(says({ kind: 'phone', checklist: [] }), /phone check/)
  assert.match(says({ kind: 'router', is_router: true, checklist: [] }), /Your router/)
})

test('with nothing left it never says safe', () => {
  const done = says({ steps: ['update', 'password', 'guest'] })
  assert.match(done, /Nothing on our list right now/)
  assert.doesNotMatch(done, /safe|secure|protected/i)
  assert.match(says({ unreadable: true }), /can’t be read/)
})
