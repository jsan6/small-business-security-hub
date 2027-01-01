import assert from 'node:assert/strict'
import { test } from 'node:test'

import { companyFor, numbersLocked, PHONE_COMPANIES } from '../src/data/phoneCompanies.ts'

test('every guide is short and links to the company’s own page, or the FCC', () => {
  const hosts = Object.fromEntries(Object.entries(PHONE_COMPANIES).map(([key, { link }]) => [key, new URL(link.url).host]))
  assert.deepEqual(hosts, { verizon: 'www.verizon.com', att: 'www.att.com', tmobile: 'www.t-mobile.com', other: 'www.fcc.gov' })
  for (const [key, guide] of Object.entries(PHONE_COMPANIES)) {
    assert.ok(guide.steps.length === 3 && guide.know.length > 0, key)
    assert.ok(guide.link.url.startsWith('https://'), key)
  }
})

test('the company is guessed from the account’s name, and only when it’s named', () => {
  for (const [name, company] of Object.entries({
    'My Verizon plan': 'verizon', 'AT&T': 'att', 'at & t family': 'att', ATT: 'att', 'T-Mobile': 'tmobile', 'tmobile kids': 'tmobile',
    'Our phone plan': 'other', 'Matt’s plan': 'other', Battery: 'other', '': 'other',
  })) assert.equal(companyFor(name), company, name)
  assert.equal(companyFor(null), 'other')
})

test('numbers count as locked only when every phone company on the list says so', () => {
  const one = (number_lock: string | null, more = {}) => ({ kind: 'carrier', number_lock, unreadable: false, ...more })
  assert.equal(numbersLocked([]), false)
  assert.equal(numbersLocked([one('yes', { kind: 'bank' })]), false)
  assert.equal(numbersLocked([one('yes')]), true)
  assert.equal(numbersLocked([one('yes'), one('unknown')]), false)
  assert.equal(numbersLocked([one('yes', { unreadable: true })]), false)
})
