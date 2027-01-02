// Getting in: signing in with and without two-step, a forgotten or temporary
// password, the first account, and links from an invite or an email.
// The server decides who gets in; this is about what the page sends, says and forgets.
// In a real browser, on the built app: npm run build && npm run test:pages
import assert from 'node:assert/strict'
import { after, before, describe, test } from 'node:test'
import { startBrowser, startSite, type Page, type Site } from './browser.ts'

let browser: Awaited<ReturnType<typeof startBrowser>>
before(async () => {
  browser = await startBrowser()
})
after(() => browser?.stop())

const PASSWORD = 'made up words for sam 42'
const SHORT = 'too short'

/** Nobody is signed in, unless `prepare` puts someone back. */
async function visit(prepare: (site: Site) => void, check: (site: Site, page: Page) => Promise<void>, hash = '') {
  const site = await startSite()
  site.answers.sam = site.answers['/auth/status'].user
  site.answers['/auth/status'] = { ...site.answers['/auth/status'], user: null }
  prepare(site)
  const page = await browser.newPage()
  try {
    await page.open(site.url + hash)
    await check(site, page)
  } finally {
    await page.close()
    site.stop()
  }
}

const box = (label: string) => `document.getElementById([...document.querySelectorAll('label')].find((l) => l.innerText.trim() === ${JSON.stringify(label)})?.htmlFor)`
/** Type into the box with this label, as React expects. */
async function type(page: Page, label: string, text: string) {
  await page.until(`the “${label}” box`, () => page.run<boolean>(`Boolean(${box(label)})`))
  await page.run(`{
    const input = ${box(label)}
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(input, ${JSON.stringify(text)})
    input.dispatchEvent(new Event('input', { bubbles: true }))
  }`)
}
const valueOf = (page: Page, label: string) => page.run<string>(`${box(label)}.value`)
const what = (site: Site, to: string) => site.sent.filter((one) => one.to === to).map((one) => one.body)
const says = (page: Page, problem: string) =>
  page.until(`the problem “${problem}”`, () => page.run<boolean>(`[...document.querySelectorAll('[role=alert]')].some((e) => e.innerText.includes(${JSON.stringify(problem)}))`))
const inside = (page: Page) => page.shows('Security score')
/** Nothing secret in the address bar, in what the browser keeps, or in an address asked for. */
async function keptNowhere(site: Site, page: Page, secret: string) {
  const kept = await page.run<string>('JSON.stringify([location.href, history.state, { ...localStorage }, { ...sessionStorage }, document.cookie])')
  assert.ok(!kept.includes(secret), kept)
  assert.ok(!site.asked.some((path) => path.includes(encodeURIComponent(secret))))
}

async function signIn(page: Page, email = ' sam@example.com ') {
  await type(page, 'Email', email)
  await type(page, 'Password', PASSWORD)
  await page.click('Sign in')
}

