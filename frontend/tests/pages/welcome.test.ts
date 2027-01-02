// The first minute: at most three short screens, always a way out, and a first result soon.
// In a real browser, on the built app: npm run build && npm run test:pages
import assert from 'node:assert/strict'
import { after, before, describe, test } from 'node:test'
import { look } from './audit.ts'
import { startBrowser, startSite, type Page, type Site } from './browser.ts'

let browser: Awaited<ReturnType<typeof startBrowser>>
before(async () => { browser = await startBrowser() })
after(() => browser?.stop())

const MAC = 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/141.0.0.0 Safari/537.36'
const type = (page: Page, box: string, text: string) => page.run(`(() => { const e = document.querySelector(${JSON.stringify(box)}); Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(e, ${JSON.stringify(text)}); e.dispatchEvent(new Event('input', { bubbles: true })) })()`)

/** Create the first account, and arrive at whatever comes after. */
async function justJoined(check: (page: Page, site: Site) => Promise<void>, { profile = 'personal', role = 'owner', phone = 0, prepare = (() => {}) as (site: Site) => void } = {}) {
  const site = await startSite()
  const { user } = site.answers['/auth/status']
  site.answers['/auth/status'] = { setup_required: true, signup_open: false, reset_by_email: 'unavailable', user: null }
  site.answers['POST /auth/setup'] = { ...user, name: 'Kim', role }
  site.answers['/workspace'] = { profile, name: null, country: null }
  site.answers['POST /assessments'] = { id: 1 }
  prepare(site)
  const page = await browser.newPage()
  try {
    await page.still()
    await page.agent(MAC)
    if (phone) await page.phone(phone)
    await page.open(site.url)
    await page.shows('Create your account')
    await page.run(`document.querySelector('input[value=${profile}]').click()`)
    await type(page, 'input[autocomplete=name]', 'Kim')
    await type(page, 'input[type=email]', 'kim@home.example')
    await page.run(`window.__boxes = [...document.querySelectorAll('input[autocomplete=new-password]')].map((e, i) => (e.id ||= 'box' + i))`)
    for (const id of await page.run<string[]>('window.__boxes')) await type(page, `#${id.replace(/:/g, '\\:')}`, 'correct horse battery')
    await page.click('Create account')
    await page.shows('Welcome, Kim')
    await check(page, site)
  } finally {
    await page.close()
    site.stop()
  }
}
const heading = (page: Page) => page.run<string>(`document.querySelector('h1').innerText`)

describe('The welcome', { concurrency: 4 }, () => {
  test('two clicks to a first score, and then the first step', () => justJoined(async (page, site) => {
    await page.click('Next')
    await page.shows('Does your main email ask for a second step')
    await page.click('Yes, it does')
    await page.until('the last screen', async () => await heading(page) === 'Your first next step')
    await page.shows('Your score starts at')
    assert.deepEqual(site.sent.find((one) => one.to === 'POST /assessments')?.body, {
      control_key: 'PA-01', title: 'Your main email account uses two-step sign-in', status: 'in_place', evidence_status: 'customer_reported',
    })
    assert.equal(await page.run('document.activeElement.tagName'), 'H1')
    await page.click('Check this Mac')
    await page.until('the checks page', () => page.run<boolean>(`document.title.startsWith('Device checks')`))
  }))

  test('not sure: nothing is written down', () => justJoined(async (page, site) => {
    await page.click('Next')
    await page.click('I’m not sure')
    await page.shows('This tells you more than any question.')
    assert.equal(site.sent.some((one) => one.to === 'POST /assessments'), false)
    await page.click('Later: show me the Overview')
    await page.shows('Your next step'.toUpperCase())
  }, { profile: 'business' }))

  test('it can be skipped at once, and doesn’t come back', () => justJoined(async (page, site) => {
    await page.click('Skip, and look around')
    await page.shows('Your next step'.toUpperCase())
    site.answers['/auth/status'] = { ...site.answers['/auth/status'], setup_required: false, user: site.answers['POST /auth/setup'] }
    await page.open(site.url)
    await page.shows('Your next step'.toUpperCase())
    assert.ok(!(await page.text()).includes('Welcome, Kim'))
  }))

  test('someone who isn’t an owner gets no question', () => justJoined(async (page) => {
    await page.click('Next')
    assert.equal(await heading(page), 'Your first next step')
    assert.ok(!(await page.text()).includes('Check this Mac'), 'only an owner adds a computer')
  }, { role: 'member' }))

  test('someone invited to only look gets one screen, and nothing to check', () => justJoined(async (page) => {
    await page.shows('You’re a viewer here')
    assert.ok(!(await page.text()).includes('You answer simple questions'))
    await page.click('Look around')
    await page.shows('Security score')
  }, { role: 'viewer' }))

  test('an answer that couldn’t be saved says so, and can be skipped', () => justJoined(async (page) => {
    await page.click('Next')
    await page.click('No, only my password')
    await page.until('the problem', () => page.run<boolean>(`Boolean(document.querySelector('[role=alert]')?.innerText)`))
    await page.click('I’m not sure')
    assert.equal(await heading(page), 'Your first next step')
  }, { prepare: (site) => { site.failing.set('/assessments', 'error') } }))

  test('on a phone: every screen fits and reads well, in light and dark', () => justJoined(async (page) => {
    for (const next of ['Next', 'I’m not sure', null]) {
      assert.deepEqual(await look(page), [], await heading(page))
      if (next) await page.click(next)
    }
  }, { phone: 360 }))
})
