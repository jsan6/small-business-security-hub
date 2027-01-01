// "Someone is leaving" on the Guides page. npm run build && npm run test:pages
import assert from 'node:assert/strict'
import { after, before, describe, test } from 'node:test'
import { LEAVING_STEPS } from '../../src/data/leaving.ts'
import { startBrowser, startSite, type Page, type Site } from './browser.ts'

let browser: Awaited<ReturnType<typeof startBrowser>>
before(async () => {
  browser = await startBrowser()
})
after(() => browser?.stop())

const settled = Object.fromEntries(LEAVING_STEPS.map((step) => [step.key, { state: 'done', on: '2026-12-30' }]))
const sam = { id: 3, started_at: '2026-12-30T10:00:00Z', finished_at: null, unreadable: false, name: 'Sam Example', steps: {}, user_id: 2, can_sign_in: true, accounts: ['Payroll portal'], phones: [] }

async function onPage(items: object[], check: (site: Site, page: Page) => Promise<void>, { role = 'owner', profile = 'business', people = [{ id: 2, name: 'Sam Example' }] } = {}) {
  const site = await startSite()
  site.answers['/auth/status'].user.role = role
  site.answers['/workspace'] = { ...site.answers['/workspace'], profile }
  site.answers['/leaving'] = { items, people }
  const page = await browser.newPage()
  try {
    await page.open(site.url)
    await page.click('Guides', 'aside')
    await page.shows('Freeze your credit (US)')
    await check(site, page)
  } finally {
    await page.close()
    site.stop()
  }
}
const pick = (page: Page, label: string, value: string) => page.run(`(() => {
  const box = [...document.querySelectorAll('label')].find((one) => one.innerText.trim().startsWith(${JSON.stringify(label)})).querySelector('select')
  box.value = ${JSON.stringify(value)}
  box.dispatchEvent(new Event('change', { bubbles: true }))
})()`)

describe('Someone is leaving', { concurrency: 4 }, () => {
  test('start a list for a colleague', () => onPage([], async (site, page) => {
    await page.shows('Only owners see it.')
    await pick(page, 'Who is leaving?', '2')
    site.answers['POST /leaving'] = sam
    site.answers['/leaving'] = { items: [sam], people: [] }
    await page.click('Start a list')
    await page.shows('0 of 12 settled')
    await page.shows('Accounts: Payroll portal')
    assert.deepEqual(site.sent.find((one) => one.to === 'POST /leaving')?.body, { user_id: 2 })
  }))

  test('someone without a sign-in here: a name, and one step fewer', () => onPage([{ ...sam, can_sign_in: null, user_id: null, accounts: [] }], async (site, page) => {
    await page.shows('0 of 11 settled')
    await page.shows('Their name')
    assert.ok(!(await page.text()).includes('Turn off their sign-in'))
    assert.ok(!site.asked.includes('/users'))
  }, { people: [] }))

  test('a step is saved, and finishing waits for all of them', () => onPage([sam], async (site, page) => {
    const finish = () => page.run<boolean>(`document.querySelector('[aria-label="Finish Sam Example’s list"]').disabled`)
    assert.equal(await finish(), true)
    site.answers['PATCH /leaving/3'] = sam
    site.answers['/leaving'] = { items: [{ ...sam, steps: settled }], people: [] }
    await pick(page, 'Work email', 'done')
    await page.shows('11 of 12 settled')
    assert.deepEqual(site.sent.find((one) => one.to === 'PATCH /leaving/3')?.body, { step: 'email', state: 'done' })
    assert.equal(await finish(), true) // they can still sign in

    site.answers['PATCH /users/2'] = {}
    site.answers['/leaving'] = { items: [{ ...sam, steps: settled, can_sign_in: false }], people: [] }
    await page.click('Turn off their sign-in')
    await page.shows('12 of 12 settled')
    assert.deepEqual(site.sent.find((one) => one.to === 'PATCH /users/2')?.body, { is_active: false })
    assert.equal(await finish(), false)
  }))

  test('removing asks first', () => onPage([{ ...sam, finished_at: '2026-12-31T10:00:00Z' }], async (site, page) => {
    await page.shows('Finished Dec 31, 2026')
    await page.click('Remove this list')
    await page.shows('Remove this list for good?')
    assert.ok(!site.sent.some((one) => one.to.startsWith('DELETE')))
    site.answers['DELETE /leaving/3'] = null
    site.answers['/leaving'] = { items: [], people: [] }
    await page.click('Yes, remove it')
    await page.shows('The list is removed.')
  }))

  for (const [who, options] of [['a member', { role: 'member' }], ['a household', { profile: 'personal' }]] as const) {
    test(`${who} doesn’t see it, and it isn’t asked for`, () => onPage([sam], async (site, page) => {
      assert.ok(!(await page.text()).includes('Someone is leaving') && !site.asked.includes('/leaving'))
    }, options))
  }
})