describe('Signing in', { concurrency: 4 }, () => {
  test('email and password', () => visit((site) => { site.answers['POST /auth/login'] = site.answers.sam }, async (site, page) => {
    await signIn(page)
    await inside(page)
    assert.deepEqual(what(site, 'POST /auth/login'), [{ email: 'sam@example.com', password: PASSWORD }])
    await keptNowhere(site, page, PASSWORD)
  }))

  test('nothing is sent until both are filled in', () => visit(() => {}, async (site, page) => {
    await type(page, 'Email', 'sam@example.com')
    await page.click('Sign in')
    await says(page, 'Enter your email and password.')
    assert.deepEqual(site.sent, [])
  }))

  test('a wrong password: the server’s own words, and only the password is emptied', () => visit((site) => {
    site.refusing.set('POST /auth/login', { status: 401, detail: 'Incorrect email or password.' })
  }, async (_site, page) => {
    await signIn(page, 'sam@example.com')
    await says(page, 'Incorrect email or password.')
    assert.deepEqual([await valueOf(page, 'Email'), await valueOf(page, 'Password')], ['sam@example.com', ''])
    assert.ok(!(await page.text()).includes('Your session ended'))
  }))

  test('two-step: the password alone doesn’t get in', () => visit((site) => {
    site.answers['POST /auth/login'] = { two_step_required: true }
    site.answers['POST /auth/login/two-step'] = site.answers.sam
  }, async (site, page) => {
    await signIn(page)
    await page.shows('Enter the 6-digit code from your authenticator app.')
    assert.ok(!site.asked.includes('/dashboard'))
    await page.click('Sign in')
    await says(page, 'Enter the code from your authenticator app.')
    assert.deepEqual(what(site, 'POST /auth/login/two-step'), [])
    await type(page, 'Code', ' 123456 ')
    await page.click('Sign in')
    await inside(page)
    assert.deepEqual(what(site, 'POST /auth/login/two-step'), [{ code: '123456' }])
  }))

  test('two-step: a wrong code can be tried again, but once time is up it’s back to the password', () => visit((site) => {
    site.answers['POST /auth/login'] = { two_step_required: true }
    site.refusing.set('POST /auth/login/two-step', { status: 400, detail: 'That code isn’t right.' })
  }, async (site, page) => {
    await signIn(page)
    await type(page, 'Code', '000000')
    await page.click('Sign in')
    await says(page, 'That code isn’t right.')
    assert.equal(await valueOf(page, 'Code'), '')
    site.refusing.set('POST /auth/login/two-step', { status: 401, detail: 'That took too long. Sign in again.' })
    await type(page, 'Code', '000000')
    await page.click('Sign in')
    await says(page, 'That took too long. Sign in again.')
    assert.equal(await valueOf(page, 'Password'), '')
  }))

  test('a password can be shown while typing, and starts hidden', () => visit(() => {}, async (_site, page) => {
    await type(page, 'Password', PASSWORD)
    const kind = () => page.run(`${box('Password')}.type`)
    assert.equal(await kind(), 'password')
    await page.click('Show password')
    await page.until('the password to show', async () => (await kind()) === 'text')
    await page.click('Hide password')
    await page.until('the password to hide', async () => (await kind()) === 'password')
  }))

  test('a session that ends elsewhere goes back to signing in, and says why', () => visit((site) => {
    site.answers['/auth/status'] = { ...site.answers['/auth/status'], user: site.answers.sam }
  }, async (site, page) => {
    await inside(page)
    site.refusing.set('GET /risks', { status: 401, detail: 'Not signed in' })
    await page.click('Risks', 'aside')
    await page.shows('Your session ended. Sign in again to continue.')
    assert.ok(!(await page.text()).includes('Risks'))
  }))

  test('a temporary password opens nothing until it’s replaced', () => visit((site) => {
    site.answers['POST /auth/login'] = { ...site.answers.sam, must_change_password: true, two_step_enabled_at: null }
    site.answers['POST /auth/change-password'] = { ...site.answers.sam, two_step_enabled_at: null }
  }, async (site, page) => {
    await signIn(page)
    await page.shows('Choose a new password')
    assert.ok(!site.asked.includes('/dashboard'))
    await type(page, 'Temporary password', PASSWORD)
    await type(page, 'New password', 'another made up password')
    await type(page, 'Confirm new password', 'another made up passwort')
    await page.click('Save and continue')
    await says(page, 'The two passwords don\'t match.')
    assert.deepEqual(what(site, 'POST /auth/change-password'), [])
    await type(page, 'Confirm new password', 'another made up password')
    await page.click('Save and continue')
    await inside(page)
    assert.equal(what(site, 'POST /auth/change-password').length, 1)
  }))
})

