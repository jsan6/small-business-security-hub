// Places that used to leave people stuck now say what happened and what to do
// next. In a real browser, on the built app: npm run build && npm run test:pages
import assert from 'node:assert/strict'
import { after, before, describe, test } from 'node:test'
import { CATALOGS } from '../../src/data/controls.ts'
import { startBrowser, startSite, type Page, type Site } from './browser.ts'

let browser: Awaited<ReturnType<typeof startBrowser>>
before(async () => {
  browser = await startBrowser()
})
after(() => browser?.stop())

async function on(menu: string, prepare: (site: Site) => void, check: (site: Site, page: Page) => Promise<void>) {
  const site = await startSite()
  prepare(site)
  const page = await browser.newPage()
  try {
    await page.open(site.url)
    await page.click(menu, 'aside')
    await check(site, page)
  } finally {
    await page.close()
    site.stop()
  }
}

const task = (more: object) => ({
  id: 7, title: 'Update the laptop', description: null, owner: null, due_date: null, priority: 'high', status: 'in_progress',
  risk_id: null, control_key: null, completed_at: null, created_at: '2026-12-01T00:00:00Z', updated_at: '2026-12-01T00:00:00Z', ...more,
})
/** The whole checklist answered, with two gaps. */
function twoGaps(site: Site, planned: string[]) {
  const { controls } = CATALOGS[site.answers['/workspace'].profile as keyof typeof CATALOGS]
  site.answers['/assessments'] = controls.map((control, index) => ({
    id: index + 1, control_key: control.key, title: control.title, status: index < 2 ? 'not_in_place' : 'in_place',
    evidence_status: 'customer_reported', notes: null, assessed_at: '2026-12-29T12:00:00Z',
  }))
  site.answers['/remediation'] = planned.map((which, index) =>
    task({ id: index + 1, control_key: which === 'unlinked' ? null : controls[Number(which)].key }))
}

describe('No dead ends', { concurrency: 4 }, () => {
  for (const [planned, says] of [
    [['unlinked'], '2 of the 2 items that need attention have no plan yet.'],
    [['0'], '1 of the 2 items that need attention has no plan yet.'],
  ] as const) {
    test(`“Plan fixes” isn’t done while ${says}`, () => on('Overview', (site) => twoGaps(site, [...planned]), async (_site, page) => {
      await page.shows(says)
      assert.match(await page.text(), /2 of 3 steps done/)
    }))
  }

  test('“Plan fixes” is done once every gap has a plan', () => on('Overview', (site) => twoGaps(site, ['0', '1']), async (_site, page) => {
    await page.shows('My tasks')
    assert.doesNotMatch(await page.text(), /Getting started/)
  }))

  test('an empty inventory offers to add the first device', () => on('Asset Inventory', (site) => {
    site.answers['/assets'] = { ...site.answers['/assets'], items: [], total: 0 }
  }, async (_site, page) => {
    await page.shows('Nothing here yet.')
    await page.click('Add your first device')
    await page.shows('Register New Asset')
  }))

  test('a search that finds nothing says so, and doesn’t say the list is empty', () => on('Asset Inventory', () => {}, async (_site, page) => {
    await page.until('the search box', () => page.run('Boolean(document.querySelector("[placeholder=\\"Search assets...\\"]"))'))
    await page.run(`{ const box = document.querySelector('[placeholder="Search assets..."]')
      Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(box, 'zzzz')
      box.dispatchEvent(new Event('input', { bubbles: true })) }`)
    await page.shows('Nothing matches your search or filters.')
    assert.doesNotMatch(await page.text(), /Nothing here yet/)
  }))

  test('a task marked done by mistake can be put back as it was', () => on('Overview', (site) => {
    site.answers['/remediation'] = [task({})]
    site.answers['PATCH /remediation/7'] = task({ status: 'done' })
  }, async (site, page) => {
    await page.click('Mark "Update the laptop" as done')
    await page.shows('Marked "Update the laptop" as done.')
    await page.click('Undo: put "Update the laptop" back on the list')
    await page.until('the change back', async () => site.sent.filter((one) => one.to === 'PATCH /remediation/7').length === 2)
    assert.deepEqual(site.sent.filter((one) => one.to === 'PATCH /remediation/7').map((one) => one.body),
      [{ status: 'done' }, { status: 'in_progress' }])
    await page.until('the offer to undo to go', async () => !(await page.text()).includes('Undo'))
  }))

  test('clearing an answer says that the notes go too', () => on('Security Assessments', (site) => {
    const [control] = CATALOGS[site.answers['/workspace'].profile as keyof typeof CATALOGS].controls
    site.answers['/assessments'] = [{ id: 1, control_key: control.key, title: control.title, status: 'in_place',
      evidence_status: 'customer_reported', notes: 'Kept in the safe', assessed_at: '2026-12-29T12:00:00Z' }]
  }, async (site, page) => {
    await page.shows('In place')
    await page.run('window.confirm = (question) => { window.question = question; return false }')
    await page.click('Update')
    await page.click('Clear assessment')
    assert.match(await page.run('window.question'), /removes your answer, evidence status and notes, and can't be undone/)
    assert.equal(site.asked.includes('/assessments/1'), false)
  }))

  test('before email is set up, one plain sentence, with the settings folded away', () => on('Account', (site) => {
    Object.assign(site.answers['/email/settings'], { available: false, problem: 'SMTP_HOST isn’t set.' })
  }, async (_site, page) => {
    await page.shows('No summary can be sent')
    assert.doesNotMatch(await page.text(), /SMTP_HOST/)
    await page.run(`[...document.querySelectorAll('summary')].find((s) => s.innerText.includes('For whoever runs')).click()`)
    await page.shows('SMTP_HOST isn’t set.')
  }))
})
