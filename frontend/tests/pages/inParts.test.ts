// Each page's code is its own file (utils/parts.ts): what's fetched when, and
// what someone sees when a file is slow or gone.
// In a real browser, on the built app: npm run build && npm run test:pages
import assert from 'node:assert/strict'
import { after, before, describe, test } from 'node:test'
import { startBrowser, startSite, type Page, type Site } from './browser.ts'

const PAGES = [
  'Account', 'Admin', 'AdminFeedback', 'BadDayInside', 'Devices', 'DomainCheck', 'Network', 'OnlineAccounts', 'Remediation', 'Reports', 'RiskRegister',
  'SecurityAssessments', 'SignIns', 'Wrapped',
]
/** A name in the menu, its file, and something only that page says. */
const OPENS = [
  ['Devices', 'Devices-', 'Phones and tablets can’t run the checker'], ['Risk Register', 'RiskRegister-', 'Add Risk'], ['Remediation', 'Remediation-', 'New Action'],
  ['Reports', 'Reports-', 'Print / Save PDF'], ['Account', 'Account-', 'Change password'],
]

let browser: Awaited<ReturnType<typeof startBrowser>>
before(async () => {
  browser = await startBrowser()
})
after(() => browser?.stop())

async function visit(prepare: (site: Site) => void, check: (site: Site, page: Page) => Promise<void>, path = '') {
  const site = await startSite()
  prepare(site)
  const page = await browser.newPage()
  try {
    await page.open(site.url + path)
    await check(site, page)
  } finally {
    await page.close()
    site.stop()
  }
}

const has = (site: Site, name: string) => [...site.served.keys()].some((file) => file.startsWith(`${name}-`))
const fetched = (site: Site, page: Page) => page.until('the other pages', async () => PAGES.every((name) => has(site, name)))
/** How many of these are drawn: a chart without its numbers is only a grid. */
const drawn = (page: Page, shape: string) => page.run<number>(`document.querySelectorAll('figure ${shape}').length`)