describe('A forgotten password', { concurrency: 4 }, () => {
  const step = (name: string) => ({ step: name, reference: 'K7', expires_at: '2026-12-30T04:15:00Z' })

  test('email, code, new password, and then signing in as usual', () => visit((site) => {
    site.answers['/auth/reset'] = { step: 'email', reference: null, expires_at: null }
    site.answers['POST /auth/reset'] = step('code')
    site.answers['POST /auth/reset/code'] = step('password')
    site.answers['POST /auth/reset/password'] = null
  }, async (site, page) => {
    await type(page, 'Email', 'sam@example.com')
    await page.click('Forgot your password?')
    await page.shows('If you use two-step sign-in, it stays on.')
    assert.equal(await valueOf(page, 'Email'), 'sam@example.com')
    await page.click('Email me a code')
    // It mustn't tell whether there is such an account.
    await page.shows('If there’s an account with that email, and the address was confirmed, a code is on its way.')
    await page.shows('K7')
    await type(page, 'Code from the email', '1234 5678')
    await page.click('Continue')
    await type(page, 'New password', SHORT)
    await type(page, 'Confirm new password', SHORT)
    await page.click('Change password')
    await says(page, 'The new password needs at least 12 characters.')
    await type(page, 'New password', PASSWORD)
    await type(page, 'Confirm new password', PASSWORD)
    await page.click('Change password')
    // Not signed in: two-step still has to be asked for.
    await page.shows('Sign in to your Security Hub workspace.')
    assert.ok(!site.asked.includes('/dashboard'))
    assert.deepEqual(site.sent.map((one) => [one.to, one.body]), [
      ['POST /auth/reset', { email: 'sam@example.com' }], ['POST /auth/reset/code', { code: '1234 5678' }],
      ['POST /auth/reset/password', { new_password: PASSWORD }],
    ])
    await keptNowhere(site, page, PASSWORD)
  }))

  test('a wrong code says how many tries are left', () => visit((site) => {
    site.answers['/auth/reset'] = step('code')
    site.refusing.set('POST /auth/reset/code', { status: 400, detail: 'That code isn’t right. 4 tries left.' })
  }, async (_site, page) => {
    await page.click('Forgot your password?')
    await type(page, 'Code from the email', '00000000')
    await page.click('Continue')
    await says(page, 'That code isn’t right. 4 tries left.')
  }))

  test('where email can’t be sent, it says who can help and asks for nothing', () => visit((site) => {
    site.answers['/auth/status'].reset_by_email = 'unavailable'
  }, async (site, page) => {
    await page.click('Forgot your password?')
    await page.shows('Ask the workspace owner to reset it.')
    assert.ok(!site.asked.includes('/auth/reset'))
  }))
})

