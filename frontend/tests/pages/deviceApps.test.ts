// App versions on the Devices page: "may", never "is", and never "up to date". npm run build && npm run test:pages
import assert from 'node:assert/strict'
import { after, before, describe, test } from 'node:test'
import { startBrowser, startSite, type Page, type Site } from './browser.ts'

let browser: Awaited<ReturnType<typeof startBrowser>>
before(async () => {
  browser = await startBrowser()
})
after(() => browser?.stop())

const chrome = { key: 'chrome', name: 'Google Chrome', version: '150.0.1', since: '2026-11-02', may: null as object | null }
const word = { key: 'word', name: 'Microsoft Word', version: '16.99', since: '2026-12-01', may: null }
const listed = { id: 'CVE-2026-20001', name: 'Made-up Chromium weakness', added: '2026-12-20' }

async function onPage(apps: object | null | undefined, check: (page: Page, site: Site) => Promise<void>) {
  const site = await startSite()
  const [device] = site.answers['/devices']
  site.answers['/devices'] = [{ ...device, apps }]
  const page = await browser.newPage()
  try {
    await page.open(site.url)
    await page.click('Device checks', 'aside')
    await page.shows('All 3 checks')
    await check(page, site)
  } finally {
    await page.close()
    site.stop()
  }
}

describe('App versions', { concurrency: 4 }, () => {
  test('one that may be affected: what, how to update, and the public entry', () => onPage({ list_date: '2026-12-30', apps: [{ ...chrome, may: listed }, word] }, async (page) => {
    await page.shows('One app may need an update')
    await page.shows('Yours may be affected.')
    await page.shows('About Google Chrome')
    await page.shows('On the list since Dec 20, 2026: Made-up Chromium weakness')
    assert.equal(await page.run(`document.querySelector('a[href*="nvd.nist.gov"]').href`), 'https://nvd.nist.gov/vuln/detail/CVE-2026-20001')
    assert.ok(!(await page.text()).includes('Microsoft Word'))
  }))

  test('nothing found isn’t called safe or up to date', () => onPage({ list_date: '2026-12-30', apps: [chrome, word] }, async (page) => {
    assert.ok(!(await page.text()).includes('need an update'))
    await page.click('App versions (2)')
    await page.shows('Google Chrome 150.0.1')
    await page.shows('This version since Nov 2, 2026')
    await page.shows('this can’t tell you that an app is up to date')
    await page.shows('doesn’t endorse it')
    const said = await page.run<string>(`document.querySelector('section[aria-label^="Apps on"]').innerText`)
    assert.doesNotMatch(said.replace('can’t tell you that an app is up to date', ''), /\bsafe\b|up to date|no known|all good/i)
  }))

  test('without the list it says nothing was compared', () => onPage({ list_date: null, apps: [chrome] }, async (page) => {
    await page.click('App versions (1)')
    await page.shows('so nothing was compared')
  }))

  for (const [name, apps] of [['an older checker', null], ['none of these apps', { list_date: '2026-12-30', apps: [] }]] as const) {
    test(`${name}: nothing about apps`, () => onPage(apps, async (page) => {
      assert.ok(!(await page.text()).includes('App versions'))
    }))
  }
})
