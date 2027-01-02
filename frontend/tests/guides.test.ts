// The guides' steps: the same here and on the server, with official links only.
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { test } from 'node:test'
import { BUREAUS, GOOD_TO_KNOW, LIFTING, MORE } from '../src/data/creditFreeze.ts'
import { MOMENTS } from '../src/data/momentGuides.ts'
import { ABOUT, FIRST, HONEST, HOW, SITES } from '../src/data/footprint.ts'

const server = readFileSync(new URL('../../backend/app/guides.py', import.meta.url), 'utf8')
const steps = (guide: string) => [...new RegExp(`"${guide}": \\(([^)]*)\\)`).exec(server)![1].matchAll(/"(\w+)"/g)].map((found) => found[1])

test('the server knows the same steps', () => {
  assert.deepEqual(steps('credit_freeze'), BUREAUS.map((bureau) => bureau.key))
  assert.deepEqual(steps('footprint'), [...FIRST, ...SITES].map((step) => step.key))
  for (const guide of MOMENTS) assert.deepEqual(steps(guide.key), guide.steps.map((step) => step.key))
})

test('only official pages, over https', () => {
  const official = ['www.equifax.com', 'www.experian.com', 'www.transunion.com', 'consumer.ftc.gov', 'www.usa.gov']
  for (const { url } of [...BUREAUS, ...MORE]) assert.ok(official.includes(new URL(url).host) && url.startsWith('https://'), url)
  for (const url of [ABOUT.url, ...FIRST.map((step) => step.url!)]) assert.ok(['consumer.ftc.gov', 'support.google.com', 'privacy.ca.gov', 'www.donotcall.gov'].includes(new URL(url).host), url)
  // Nobody has checked these sites' opt-out pages yet, so they have no link.
  assert.ok(SITES.every((one) => !one.url))
  for (const bureau of BUREAUS) assert.ok(new URL(bureau.url).host.includes(bureau.key))
})

test('it doesn’t promise too much', () => {
  const words = JSON.stringify([GOOD_TO_KNOW, LIFTING, FIRST, HOW, HONEST])
  assert.ok(!/impossible|guarantee|can’t steal|fully protected/i.test(words))
  assert.match(words, /What it doesn’t stop/)
})

test('the calendar has the same four things, with the same names, as the bell', () => {
  const ours = readFileSync(new URL('../src/components/SecurityCalendar.tsx', import.meta.url), 'utf8')
  const theirs = readFileSync(new URL('../../backend/app/calendar_api.py', import.meta.url), 'utf8')
  const named = [...theirs.matchAll(/"(\w+)": \{"every": \d+, "first": \d+, "title": "([^"]+)"/g)]
  assert.equal(named.length, 4)
  for (const [, key, title] of named) assert.ok(ours.includes(`${key}: { title: '${title}'`), key)
})

test('a new phone: what can’t be undone comes after what it would lose', () => {
  const order = MOMENTS.find((guide) => guide.key === 'new_phone')!.steps.map((step) => step.key)
  for (const first of ['backup', 'copy', 'codes', 'number', 'accounts']) assert.ok(order.indexOf(first) < order.indexOf('erase'), first)
  assert.ok(order.indexOf('codes') < order.indexOf('accounts'))
})

test('the two moments stay short and ask for no secret', () => {
  for (const guide of MOMENTS) {
    assert.equal(guide.steps.length, 10)
    for (const step of guide.steps) assert.ok(step.how.length <= 260 && !/https?:|type (it|them) here/i.test(step.how), step.title)
  }
})
