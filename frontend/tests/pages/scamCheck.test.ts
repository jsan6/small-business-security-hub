// "Is this a scam?" and the emergency sheet: both on the "I think I got hacked"
// page, and neither one saves or sends anything.
import assert from 'node:assert/strict'
import { after, before, test } from 'node:test'
import { startBrowser, startSite, type Page, type Site } from './browser.ts'

let browser: Awaited<ReturnType<typeof startBrowser>>
before(async () => { browser = await startBrowser() })
after(() => browser?.stop())

async function withHelp(check: (site: Site, page: Page) => Promise<void>, prepare?: (site: Site) => void) {
  const site = await startSite()
  const page = await browser.newPage()
  site.answers['/bad-day'] = null
  site.answers['/bad-day/who-knows'] = { names: [], choice: 'nobody' }
  site.answers['/bad-day/noticed'] = { days: 30, new_devices: [], wrong_passwords: 0, wrong_codes: 0, changes: [], devices: [] }
  prepare?.(site)
  try {
    await page.phone(390)
    await page.open(site.url)
    await page.click('I think I got hacked', 'aside')
    await check(site, page)
  } finally {
    await page.close()
    site.stop()
  }
}

const SCAM = 'Not sure if a message is real? Check it'
const answer = (page: Page, reply: string) => page.run(`document.querySelectorAll('fieldset').forEach((set) =>
  [...set.querySelectorAll('label')].find((label) => label.innerText.trim() === ${JSON.stringify(reply)}).click())`)
const saved = (site: Site) => site.sent.filter((one) => !/\/auth\/|usage/.test(one.to))

test('five answers, then what to do, with nothing sent', () => withHelp(async (site, page) => {
  await page.click(SCAM)
  await page.shows('Nothing is saved or sent.')
  const ready = () => page.run<boolean>(`![...document.querySelectorAll('button')].find((b) => /What should I do/.test(b.innerText)).disabled`)
  assert.equal(await ready(), false)
  assert.equal(await page.run('document.querySelectorAll("main textarea, main input:not([type=radio])").length'), 0)
  await answer(page, 'Yes')
  await page.until('the button to be ready', ready)
  await page.click('What should I do?')
  await page.shows('Treat it as a scam')
  await page.shows('Contact the person or company another way')
  assert.equal(await page.run('document.activeElement.innerText'), 'Treat it as a scam')
  await page.click('Go to the steps for that')
  await page.shows('You’re not in trouble.')
  assert.deepEqual(saved(site), [])
}))

test('five times “No” still says to check', () => withHelp(async (_site, page) => {
  await page.click(SCAM)
  await page.shows('Is this a scam?')
  await answer(page, 'No')
  await page.click('What should I do?')
  await page.shows('We can’t tell, so check first')
  await page.click('Check another message')
  await page.shows('Is this a scam?')
  assert.equal(await page.run('document.querySelectorAll("input:checked").length'), 0)
}))

test('the sheet has only lines to fill in by hand, and prints on its own', () => withHelp(async (site, page) => {
  await page.click('Print an emergency sheet')
  await page.shows('Never write a password, a PIN or a code on this page.')
  assert.equal(await page.run('document.querySelectorAll("main input, main textarea, main select").length'), 0)
  await page.run('window.print = () => { window.printed = true }')
  await page.click('Print or save as PDF')
  assert.equal(await page.run('window.printed'), true)
  await page.click('Back')
  await page.shows('You’re not in trouble.')
  assert.deepEqual(saved(site), [])
}))

test('both open even when the server can’t answer', () => withHelp(async (_site, page) => {
  await page.shows('Open the steps without saving')
  await page.click(SCAM)
  await page.shows('Is this a scam?')
}, (site) => { site.failing.set('/bad-day', 'error') }))
