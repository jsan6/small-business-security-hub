// The words on the pages keep to docs/voice.md. Its table of words we don't use is the rule:
// this test reads it, so the guide and the app can't drift apart. The server's own texts,
// emails and help pages are read by backend/tests/test_voice.py.
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { test } from 'node:test'
import { PAGE_NAMES } from '../src/utils/menuWords.ts'
import { files, saidIn } from './words/said.ts'

const guide = readFileSync('../docs/voice.md', 'utf8')
const banned = guide.split('## Words we don’t use')[1] ?? guide.split("## Words we don't use")[1]
const words = banned.split('\n').filter((line) => line.startsWith('| ') && !line.startsWith('| Not this')).flatMap((line) => line.split('|')[1].split(',').map((word) => word.trim()))
const pattern = new RegExp(`(?<![\\w-])(${words.map((word) => word.replace(/[.*+?^${}()|[\]\\]/g, '\\$&').replaceAll("'", "['’]")).join('|')})(?![\\w-])`, 'i')

/** The places that need such a word, each with its reason. */
const NEEDED: [file: string, words: string, why: string][] = [
  ['components/DeviceApps.tsx', 'so this can’t tell you that an app is up to date', 'says what it can’t know'],
  ['data/controls.ts', 'Also called MFA or 2FA.', 'explains the words'],
  ['data/badDay.ts', 'Look for “two-step” or “two-factor” in the security settings.', 'what other companies call it'],
  ['data/howTo.ts', 'Apple: two-factor authentication', 'the name of Apple’s page'],
  ['data/howTo.ts', 'Microsoft: two-step verification', 'the name of Microsoft’s page'],
  ['data/howTo.ts', 'Two-factor authentication should say On.', 'the words on an iPhone'],
  ['data/howTo.ts', 'turn on two-step verification.', 'the words on Microsoft’s page'],
  ['data/howTo.ts', 'Look for “security” or “two-factor” in its account settings.', 'what other companies call it'],
  ['data/howTo.ts', 'look for Security, then “two-step”, “2FA” or “two-factor”.', 'what other companies call it'],
  ['data/networkSteps.ts', 'look for “Two-step verification” or “Two-factor authentication”.', 'what other companies call it'],
  ['data/onlineAccounts.ts', 'Apple: two-factor authentication', 'the name of Apple’s page'],
  ['data/onlineAccounts.ts', 'Microsoft: two-step verification', 'the name of Microsoft’s page'],
  ['data/onlineAccounts.ts', 'Look for “Two-step verification”, “Two-factor authentication” or “2FA”.', 'what other companies call it'],
  ['utils/spreadsheet.ts', 'asset name', 'a column in someone’s own spreadsheet'],
  ['utils/spreadsheet.ts', 'asset type', 'a column in someone’s own spreadsheet'],
]

// Pages have a fixed name in the code ("Remediation"); people read the one in PAGE_NAMES.
const INSIDE = new Set(Object.keys(PAGE_NAMES))

const everything = files('src', /\.tsx?$/).flatMap((file) => saidIn(file)).filter((said) => !INSIDE.has(said.words))

test('the guide has a table of words we don’t use', () => {
  assert.ok(words.length > 30)
  for (const word of ["you're safe", 'up to date', 'asset', 'act now']) assert.ok(words.includes(word), word)
})

test('nothing on the pages uses a word from that table', () => {
  assert.ok(everything.length > 2500, 'the texts are found')
  const found = everything.filter(({ place, words: said }) => pattern.test(NEEDED.reduce((rest, [file, allowed]) => place.startsWith(`src/${file}:`) ? rest.replace(allowed, '') : rest, said)))
  assert.deepEqual(found.map(({ place, words: said }) => `${place}: “${pattern.exec(said)?.[0]}” in: ${said}`), [])
})

test('a page is called what it’s called in the menu', () => {
  const old = /\b(Devices page|(open|on|under) Devices\b(?! (that|you|and)))|Asset Inventory|Risk Register|Security Assessments|Remediation page|Audit Log\b/
  const found = everything.filter(({ words: said }) => old.test(said))
  assert.deepEqual(found.map(({ place, words: said }) => `${place}: ${said}`), [])
})

test('every exception is still needed', () => {
  for (const [file, allowed] of NEEDED) assert.ok(everything.some(({ place, words: said }) => place.startsWith(`src/${file}:`) && said.includes(allowed)), `${file}: ${allowed}`)
})

test('the test notices a banned word in markup, a label, a message and a longer text with values in it', () => {
  const said = saidIn('made-up.tsx', `
    // assets in a comment are fine
    import { assets } from './assets'
    export const A = ({ n }: { n: number }) => <p className="assets-grid up-to-date" aria-label="Unable to open">You're safe <b title="Please wait">now</b> {'Your asset list'} {\`\${n} assets found\`}</p>
  `).filter((one) => pattern.test(one.words)).map((one) => one.words)
  assert.deepEqual(said, ['Unable to open', "You're safe", 'Please wait', 'Your asset list', '… assets found'])
})

test('words in capitals only where a name has them', () => {
  // "Save changes", not "Save Changes". Names of things outside Security Hub keep their own capitals.
  const names = /Security (Hub|Wrapped)|Wi-Fi|Windows|Google|Apple|Microsoft|Find My|Mac\b|Social Security|United States|Have I Been Pwned|PDF|CSV|QR/
  const shouting = everything.filter(({ place, words: said }) => !place.startsWith('src/data/') && /^[A-Z][a-z]+( [A-Z][a-z]+)+$/.test(said) && !names.test(said))
  assert.deepEqual(shouting.map(({ place, words: said }) => `${place}: ${said}`), [])
})