describe('A new account', { concurrency: 4 }, () => {
  async function details(page: Page, password = PASSWORD) {
    await type(page, 'Your name', ' Sam Example ')
    await type(page, 'Email', 'sam@example.com')
    await type(page, 'Password', password)
    await type(page, 'Confirm password', password)
  }
  const SENT = { name: 'Sam Example', email: 'sam@example.com', password: PASSWORD }
  // A new workspace is asked for its country. It starts as a guess from the browser's language, US English here.
  const NEW_WORKSPACE = { ...SENT, country: 'US' }

  test('the first one: who it’s for has to be chosen, and the password long enough', () => visit((site) => {
    site.answers['/auth/status'] = { ...site.answers['/auth/status'], setup_required: true }
    site.answers['POST /auth/setup'] = site.answers.sam
  }, async (site, page) => {
    await details(page, SHORT)
    await page.click('Create account')
    await says(page, 'Choose who Security Hub is for.')
    await page.run("document.querySelector('input[value=personal]').click()")
    await page.click('Create account')
    await says(page, 'The new password needs at least 12 characters.')
    assert.deepEqual(site.sent, [])
    await details(page)
    await page.click('Create account')
    await page.click('Skip, and look around')
    await inside(page)
    assert.deepEqual(what(site, 'POST /auth/setup'), [{ ...NEW_WORKSPACE, profile: 'personal' }])
  }))

  test('a code by email is only promised where email can be sent', async () => {
    for (const delivery of ['sent', 'caught', 'unavailable']) {
      await visit((site) => { Object.assign(site.answers['/auth/status'], { setup_required: true, reset_by_email: delivery }) }, async (_site, page) => {
        await page.shows("You'll use this to sign in.")
        assert.equal((await page.text()).includes('a code we email you'), delivery === 'sent', delivery)
      })
    }
  })

  test('there’s no way to make one unless the server says so', () => visit(() => {}, async (_site, page) => {
    await page.shows('Forgot your password?')
    assert.ok(!(await page.text()).includes('Create an account'))
  }))

  const INVITE = { workspace_name: 'Kim’s Bakery', invited_by: 'Kim', role: 'member', expires_at: '2027-01-06T12:00:00Z' }

  test('an invite: says whose it is, and its secret leaves the address bar', () => visit((site) => {
    site.answers['POST /invites/check'] = INVITE
    site.answers['POST /invites/accept'] = site.answers.sam
  }, async (site, page) => {
    await page.shows('Join Kim’s Bakery')
    await page.shows('Kim invited you to join as a member.')
    await details(page)
    await page.click('Create account and join')
    await page.click('Skip, and look around')
    await inside(page)
    assert.deepEqual(what(site, 'POST /invites/accept'), [{ token: 'made+up/token', ...SENT }])
    await keptNowhere(site, page, 'made')
  }, '#invite=made%2Bup%2Ftoken'))

  test('a used invite says so. One that couldn’t be checked isn’t called used', () => visit((site) => {
    site.failing.set('/invites/check', 'dropped')
  }, async (site, page) => {
    await page.shows('We couldn\'t check your invite yet')
    site.failing.clear()
    site.refusing.set('POST /invites/check', { status: 404, detail: 'This invite was already used.' })
    await page.click('Try again')
    await says(page, 'This invite was already used.')
    await page.click('Go to sign in')
    await page.shows('Sign in to your Security Hub workspace.')
    await keptNowhere(site, page, 'made-up-token')
  }, '#invite=made-up-token'))

  test('someone already signed in isn’t signed out by opening an invite', () => visit((site) => {
    site.answers['/auth/status'] = { ...site.answers['/auth/status'], user: site.answers.sam }
  }, async (site, page) => {
    await page.shows('You\'re already signed in')
    assert.ok(!site.asked.includes('/auth/logout') && !site.asked.includes('/invites/check'))
    await page.click('Go to Security Hub instead')
    await inside(page)
  }, '#invite=made-up-token'))

  test('a sign-up link sends its secret along with the new account', () => visit((site) => {
    site.answers['POST /auth/signup-links/check'] = { expires_at: '2027-01-06T12:00:00Z' }
    site.answers['POST /auth/signup'] = site.answers.sam
  }, async (site, page) => {
    await details(page)
    await page.run("document.querySelector('input[value=business]').click()")
    await page.click('Create account')
    await page.click('Skip, and look around')
    await inside(page)
    assert.deepEqual(what(site, 'POST /auth/signup'), [{ ...NEW_WORKSPACE, profile: 'business', signup_token: 'made-up-token' }])
    await keptNowhere(site, page, 'made-up-token')
  }, '#signup=made-up-token'))
})

test('opening an unsubscribe link changes nothing until the button is pressed', () => visit((site) => {
  site.answers['POST /email/unsubscribe'] = null
}, async (site, page) => {
  await page.shows('Stop the weekly email?')
  await new Promise((resolve) => setTimeout(resolve, 300))
  assert.deepEqual(site.sent, [])
  await page.click('Stop weekly emails')
  await page.shows('You’re unsubscribed')
  assert.deepEqual(what(site, 'POST /email/unsubscribe'), [{ token: 'made-up-token' }])
}, '#unsubscribe=made-up-token'))
