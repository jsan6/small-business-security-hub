// Someone with a keyboard or a screen reader keeps their place when what they pressed goes away.
// In a real browser, on the built app: npm run build && npm run test:pages
import assert from 'node:assert/strict'
import { after, before, describe, test } from 'node:test'
import { startBrowser, startSite, type Page, type Site } from './browser.ts'

let browser: Awaited<ReturnType<typeof startBrowser>>
before(async () => { browser = await startBrowser() })
after(() => browser?.stop())

async function open(menu: string, check: (page: Page, site: Site) => Promise<void>, prepare: (site: Site) => void = () => {}) {
  const site = await startSite()
  prepare(site)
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
const YES = 'window.confirm = () => true'
const at = (name: string) => `[...document.querySelectorAll('main button')].find((b) => b.getAttribute('aria-label') === ${JSON.stringify(name)} || b.innerText.trim() === ${JSON.stringify(name)})`
/** With the keyboard: go to a button, and press Enter. */
async function enter(page: Page, name: string) {
  await page.until(`“${name}”`, () => page.run<boolean>(`Boolean(${at(name)})`))
  await page.run(`${YES}; ${at(name)}.focus()`)
  await page.key('Enter')
}
const here = (page: Page) => page.run<string>(`document.activeElement === document.body ? 'NOWHERE' : document.activeElement.innerText.trim()`)
const moves = (page: Page, to: string) => page.until(`the focus on “${to}”`, async () => (await here(page)) === to)

describe('Keeping your place', { concurrency: 4 }, () => {
  for (const [menu, button, path, heading] of [
    ['Risk Register', 'Delete risk Old laptop has no updates', '/risks', 'Risk Register'],
    ['Asset Inventory', 'Delete Front desk laptop', '/assets', 'Asset Inventory'],
  ]) {
    test(`after “${button}”`, () => open(menu, async (page, site) => {
      await page.until('the button', () => page.run<boolean>(`Boolean(${at(button)})`))
      // Some lists come as they are, and some a page at a time.
      const list = site.answers[path].items ?? site.answers[path]
      const gone = list.find((one: { name?: string; title?: string }) => button.endsWith(one.name ?? one.title ?? '?'))
      const left = list.filter((one: unknown) => one !== gone)
      site.answers[`DELETE ${path}/${gone.id}`] = null
      site.answers[path] = site.answers[path].items ? { ...site.answers[path], items: left, total: left.length } : left
      await enter(page, button)
      await page.until('it to be gone', () => page.run<boolean>(`!${at(button)}`))
      await page.until('a place', async () => (await here(page)) !== 'NOWHERE')
      assert.equal(await page.run(`/^H[1-4]$/.test(document.activeElement.tagName)`), true, `${await here(page)}, near ${heading}`)
    }))
  }

  test('a click beside a button isn’t undone', () => open('Risk Register', async (page) => {
    await page.until('the button', () => page.run<boolean>(`Boolean(${at('Add Risk')})`))
    await page.run(`${at('Add Risk')}.focus(); document.activeElement.blur(); document.body.append(document.createElement('i'))`)
    await new Promise((done) => setTimeout(done, 300)) // longer than it ever waits
    assert.equal(await here(page), 'NOWHERE')
  }))

  test('what the page chose itself stays', () => open('Risk Register', async (page) => {
    await enter(page, 'Add Risk')
    await page.until('the form', () => page.run<boolean>(`Boolean(document.querySelector('dialog[open]'))`))
    await page.key('Escape')
    await moves(page, 'Add Risk')
  }))

  test('a button that was off while it saved has the focus again', () => open('Account', async (page) => {
    await page.shows('People')
    await page.run(`{ const b = document.createElement('button'); b.textContent = 'Save it'; b.id = 'made-up'; document.querySelector('main').append(b); b.focus() }`)
    await page.run(`document.getElementById('made-up').disabled = true`)
    await page.until('the browser to let go', async () => (await here(page)) === 'NOWHERE')
    await new Promise((done) => setTimeout(done, 200))
    await page.run(`document.getElementById('made-up').disabled = false`)
    await moves(page, 'Save it')
  }))

  test('also when saving took only a moment', () => open('Account', async (page) => {
    await page.shows('People')
    await page.run(`(async () => {
      const b = document.createElement('button'); b.textContent = 'Save it'; document.querySelector('main').append(b); b.focus()
      b.disabled = true
      while (document.activeElement === b) await new Promise(requestAnimationFrame)
      b.disabled = false
    })()`)
    await moves(page, 'Save it')
    // That was it: clicking beside it afterwards is a choice.
    await new Promise((done) => setTimeout(done, 200))
    await page.run(`document.activeElement.blur(); document.body.append(document.createElement('i'))`)
    await new Promise((done) => setTimeout(done, 300))
    assert.equal(await here(page), 'NOWHERE')
  }))

  test('deactivating someone is said out loud', () => open('Account', async (page, site) => {
    const sam = { ...site.answers['/users'][0], id: 77, name: 'Sam Made-up', email: 'sam@example.com', role: 'member', is_active: true }
    site.answers['/users'] = [...site.answers['/users'], sam]
    site.answers['PATCH /users/77'] = { ...sam, is_active: false }
    await page.click('Overview', 'aside')
    await page.click('Account', 'aside')
    await enter(page, 'Deactivate Sam Made-up')
    await page.until('it to be said', () => page.run<boolean>(`[...document.querySelectorAll('[role=status]')].some((e) => e.textContent === 'Sam Made-up is deactivated and signed out.')`))
  }))
})
