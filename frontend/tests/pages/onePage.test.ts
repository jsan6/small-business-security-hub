// The pages are one product (docs/design-system.md): the same top, one main button, and something to read while loading or when it's empty.
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import { after, before, describe, test } from 'node:test'
import { look } from './audit.ts'
import { startBrowser, startSite, type Page, type Site } from './browser.ts'

let browser: Awaited<ReturnType<typeof startBrowser>>
before(async () => { browser = await startBrowser() })
after(() => browser?.stop())

async function inApp(profile: 'business' | 'personal', check: (page: Page, site: Site) => Promise<void>, answers = {}, width?: number, silent: string[] = []) {
  const site = await startSite()
  site.answers['/workspace'].profile = profile
  Object.assign(site.answers, answers)
  for (const path of silent) site.failing.set(path, 'silent')
  const page = await browser.newPage()
  try {
    await page.still()
    if (width) await page.phone(width)
    else await page.window(1280, 900)
    await page.open(site.url)
    await page.until('the menu', () => page.run<boolean>(`document.querySelectorAll('aside nav button').length > 5`))
    await check(page, site)
  } finally {
    await page.close()
    site.stop()
  }
}
/** An owner without the server's own pages: what nearly everyone has. */
const NOT_ADMIN = (() => {
  const status = JSON.parse(readFileSync(join(import.meta.dirname, 'answers.json'), 'utf8'))['/auth/status']
  return { ...status, user: { ...status.user, is_admin: false } }
})()
const menu = (page: Page) => page.run<string[]>(`[...document.querySelectorAll('aside nav button')].map((one) => one.textContent.trim())`)
async function go(page: Page, name: string) {
  const button = `[...document.querySelectorAll('aside nav button')].find((one) => one.textContent.trim() === ${JSON.stringify(name)})`
  await page.until(`${name} in the menu`, () => page.run<boolean>(`Boolean(${button})`)) // Domain check comes a moment later
  await page.run(`${button}.click()`)
}
const loaded = (page: Page) => page.until('the page to load', async () => !/Loading|Opening…|Looking for/.test(await page.text()))

describe('One product, not fifteen pages', { concurrency: 4 }, () => {
  for (const profile of ['business', 'personal'] as const) {
    test(`every page has the same top, and one main button at most (${profile})`, () => inApp(profile, async (page) => {
      const names = await menu(page)
      assert.ok(names.length >= 12)
      const tops = new Set<string>()
      for (const name of names) {
        await go(page, name)
        await loaded(page)
        const heading = await page.run<{ words: string; at: string }>(`(() => { const all = [...document.querySelectorAll('main h1')]; const box = all[0].getBoundingClientRect(), look = getComputedStyle(all[0]); return { words: all.map((one) => one.textContent).join(' | '), at: [Math.round(box.left), look.fontSize, look.fontWeight].join() } })()`)
        assert.equal(heading.words, name === 'Overview' ? 'Security Overview' : name)
        tops.add(heading.at)
        const main = await page.run<string[]>(`[...document.querySelectorAll('main .btn-main')].filter((one) => one.checkVisibility()).map((one) => one.textContent.trim())`)
        // The Overview's step is the main thing there; “Add” stays within reach. A phone without a check has its own, on its card.
        assert.ok(main.length <= (name === 'Overview' ? 2 : 1) || /^Device/.test(name), `${name}: ${main.join(', ')}`)
      }
      assert.equal(tops.size, 1, [...tops].join(' / '))
    }))
  }

  test('the whole menu fits on a laptop, without scrolling', () => inApp('business', async (page) => {
    await page.window(1280, 800)
    await page.until('the Domain check', async () => (await menu(page)).includes('Domain check'))
    const [whole, seen] = await page.run<number[]>(`(() => { const list = document.querySelector('aside nav').parentElement; return [list.scrollHeight, list.clientHeight] })()`)
    assert.ok(whole <= seen, `${whole} pixels in ${seen}`)
  }, { '/auth/status': NOT_ADMIN }))

  test('a page says that it’s loading, and with words', () => inApp('business', async (page, site) => {
    await loaded(page)
    const names = await menu(page)
    // From here on nothing is answered.
    for (const path of Object.keys(site.answers)) if (path.startsWith('/')) site.failing.set(path, 'silent')
    // The first two were loaded already. What they say is below.
    for (const name of names.filter((one) => one !== 'Overview' && one !== 'Asset Inventory')) {
      await go(page, name)
      await page.until(`${name} to say that it’s loading`, () => page.run<boolean>(`[...document.querySelectorAll('main [role=status]')].some((one) => one.checkVisibility() && !one.closest('.sr-only') && /Loading|Looking for|Putting your report together/.test(one.textContent))`))
      assert.deepEqual(await page.run(`[...document.querySelectorAll('main h1')].length`), 1, name)
    }
  }))

  test('so do the two that share their numbers', () => inApp('business', async (page) => {
    await page.shows('Loading security dashboard…')
    await go(page, 'Asset Inventory')
    await page.shows('Loading assets…')
  }, {}, undefined, ['/dashboard', '/assets']))
})

describe('Nothing here yet', { concurrency: 4 }, () => {
  const EMPTY = {
    '/assets': { items: [], total: 0 }, '/risks': [], '/remediation': [], '/assessments': [], '/devices': [], '/mobile-devices': [], '/domains': [],
    '/overview': { ...{ assets: [], assessments: [], risks: [], actions: [] }, score: null, history: [], tasks: [] },
  }
  for (const [name, title, first] of [
    ['Asset Inventory', 'Nothing here yet', 'Add your first device'],
    ['Risk Register', 'No risks written down yet', 'Add the first one'],
    ['Remediation', 'No remediation actions yet', 'Add the first action'],
    ['Devices', 'No computers here yet', 'Add the first one'],
    ['Domain check', 'No domain here yet', 'Add domain'],
  ]) for (const width of [undefined, 390]) {
    test(`${name}${width ? ' on a phone' : ''}: says what comes here, with the first step`, () => inApp('business', async (page) => {
      await go(page, name)
      await page.shows(title)
      assert.ok(await page.run<boolean>(`[...document.querySelectorAll('main button')].some((one) => one.checkVisibility() && one.textContent.includes(${JSON.stringify(first)}))`), first)
      assert.ok(!/No \w+ found/.test(await page.text()))
      assert.deepEqual(await look(page), [])
    }, EMPTY, width))
  }
})
