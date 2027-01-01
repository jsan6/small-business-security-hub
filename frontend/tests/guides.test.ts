// The guides' steps: the same here and on the server, with official links only.
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { test } from 'node:test'
import { BUREAUS, GOOD_TO_KNOW, LIFTING, MORE } from '../src/data/creditFreeze.ts'

const server = readFileSync(new URL('../../backend/app/guides.py', import.meta.url), 'utf8')
const steps = (guide: string) => [...new RegExp(`"${guide}": \\(([^)]*)\\)`).exec(server)![1].matchAll(/"(\w+)"/g)].map((found) => found[1])

test('the server knows the same steps', () => assert.deepEqual(steps('credit_freeze'), BUREAUS.map((bureau) => bureau.key)))

test('only official pages, over https', () => {
  const official = ['www.equifax.com', 'www.experian.com', 'www.transunion.com', 'consumer.ftc.gov', 'www.usa.gov']
  for (const { url } of [...BUREAUS, ...MORE]) assert.ok(official.includes(new URL(url).host) && url.startsWith('https://'), url)
  for (const bureau of BUREAUS) assert.ok(new URL(bureau.url).host.includes(bureau.key))
})

test('it doesn’t promise too much', () => {
  const words = JSON.stringify([GOOD_TO_KNOW, LIFTING])
  assert.ok(!/impossible|guarantee|can’t steal|fully protected/i.test(words))
  assert.match(words, /What it doesn’t stop/)
})
