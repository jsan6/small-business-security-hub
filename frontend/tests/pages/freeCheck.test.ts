// The free 2-minute check: for anyone, without an account, and without anything leaving the browser.
// In a real browser, on the built app: npm run build && npm run test:pages
import assert from 'node:assert/strict'
import { after, before, describe, test } from 'node:test'
import { look } from './audit.ts'
import { startBrowser, startSite, type Page, type Site } from './browser.ts'

let browser: Awaited<ReturnType<typeof startBrowser>>
before(async () => { browser = await startBrowser() })
after(() => browser?.stop())

async function onCheck(check: (page: Page, site: Site) => Promise<void>, { phone = 0, signup = true } = {}) {
  const site = await startSite()
  const { user } = site.answers['/auth/status']
  site.answers['POST /auth/signup'] = { ...user, name: 'Kim', role: 'owner' }
  site.answers['/auth/status'] = { setup_required: false, signup_open: signup, reset_by_email: 'unavailable', user: null }
  site.answers['/workspace'] = { profile: 'personal', name: null, country: null }
  site.answers['POST /assessments'] = { id: 1 }
  const page = await browser.newPage({ folded: true }) // so nothing at all is kept in the browser
  try {
    await page.still()
    if (phone) await page.phone(phone)
    await page.open(`${site.url}check`)
    await page.shows('How well are you protected?')
    await check(page, site)
  } finally {
    await page.close()
    site.stop()
  }
}
const ALL_YES = Array(8).fill('Yes')
async function answer(page: Page, replies: string[], about = 'Me, or my home') {
  await page.click(about)
  for (const [index, reply] of replies.entries()) {
    await page.shows(`Question ${index + 1} of 8`)
    await page.click(reply)
  }
}
const type = (page: Page, box: string, text: string) => page.run(`(() => { const e = document.querySelector(${JSON.stringify(box)}); Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(e, ${JSON.stringify(text)}); e.dispatchEvent(new Event('input', { bubbles: true })) })()`)
async function createAccount(page: Page) {
  await type(page, 'input[autocomplete=name]', 'Kim')
  await type(page, 'input[type=email]', 'kim@home.example')
  for (const index of [0, 1]) await page.run(`document.querySelectorAll('input[autocomplete=new-password]')[${index}].id = 'box${index}'`)
  for (const index of [0, 1]) await type(page, `#box${index}`, 'correct horse battery')
  await page.click('Create account')
}

