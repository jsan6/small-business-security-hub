// "I think I got hacked", the public page: it works without signing in, asks
// the server nothing, and fits a phone.
import assert from 'node:assert/strict'
import { after, before, test } from 'node:test'
import { startBrowser, startSite, type Page, type Site } from './browser.ts'

let browser: Awaited<ReturnType<typeof startBrowser>>
before(async () => { browser = await startBrowser() })
after(() => browser?.stop())

async function withPage(check: (site: Site, page: Page) => Promise<void>) {
  const site = await startSite()
  const page = await browser.newPage({ folded: true }) // so nothing at all is kept in the browser
  try {
    await page.phone(390)
    await check(site, page)
  } finally {
    await page.close()
    site.stop()
  }
}

const heading = (page: Page, title: string) =>
  page.until(`the heading “${title}”, with the focus`, () =>
    page.run<boolean>(`document.activeElement?.tagName === 'H1' && document.activeElement.innerText === ${JSON.stringify(title)}`))

async function answer(page: Page, happened: string[], accounts: string[] = [], canSignIn = '') {
  await heading(page, 'What happened?')
  for (const what of happened) await page.click(what)
  await page.click('Continue')
  if (accounts.length) {
    await heading(page, 'Which account?')
    for (const account of accounts) await page.click(account)
    await page.click('Continue')
  }
  if (canSignIn) {
    await heading(page, 'Can you still sign in to it?')
    await page.click(canSignIn)
  }
}

test('the sign-in page leads to it', () => withPage(async (site, page) => {
  site.answers['/auth/status'] = { setup_required: false, signup_open: false, reset_by_email: 'unavailable', user: null }
  await page.open(site.url)
  await page.shows('Think you’ve been hacked?')
  await page.run(`[...document.querySelectorAll('a')].find((a) => a.innerText === 'Start here').click()`)
  await heading(page, 'You’re not in trouble. Let’s go step by step.')
}))

test('it works to the end with no server, saves nothing, and never says you’re safe', () => withPage(async (site, page) => {
  await page.open(`${site.url}hacked`)
  await page.click('Start')
  await answer(page, ['Someone got into my email'], ['Google or Gmail'], 'No')
  await heading(page, 'Get back into your account')
  assert.equal(await page.run(`document.querySelector('main ul a').hostname`), 'support.google.com')
  await page.click('Done')
  await heading(page, 'Change your email password')
  await page.click('Skip for now')
  for (let i = 0; i < 3; i++) {
    await page.shows(`Step ${i + 3} of 5`)
    await page.click('Done')
  }
  await heading(page, 'That’s the end of the list')
  await page.shows('You did 4 of 5 steps.')
  await page.shows('Security Hub can’t see your email, bank or other accounts.')
  // What was skipped is one tap away.
  await page.click('Change your email password')
  await heading(page, 'Change your email password')

  assert.deepEqual(site.asked, [])
  assert.equal(await page.run(`localStorage.length + sessionStorage.length + document.cookie.length`), 0)
  assert.ok(!(await page.seen()).some((text) => /you.re safe|all clear/i.test(text)))
}))

test('adding “Money is missing” puts the bank first', () => withPage(async (site, page) => {
  await page.open(`${site.url}hacked`)
  await page.click('Start')
  await answer(page, ['Someone got into my email'], ['Google or Gmail'], 'No')
  await page.click('Change my answers')
  await heading(page, 'What happened?')
  await page.click('Money is missing')
  await page.click('Continue')
  await page.click('Continue')
  await page.click('No')
  await heading(page, 'Call your bank now')
}))

test('“I’m not sure” and the others can’t both be chosen', () => withPage(async (site, page) => {
  await page.open(`${site.url}hacked`)
  await page.click('Start')
  await heading(page, 'What happened?')
  const chosen = () => page.run<string[]>(`[...document.querySelectorAll('[aria-pressed=true]')].map((b) => b.innerText.trim())`)
  await page.click('Money is missing')
  await page.click('I’m not sure')
  await page.until('only “I’m not sure”', async () => (await chosen()).join() === 'I’m not sure')
  await page.click('I clicked something bad')
  await page.until('only the other one', async () => (await chosen()).join() === 'I clicked something bad')
}))

test('outside the US, the US government pages are hidden', () => withPage(async (site, page) => {
  await page.open(`${site.url}hacked`)
  await page.click('Start')
  await answer(page, ['A message says my files are locked'])
  for (let i = 0; i < 4; i++) await page.click('Done')
  await page.shows('www.cisa.gov')
  await page.run(`document.querySelector('input[type=checkbox]').click()`)
  await page.until('no US page', async () => !(await page.text()).includes('www.cisa.gov'))
}))

test('every screen fits a small phone, with big buttons', () => withPage(async (site, page) => {
  await page.phone(320)
  await page.open(`${site.url}hacked`)
  const fits = async () => {
    assert.ok(await page.run<boolean>('document.documentElement.scrollWidth <= innerWidth'), 'scrolls sideways')
    assert.deepEqual(await page.run(`[...document.querySelectorAll('main button')].filter((b) => b.offsetHeight < 44).map((b) => b.innerText)`), [])
  }
  await page.shows('Start')
  await fits()
  await page.click('Start')
  await heading(page, 'What happened?')
  await fits()
  await page.click('I got a strange sign-in alert')
  await page.click('Continue')
  await heading(page, 'Which account?')
  await fits()
  await page.click('Microsoft or Outlook')
  await page.click('Continue')
  await page.click('I don’t know')
  await heading(page, 'Don’t use the links in the alert')
  for (let i = 0; i < 5; i++) {
    await fits()
    await page.click('Done')
  }
  await heading(page, 'That’s the end of the list')
  await fits()
}))
