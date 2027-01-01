// "I think I got hacked", signed in: what was noticed, and the steps that can
// be done right there.
import assert from 'node:assert/strict'
import { after, before, test } from 'node:test'
import { startBrowser, startSite, type Page, type Site } from './browser.ts'

let browser: Awaited<ReturnType<typeof startBrowser>>
before(async () => { browser = await startBrowser() })
after(() => browser?.stop())

const NAME = 'I think I got hacked'
const now = Date.now()
const daysAgo = (days: number) => new Date(now - days * 86_400_000).toISOString()
const QUIET = { days: 30, new_devices: [], wrong_passwords: 0, wrong_codes: 0, changes: [], devices: [] }

async function withApp(check: (site: Site, page: Page) => Promise<void>, noticed: object = QUIET) {
  const site = await startSite()
  const page = await browser.newPage()
  site.answers['/bad-day'] = null
  site.answers['/bad-day/who-knows'] = { names: [], choice: 'nobody' }
  site.answers['/bad-day/noticed'] = noticed
  site.answers['POST /auth/sign-out-others'] = { signed_out: 2 }
  try {
    await page.open(site.url)
    await check(site, page)
  } finally {
    await page.close()
    site.stop()
  }
}

async function choose(page: Page, happened: string, account = '') {
  await page.click('Start')
  await page.click(happened)
  await page.click('Continue')
  if (account) {
    await page.click(account)
    await page.click('Continue')
  }
}

test('it’s at the bottom of the menu, and at the top of the Overview on a phone', () => withApp(async (_site, page) => {
  await page.click(NAME, 'aside')
  await page.shows('You’re not in trouble. Let’s go step by step.')
  await page.click('Overview', 'aside')
  await page.shows('Security Overview')
  const there = () => page.run<boolean>(`[...document.querySelectorAll('main button')].some((b) => b.innerText.trim() === ${JSON.stringify(NAME)} && b.offsetHeight >= 44)`)
  assert.equal(await there(), false)
  await page.phone(390)
  await page.until('the button on the Overview', there)
  await page.click(NAME, 'main')
  await page.shows('You’re not in trouble. Let’s go step by step.')
  assert.ok(await page.run<boolean>('document.documentElement.scrollWidth <= innerWidth'))
}))

test('it stays in sight, however long the page or short the window', () => withApp(async (_site, page) => {
  // Far enough down that a menu as long as the page would have left the button behind.
  const inSight = () => page.run<boolean>(`(() => {
    window.scrollTo(0, 600)
    const button = [...document.querySelectorAll('aside button')].find((b) => b.innerText.trim() === ${JSON.stringify(NAME)})
    const { x, y, width, height } = button.getBoundingClientRect()
    return document.documentElement.scrollHeight > innerHeight + 600 && button.contains(document.elementFromPoint(x + width / 2, y + height / 2))
  })()`)
  await page.shows('Security Overview')
  for (const [width, height] of [[1400, 1000], [1280, 620]]) {
    await page.window(width, height)
    await page.until(`the button in a ${width} by ${height} window`, inSight)
  }
  // The rest of the menu can still be reached.
  await page.run(`[...document.querySelectorAll('aside nav button')].at(-1).scrollIntoView()`)
  assert.ok(await page.run<boolean>(`(() => { const last = [...document.querySelectorAll('aside nav button')].at(-1); const { x, y } = last.getBoundingClientRect(); return last.contains(document.elementFromPoint(x + 20, y + 20)) })()`))
}))

test('nothing noticed doesn’t mean safe', () => withApp(async (_site, page) => {
  await page.click(NAME, 'aside')
  await page.shows('We didn’t notice anything unusual in Security Hub.')
  await page.shows('We can’t see your email, bank or other accounts.')
}))

