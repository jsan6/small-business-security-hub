// "I think I got hacked", signed in: progress is saved, carries on after a
// reload, and can be printed or deleted.
import assert from 'node:assert/strict'
import { after, before, test } from 'node:test'
import { startBrowser, startSite, type Page, type Site } from './browser.ts'

let browser: Awaited<ReturnType<typeof startBrowser>>
before(async () => { browser = await startBrowser() })
after(() => browser?.stop())

const AT = '2026-12-30T15:04:00Z'
const saved = (changed: object = {}, answers: object = {}) => ({
  started_at: AT, changed_at: AT, finished_at: null, owner_told: false, unreadable: false,
  answers: {
    happened: ['email'], accounts: ['google'], can_sign_in: 'no', in_us: true,
    marks: { 'account-recover': { as: 'done', at: AT }, 'email-secure': { as: 'skipped', at: AT } }, ...answers,
  },
  ...changed,
})

async function withApp(before: object | null, check: (site: Site, page: Page) => Promise<void>) {
  const site = await startSite()
  const page = await browser.newPage()
  site.answers['/bad-day'] = before
  site.answers['/bad-day/who-knows'] = { names: [], choice: 'nobody' }
  site.answers['PUT /bad-day'] = saved()
  site.answers['DELETE /bad-day'] = null
  site.answers['/bad-day/noticed'] = { days: 30, new_devices: [], wrong_passwords: 2, wrong_codes: 0, changes: [], devices: [] }
  try {
    await page.open(site.url)
    await page.click('I think I got hacked', 'aside')
    await check(site, page)
  } finally {
    await page.close()
    site.stop()
  }
}

const puts = (site: Site) => site.sent.filter((one) => one.to === 'PUT /bad-day').map((one) => one.body)

test('each step is saved as you go', () => withApp(null, async (site, page) => {
  await page.shows('Only you can see your answers here.')
  await page.click('Start')
  await page.click('Money is missing')
  assert.equal(puts(site).length, 0, 'nothing is saved before there are steps')
  await page.click('Continue')
  await page.shows('Call your bank now')
  await page.click('Done')
  await page.shows('Write down what’s missing')
  await page.click('Skip for now')
  await page.until('three saves', async () => puts(site).length >= 2 && Object.keys((puts(site).at(-1) as { marks: object }).marks).length === 2)
  assert.deepEqual(puts(site).at(-1), {
    happened: ['money'], accounts: [], can_sign_in: null, in_us: true, finished: false, tell_owner: null,
    marks: { 'bank-call': 'done', 'money-notes': 'skipped' },
  })
  await page.shows('Saved. You can stop')
}))

test('it carries on at the first step that isn’t marked', () => withApp(saved(), async (_site, page) => {
  await page.shows('Look for what they left behind')
  await page.shows('Step 3 of 6')
}))

test('a finished one opens at the end', () => withApp(saved({ finished_at: AT }), async (_site, page) => {
  await page.shows('That’s the end of the list')
}))

test('if saving fails it says so, you can go on, and nothing is lost', () => withApp(saved(), async (site, page) => {
  await page.shows('Look for what they left behind')
  site.failing.set('/bad-day', 'error')
  await page.click('Done')
  await page.shows('Your last step isn’t saved yet. You can go on.')
  await page.shows('Step 4 of 6')
  assert.ok(!(await page.text()).includes('Saved. You can stop'))
  site.failing.clear()
  site.sent.length = 0 // only what's sent from now on counts
  await page.click('Save again')
  await page.shows('Saved. You can stop')
  assert.equal((puts(site).at(-1) as { marks: Record<string, string> }).marks['email-rules'], 'done')
}))

test('it doesn’t say “Saved” before the server has answered', () => withApp(saved(), async (site, page) => {
  await page.shows('Saved. You can stop')
  site.failing.set('/bad-day', 'silent')
  await page.click('Done')
  await page.shows('Step 4 of 6')
  await page.shows('Saving…')
  assert.ok(!(await page.text()).includes('Saved. You can stop'))
}))

test('if it can’t be read or loaded, it says so and doesn’t pretend you never started', async () => {
  await withApp(saved({ answers: null, unreadable: true }), async (_site, page) => {
    await page.shows('what you did can’t be read')
    await page.shows('You’re not in trouble.')
  })
  const site = await startSite()
  const page = await browser.newPage()
  try {
    site.answers['/bad-day/who-knows'] = { names: [], choice: 'nobody' }
    site.failing.set('/bad-day', 'error')
    await page.open(site.url)
    await page.click('I think I got hacked', 'aside')
    await page.shows('We couldn’t check whether you started this before.')
    await page.shows('Open the steps without saving')
    assert.ok(!(await page.text()).includes('Only you can see your answers here.'))
  } finally {
    await page.close()
    site.stop()
  }
})

test('the summary says what was done and when, and who wrote it', () => withApp(saved(), async (_site, page) => {
  await page.click('What I did and when')
  await page.shows('Someone tried a wrong password for your account 2 times.')
  const text = await page.text()
  for (const wanted of [
    'Written by the person named here. Security Hub didn’t investigate or confirm it.',
    'Someone got into my email', 'Google or Gmail', 'Get back into your account', 'Not yet', 'Notes, by hand',
  ]) assert.ok(text.includes(wanted), wanted)
  assert.match(text, /Done, .*2026/)
  assert.match(text, /Skipped, .*2026/)
  assert.doesNotMatch(text, /\d+\.\d+\.\d+\.\d+|you.re safe/i)
  assert.equal(await page.run('document.querySelectorAll("main article input, main article textarea").length'), 0)
}))

test('deleting asks first, and starts again', () => withApp(saved(), async (site, page) => {
  await page.click('Delete my progress and start again')
  await page.shows('Delete your progress? This can’t be undone.')
  const deleted = () => site.asked.filter((path) => path === '/bad-day').length
  const beforeYes = deleted()
  await page.click('Yes, delete it')
  await page.shows('You’re not in trouble.')
  assert.equal(deleted(), beforeYes + 1)
  assert.ok(!(await page.text()).includes('What I did and when'))
}))
