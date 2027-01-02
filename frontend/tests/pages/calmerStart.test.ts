// A new person's first look is short: nothing about zero things, no office
// footer, and a form that asks only what's needed. In a real browser, on the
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
  prepare(site)
  const page = await browser.newPage()
  try {
    await page.open(site.url)
    await page.click(menu, 'aside')
    await page.until('the page to load', async () => !/Loading/.test(await page.text()))
    await check(site, page)
  } finally {
    await page.close()
    site.stop()
  }
}

const household = (site: Site) => {
  site.answers['/workspace'].profile = 'personal'
}
const nothingYet = (site: Site) => {
  site.answers['/dashboard'] = { ...site.answers['/dashboard'], assets_tracked: 0, high_criticality_assets: 0, controls_assessed: 0, open_risks: 0 }
  site.answers['/assets'] = { ...site.answers['/assets'], items: [], total: 0 }
  site.answers['/assessments'] = []
  site.answers['/risks'] = []
}
const inMenu = (page: Page) => page.run<boolean>(`[...document.querySelectorAll('aside button')].some((e) => e.textContent.includes('Domain check'))`)

describe('A calmer start', { concurrency: 4 }, () => {
  test('with nothing added yet, Overview has no rows of zeros or empty charts', () => on('Overview', nothingYet, async (_, page) => {
    await page.shows('Security Hub ·')
    const text = await page.text()
    for (const gone of ['Look after these first', 'Added most recently', 'Risk matrix']) assert.ok(!text.includes(gone), gone)
  }))

  test('with something added, they’re all there', () => on('Overview', () => {}, async (_, page) => {
    for (const there of ['Look after these first', 'Added most recently', 'Risk matrix']) await page.shows(there)
  }))

  test('the footer says what this is, and nothing about an MVP', () => on('Overview', () => {}, async (_, page) => {
    const footer = await page.run<string>(`document.querySelector('footer').innerText`)
    assert.deepEqual(footer.trim().split(/\n+/), ['Security Hub · Privacy · What we can see · Help', 'Something confusing or missing here? Tell us'])
  }))

  test('a household without a domain isn’t shown the Domain check, but can open it', () => on('Account', (site) => {
    household(site)
    site.answers['/domains'] = []
  }, async (_, page) => {
    assert.equal(await inMenu(page), false)
    // Not even for a moment, while the page finds out that this is a household.
    assert.ok(!(await page.seen()).some((text) => text.split('\n').includes('Domain check')))
    await page.click('Open the Domain check')
    await page.until('Domain check to open', async () => /Workspace \/ Domain check/.test(await page.text()))
    assert.equal(await inMenu(page), true)
  }))

  test('a household with a domain finds it in the menu', () => on('Overview', household, async (_, page) => {
    await page.until('the menu', () => inMenu(page))
  }))

  test('if the domains can’t be loaded, it isn’t hidden', () => on('Overview', (site) => {
    household(site)
    site.failing.set('/domains', 'error')
  }, async (_, page) => {
    await page.until('the menu', () => inMenu(page))
  }))

  test('if it isn’t known whether this is a household, it shows', () => on('Overview', (site) => {
    site.failing.set('/workspace', 'error')
  }, async (_, page) => {
    await page.until('the menu', () => inMenu(page))
  }))

  test('a business always has it', () => on('Overview', (site) => {
    site.answers['/domains'] = []
  }, async (_, page) => page.until('the menu', () => inMenu(page))))

  test('adding something starts short, and the rest is one click away', () => on('Things you own', () => {}, async (_, page) => {
    await page.click('Add something', 'main')
    const open = () => page.run<boolean>(`[...document.querySelectorAll('details')].find((e) => /More details/.test(e.textContent)).open`)
    assert.equal(await open(), false)
    await page.run(`[...document.querySelectorAll('summary')].find((e) => /More details/.test(e.textContent)).click()`)
    assert.equal(await open(), true)
  }))

  test('editing something with a maker or system filled in shows them', () => on('Things you own', (site) => {
    Object.assign(site.answers['/assets'].items[0], { manufacturer: 'Dell' })
  }, async (site, page) => {
    await page.click(`Edit ${site.answers['/assets'].items[0].name}`, 'main')
    assert.equal(await page.run(`[...document.querySelectorAll('details')].find((e) => /More details/.test(e.textContent)).open`), true)
  }))

  test('before a command is pasted, the page says how to tell it from a scam', () => on('Device checks', () => {}, async (site, page) => {
    site.answers['POST /devices/pairing-codes'] ??= { code: 'ABCD-EFGH', expires_at: new Date(Date.now() + 6e5).toISOString() }
    await page.click('Add a device', 'main')
    await page.until('the steps', async () => /also what scammers ask for/.test(await page.text()))
    assert.match(await page.text(), new RegExp(`only mentions this address: ${site.url.replace(/\/$/, '')}`))
  }))
})
