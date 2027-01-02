// Finding one of many computers and phones on the Devices page. npm run build && npm run test:pages
import assert from 'node:assert/strict'
import { after, before, describe, test } from 'node:test'
import { startBrowser, startSite, type Page, type Site } from './browser.ts'

let browser: Awaited<ReturnType<typeof startBrowser>>
before(async () => {
  browser = await startBrowser()
})
after(() => browser?.stop())

const names = (page: Page) => page.run<string>(`[...document.querySelectorAll('main li h3')].map((name) => name.innerText.trim()).join()`).then((all) => all.split(',').filter(Boolean))
const type = (page: Page, label: string, text: string) => page.run(`(() => {
  const box = [...document.querySelectorAll('label')].find((item) => item.innerText === '${label}').control
  Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(box, ${JSON.stringify(text)})
  box.dispatchEvent(new Event('input', { bubbles: true }))
})()`)

async function onPage(computers: number, phones: number, check: (page: Page, site: Site) => Promise<void>) {
  const site = await startSite()
  const [computer] = site.answers['/devices'], [phone] = site.answers['/mobile-devices']
  site.answers['/devices'] = Array.from({ length: computers }, (_, n) => ({ ...computer, id: 100 + n, name: `Computer ${n + 1}`, model: n ? 'MacBook Air' : 'Mac mini' }))
  site.answers['/mobile-devices'] = Array.from({ length: phones }, (_, n) => ({ ...phone, id: 200 + n, name: `Phone ${n + 1}`, kind: n ? 'iphone' : 'android', owner_name: n === 1 ? 'Sam Example' : 'Pat Example' }))
  const page = await browser.newPage()
  try {
    await page.open(site.url)
    await page.click('Device checks', 'aside')
    await page.shows(`Computer ${computers}`)
    await page.shows(`Phone ${phones}`)
    await check(page, site)
  } finally {
    await page.close()
    site.stop()
  }
}

describe('Finding a device', { concurrency: 4 }, () => {
  test('a few are quicker to look through: no boxes, and no jump', () => onPage(3, 3, async (page) => {
    assert.equal(await page.run(`document.querySelectorAll('main input[type=search]').length`), 0)
    assert.ok(!(await page.text()).includes('Go to phones and tablets'))
  }))

  test('a computer by name or model, and the phones stay', () => onPage(16, 2, async (page) => {
    await type(page, 'Find a computer', 'mini')
    await page.shows('1 of 16 computers')
    assert.deepEqual(await names(page), ['Computer 1', 'Phone 1', 'Phone 2'])
    await type(page, 'Find a computer', 'zebra')
    await page.shows('No computer matches')
    await page.click('Show all')
    await page.shows('Computer 16')
    assert.equal((await names(page)).length, 18)
  }))

  test('a phone by kind or person, and the computers stay', () => onPage(2, 16, async (page) => {
    for (const [typed, expected] of [['android', 'Phone 1'], ['sam', 'Phone 2'], ['iphone 16', 'Phone 16']]) {
      await type(page, 'Find a phone or tablet', typed)
      await page.shows('1 of 16 phones and tablets')
      assert.deepEqual(await names(page), ['Computer 1', 'Computer 2', expected])
    }
  }))

  test('past many computers, straight to the phones', () => onPage(5, 1, async (page) => {
    await page.click('Go to phones and tablets')
    assert.equal(await page.run('document.activeElement.id'), 'phones-heading')
    await page.until('the phones are on the screen', () => page.run<boolean>(`(() => { const at = document.activeElement.getBoundingClientRect().top; return at >= 0 && at < innerHeight })()`))
  }))

  test('one needs fixing, two need fixing', () => onPage(3, 1, async (page, site) => {
    for (const [n, failed] of [1, 2, 0].entries()) site.answers['/devices'][n].latest_report = { ...site.answers['/devices'][n].latest_report, failed }
    await page.open(site.url)
    await page.click('Device checks', 'aside')
    for (const words of ['1 needs fixing', '2 need fixing', '0 need fixing']) await page.shows(words)
  }))

  test('adding a computer shows all of them again', () => onPage(16, 1, async (page) => {
    await type(page, 'Find a computer', 'mini')
    await page.shows('1 of 16 computers')
    await page.click('Add a device')
    await page.shows('Computer 16')
  }))
})
