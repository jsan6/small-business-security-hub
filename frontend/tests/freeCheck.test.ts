// The free check's questions: short, honest, and tied to real help pages and checklist lines.
import assert from 'node:assert/strict'
import { existsSync } from 'node:fs'
import { test } from 'node:test'
import { CATALOGS } from '../src/data/controls.ts'
import { CHECK, forChecklist, inGoodShape, topFixes, type Replies } from '../src/data/freeCheck.ts'

const all = (reply: 'yes' | 'no' | 'unsure') => Object.fromEntries(CHECK.map(({ key }) => [key, reply])) as Replies

test('eight questions, each with a fix, a help page and a real checklist line', () => {
  assert.equal(CHECK.length, 8)
  for (const { key, help, control, fix } of CHECK) {
    assert.ok(existsSync(new URL(`../../docs/help/${help}.md`, import.meta.url)), key)
    assert.equal(fix.how.length, 3)
    for (const about of ['personal', 'business'] as const) {
      if (control[about]) assert.ok(CATALOGS[about].controls.some((one) => one.key === control[about]), `${key} ${about}`)
    }
  }
})

test('three fixes at most, and your email comes first', () => {
  assert.deepEqual(topFixes(all('no')).map((one) => one.key), ['email', 'passwords', 'updates'])
  assert.deepEqual(topFixes({ ...all('yes'), lost: 'unsure', backup: 'partly' }).map((one) => one.key), ['backup', 'lost'])
  assert.deepEqual(topFixes(all('yes')), [])
  assert.equal(inGoodShape({ ...all('yes'), scams: 'partly' }), 7)
})

test('“I’m not sure” is never written on the checklist, and neither is what has no line there', () => {
  assert.deepEqual(forChecklist({ about: 'personal', replies: all('unsure') }), [])
  assert.equal(forChecklist({ about: 'personal', replies: all('yes') }).length, 8)
  assert.deepEqual(forChecklist({ about: 'business', replies: { ...all('no'), email: 'yes' } }), [
    { control: 'AC-02', status: 'in_place' }, { control: 'DV-01', status: 'not_in_place' }, { control: 'DP-01', status: 'not_in_place' },
  ])
})
