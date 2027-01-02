// Advice made for the US is only hidden when someone said they're somewhere else.
import assert from 'node:assert/strict'
import { test } from 'node:test'
import { COUNTRIES, guessCountry, usAdvice } from '../src/utils/country.ts'

test('every country has a name of its own', () => {
  assert.equal(COUNTRIES.length, 243)
  assert.equal(new Set(COUNTRIES.map((one) => one.name)).size, 243)
  for (const { code, name } of COUNTRIES) assert.ok(/^[A-Z]{2}$/.test(code) && name !== code, code)
})

test('hidden only elsewhere: not when nobody said', () => {
  for (const code of [null, undefined, '', 'US', 'PR']) assert.ok(usAdvice(code))
  for (const code of ['CA', 'GB', 'MX', 'DE']) assert.ok(!usAdvice(code))
})

test('the first guess is a real country, or none', () => {
  assert.equal(guessCountry(['de', 'en-GB', 'en-US']), 'GB')
  assert.equal(guessCountry(['es-419', 'en']), null)
  assert.equal(guessCountry(['en-XX']), null)
})
