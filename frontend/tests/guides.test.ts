// The guides' steps: the same here and on the server, with official links only.
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { test } from 'node:test'
import { BUREAUS, GOOD_TO_KNOW, LIFTING, MORE } from '../src/data/creditFreeze.ts'
import { ABOUT, FIRST, HONEST, HOW, SITES } from '../src/data/footprint.ts'

const server = readFileSync(new URL('../../backend/app/guides.py', import.meta.url), 'utf8')
const steps = (guide: string) => [...new RegExp(`"${guide}": \\(([^)]*)\\)`).exec(server)![1].matchAll(/"(\w+)"/g)].map((found) => found[1])

test('the server knows the same steps', () => {
  assert.deepEqual(steps('credit_freeze'), BUREAUS.map((bureau) => bureau.key))
  assert.deepEqual(steps('footprint'), [...FIRST, ...SITES].map((step) => step.key))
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
