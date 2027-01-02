// Every page starts at the top, however far down the last one was; and the
// sign-up form explains a forgotten password without a command in it.
import assert from 'node:assert/strict'
import { after, before, test } from 'node:test'
import { startBrowser, startSite, type Page, type Site } from './browser.ts'

let browser: Awaited<ReturnType<typeof startBrowser>>
before(async () => { browser = await startBrowser() })
after(() => browser?.stop())

const PAGES = ['Things you own', 'Device checks', 'Domain check', 'Checklist', 'Risks', 'To do', 'Reports', 'Audit log', 'Account', 'Admin', 'Feedback', 'Overview']

async function open(check: (page: Page, site: Site) => Promise<void>, prepare: (site: Site) => void = () => {}) {
  const site = await startSite()
  prepare(site)
  const page = await browser.newPage()
  try {
    await page.open(site.url)
    await check(page, site)
  } finally {
    await page.close()
    site.stop()
  }
}

/** Far down, with room below that no page can take away: so only starting at the top gets it back there. */
async function scrollDown(page: Page) {
  // Without overflowAnchor, the browser moves a little further by itself when something loads above.
  await page.run(`document.documentElement.style.overflowAnchor = 'none'; document.body.style.paddingBottom = '3000px'; window.scrollTo(0, 700)`)
  assert.equal(await page.run('scrollY'), 700)
}

const signUp = (site: Site) => {
  const { user } = site.answers['/auth/status']
  Object.assign(site.answers['/auth/status'], { setup_required: true, user: null })
  site.answers['POST /auth/setup'] = user
}
const type = (page: Page, values: Record<string, string>) => page.run(`(() => {
  for (const [name, value] of Object.entries(${JSON.stringify(values)})) {
    const input = [...document.querySelectorAll('label')].find((label) => label.innerText.trim() === name).control
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(input, value)
    input.dispatchEvent(new Event('input', { bubbles: true }))
  }
})()`)
const PERSON = { 'Your name': 'Sam Example', Email: 'sam@example.com', Password: 'made up words 12', 'Confirm password': 'made up words 12' }

test('every page in the menu opens at the top', () => open(async (page) => {
  await page.shows('Overview')
  for (const name of PAGES) {
    await scrollDown(page)
    await page.click(name, 'aside')
    await page.until(`${name} to open`, () => page.run(`document.querySelector('header :is(h1, h2, p.text-lg)')?.innerText === ${JSON.stringify(name)}`))
    assert.equal(await page.run('scrollY'), 0, name)
  }
}))

test('a link to one part of a page still goes to that part', () => open(async (page) => {
  await page.click('Go to backups')
  await page.until('the Backups heading, near the top', () => page.run(`(() => {
    const heading = document.getElementById('backups-heading')
    return scrollY > 0 && document.activeElement === heading && Math.abs(heading.getBoundingClientRect().top) < 200
  })()`))
}, (site) => { site.answers['/backups'].last_backup_at = null }))

test('the Overview opens at the top after creating an account', () => open(async (page) => {
  await page.shows('Create your account')
  await page.run(`document.querySelector('input[type=radio]').click()`)
  await type(page, PERSON)
  await scrollDown(page)
  await page.click('Create account')
  await page.shows('Welcome, ')
  assert.equal(await page.run('scrollY'), 0)
  await page.click('Skip, and look around')
  await page.shows('Overview')
  assert.equal(await page.run('scrollY'), 0)
}, signUp))

test('the sign-in screens and the app after them open at the top', () => open(async (page, site) => {
  const { user } = site.answers['/auth/status']
  site.answers['POST /auth/login'] = user
  site.answers['/auth/status'].user = null
  await page.open('about:blank')
  await page.open(site.url)
  await page.shows('Forgot your password?')
  // In a low window the browser scrolls to the box it puts the cursor in, not to the top.
  await page.run(`document.body.style.paddingTop = '1500px'`)
  await scrollDown(page)
  await page.click('Forgot your password?')
  await page.until('the other screen', () => page.run(`document.querySelector('h1').innerText === 'Forgot your password?'`))
  assert.equal(await page.run('scrollY'), 0)

  await page.open('about:blank')
  await page.open(site.url)
  await page.shows('Forgot your password?')
  await type(page, { Email: 'sam@example.com', Password: 'made up words 12' })
  await scrollDown(page)
  await page.click('Sign in')
  await page.shows('Overview')
  assert.equal(await page.run('scrollY'), 0)
}))

test('"What if I forget this password?" opens an explanation, and what was typed stays', () => open(async (page) => {
  await page.shows('What if I forget this password?')
  assert.doesNotMatch(await page.text(), /email you a code to choose|python|app\.manage/)
  await type(page, PERSON)
  await page.run(`document.querySelector('form summary').click()`)
  await page.shows('We can email you a code to choose a new one, once you\'ve confirmed your email address.')
  assert.match(await page.text(), /ask whoever runs this Security Hub for help/)
  assert.doesNotMatch(await page.text(), /python|app\.manage/)
  assert.deepEqual(await page.run(`[...document.querySelectorAll('form input:not([type=radio])')].map((input) => input.value)`), Object.values(PERSON))
}, signUp))
