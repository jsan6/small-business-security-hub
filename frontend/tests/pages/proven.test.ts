// Nothing is sent to, or said about, an address that nobody confirmed. npm run build && npm run test:pages
import assert from 'node:assert/strict'
import { after, before, describe, test } from 'node:test'
import { startBrowser, startSite, type Page, type Site } from './browser.ts'

let browser: Awaited<ReturnType<typeof startBrowser>>
before(async () => {
  browser = await startBrowser()
})
after(() => browser?.stop())

async function onAccount(change: (site: Site) => void, check: (page: Page, site: Site) => Promise<void>) {
  const site = await startSite()
  change(site)
  const page = await browser.newPage()
  try {
    await page.open(site.url)
    await page.click('Account', 'aside')
    await page.shows('Weekly email summary')
    await check(page, site)
  } finally {
    await page.close()
    site.stop()
  }
}
const settings = (site: Site, more: object) => Object.assign(site.answers['/email/settings'], { available: true, problem: null, ...more })
const disabled = (page: Page, name: string) => page.run<boolean>(
  `[...document.querySelectorAll('main button')].find((one) => one.innerText.trim() === ${JSON.stringify(name)}).disabled`)

describe('An address nobody confirmed', { concurrency: 4 }, () => {
  test('the weekly email can’t be turned on, and the page says why', () => onAccount((site) => settings(site, { confirmed: false }), async (page) => {
    await page.shows('Confirm your email address first, higher on this page.')
    assert.equal(await page.run(`document.querySelector('[role=switch]').disabled`), true)
    assert.equal(await disabled(page, 'Send me a test email'), true)
  }))

  test('one that’s on can still be turned off', () => onAccount((site) => settings(site, { confirmed: false, weekly_summary: true }), async (page) => {
    await page.shows('Confirm your email address first, higher on this page.')
    assert.equal(await page.run(`document.querySelector('[role=switch]').disabled`), false)
  }))

  test('once it’s confirmed, nothing stands in the way', () => onAccount((site) => settings(site, { confirmed: true }), async (page) => {
    await page.shows('Send me the weekly summary')
    assert.equal(await page.run(`document.querySelector('[role=switch]').disabled`), false)
    assert.equal(await disabled(page, 'Send me a test email'), false)
    assert.ok(!(await page.text()).includes('Confirm your email address first'))
  }))

  test('People says whose address isn’t confirmed', () => onAccount((site) => {
    site.answers['/users'] = [
      site.answers['/auth/status'].user,
      { ...site.answers['/auth/status'].user, id: 2, name: 'Kim', email: 'kim@example.com', role: 'member', email_unconfirmed: true },
    ]
  }, async (page) => {
    await page.shows('kim@example.com')
    await page.shows('Not confirmed yet: we don’t know that this address is really theirs.')
    assert.equal((await page.text()).split('Not confirmed yet').length, 2)
  }))
})