test('what was noticed is told as facts', () => withApp(async (_site, page) => {
  await page.click(NAME, 'aside')
  await page.shows('A sign-in from a new device on')
  const text = await page.text()
  for (const wanted of [
    'Safari on iOS, Austin, US. Was this you?',
    'Someone typed your right password but a wrong two-step code once.',
    'Someone tried a wrong password for your account 3 times. It may have been you.',
    'Your password was reset on', 'by someone else. Did you expect that?',
    'Old Mac was last checked 12 days ago, so we don’t know how it is now.',
    'New Mac was never checked, so we don’t know how it is.',
    'with 2 things to fix.',
  ]) assert.ok(text.includes(wanted), `${wanted}\n${text}`)
  assert.ok(!text.includes('Fine Mac') && !text.includes('anything unusual'))
  assert.doesNotMatch(text, /hacker|you.re safe|all clear/i)
}, {
  days: 30, wrong_passwords: 3, wrong_codes: 1,
  new_devices: [{ id: 1, occurred_at: daysAgo(2), outcome: 'success', ip_address: null, browser: 'Safari', os: 'iOS', device_type: 'phone', city: 'Austin', country: 'US', new_device: true }],
  changes: [{ action: 'user.password_reset', occurred_at: daysAgo(1), by_you: false }],
  devices: [
    { name: 'Old Mac', kind: 'computer', to_fix: 0, checked_at: daysAgo(12) },
    { name: 'New Mac', kind: 'computer', to_fix: null, checked_at: null },
    { name: 'My phone', kind: 'phone', to_fix: 2, checked_at: daysAgo(1) },
    { name: 'Fine Mac', kind: 'computer', to_fix: 0, checked_at: daysAgo(1) },
  ],
}))

test('if that can’t load, it says so, and you can start anyway', () => withApp(async (site, page) => {
  site.failing.set('/bad-day/noticed', 'error')
  await page.click(NAME, 'aside')
  await page.shows('We couldn’t load what Security Hub noticed.')
  assert.ok(!(await page.text()).includes('anything unusual'))
  await page.click('Start')
  await page.shows('What happened?')
}))

test('a Security Hub problem starts with signing out everywhere else, after a confirm', () => withApp(async (site, page) => {
  await page.click(NAME, 'aside')
  await choose(page, 'I gave a code or password to someone', 'Security Hub')
  await page.shows('Sign out of Security Hub everywhere else')
  await page.click('Sign out everywhere else')
  await page.shows('Sign out every other device? You stay signed in here.')
  assert.ok(!site.asked.includes('/auth/sign-out-others'), 'nothing happens before the confirm')
  await page.click('Yes, sign them out')
  await page.shows('Done. 2 other sessions were signed out.')
  await page.click('Done')
  await page.shows('Change your Security Hub password')
  await page.shows('Confirm new password')
  await page.click('Skip for now')
  await page.shows('Recent sign-ins')
  await page.click('Done')
  await page.shows('Check two-step sign-in in Security Hub')
}))

test('if signing out fails, it doesn’t say that it worked', () => withApp(async (site, page) => {
  site.failing.set('/auth/sign-out-others', 'error')
  await page.click('Account', 'aside')
  await page.click('Sign out everywhere else')
  await page.click('Yes, sign them out')
  await page.shows('That didn’t work, so nothing was signed out.')
  assert.ok(!(await page.text()).includes('were signed out.'))
}))

test('it names your own accounts from the list, and only yours', () => withApp(async (site, page) => {
  const [bank, mail] = site.answers['/online-accounts'].accounts
  site.answers['/online-accounts'].accounts = [{ ...mail, kind: 'social', name: 'Photo club' }, { ...bank, two_step: 'no' }, { ...bank, id: 3, user_id: 2, name: 'Robin’s bank' }]
  await page.click(NAME, 'aside')
  await page.click('Start')
  await page.click('I gave a code or password to someone')
  await page.click('Continue')
  await page.shows('On your list: Made-up Savings')
  await page.shows('On your list: Photo club')
  await page.click('Security Hub', 'main')
  await page.click('Continue')
  await page.until('the step about the same password', async () => {
    if ((await page.text()).includes('Used the same password somewhere else?')) return true
    await page.click('Skip for now')
    return false
  })
  await page.shows('From your Online accounts')
  assert.deepEqual(await page.run(`[...document.querySelectorAll('main ul.list-disc li')].map((item) => item.innerText)`), ['Made-up Savings (no two-step sign-in)', 'Photo club'])
  assert.ok(!(await page.seen()).some((text) => text.includes('Robin’s bank')))
}))

test('when the list can’t be loaded, the steps go on as before', () => withApp(async (site, page) => {
  site.failing.set('/online-accounts', 'error')
  await page.click(NAME, 'aside')
  await choose(page, 'I gave a code or password to someone', 'My bank, or a payment app')
  await page.shows('Call your bank now')
  assert.ok(!(await page.text()).includes('On your list'))
}))
