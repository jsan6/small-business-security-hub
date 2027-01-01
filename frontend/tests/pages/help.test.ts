// The help pages: open for anyone, the right one for the page you're on, and usable with a keyboard.
// In a real browser, on the built app.
import assert from 'node:assert/strict'
import { after, before, describe, test } from 'node:test'
import { startBrowser, startSite, type Page, type Site } from './browser.ts'

let browser: Awaited<ReturnType<typeof startBrowser>>
before(async () => {
  browser = await startBrowser()
})
after(() => browser?.stop())

async function on(path: string, check: (page: Page, site: Site) => Promise<void>, prepare: (site: Site) => void = () => {}) {
  const site = await startSite()
  prepare(site)
  const page = await browser.newPage()
  try {
    await page.open(site.url + path)
    await check(page, site)
  } finally {
    await page.close()
    site.stop()
  }
}
/** These are links, not buttons. */
const follow = (page: Page, name: string, within = 'body') => page.run(`[...document.querySelectorAll('${within} a')].find((a) => a.innerText.trim() === '${name}').click()`)
const title = (page: Page) => page.run<string>(`document.querySelector('h1').innerText`)
const link = (page: Page) => page.run<string>(`[...document.querySelectorAll('aside a')].find((a) => a.innerText.includes('Help with this page')).getAttribute('href')`)

describe('Help', { concurrency: 4 }, () => {
  test('opens without an account, and asks the server nothing', () => on('help#network', async (page, site) => {
    await page.shows('Only scan a network that’s yours'.replace('’', "'"))
    assert.match(await title(page), /^Network/)
    assert.deepEqual(site.asked, [])
    assert.ok(!(await page.text()).includes('**'))
  }, (site) => { site.answers['/auth/status'].user = null }))

  test('without a topic, or with one that doesn’t exist, it starts at the beginning', async () => {
    for (const path of ['help', 'help#nothing-like-this', 'help#constructor']) {
      await on(path, async (page) => {
        await page.shows('Your first five minutes')
        assert.equal(await title(page), 'Start here')
      })
    }
  })

  test('another topic: its heading has the keyboard, the page starts at the top, and Back goes back', () => on('help', async (page) => {
    await page.shows('All help pages')
    await page.run('window.scrollTo(0, 400)')
    await follow(page, 'Reports', 'nav')
    await page.until('the heading', () => page.run<boolean>(`document.activeElement === document.querySelector('h1') && document.activeElement.innerText === 'Reports'`))
    assert.equal(await page.run('scrollY'), 0)
    assert.equal(await page.run(`document.querySelector('[aria-current=page]').innerText`), 'Reports')
    assert.match(await page.run<string>('document.title'), /^Reports · Help/)
    await page.run('history.back()')
    await page.until('the first page again', async () => await title(page) === 'Start here')
  }))

  test('the menu opens the help for the page you’re on, in a new tab', () => on('', async (page) => {
    await page.until('the next step', async () => /your next step/i.test(await page.text()))
    assert.equal(await link(page), '/help#overview')
    for (const [name, slug] of [['Network', 'network'], ['Risk Register', 'risks-and-tasks'], ['Account', 'signing-in']]) {
      await page.click(name, 'aside')
      await page.until(`help for ${name}`, async () => await link(page) === `/help#${slug}`)
    }
    assert.equal(await page.run(`[...document.querySelectorAll('aside a')].find((a) => a.innerText.includes('Help')).target`), '_blank')
  }))

  test('the sign-in page has a way to it', () => on('', async (page) => {
    await page.shows('Forgot your password?')
    await follow(page, 'Help')
    await page.shows('Your first five minutes')
  }, (site) => { site.answers['/auth/status'].user = null }))
})
