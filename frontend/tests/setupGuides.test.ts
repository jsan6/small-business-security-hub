import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { test } from 'node:test'

import { guideForAsset, guideForKind, justBought, SETUP_GUIDES } from '../src/data/setupGuides.ts'

const python = (file: string) => readFileSync(new URL(`../../backend/app/${file}`, import.meta.url), 'utf8')

test('every guide is five short steps, each said once', () => {
  assert.deepEqual(Object.keys(SETUP_GUIDES).sort(), ['camera', 'computer', 'console', 'phone', 'plug', 'printer', 'router', 'speaker', 'tv'])
  for (const [kind, guide] of Object.entries(SETUP_GUIDES)) {
    assert.equal(guide.steps.length, 5, kind)
    assert.equal(new Set(guide.steps.map((step) => step.title)).size, 5, kind)
    for (const step of guide.steps) assert.ok(step.how.length < 260, `${kind}: ${step.title} is long`)
  }
})

test('every type on the Network page that fits a guide gets one that exists', () => {
  const kinds = [...python('network_types.py').match(/^KINDS = \{([\s\S]*?)^\}/m)![1].matchAll(/"(\w+)":/g)].map((found) => found[1])
  const without = kinds.filter((kind) => !guideForKind(kind))
  assert.deepEqual(without, ['watch', 'storage', 'other', 'unknown'])
  for (const kind of kinds) assert.ok(!guideForKind(kind) || SETUP_GUIDES[guideForKind(kind)!], kind)
})

test('the name says more than the type, and software is nothing to set up', () => {
  assert.equal(guideForAsset('Front door camera', 'Other'), 'camera')
  assert.equal(guideForAsset('Front door camera', 'Laptop'), 'camera') // the form starts on Laptop
  assert.equal(guideForAsset('Kim’s', 'Mobile Device'), 'phone')
  assert.equal(guideForAsset('Office', 'Network Equipment'), 'router')
  assert.equal(guideForAsset('Den', 'Printer'), 'printer')
  assert.equal(guideForAsset('Reception', 'Laptop'), 'computer')
  assert.equal(guideForAsset('Bookkeeping', 'Software'), null)
  assert.equal(guideForAsset('Highlights reel', 'Other'), null)
})

test('“just bought” is only for something new that’s yours', () => {
  const now = Date.parse('2026-12-31T12:00:00Z')
  const made = (more: object) => justBought({
    kind: 'tv', answer: 'mine', starting: false, first_seen_at: '2026-12-20T12:00:00Z', unreadable: false, checklist: ['update', 'guest'], steps: [], ...more }, now)
  assert.equal(made({}), true)
  for (const not of [{ answer: null }, { answer: 'not_mine' }, { starting: true }, { first_seen_at: '2026-11-20T12:00:00Z' }, { kind: 'unknown' }, { unreadable: true }, { steps: ['update', 'guest'] }]) {
    assert.equal(made(not), false, JSON.stringify(not))
  }
  assert.equal(made({ kind: 'phone', checklist: [] }), true)
})
