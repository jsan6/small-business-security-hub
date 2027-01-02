// The demo: the whole app on made-up answers. Nothing is asked of the server, nothing is
// kept in the browser, and it always says it's a demo. It's only linked where it's switched on.
// In a real browser, on the built app: npm run build && npm run test:pages
import assert from 'node:assert/strict'
import { after, before, describe, test } from 'node:test'
import { look } from './audit.ts'
import { startBrowser, startSite, type Page, type Site } from './browser.ts'

let browser: Awaited<ReturnType<typeof startBrowser>>
before(async () => { browser = await startBrowser() })
after(() => browser?.stop())

async function visit(check: (page: Page, site: Site, requests: string[]) => Promise<void>, { address = 'demo', phone = 0, on = true } = {}) {
  const site = await startSite()
  site.answers['/auth/status'] = { setup_required: false, signup_open: false, reset_by_email: 'unavailable', demo: on, user: null }
  const page = await browser.newPage({ folded: true }) // so nothing at all is kept in the browser
  try {
    await page.still()
    if (phone) await page.phone(phone)
    const requests = await page.watch()
    await page.open(site.url + address)
    await check(page, site, requests)
  } finally {
    await page.close()
    site.stop()
  }
}
const WHO = { 'A household': 'The Riveras are made up', 'A small business': 'Corner Bakery is made up' }
async function start(page: Page, which: keyof typeof WHO) {
  await page.shows('Look around first')
  await page.click(which)
  await page.shows(WHO[which])
  await page.until('the Overview', async () => (await page.run<string>('document.querySelector("h1")?.textContent ?? ""')) !== '')
}
const loaded = (page: Page) => page.until('the page to load', async () => !/Loading|Opening…|Opening the demo/.test(await page.text()))
const menu = (page: Page) => page.run<string[]>(`[...document.querySelectorAll('aside nav button')].map((e) => e.textContent.trim())`)
const askedServer = (requests: string[], site: Site) => requests.filter((one) => !one.startsWith('GET ' + site.url) || one.includes('/api/')).filter((one) => !/^GET (data|blob):/.test(one))

describe('The demo', { concurrency: 3 }, () => {
  for (const which of Object.keys(WHO) as (keyof typeof WHO)[]) {
    test(`${which}: every page opens, asks the server nothing and keeps nothing`, () => visit(async (page, site, requests) => {
      await start(page, which)
      const names = await menu(page)
      assert.ok(names.length >= 12, String(names))
      for (const name of [...names, 'I think I got hacked']) {
        await page.click(name, 'aside')
        await loaded(page)
        const text = await page.text()
        assert.match(text, /Nothing you do here is saved/, name)
        assert.doesNotMatch(text, /couldn’t|could not|doesn’t have this|Something went wrong|try again/i, name)
      }
      assert.deepEqual(askedServer(requests, site), [])
      // The page's own stores are pretend ones, so look at the browser's from a clean frame.
      assert.deepEqual(await page.run(`(() => {
        const frame = document.body.appendChild(document.createElement('iframe'))
        const real = frame.contentWindow
        const kept = [real.localStorage.length, real.sessionStorage.length, document.cookie]
        frame.remove()
        return kept
      })()`), [0, 0, ''])
    }))

    for (const phone of [0, 390]) test(`${which}${phone ? ' on a phone' : ''}: names, headings and contrast, in both colors`, () => visit(async (page) => {
      await start(page, which)
      await loaded(page)
      assert.deepEqual(await look(page), [])
      if (phone) assert.ok(await page.run<boolean>('document.documentElement.scrollWidth <= innerWidth'), 'nothing sideways')
    }, { phone }))
  }

  test('a change is refused, in plain words, and nothing is sent', () => visit(async (page, site, requests) => {
    await start(page, 'A household')
    await page.click('Send feedback')
    await page.shows('Your message')
    await page.run(`(() => { const e = document.querySelector('dialog textarea'); Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, 'value').set.call(e, 'Typed in the demo'); e.dispatchEvent(new Event('input', { bubbles: true })); e.form.requestSubmit() })()`)
    await page.shows('This is the demo, so nothing is saved')
    assert.deepEqual(askedServer(requests, site), [])
  }))

  test('it looks like today', () => visit(async (page) => {
    await start(page, 'A small business')
    await page.click('Audit log', 'aside')
    await loaded(page)
    const newest = await page.run<string>(`document.querySelector('main time').dateTime`)
    const days = (Date.now() - Date.parse(newest)) / 86_400_000
    assert.ok(days > -1 && days < 8, newest)
  }))

  test('from one to the other, and out', () => visit(async (page) => {
    await start(page, 'A household')
    await page.click('See a business')
    await page.shows(WHO['A small business'])
    await page.click('See a household')
    await page.shows(WHO['A household'])
    await page.run(`document.querySelector('[role=note] a').click()`)
    await page.shows('Forgot your password?')
  }))

  test('the sign-in page links to it only where it’s switched on', async () => {
    for (const on of [true, false]) await visit(async (page) => {
      await page.shows('Forgot your password?')
      assert.equal(await page.run<number>(`document.querySelectorAll('a[href="/demo"]').length`), on ? 1 : 0)
    }, { address: '', on })
  })

  test('choosing one, on a phone', () => visit(async (page) => {
    await page.shows('Look around first')
    assert.deepEqual(await look(page), [])
  }, { phone: 390 }))
})
