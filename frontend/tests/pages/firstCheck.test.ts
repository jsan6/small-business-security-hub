// The first five minutes: from "Your next step" straight into checking this device. npm run build && npm run test:pages
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import { after, before, describe, test } from 'node:test'
import { startBrowser, startSite, type Page, type Site } from './browser.ts'

let browser: Awaited<ReturnType<typeof startBrowser>>
before(async () => {
  browser = await startBrowser()
})
after(() => browser?.stop())

const IPHONE = 'Mozilla/5.0 (iPhone; CPU iPhone OS 26_2 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/26.2 Mobile/15E148 Safari/604.1'
const MAC = 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/26.2 Safari/605.1.15'
const CHECKS = ['Screen lock', 'Updates', 'Find My'].map((title, n) => ({ id: `c${n}`, title, why: 'Why it matters.', how: `Settings, step ${n}.`, core: n === 0 }))
const FIRST = { key: 'step:first-device', kind: 'first_device', level: 'first', title: 'Check your first device', detail: 'About 5 minutes.', page: 'Devices', control: null }
const phone = (more = {}) => ({
  id: 7, name: 'Sam’s iPhone', kind: 'iphone', owner_user_id: 1, owner_name: 'Sam', created_at: '2027-01-01T12:00:00Z',
  latest_check: null, recheck_due: false, stale: false, can_manage: true, ...more,
})
const checked = phone({
  latest_check: { id: 3, checked_at: '2027-01-01T12:05:00Z', checked_by: 'Sam', os_version: null, done: 2, not_done: 1, answers: { c0: 'done', c1: 'not_yet', c2: 'done' }, unreadable: false },
})

async function holding(agent: string, role: 'owner' | 'member', check: (page: Page, site: Site) => Promise<void>) {
  const site = await startSite()
  Object.assign(site.answers['/auth/status'].user, { role, name: 'Sam Made-up' })
  site.answers['/next-step'] = { step: FIRST, more: [], left: 0 }
  site.answers['/mobile-devices'] = []
  site.answers['/devices'] = []
  site.answers['/mobile-devices/checks'] = { iphone: CHECKS, ipad: CHECKS, android: CHECKS }
  const page = await browser.newPage({ folded: true })
  try {
    await page.agent(agent)
    await page.open(site.url)
    await page.shows('Check your first device')
    await check(page, site)
  } finally {
    await page.close()
    site.stop()
  }
}
const sent = (site: Site, to: string) => site.sent.filter((one) => one.to === to).map((one) => one.body)
/** How many pairing codes were asked for. They're asked for without a body, so they aren't in `sent`. */
const codes = (site: Site) => site.asked.filter((path) => path === '/devices/pairing-codes').length

