// "Add from a spreadsheet": choose a file, see what was read, then add it.
// In a real browser, on the built app: npm run build && npm run test:pages
import assert from 'node:assert/strict'
import { after, before, describe, test } from 'node:test'
import { startBrowser, startSite, type Page, type Site } from './browser.ts'

let browser: Awaited<ReturnType<typeof startBrowser>>
before(async () => { browser = await startBrowser() })
after(() => browser?.stop())

async function withForm(check: (page: Page, site: Site) => Promise<void>, width?: number) {
  const site = await startSite()
  site.answers['POST /assets/import'] = []
  const page = await browser.newPage()
  try {
    if (width) await page.phone(width)
    await page.open(site.url)
    await page.click('Things you own', 'aside')
    await page.click('Add from a spreadsheet', 'main')
    await page.shows('Your CSV file')
    await check(page, site)
  } finally {
    await page.close()
    site.stop()
  }
}
const choose = (page: Page, text: string) => page.run(`(() => {
  const files = new DataTransfer(); files.items.add(new File([${JSON.stringify(text)}], 'list.csv', { type: 'text/csv' }))
  const input = document.querySelector('input[type=file]'); input.files = files.files; input.dispatchEvent(new Event('change', { bubbles: true }))
})()`)
const imports = (site: Site) => site.sent.filter((one) => one.to === 'POST /assets/import').map((one) => one.body as { assets: { name: string }[] })
const FILE = 'Name,Type,PIN\nTill,Tablet,4321\nFront desk laptop,Laptop,1\n,Printer,2\n'

describe('Add from a spreadsheet', { concurrency: 4 }, () => {
  test('nothing is sent until you say so, and then only what you saw', () => withForm(async (page, site) => {
    await choose(page, FILE)
    await page.shows('1 to add, 1 can’t be added, 1 left out')
    await page.shows('Line 4: It has no name')
    await page.shows('These columns aren’t used, and aren’t sent anywhere: PIN.')
    assert.deepEqual(imports(site), [])
    const lists = () => site.asked.filter((path) => path === '/assets').length
    const before = lists()
    await page.click('Add 1', 'dialog')
    await page.until('the form to close', () => page.run<boolean>(`!document.querySelector('dialog')`))
    assert.deepEqual(imports(site).map((body) => body.assets.map((asset) => asset.name)), [['Till']])
    assert.ok(!JSON.stringify(site.sent).includes('4321'))
    await page.until('the list to load again', async () => lists() > before)
  }))

  test('a name that’s already there is only added if you ask', () => withForm(async (page, site) => {
    await choose(page, FILE)
    await page.shows('Also add the 1 with a name')
    await page.run(`document.querySelector('dialog input[type=checkbox]').click()`)
    await page.click('Add 2', 'dialog')
    await page.shows('Added 2 from your spreadsheet.')
    await page.until('the form to close', () => page.run<boolean>(`!document.querySelector('dialog')`))
    assert.deepEqual(imports(site)[0].assets.map((asset) => asset.name), ['Till', 'Front desk laptop'])
  }))

  test('a file that can’t be read says why, and takes the last one’s rows away', () => withForm(async (page) => {
    await choose(page, FILE)
    await page.shows('1 to add')
    await choose(page, 'Type\nTablet')
    await page.shows('The first line needs a column called Name')
    assert.ok(!(await page.text()).includes('1 to add'))
    assert.equal(await page.run(`[...document.querySelectorAll('dialog button')].at(-1).disabled`), true)
  }))

  test('if saving fails, it says so and keeps your list', () => withForm(async (page, site) => {
    site.failing.set('/assets/import', 'error')
    await choose(page, FILE)
    await page.click('Add 1', 'dialog')
    await page.shows('We couldn’t add them. Nothing was added.')
    await page.shows('1 to add')
  }))

  test('it fits a phone', () => withForm(async (page) => {
    await choose(page, `Name\n${'w'.repeat(150)}`)
    await page.shows('1 to add')
    assert.ok(await page.run<boolean>(`[...document.querySelectorAll('dialog, dialog ul')].every((e) => e.scrollWidth <= e.clientWidth) && document.documentElement.scrollWidth <= innerWidth`))
  }, 390))
})
