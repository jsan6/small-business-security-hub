// Breach alerts on the Online accounts page. npm run build && npm run test:pages
import assert from 'node:assert/strict'
import { after, before, describe, test } from 'node:test'
import { startBrowser, startSite, type Page, type Site } from './browser.ts'

let browser: Awaited<ReturnType<typeof startBrowser>>
before(async () => {
  browser = await startBrowser()
})
after(() => browser?.stop())

const breach = (title: string, more = {}) => ({ name: title.replaceAll(' ', ''), title, domain: 'shop.example.com', date: '2026-11-02', leaked: ['Passwords'], new: false, ...more })
const watched = (more = {}) => ({ id: 4, address: 'kim@example.com', unreadable: false, breaches: [], agreed_at: '2026-12-30T12:00:00Z', checked_at: '2026-12-31T12:00:00Z', ...more })

async function onPage(answer: object, check: (site: Site, page: Page) => Promise<void>) {
  const site = await startSite()
  site.answers['/breach-watch'] = { on: true, most: 5, watches: [], ...answer }
  const page = await browser.newPage()
  try {
    await page.open(site.url)
    await page.click('Online accounts', 'aside')
    await page.shows('Security Hub never signs in to these accounts')
    await page.until('the alerts asked for', async () => site.asked.includes('/breach-watch'))
    await check(site, page)
  } finally {
    await page.close()
    site.stop()
  }
}

describe('Breach alerts', { concurrency: 4 }, () => {
  test('switched off: nothing about it is shown', () => onPage({ on: false }, async (_site, page) => {
    await new Promise((resolve) => setTimeout(resolve, 300))
    assert.ok(!(await page.seen()).some((text) => text.includes('Breach alerts')))
  }))

  test('switched off later: what’s watched says it’s paused, and can be stopped', () => onPage({ on: false, watches: [watched()] }, async (site, page) => {
    site.answers['DELETE /breach-watch/4'] = null
    await page.shows('Paused: breach alerts are switched off here.')
    assert.ok(!(await page.text()).includes('Watch this address'))
    await page.click('Stop watching kim@example.com')
    await page.until('it gone', async () => !(await page.text()).includes('kim@example.com is') && site.asked.includes('/breach-watch/4'))
  }))

  test('nothing is sent before the yes, which says where the address goes', () => onPage({}, async (site, page) => {
    site.answers['POST /breach-watch'] = watched({ checked_at: null })
    await page.shows('it may be sent to Have I Been Pwned')
    const button = `[...document.querySelectorAll('main form button')].find((one) => one.innerText === 'Watch this address')`
    assert.equal(await page.run(`${button}.disabled`), true)
    assert.equal(await page.run(`document.querySelector('main form input[type=checkbox]').checked`), false)
    await page.run(`document.querySelector('main form input[type=checkbox]').click()`)
    await page.click('Watch this address')
    await page.shows('Not checked yet. The first answer can take an hour.')
    const sent = site.sent.filter((one) => one.to === 'POST /breach-watch').map((one) => one.body)
    assert.deepEqual(sent, [{ address: site.answers['/auth/status'].user.email, agreed: true }])
    // The next address needs a yes of its own.
    assert.equal(await page.run(`document.querySelector('main form input[type=checkbox]').checked`), false)
  }))

  test('a new breach says what leaked and what to do, until it’s seen', () => onPage({
    watches: [watched({ breaches: [breach('Made-up Shop', { new: true }), breach('Old Club')] })],
  }, async (site, page) => {
    site.answers['PATCH /breach-watch/4'] = watched({ breaches: [breach('Made-up Shop'), breach('Old Club')] })
    await page.shows('New since you’ve been watching')
    await page.shows('Leaked: Passwords')
    await page.shows('1 earlier breach')
    await page.click('Done, stop reminding me')
    await page.shows('2 earlier breaches')
    assert.ok(!(await page.text()).includes('New since you’ve been watching'))
  }))

  test('no result is never called safe, and the source is always named', () => onPage({ watches: [watched({ checked_at: new Date(Date.now() - 3 * 3_600_000).toISOString() })] }, async (_site, page) => {
    await page.shows('That doesn’t prove it never leaked.')
    await page.shows('Last checked 3 hours ago.')
    assert.ok(await page.run<number>(`document.querySelectorAll('main a[href="https://haveibeenpwned.com"]').length`) >= 1)
    await page.shows('breaches on sensitive websites are only shown on their own site')
  }))
})
