// The country question: asked at setup, and what it hides.
// In a real browser, on the built app: npm run build && npm run test:pages
import assert from 'node:assert/strict'
import { after, before, describe, test } from 'node:test'
import { startBrowser, startSite, type Page, type Site } from './browser.ts'

let browser: Awaited<ReturnType<typeof startBrowser>>
before(async () => { browser = await startBrowser() })
after(() => browser?.stop())

async function onPage(menu: string, country: string | null, check: (page: Page, site: Site) => Promise<void>, prepare?: (site: Site) => void) {
  const site = await startSite()
  site.answers['/workspace'].country = country
  site.answers['/guides'] = []
  prepare?.(site)
  const page = await browser.newPage()
  try {
    await page.open(site.url)
    await page.click(menu, 'aside')
    await check(page, site)
  } finally {
    await page.close()
    site.stop()
  }
}

describe('Countries', { concurrency: 4 }, () => {
  test('in Canada the two US guides are hidden, it says so, and they can be shown', () => onPage('Guides', 'CA', async (page) => {
    await page.shows('Two more guides only work in the US')
    await page.shows('New phone')
    assert.ok(!(await page.text()).includes('Freeze your credit'))
    await page.click('Show them anyway')
    await page.shows('Freeze your credit (US)')
  }))

  for (const country of [null, 'US']) test(`with ${country ?? 'no answer'}, all of them are there`, () => onPage('Guides', country, async (page) => {
    await page.shows('Freeze your credit (US)')
    assert.ok(!(await page.text()).includes('so they’re hidden'))
  }))

  test('a US guide that was started isn’t taken away', () => onPage('Guides', 'CA', async (page) => {
    await page.shows('1 of 3 frozen')
  }, (site) => { site.answers['/guides'] = [{ guide: 'credit_freeze', done: { equifax: '2026-12-01' }, unreadable: false, remind_on: null }] }))

  test('an owner can change it on the Account page', () => onPage('Account', 'CA', async (page, site) => {
    await page.shows('Which country are you in?')
    site.answers['PATCH /workspace'] = { profile: 'business', name: null, country: 'US' }
    await page.run(`(() => { const e = [...document.querySelectorAll('select')].find((one) => one.value === 'CA'); Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, 'value').set.call(e, 'US'); e.dispatchEvent(new Event('change', { bubbles: true })) })()`)
    await page.click('Save', 'section[aria-labelledby=workspace-heading]')
    await page.shows('Saved.')
    assert.deepEqual(site.sent.find((one) => one.to === 'PATCH /workspace')?.body, { profile: 'business', name: null, country: 'US' })
    await page.click('Guides', 'aside')
    await page.shows('Freeze your credit (US)')
  }))
})
