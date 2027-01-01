// "Paste the message or link instead", in the Scam check. npm run build && npm run test:pages
import assert from 'node:assert/strict'
import { after, before, test } from 'node:test'
import { startBrowser, startSite, type Page, type Site } from './browser.ts'

let browser: Awaited<ReturnType<typeof startBrowser>>
before(async () => { browser = await startBrowser() })
after(() => browser?.stop())

async function pasting(text: string, check: (site: Site, page: Page) => Promise<void>) {
  const site = await startSite()
  const page = await browser.newPage()
  site.answers['/bad-day'] = null
  site.answers['/bad-day/who-knows'] = { names: [], choice: 'nobody' }
  site.answers['/bad-day/noticed'] = { days: 30, new_devices: [], wrong_passwords: 0, wrong_codes: 0, changes: [], devices: [] }
  try {
    await page.phone(390)
    await page.open(site.url)
    await page.click('I think I got hacked', 'aside')
    await page.click('Not sure if a message is real? Check it')
    await page.click('Paste the message or link instead')
    await page.shows('nothing is saved or sent, and no link is opened')
    assert.equal(await page.run('document.activeElement.innerText'), 'Paste the message or link')
    assert.equal(await page.run('document.querySelector("main textarea").spellcheck'), false)
    site.asked.length = 0
    await page.run(`(() => {
      const box = document.querySelector('main textarea')
      Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, 'value').set.call(box, ${JSON.stringify(text)})
      box.dispatchEvent(new Event('input', { bubbles: true }))
    })()`)
    await page.click('Check it')
    await check(site, page)
  } finally {
    await page.close()
    site.stop()
  }
}

test('a fake delivery text: why, where the link goes, and what to do. Nothing is sent', () => pasting(
  'USPS: your package is on hold because of an incomplete address. Update it within 24 hours: https://usps-redelivery.top/x?me=1', async (site, page) => {
    await page.shows('This looks like a fake delivery text')
    assert.equal(await page.run('document.activeElement.innerText'), 'This looks like a fake delivery text')
    await page.shows('usps-redelivery.top')
    await page.shows('isn’t an address of theirs that we know')
    await page.shows('Contact the person or company another way')
    // The link can't be pressed, and nothing about the message left the page.
    assert.equal(await page.run('[...document.querySelectorAll("main a")].filter((one) => /usps/.test(one.href)).length'), 0)
    assert.ok(!JSON.stringify([site.asked, site.sent]).includes('usps'))
    assert.equal(await page.run('JSON.stringify([{ ...localStorage }, { ...sessionStorage }, location.href]).includes("usps")'), false)
    assert.equal(await page.run('document.documentElement.scrollWidth <= innerWidth'), true)
    await page.click('Go to the steps for that')
    await page.shows('You’re not in trouble.')
  }))

test('no signs is never “safe”, and the next one starts empty', () => pasting('See you at 7 tomorrow?', async (_site, page) => {
  await page.shows('We can’t tell, so check first')
  await page.shows('Some scams have none')
  await page.click('Check another one')
  await page.shows('Paste the message or link')
  assert.equal(await page.run('document.querySelector("main textarea").value'), '')
  await page.click('Back')
  await page.shows('Is this a scam?')
}))

test('pasted code is shown as text, not run', () => pasting('<img src=x onerror="window.hit=1"> https://example.com/<b>x</b> your code is 482913', async (_site, page) => {
  await page.shows('There’s a code in it.')
  assert.equal(await page.run('window.hit === undefined && document.querySelectorAll("main img").length === 0'), true)
}))
