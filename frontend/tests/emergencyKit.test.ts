// The emergency kit never carries a secret (src/data/emergencyKit.ts).
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { test } from 'node:test'
import { LINES, looksSecret } from '../src/data/emergencyKit.ts'

test('passwords, PINs and codes are noticed', () => {
  for (const text of ['Tr0ub4dor&3', 'my password is fluffy', 'PIN: 4821', 'it’s 482913', 'ABCD-EFGH-JKLM', 'Summer2026!', 'code = 77', 'in the desk, 9917', 'hunter#22', 'k9$Lq2vX']) assert.equal(looksSecret(text), true, text)
  assert.equal(looksSecret('4821', true), true)
})

test('places, names and phone numbers aren’t', () => {
  for (const text of ['', 'Apple Passwords, on my phone and the laptop', '1Password', 'In the blue folder in the desk', 'My sister Kim (upstairs)', 'iCloud Drive', 'The WD drive in the hall closet', 'Nobody yet', 'kim@example.com']) assert.equal(looksSecret(text), false, text)
  for (const text of ['Kim 555-010-0199', '(555) 010-0142', '+44 20 7946 0000', '1-800-555-0100']) assert.equal(looksSecret(text, true), false, text)
})

test('the hints themselves would pass', () => {
  for (const { lines } of LINES) for (const line of lines) assert.equal(looksSecret(line.hint, line.phone), false, line.hint)
})

test('what’s typed has nowhere to go', () => {
  const source = readFileSync(new URL('../src/components/EmergencyKit.tsx', import.meta.url), 'utf8')
  for (const way of ['localStorage', 'sessionStorage', 'fetch(', 'axios', 'api.post', 'api.put', 'sendBeacon', 'console.']) assert.ok(!source.includes(way), way)
  assert.deepEqual([...source.matchAll(/from '\.\.\/services\/(\w+)'/g)].map((found) => found[1]), ['onlineAccounts'])
  assert.match(source, /import \{ getOnlineAccounts \}/)
})
