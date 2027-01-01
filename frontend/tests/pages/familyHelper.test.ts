// "Let someone you trust help" and "People you help", on the Account page. npm run build && npm run test:pages
import assert from 'node:assert/strict'
import { after, before, describe, test } from 'node:test'
import { startBrowser, startSite, type Page, type Site } from './browser.ts'

let browser: Awaited<ReturnType<typeof startBrowser>>
before(async () => {
  browser = await startBrowser()
})
after(() => browser?.stop())

const helper = (more = {}) => ({ id: 3, state: 'active', name: 'Robin Example', email: 'robin@example.com', code_expires_at: null, confirmed_at: '2026-12-30T12:00:00Z', looked_at: null, ...more })
const look = { name: 'Made-up home', score: 64, parts: [{ part: 'controls', points: 30, most: 50 }], tasks: [{ title: 'Turn on two-step sign-in', due_date: '2027-02-01', priority: 'high' }], more_tasks: 2 }

async function onPage({ hosted = true, role = 'owner', helpers = [] as object[], homes = [] as object[] }, check: (site: Site, page: Page) => Promise<void>) {
  const site = await startSite()
  const { user } = site.answers['/auth/status']
  Object.assign(user, { server_hosted: hosted, role, two_step_enabled_at: null })
  site.answers['/helpers'] = { available: true, most: 5, helpers }
  site.answers['/helping'] = { available: true, homes }
  const page = await browser.newPage()
  try {
    await page.open(site.url)
    await page.click('Account', 'aside')
    await page.shows('Change password')
    await check(site, page)
  } finally {
    await page.close()
    site.stop()
  }
}
const typeIn = (page: Page, form: string, value: string) => page.run(`(() => {
  const box = document.querySelector('form[aria-label="${form}"] input')
  Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(box, '${value}')
  box.dispatchEvent(new Event('input', { bubbles: true }))
})()`)