describe('The first check', { concurrency: 4 }, () => {
  test('on an iPhone: one press to start, one for each question, and the result in view', () => holding(IPHONE, 'owner', async (page, site) => {
    site.answers['POST /mobile-devices'] = phone()
    site.answers['POST /mobile-devices/7/checks'] = checked
    await page.click('Check this iPhone')
    await page.shows('Question 1 of 3')
    await page.shows('Checking Sam’s iPhone')
    assert.deepEqual(sent(site, 'POST /mobile-devices'), [], 'nothing is added before the questions are answered')
    await page.click('Done', 'dialog')
    await page.shows('Question 2 of 3')
    await page.click('Not yet', 'dialog')
    await page.shows('Question 3 of 3')
    await page.click('Done', 'dialog')
    await page.shows('2 of 3 done')
    site.answers['/mobile-devices'] = [checked]
    await page.click('Save this check')
    await page.shows('2 of 3 done. 1 to fix:')
    await page.shows('How to fix: Settings, step 1.') // open already
    assert.deepEqual(sent(site, 'POST /mobile-devices'), [{ name: 'Sam’s iPhone', kind: 'iphone' }])
    assert.deepEqual(sent(site, 'POST /mobile-devices/7/checks').map((body) => (body as { answers: object }).answers), [{ c0: 'done', c1: 'not_yet', c2: 'done' }])
    await page.until('the result to be in view', () => page.run<boolean>(
      `(() => { const box = document.activeElement.getBoundingClientRect(); return document.activeElement.innerText === 'Sam’s iPhone' && box.top >= 0 && box.bottom <= innerHeight })()`))
  }))

  test('a slip can be put right, and closing keeps nothing', () => holding(IPHONE, 'member', async (page, site) => {
    await page.click('Check this iPhone')
    await page.shows('Question 1 of 3')
    await page.click('Not yet', 'dialog')
    await page.shows('Question 2 of 3')
    await page.click('Back', 'dialog')
    await page.shows('Question 1 of 3')
    assert.equal(await page.run(`[...document.querySelectorAll('dialog button')].find((one) => one.innerText === 'Not yet').getAttribute('aria-pressed')`), 'true')
    await page.click('Done', 'dialog')
    await page.shows('Question 2 of 3')
    await page.click('Close without saving')
    await page.shows('No phones or tablets yet.')
    assert.deepEqual(site.sent.filter((one) => one.to.includes('mobile-devices')), [])
  }))

  test('when saving fails halfway, trying again doesn’t add it twice', () => holding(IPHONE, 'owner', async (page, site) => {
    site.answers['POST /mobile-devices'] = phone()
    site.refusing.set('POST /mobile-devices/7/checks', { status: 503, detail: 'Try again in a minute.' })
    await page.click('Check this iPhone')
    for (const question of [1, 2, 3]) {
      await page.shows(`Question ${question} of 3`)
      await page.click('Done', 'dialog')
    }
    await page.click('Save this check')
    await page.shows('Try again in a minute.')
    site.refusing.delete('POST /mobile-devices/7/checks')
    site.answers['POST /mobile-devices/7/checks'] = checked
    site.answers['/mobile-devices'] = [checked]
    await page.click('Save this check')
    await page.shows('1 to fix:')
    assert.equal(sent(site, 'POST /mobile-devices').length, 1)
  }))

  test('on a Mac: one press, and the command is there', () => holding(MAC, 'owner', async (page, site) => {
    site.answers['POST /devices/pairing-codes'] = { code: 'ABCD-EFGH', expires_at: new Date(Date.now() + 900_000).toISOString() }
    await page.click('Check this Mac')
    await page.shows('ABCD-EFGH')
    assert.equal(codes(site), 1)
    // It pairs: what it found is said right here, with what to do first.
    const check = (id: string, title: string, status: string, fix: string | null = null) => ({ id, title, status, evidence: 'Made up.', fix })
    const known = JSON.parse(readFileSync(join(import.meta.dirname, 'answers.json'), 'utf8'))['/devices'][0]
    site.answers['/devices'] = [{ ...known, id: 991, name: 'Made-up Mac', latest_report: {
      ...known.latest_report, passed: 2, failed: 2, unknown: 0, unreadable: false, checks: [
        check('a', 'Firewall', 'fail', 'Turn the firewall on in System Settings.'), check('b', 'Disk encryption', 'pass'),
        check('c', 'Screen lock', 'fail', 'Ask for a password at once.'), check('d', 'Updates', 'pass')] } }]
    await page.shows('2 of 4 checks passed, 2 to fix.')
    await page.shows('Start here: Firewall. Turn the firewall on in System Settings. The rest is below.')
    // Going there any other way starts nothing.
    await page.click('Overview', 'aside')
    await page.shows('Check your first device')
    await page.click('Device checks', 'aside')
    await page.shows('No phones or tablets yet.')
    assert.equal(codes(site), 1)
  }))

  test('a member on a Mac is only offered what they may do', () => holding(MAC, 'member', async (page, site) => {
    assert.ok(!(await page.text()).includes('Check this Mac'))
    await page.click('Check a phone or tablet')
    await page.until('the form', () => page.run<boolean>(`Boolean(document.querySelector('form[aria-label="Add a phone or tablet"]'))`))
    assert.equal(codes(site), 0)
  }))
})
