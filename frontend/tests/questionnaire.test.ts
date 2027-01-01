// The client questionnaire as text and as a spreadsheet.
import assert from 'node:assert/strict'
import { test } from 'node:test'
import { FOOTER, asCsv, asText } from '../src/utils/questionnaire.ts'

const page = { made_on: '2026-12-30', answers: [
  { key: 'a', question: 'One, two?', answer: 'Partly: “this” is true, and "that" isn’t.', basis: 'told' as const, gap: true },
  { key: 'b', question: 'Three?', answer: 'We haven’t checked this yet.', basis: 'unknown' as const, gap: true },
] }

test('both say when, what it’s based on, and that it’s no audit', () => {
  assert.ok(asText(page).startsWith('Security questions and answers, 2026-12-30\n\nOne, two?\nPartly') && asText(page).includes(FOOTER))
  const rows = asCsv(page).split('\r\n')
  assert.equal(rows[0], '\uFEFF"Question","Answer","Based on","Date"')
  assert.equal(rows[1], '"One, two?","Partly: “this” is true, and ""that"" isn’t.","Our own assessment","2026-12-30"')
  assert.ok(rows[2].includes('"Not known yet"') && rows[3].includes(FOOTER))
  assert.match(FOOTER, /aren’t a certificate or an outside audit/)
})