describe('Family helper', { concurrency: 4 }, () => {
  test('a copy of your own shows nothing about it, and asks for nothing', () => onPage({ hosted: false }, async (site, page) => {
    assert.ok(!(await page.text()).includes('Let someone you trust help') && !(await page.text()).includes('People you help'))
    assert.ok(!site.asked.includes('/helpers') && !site.asked.includes('/helping'))
  }))

  test('someone who isn’t an owner can help others, but can’t let anyone in', () => onPage({ role: 'member' }, async (site, page) => {
    await page.shows('People you help')
    assert.ok(!(await page.text()).includes('Let someone you trust help'))
    assert.ok(!site.asked.includes('/helpers'))
  }))

  test('making a code warns about scams, says what they see, and shows it once', () => onPage({}, async (site, page) => {
    await page.shows('Your open to-dos: the title as you wrote it')
    await page.shows('“I think I got hacked”')
    await page.click('Make a code for someone')
    await page.shows('Then stop: it’s a scam.')
    site.answers['POST /helpers'] = { id: 3, code: 'ABCD-EFGH-JKLM', code_expires_at: '2027-01-02T12:00:00Z' }
    site.answers['/helpers'] = { available: true, most: 5, helpers: [helper({ state: 'invited', name: null, email: null, code_expires_at: '2027-01-02T12:00:00Z' })] }
    await typeIn(page, 'Make a helper code', 'made up words')
    await page.click('Make the code')
    await page.shows('ABCD-EFGH-JKLM')
    // On the box itself: with nothing focused, "the focused thing" is the whole page, and that has the code in it too.
    assert.equal(await page.run(`document.activeElement === document.querySelector('code').closest('div')`), true)
    await page.click('Done')
    assert.ok(!(await page.text()).includes('ABCD-EFGH-JKLM'))
    await page.shows('A code nobody has used yet.')
  }))

  test('nobody is let in before the yes, and it asks whether it’s them', () => onPage({ helpers: [helper({ state: 'waiting', confirmed_at: null })] }, async (site, page) => {
    await page.shows('Is this the person you gave the code to?')
    await page.shows('robin@example.com')
    site.answers['POST /helpers/3/confirm'] = null
    site.answers['/helpers'] = { available: true, most: 5, helpers: [helper()] }
    assert.ok(!site.asked.includes('/helpers/3/confirm'))
    await page.click('Yes, let Robin Example look')
    await page.shows('Robin Example can see your score and to-dos now.')
    await page.shows('Hasn’t looked yet.')
  }))

  test('it can be stopped', () => onPage({ helpers: [helper({ looked_at: new Date(Date.now() - 2 * 3_600_000).toISOString() })] }, async (site, page) => {
    await page.shows('Last looked 2 hours ago.')
    site.answers['DELETE /helpers/3'] = null
    site.answers['/helpers'] = { available: true, most: 5, helpers: [] }
    await page.click('Stop sharing with Robin Example')
    await page.shows('Robin Example can’t see anything any more.')
    assert.ok(site.sent.some((one) => one.to === 'DELETE /helpers/3') || site.asked.includes('/helpers/3'))
  }))

  test('a helper types the code, and waits', () => onPage({}, async (site, page) => {
    await page.click('I have a helper code')
    await typeIn(page, 'Type a helper code', 'abcd-efgh-jklm')
    site.answers['POST /helping'] = { id: 7, state: 'waiting', name: null }
    site.answers['/helping'] = { available: true, homes: [{ id: 7, state: 'waiting', name: null }] }
    await page.click('Offer to help')
    await page.shows('Good. Now they have to say yes.')
    await page.shows('Waiting for their yes')
    assert.deepEqual(site.sent.filter((one) => one.to === 'POST /helping').map((one) => one.body), [{ code: 'abcd-efgh-jklm' }])
  }))

  test('a helper looks only when they press it, and sees it can’t be changed', () => onPage({ homes: [{ id: 7, state: 'active', name: 'Made-up home' }] }, async (site, page) => {
    site.answers['/helping/7'] = look
    await page.shows('Made-up home')
    assert.ok(!site.asked.includes('/helping/7'))  // every look is written down, so none by itself
    await page.click('Look at Made-up home')
    await page.shows('They can see that you looked.')
    await page.shows('Turn on two-step sign-in')
    await page.shows('Due Feb 1')
    await page.shows('And 2 more.')
    await page.shows('Never ask for their password')
    await page.click('Close')
    assert.ok(!(await page.text()).includes('Turn on two-step sign-in'))
  }))

  test('when sharing was stopped, what was open goes away', () => onPage({ homes: [{ id: 7, state: 'active', name: 'Made-up home' }] }, async (site, page) => {
    site.answers['/helping/7'] = look
    await page.click('Look at Made-up home')
    await page.shows('And 2 more.')
    await page.shows('Here it is. They can see that you looked.')  // the list was read again by now
    site.answers['DELETE /helping/7'] = null
    site.answers['/helping'] = { available: true, homes: [] }
    await page.click('Stop helping Made-up home')
    await page.shows('You can’t see anything of theirs any more.')
    assert.ok(!(await page.text()).includes('And 2 more.'))
  }))

  test('the bell goes to the helpers, not to backups', () => onPage({ helpers: [helper({ state: 'waiting', confirmed_at: null })] }, async (site, page) => {
    site.answers['/reminders'] = { ...site.answers['/reminders'], items: [{ key: 'helper:3:1', kind: 'helper_waiting', severity: 'urgent', title: 'Robin Example used your helper code. Is it them?', detail: 'They see nothing until you say yes.', page: 'Family helper', on: null }] }
    await page.open(site.url)
    await page.shows('Security Overview')
    await page.run(`[...document.querySelectorAll('button')].find((one) => /reminder/i.test(one.getAttribute('aria-label') ?? '')).click()`)
    await page.click('Open your helpers')
    await page.until('the helpers in view', () => page.run<boolean>(`document.activeElement.id === 'helpers-heading'`))
  }))
})
