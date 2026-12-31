// Bad Day Mode's steps: the right order, official links only, no phone numbers,
// and nothing that promises more than this page can know.
import assert from 'node:assert/strict'
import { test } from 'node:test'
import {
  ACCOUNTS, BAD_DAY_CHECKED, HAPPENED, OFFICIAL_SITES, accountChoices, linksFor, linksMayBeOld, stepsFor,
  type Account, type Answers, type CanSignIn, type Happened,
} from '../src/data/badDay.ts'

const happened = Object.keys(HAPPENED) as Happened[]

/** Every mix of answers that the questions allow. */
function* everyMix(): Generator<Answers> {
  for (let bits = 1; bits < 2 ** happened.length; bits++) {
    const chosen = happened.filter((_, i) => bits & (2 ** i))
    if (chosen.includes('unsure') && chosen.length > 1) continue
    const choices = accountChoices(chosen)
    const some: Account[][] = choices.length ? [...choices.map((one) => [one]), choices] : [[]]
    for (const picked of some) {
      for (const canSignIn of ['yes', 'no', 'unknown'] as CanSignIn[]) yield { happened: chosen, accounts: picked, canSignIn }
    }
  }
}
const mixes = [...everyMix()]
const ids = (answers: Partial<Answers>) => stepsFor({ happened: [], accounts: [], ...answers }).map((step) => step.id)

test('money comes first, in every mix of answers', () => {
  assert.ok(mixes.length > 1000)
  for (const mix of mixes) {
    const steps = ids(mix)
    if (mix.happened.includes('money') || mix.accounts.includes('bank')) assert.equal(steps[0], 'bank-call', JSON.stringify(mix))
    else if (mix.happened.includes('clicked')) assert.equal(steps[0], 'clicked-card', JSON.stringify(mix))
  }
})

test('then email, then the phone number, then the rest, whatever order they were tapped in', () => {
  const steps = ids({ happened: ['device', 'email', 'money'], accounts: ['google'], canSignIn: 'no' })
  const places = ['bank-call', 'account-recover', 'email-secure', 'device-lost', 'money-report'].map((id) => steps.indexOf(id))
  assert.ok(!places.includes(-1), steps.join())
  assert.deepEqual(places, [...places].sort((a, b) => a - b))
})

test('every mix has steps, and none twice', () => {
  for (const mix of mixes) {
    const steps = ids(mix)
    assert.ok(steps.length >= 3, JSON.stringify(mix))
    assert.equal(new Set(steps).size, steps.length, JSON.stringify(mix))
  }
})

test('someone locked out of Google starts at Google’s own recovery page', () => {
  const [first] = stepsFor({ happened: ['email'], accounts: ['google'], canSignIn: 'no' })
  assert.equal(first.id, 'account-recover')
  assert.deepEqual(first.links?.map((link) => new URL(link.url).hostname), ['support.google.com'])
  assert.ok(!ids({ happened: ['email'], accounts: ['google'], canSignIn: 'yes' }).includes('account-recover'))
})

test('a second account isn’t forgotten when email is one of the answers', () => {
  const steps = ids({ happened: ['email', 'code'], accounts: ['google', 'other'], canSignIn: 'yes' })
  assert.ok(steps.includes('email-secure') && steps.includes('account-password'), steps.join())
})

const everyStep = new Map(mixes.flatMap((mix) => stepsFor(mix)).map((step) => [`${step.id} ${step.title}`, step]))
const words = [
  ...[...everyStep.values()].flatMap((step) => [step.title, ...step.how, ...(step.links ?? []).map((link) => link.label)]),
  ...Object.values(HAPPENED), ...Object.values(ACCOUNTS),
]

test('links are https, to official sites, and carry nothing about the person', () => {
  for (const { links = [] } of everyStep.values()) {
    for (const { url, us } of links) {
      const { protocol, hostname, search, hash } = new URL(url)
      assert.equal(protocol, 'https:', url)
      assert.ok(OFFICIAL_SITES.includes(hostname), `${hostname} isn't on the list`)
      assert.equal(search + hash, '', url)
      assert.equal(Boolean(us), hostname.endsWith('.gov'), `${url}: US government pages are marked`)
    }
  }
})

test('somewhere else, only the makers’ pages are shown', () => {
  for (const step of everyStep.values()) {
    assert.ok(linksFor(step, false).every((link) => !link.url.includes('.gov')), step.id)
    assert.equal(linksFor(step, true).length, step.links?.length ?? 0)
  }
})

test('there are no phone numbers', () => {
  for (const text of words) assert.doesNotMatch(text, /\d[\d\s().-]{1,}\d/, text)
})

test('it never promises safety, and never blames', () => {
  for (const text of words) assert.doesNotMatch(text, /you.re safe|you are safe|all clear|nothing to worry|should have|your fault|problem is (over|solved)/i, text)
})

test('old links say so', () => {
  const checked = Date.parse(BAD_DAY_CHECKED)
  assert.equal(linksMayBeOld(new Date(checked + 179 * 86_400_000)), false)
  assert.equal(linksMayBeOld(new Date(checked + 181 * 86_400_000)), true)
})