describe('The free check', { concurrency: 4 }, () => {
  test('from the first question to the end, nothing is asked for, sent, stored or put in the address', () => onCheck(async (page, site) => {
    const requests = await page.watch()
    await answer(page, ['No', 'Some of them', 'I’m not sure', 'Yes', 'Yes', 'Yes', 'Yes', 'Yes'])
    await page.shows('5 of 8 are in good shape')
    await page.run(`navigator.clipboard.writeText = (text) => { window.copied = text; return Promise.resolve() }; Object.defineProperty(navigator, 'share', { value: undefined })`)
    await page.click('Share this check')
    await page.shows('Your answers aren’t in it.')
    await page.click('Start again')
    await page.shows('How well are you protected?')
    // Long enough for something late, such as a beacon.
    await new Promise((resolve) => setTimeout(resolve, 500))

    assert.deepEqual(requests, [])
    assert.deepEqual(site.asked, [])
    assert.equal(await page.run('window.copied'), `${site.url}check`)
    assert.equal(await page.run('location.href'), `${site.url}check`)
    assert.deepEqual(await page.run(`(async () => [localStorage.length, sessionStorage.length, document.cookie, (await indexedDB.databases()).length, (await caches.keys()).length, history.state])()`), [0, 0, '', 0, 0, null])
  }))

  test('opening it asks only for the site’s own files', () => onCheck(async (page, site) => {
    const requests = await page.watch()
    await page.open(`${site.url}check?again`)
    await page.shows('How well are you protected?')
    assert.ok(requests.length > 2)
    for (const one of requests) assert.ok(one.startsWith(`GET ${site.url}`) && !one.includes('/api/'), one)
  }))

  test('the three most important first, each with a real guide', () => onCheck(async (page) => {
    await answer(page, Array(8).fill('No'), 'My business')
    await page.shows('0 of 8 are in good shape')
    assert.deepEqual(await page.run(`[...document.querySelectorAll('#check-fixes + ol h3')].map((one) => one.innerText)`), [
      '1. Turn on two-step sign-in for your email', '2. Give your important accounts passwords of their own', '3. Turn on automatic updates',
    ])
    assert.deepEqual(await page.run(`[...document.querySelectorAll('#check-fixes + ol a')].map((one) => one.getAttribute('href'))`), ['/help#online-accounts', '/help#online-accounts', '/help#computers'])
  }))

  test('back keeps the answer, and all good promises nothing', () => onCheck(async (page) => {
    await answer(page, ['No'])
    await page.shows('Question 2 of 8')
    await page.click('Back')
    await page.shows('Question 1 of 8')
    assert.equal(await page.run(`document.querySelector('[aria-pressed=true]').innerText`), 'No')
    for (const [index, reply] of ALL_YES.entries()) {
      await page.shows(`Question ${index + 1} of 8`)
      await page.click(reply)
    }
    await page.shows('All eight are in good shape')
    await page.shows('It isn’t a promise')
  }))

  test('answers come along only when they say so', () => onCheck(async (page, site) => {
    await answer(page, ['No', 'Some of them', 'I’m not sure', ...ALL_YES.slice(3)])
    await page.run(`document.querySelector('input[type=checkbox]').click()`)
    assert.deepEqual(site.asked, [])
    await page.click('Create a free account')
    await page.shows('Your answers from the check go on your checklist')
    assert.equal(await page.run('location.pathname + location.search + location.hash'), '/')
    await createAccount(page)
    await page.shows('Next puts your 7 answers from the check on your checklist.')
    await page.click('Next')
    await page.shows('Your first next step')
    const saved = site.sent.filter((one) => one.to === 'POST /assessments').map((one) => `${one.body.control_key} ${one.body.status}`)
    assert.deepEqual(saved, ['PA-01 not_in_place', 'PA-03 needs_improvement', 'PB-01 in_place', 'PD-02 in_place', 'PH-01 in_place', 'PS-01 in_place', 'PD-04 in_place'])
    assert.ok(!JSON.stringify(site.sent.find((one) => one.to === 'POST /auth/signup')).includes('partly'), 'not with the sign-up either')
  }))

  test('pressing Next at once, before the server has said anything, still brings them along', () => onCheck(async (page, site) => {
    await answer(page, Array(8).fill('No'))
    await page.run(`document.querySelector('input[type=checkbox]').click()`)
    await page.click('Create a free account')
    await page.shows('Your answers from the check go on your checklist')
    site.failing.set('/workspace', 'silent') // as slow as it gets: no answer
    await createAccount(page)
    await page.shows('from the check on your checklist.')
    await page.click('Next')
    await page.shows('Your first next step')
    assert.ok(site.sent.filter((one) => one.to === 'POST /assessments').length > 5)
  }))

  test('without the tick they’re forgotten', () => onCheck(async (page, site) => {
    await answer(page, Array(8).fill('No'))
    await page.click('Create a free account')
    await page.shows('Create your account')
    assert.ok(!(await page.text()).includes('from the check'))
    await page.run(`document.querySelector('input[value=personal]').click()`)
    await createAccount(page)
    await page.click('Next')
    await page.shows('Does your main email ask')
    assert.equal(site.sent.some((one) => one.to === 'POST /assessments'), false)
  }))

  test('where new accounts are closed, it says so', () => onCheck(async (page) => {
    await answer(page, ALL_YES)
    await page.click('Create a free account')
    await page.shows('isn’t open for new accounts')
  }, { signup: false }))

  test('a phone, both colors, and a keyboard', () => onCheck(async (page) => {
    assert.deepEqual(await look(page), [])
    await page.click('Me, or my home')
    await page.until('the focus on the question', () => page.run<boolean>(`document.activeElement.tagName === 'H1'`))
    assert.deepEqual(await look(page), [])
    await page.press('Tab')
    await page.press('Enter')
    await page.shows('Question 2 of 8')
    for (let index = 1; index < 8; index++) {
      await page.shows(`Question ${index + 1} of 8`)
      await page.click('No')
    }
    await page.shows('1 of 8 is in good shape')
    assert.deepEqual(await look(page), [])
  }, { phone: 360 }))
})
