// "I think I got hacked": who will know, and how an alert leads there.
import assert from 'node:assert/strict'
import { after, before, test } from 'node:test'
import { startBrowser, startSite, type Page, type Site } from './browser.ts'

let browser: Awaited<ReturnType<typeof startBrowser>>
before(async () => { browser = await startBrowser() })
after(() => browser?.stop())

const NAME = 'I think I got hacked'
const AT = '2026-12-30T15:04:00Z'

async function withApp(who: object, check: (site: Site, page: Page) => Promise<void>) {
  const site = await startSite()
  const page = await browser.newPage()
  site.answers['/bad-day'] = null
  site.answers['/bad-day/who-knows'] = who
  site.answers['/bad-day/noticed'] = { days: 30, new_devices: [], wrong_passwords: 0, wrong_codes: 0, changes: [], devices: [] }
  site.answers['PUT /bad-day'] = {
    started_at: AT, changed_at: AT, finished_at: null, owner_told: false, unreadable: false,
    answers: { happened: ['money'], accounts: [], can_sign_in: null, in_us: true, marks: {} },
  }
  try {
    await check(site, page)
  } finally {
    await page.close()
    site.stop()
  }
}

const startOff = (page: Page) => page.run<boolean>(`[...document.querySelectorAll('main button')].find((b) => b.innerText.trim() === 'Start').disabled`)

test('at work it says who will know before you start', () => withApp({ names: ['Alex', 'Kim'], choice: 'always' }, async (site, page) => {
  await page.open(site.url)
  await page.click(NAME, 'aside')
  await page.shows('Alex and Kim will see that you started this, when, and whether it’s finished, but not your answers.')
  assert.equal(await startOff(page), false)
}))

test('at home it asks, with nothing chosen, and waits for the answer', () => withApp({ names: ['Alex'], choice: 'ask' }, async (site, page) => {
  await page.open(site.url)
  await page.click(NAME, 'aside')
  await page.shows('Do you want Alex to know?')
  assert.equal(await page.run('document.querySelectorAll("main input[type=radio]:checked").length'), 0)
  assert.equal(await startOff(page), true)
  await page.run(`[...document.querySelectorAll('main label')].find((l) => l.innerText.includes('don’t tell')).click()`)
  await page.click('Start')
  await page.click('Money is missing')
  await page.click('Continue')
  await page.shows('Saved. You can stop')
  await page.shows('Nobody else in Security Hub is told.')
  assert.equal(site.sent.find((one) => one.to === 'PUT /bad-day')?.body.tell_owner, false)
}))

const reminder = (kind: string, title: string) => ({
  items: [{ key: 'k:1', kind, severity: 'urgent', title, detail: 'Details here.', page: kind === 'bad_day' ? 'Overview' : 'Change password', on: null }],
  hidden: 0,
})
const openBell = (page: Page) => page.run(`[...document.querySelectorAll('header button')].find((b) => /reminder/i.test(b.getAttribute('aria-label') ?? '')).click()`)

test('a sign-in that wasn’t you leads here, already filled in', () => withApp({ names: [], choice: 'nobody' }, async (site, page) => {
  site.answers['/reminders'] = reminder('new_sign_in', 'New sign-in: Chrome on Windows')
  await page.open(site.url)
  await page.shows('Security Overview')
  await openBell(page)
  await page.click('No, show me what to do')
  await page.click('Start')
  await page.until('the answer already chosen', () => page.run<boolean>(`document.querySelector('[aria-pressed=true]')?.innerText.trim() === 'I got a strange sign-in alert'`))
  await page.click('Continue')
  await page.click('Continue')
  await page.shows('Sign out of Security Hub everywhere else')
  await page.shows('Step 1 of 4')
}))

test('an owner sees that someone started, with nothing to open', () => withApp({ names: [], choice: 'nobody' }, async (site, page) => {
  site.answers['/reminders'] = reminder('bad_day', 'Sam started “I think I got hacked”')
  await page.open(site.url)
  await page.shows('Security Overview')
  await openBell(page)
  await page.shows('Sam started “I think I got hacked”')
  assert.ok(!(await page.text()).includes('Open Overview'))
}))