describe('The app comes in parts', { concurrency: 4 }, () => {
  test('signing in needs a small part of it, and none of the pages', () => visit((site) => {
    site.answers['/auth/status'] = { ...site.answers['/auth/status'], user: null }
  }, async (site, page) => {
    await page.shows('Sign in')
    await new Promise((resolve) => setTimeout(resolve, 500))
    const code = [...site.served].filter(([name]) => name.endsWith('.js'))
    assert.deepEqual(code.filter(([name]) => PAGES.some((start) => name.startsWith(`${start}-`))), [])
    const size = code.reduce((total, [, bytes]) => total + bytes, 0)
    assert.ok(size < 600_000, `${size} bytes of code before anyone has signed in`)
  }))

  test('the Overview doesn’t wait for the other pages, which are then fetched ahead', async () => {
    let send = () => {}
    const wait = new Promise((resolve) => { send = () => resolve(null) })
    await visit((site) => PAGES.forEach((name) => site.files.set(`${name}-`, wait)), async (site, page) => {
      await page.shows('Security score')
      assert.ok(!PAGES.some((name) => has(site, name)))
      send()
      await fetched(site, page)
    })
  })

  test('and they don’t get in the way of its numbers', () => visit((site) => site.failing.set('/overview', 'silent'), async (site, page) => {
    await page.shows('Loading your security score…')
    await new Promise((resolve) => setTimeout(resolve, 1000))
    assert.ok(!PAGES.some((name) => has(site, name)))
  }))

  for (const [menu, , says] of OPENS) {
    test(`${menu} opens without a “Opening…” first`, () => visit(() => {}, async (site, page) => {
      await page.shows('Security score')
      await fetched(site, page)
      await page.run('window.seen.clear()')
      await page.click(menu, 'aside')
      await page.shows(says)
      assert.ok(!(await page.seen()).some((text) => /^Opening…$/m.test(text)))
    }))
  }

  test('a page that isn’t here yet says so, then opens', async () => {
    let send = () => {}
    const wait = new Promise((resolve) => { send = () => resolve(null) })
    await visit((site) => site.files.set('Reports-', wait), async (_site, page) => {
      await page.click('Reports', 'aside')
      await page.until('the wait', async () => /^Opening…$/m.test(await page.text()))
      send()
      await page.shows('Print / Save PDF')
    })
  })

  test('a page whose file is gone says what to do, and the others still work', () => visit((site) => site.files.set('Reports-', 'missing'), async (site, page) => {
    await page.click('Reports', 'aside')
    await page.shows('This page couldn’t be opened.')
    await page.click('Remediation', 'aside')
    await page.shows('New Action')
    await page.click('Reports', 'aside')
    await page.shows('This page couldn’t be opened.')
    // What an update leaves behind: loading again gets the new files.
    site.files.clear()
    await page.click('Load again')
    await page.shows('Security score')
    await page.click('Reports', 'aside')
    await page.shows('Print / Save PDF')
  }))

  test('the page for a bad day is fetched before the others, so it’s there if the connection goes', () => visit((site) => {
    site.files.set('Account-', 'missing')
  }, async (site, page) => {
    await page.until('the last page', async () => has(site, 'Wrapped'))
    const order = [...site.served.keys()].filter((name) => PAGES.some((start) => name.startsWith(`${start}-`)))
    assert.match(order[0], /^BadDayInside-/)
  }))

  test('the public page for a bad day needs neither the app nor the server', () => visit((site) => {
    Object.keys(site.answers).forEach((path) => site.failing.set(path, 'dropped'))
  }, async (site, page) => {
    await page.shows('You’re not in trouble')
    assert.ok(!has(site, 'App'))
  }, 'hacked'))

  test('it says so when its file is gone', () => visit((site) => site.files.set('BadDayPage-', 'missing'), async (_site, page) => {
    await page.shows('This page couldn’t be opened')
  }, 'hacked'))

  test('even the first page says so when its file is gone', () => visit((site) => site.files.set('App-', 'missing'), async (site, page) => {
    await page.shows('This page couldn’t be opened.')
    site.files.clear()
    await page.click('Load again')
    await page.shows('Security score')
  }))

  test('the charts are drawn', () => visit(() => {}, async (_site, page) => {
    await page.until('the bars', async () => (await drawn(page, '.recharts-bar-rectangle path')) > 0)
    await page.click('Chart')
    await page.until('the line', async () => (await drawn(page, 'path.recharts-line-curve')) === 1)
  }))

  test('without its chart, the Overview keeps everything else', () => visit((site) => site.files.set('AgingChart-', 'missing'), async (_site, page) => {
    await page.shows('The chart couldn’t be drawn. The same numbers are in the table below.')
    await page.shows('Show open risks as a table')
    await page.shows('Security score')
  }))

  test('“back up now” still lands on the backups, however slow the Account page is', async () => {
    let send = () => {}
    const wait = new Promise((resolve) => { send = () => resolve(null) })
    await visit((site) => {
      site.files.set('Account-', wait)
      site.answers['/backups'] = { ...site.answers['/backups'], last_backup_at: null, backups: [] }
    }, async (_site, page) => {
      await page.click('Go to backups')
      await page.until('the wait', async () => /^Opening…$/m.test(await page.text()))
      send()
      await page.until('the backups', () => page.run("document.activeElement.id === 'backups-heading'"))
      // Only once: opening the page again from the menu starts at its top.
      await page.click('Reports', 'aside')
      await page.shows('Print / Save PDF')
      await page.click('Account', 'aside')
      await page.shows('Change password')
      assert.notEqual(await page.run('document.activeElement.id'), 'backups-heading')
    })
  })

  test('the privacy page comes without the rest', () => visit(() => {}, async (site, page) => {
    await page.until('the page', async () => has(site, 'PrivacyPage') && (await page.run<string>("document.querySelector('h1')?.innerText ?? ''")) === 'Privacy')
    assert.ok(!PAGES.some((name) => has(site, name)))
  }, 'privacy'))
})
