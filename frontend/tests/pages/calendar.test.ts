// The security calendar on the Guides page. npm run build && npm run test:pages
import assert from 'node:assert/strict'
import { after, before, describe, test } from 'node:test'
import { startBrowser, startSite, type Page, type Site } from './browser.ts'

let browser: Awaited<ReturnType<typeof startBrowser>>
before(async () => {
  browser = await startBrowser()
})
after(() => browser?.stop())

const day = (ahead: number) => {
  const date = new Date()
  date.setDate(date.getDate() + ahead)
  return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, '0')}-${String(date.getDate()).padStart(2, '0')}`
}
const items = (first: number) => [
  { key: 'backup', every_days: 30, next_on: day(first), done_on: null },
  { key: 'router', every_days: 91, next_on: day(14), done_on: '2026-10-01' },
]
async function onPage(answer: object, check: (site: Site, page: Page) => Promise<void>, role = 'owner') {
  const site = await startSite()
  site.answers['/auth/status'].user.role = role
  site.answers['/calendar'] = answer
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

describe('Security calendar', { concurrency: 4 }, () => {
  test('off until someone turns it on', () => onPage({ on: false, items: [] }, async (site, page) => {
    await page.shows('Check that your backup works')
    site.answers['POST /calendar'] = { on: true, items: items(7) }
    await page.click('Turn the calendar on')
    await page.shows('The first reminder comes in about a week.')
    await page.shows('Last done Oct 1, 2026')
    assert.ok(!(await page.text()).includes('Ready when you are') && !(await page.text()).includes('In two weeks'))
  }))

  test('due: done, or later. Calm words', () => onPage({ on: true, items: items(-20) }, async (site, page) => {
    await page.shows('Ready when you are')
    assert.doesNotMatch((await page.text()).split('Security calendar')[1], /overdue|late|missed/i)
    site.answers['PATCH /calendar/backup'] = { on: true, items: items(30) }
    await page.click('In two weeks: Check that your backup works')
    await page.shows('Moved by two weeks.')
    await page.click('Done: Check that your backup works')
    await page.shows('We’ll remind you next time.')
    assert.deepEqual(site.sent.filter((one) => one.to === 'PATCH /calendar/backup').map((one) => one.body), [{ next_on: day(14) }, { done: true }])
  }))

  test('someone who isn’t an owner doesn’t see it, and it isn’t asked for', () => onPage({ on: true, items: items(0) }, async (site, page) => {
    assert.ok(!(await page.text()).includes('Security calendar'))
    assert.ok(!site.asked.includes('/calendar'))
  }, 'member'))
})
