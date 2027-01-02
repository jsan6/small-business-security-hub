// Two shortcuts: a date for a task in one tap, and a checked computer into the inventory.
// In a real browser, on the built app: npm run build && npm run test:pages
import assert from 'node:assert/strict'
import { after, before, test } from 'node:test'
import { startBrowser, startSite, type Page, type Site } from './browser.ts'

let browser: Awaited<ReturnType<typeof startBrowser>>
before(async () => { browser = await startBrowser() })
after(() => browser?.stop())

async function visit(menu: string, check: (page: Page, site: Site) => Promise<void>, prepare: (site: Site) => void = () => {}, zone?: string) {
  const site = await startSite()
  prepare(site)
  const page = await browser.newPage()
  try {
    if (zone) await page.zone(zone)
    await page.open(site.url)
    await page.click(menu, 'aside')
    await check(page, site)
  } finally {
    await page.close()
    site.stop()
  }
}
const added = (site: Site) => site.sent.filter((one) => one.to === 'POST /assets').map((one) => one.body)
const ADD = 'Add MacBook Air to the inventory'
const offered = (page: Page) => page.run<boolean>(`Boolean(document.querySelector('[aria-label="${ADD}"]'))`)

for (const zone of ['Etc/GMT+12', 'Etc/GMT-14']) {
  test(`a due date is offered, never filled in, and counts from the person’s own day (${zone})`, () => visit('To do', async (page) => {
    await page.click('New Action', 'main')
    const date = () => page.run<string>(`document.getElementById('action-due-date').value`)
    assert.equal(await date(), '')
    // Worked out here in another way than the page does it.
    const today = new Date(Date.now() + (zone === 'Etc/GMT+12' ? -12 : 14) * 3_600_000)
    for (const [label, days] of [['In a week', 7], ['In 2 weeks', 14], ['In a month', 30]] as const) {
      await page.click(label, 'dialog')
      const wanted = new Date(today.getTime() + days * 86_400_000).toISOString().slice(0, 10)
      await page.until(`${label}: ${wanted}`, async () => (await date()) === wanted)
    }
  }, undefined, zone))
}

test('a checked computer goes into the inventory in one tap, and isn’t offered again', () => visit('Device checks', async (page, site) => {
  site.answers['POST /assets'] = {}
  await page.until('the button', () => offered(page))
  const { items } = site.answers['/assets']
  site.answers['/assets'] = { ...site.answers['/assets'], items: [...items, { ...items[0], id: 99, name: 'macbook air ' }] }
  await page.click(ADD, 'main')
  await page.shows('Added MacBook Air to the inventory.')
  await page.until('the button to go', async () => !(await offered(page)))
  assert.deepEqual(added(site).map((body) => [body.name, body.asset_type, body.model]), [['MacBook Air', 'Laptop', 'MacBook Air']])
}))

test('if it can’t be added, it says so and can be tried again', () => visit('Device checks', async (page, site) => {
  site.answers['POST /assets'] = {}
  await page.until('the button', () => offered(page))
  site.failing.set('/assets', 'error')
  await page.click(ADD, 'main')
  await page.shows('We couldn’t add this device to the inventory.')
  assert.ok(await offered(page))
}))

test('a household isn’t asked: its list shows checked devices by itself', () => visit('Device checks', async (page) => {
  await page.shows('MacBook Air')
  assert.equal(await offered(page), false)
}, (site) => { site.answers['/workspace'].profile = 'personal' }))
