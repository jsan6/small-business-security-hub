// A household sees everything it owns in one place: the computers and phones
// that Security Hub checks show under the list. In a real browser, on the
// built app: npm run build && npm run test:pages
import assert from 'node:assert/strict'
import { after, before, describe, test } from 'node:test'
import { startBrowser, startSite, type Page, type Site } from './browser.ts'

let browser: Awaited<ReturnType<typeof startBrowser>>
before(async () => {
  browser = await startBrowser()
})
after(() => browser?.stop())

async function on(menu: string, prepare: (site: Site) => void, check: (site: Site, page: Page) => Promise<void>) {
  const site = await startSite()
  site.answers['/workspace'].profile = 'personal'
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

describe('One list of devices', { concurrency: 4 }, () => {
  test('checked computers and phones are listed, and nothing is saved', () => on('Things you own', () => {}, async (site, page) => {
    await page.shows('Also checked by Security Hub')
    await page.shows('MacBook Air')
    await page.shows('Sam’s iPhone')
    await page.click('Open Device checks')
    await page.until('Device checks to open', async () => /Workspace \/ Device checks/.test(await page.text()))
    assert.deepEqual(site.sent.filter((one) => /asset|device/.test(one.to)), [])
  }))

  test('one with the same name as something on the list isn’t shown twice', () => on('Things you own', (site) => {
    site.answers['/assets'].items[0].name = ' macbook air '
  }, async (_site, page) => {
    await page.shows('Sam’s iPhone')
    assert.equal(await page.run(`document.querySelector('[aria-labelledby=checked-heading]').innerText.includes('MacBook Air')`), false)
  }))

  test('if they can’t be loaded, it says so and offers to try again', () => on('Things you own', (site) => {
    site.failing.set('/mobile-devices', 'error')
  }, async (site, page) => {
    await page.shows('We couldn’t load your checked devices.')
    site.failing.clear()
    await page.click('Try again')
    await page.shows('Sam’s iPhone')
  }))

  test('a business keeps two separate lists', () => on('Things you own', (site) => {
    site.answers['/workspace'].profile = 'business'
  }, async (site, page) => {
    await page.shows('All Assets')
    assert.equal(site.asked.includes('/devices'), false)
    assert.doesNotMatch(await page.text(), /Also checked/)
  }))
})
